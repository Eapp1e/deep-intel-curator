#!/usr/bin/env python3
"""Stage 3a Deterministic Rule Scoring, Deduplication, RRF Fusion, and Diversity Selection.

Ported/adapted from mvanhorn/last30days-skill (MIT):
- Standard Reciprocal Rank Fusion (RRF, K=60) across (channel, perspective) streams
- CJK-aware hybrid trigram/token near-duplicate clustering (collapsing syndicated clones)
- Per-platform log1p engagement weighting & reference scaling (signals.py)
- Diversity-preserving Top-K pool reservation across all orthogonal perspectives
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from _common import (
    MODE_CONFIGS,
    PERSPECTIVES,
    RESOURCES_DIR,
    RRF_K,
    ensure_utf8_stdio,
    extract_domain,
    extract_source_family,
    load_yaml,
    log1p_safe,
    read_json,
    read_jsonl,
    recency_decay_score,
    text_similarity,
    write_json,
    write_jsonl,
)

ensure_utf8_stdio()

# Per-platform weighted log1p engagement formulas & upper reference ceilings
# Adapted directly from mvanhorn/last30days-skill/scripts/lib/signals.py
ENGAGEMENT_WEIGHTS: dict[str, list[tuple[str, float]]] = {
    "hackernews": [("points", 0.55), ("comments", 0.45)],
    "reddit": [("score", 0.55), ("num_comments", 0.45)],
    "github": [("stars", 0.65), ("forks", 0.20), ("comments", 0.15)],
    "v2ex": [("replies", 1.0)],
    "juejin": [("likes", 0.40), ("comments", 0.25), ("saves", 0.15), ("views", 0.20)],
    "devto": [("reactions", 0.60), ("comments", 0.40)],
    "x": [("likes", 0.55), ("reposts", 0.25), ("replies", 0.20)],
    "youtube": [("views", 0.50), ("likes", 0.35), ("comments", 0.15)],
}

PLATFORM_LOG_REF: dict[str, float] = {
    "hackernews": 6.2,   # ~log1p(500)
    "reddit": 7.6,       # ~log1p(2000)
    "github": 9.2,       # ~log1p(10000)
    "v2ex": 4.8,         # ~log1p(120)
    "juejin": 6.8,       # weighted views+likes scale
    "devto": 5.5,        # ~log1p(250)
    "x": 9.2,
    "youtube": 10.3,
}

CLICKBAIT_PATTERNS = [
    re.compile(r"(?i)\b(shocking|unbelievable|you won't believe|secret trick|10x overnight|miracle)\b"),
    re.compile(r"(震惊|重磅炸弹|彻夜难眠|全网疯传|不转不是|竟然|惊呆|割韭菜必看|太可怕了)"),
]

SIGNAL_DATA_PATTERNS = [
    re.compile(r"\b\d+(?:\.\d+)?%"),
    re.compile(r"\b(?:benchmark|ablation|latency|throughput|dataset|github\.com|arxiv|doi|rfc|v\d+\.\d+)\b", re.I),
    re.compile(r"(实测|基准测试|源码|架构|论文|财报|数据对比|吞吐|延迟|复现)"),
]


def _load_domain_rules(tiers_path: Path, registry_path: Path, profile_path: Path) -> dict[str, Any]:
    tiers = load_yaml(tiers_path, {}) or {}
    registry = load_yaml(registry_path, {}) or {}
    profile = load_yaml(profile_path, {}) or {}

    tier_map: dict[str, str] = {}
    for tier_key, label in (("tier_s", "S"), ("tier_a", "A"), ("tier_b", "B"), ("tier_c", "C")):
        for dom in tiers.get(tier_key, []) or []:
            tier_map[str(dom).strip().lower()] = label

    # Registry trusted sources automatically get at least Tier A (or their declared tier)
    for src in registry.get("sources", []) or []:
        dom = extract_domain(src.get("url") or src.get("feed_url") or "")
        if not dom:
            continue
        declared = str(src.get("tier", "A")).upper()
        if declared not in {"S", "A", "B", "C"}:
            declared = "A"
        prev = tier_map.get(dom)
        rank_order = {"S": 4, "A": 3, "B": 2, "C": 1}
        if prev is None or rank_order[declared] > rank_order[prev]:
            tier_map[dom] = declared

    blacklist = {str(d).strip().lower() for d in (tiers.get("blacklist", []) or [])}
    blacklist.update(str(d).strip().lower() for d in (profile.get("blocked_domains", []) or []))

    return {"tier_map": tier_map, "blacklist": blacklist, "profile": profile}


def _match_domain_set(domain: str, domain_set: set[str]) -> bool:
    if not domain:
        return False
    if domain in domain_set:
        return True
    parts = domain.split(".")
    for i in range(1, len(parts) - 1):
        if ".".join(parts[i:]) in domain_set:
            return True
    return False


def _authority_score(domain: str, url: str, tier_map: dict[str, str]) -> tuple[str, float]:
    # Exact or suffix match in tier_map
    matched_tier: str | None = None
    if domain in tier_map:
        matched_tier = tier_map[domain]
    else:
        parts = domain.split(".")
        for i in range(1, len(parts) - 1):
            sub = ".".join(parts[i:])
            if sub in tier_map:
                matched_tier = tier_map[sub]
                break

    if matched_tier is None:
        # Structural heuristics for authoritative primary sites
        if domain.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk")):
            matched_tier = "S"
        elif domain.startswith(("docs.", "developer.", "developers.", "spec.", "research.")):
            matched_tier = "S"
        elif "/docs/" in url.lower() or "/whitepaper" in url.lower() or "/releases/tag/" in url.lower():
            matched_tier = "A"
        else:
            matched_tier = "C"

    points = {"S": 20.0, "A": 15.0, "B": 10.0, "C": 5.0}[matched_tier]
    return matched_tier, points


def _engagement_score(item: dict[str, Any], max_points: float = 8.0) -> float:
    eng = item.get("engagement") or {}
    if not eng:
        return 0.0
    channels = item.get("channels_seen") or ["web"]
    best_norm = 0.0
    for ch in channels:
        weights = ENGAGEMENT_WEIGHTS.get(ch)
        if weights:
            weighted = sum(log1p_safe(eng.get(field)) * w for field, w in weights)
            if weighted > 0:
                ref = PLATFORM_LOG_REF.get(ch, 7.6)
                best_norm = max(best_norm, min(1.0, weighted / ref))
    if best_norm == 0.0:
        # Generic fallback for score/likes/stars/upvotes
        generic_val = max(
            (log1p_safe(eng.get(k)) for k in ("score", "points", "stars", "likes", "upvotes", "replies", "comments")),
            default=0.0,
        )
        if generic_val > 0:
            best_norm = min(1.0, generic_val / 7.6)
    return round(best_norm * max_points, 2)


def _signal_density_score(item: dict[str, Any], max_points: float = 5.0) -> float:
    title = item.get("title", "")
    snippet = item.get("snippet", "")
    combined = f"{title} {snippet}"

    score = 2.5  # Neutral midpoint
    # Positive signal density markers
    data_hits = sum(1 for pat in SIGNAL_DATA_PATTERNS if pat.search(combined))
    score += min(2.0, data_hits * 0.75)
    if len(snippet) >= 180:
        score += 0.5
    # Negative clickbait / thin noise markers
    clickbait_hits = sum(1 for pat in CLICKBAIT_PATTERNS if pat.search(title))
    score -= min(2.5, clickbait_hits * 1.25)
    if len(title) < 8:
        score -= 0.75

    return round(min(max_points, max(0.0, score)), 2)


def _compute_rrf_scores(items: list[dict[str, Any]]) -> dict[str, float]:
    """Compute Reciprocal Rank Fusion score across every (channel:perspective) stream."""
    raw_rrf: dict[str, float] = {}
    for item in items:
        sid = item["source_id"]
        ranks = item.get("stream_ranks") or {"web:domain_analysis": 10}
        rrf_sum = sum(1.0 / (RRF_K + max(1, int(rank))) for rank in ranks.values())
        # Mild bonus for genuine cross-channel corroboration
        corrob = max(1, int(item.get("corroboration_count", 1)))
        rrf_sum *= 1.0 + 0.25 * min(3, corrob - 1)
        raw_rrf[sid] = rrf_sum

    max_val = max(raw_rrf.values(), default=1.0) or 1.0
    # Normalize RRF contribution into [0, 7.0]
    return {sid: round((val / max_val) * 7.0, 2) for sid, val in raw_rrf.items()}


def score_and_select(
    raw_items: list[dict[str, Any]],
    *,
    mode: str,
    anchor_date: str,
    tiers_path: Path = RESOURCES_DIR / "domain_tiers.yaml",
    registry_path: Path = RESOURCES_DIR / "sources_registry.yaml",
    profile_path: Path = RESOURCES_DIR / "profile.yaml",
    half_life_override: float | None = None,
    dedup_threshold: float = 0.72,
    top_k_override: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cfg = MODE_CONFIGS[mode]
    half_life = half_life_override if half_life_override is not None else float(cfg["half_life_days"])
    top_k = top_k_override if top_k_override is not None else int(cfg["top_k_fetch"])
    min_per_persp = int(cfg["min_per_perspective"])
    max_per_domain = int(cfg["max_per_domain"])

    rules = _load_domain_rules(tiers_path, registry_path, profile_path)
    tier_map = rules["tier_map"]
    blacklist = rules["blacklist"]

    dropped: list[dict[str, Any]] = []
    eligible: list[dict[str, Any]] = []

    # Pass 1: Blacklist filtering (Tier D content farms / blocked domains)
    for row in raw_items:
        dom = row.get("domain") or extract_domain(row.get("raw_url", ""))
        if _match_domain_set(dom, blacklist):
            dropped.append({
                "source_id": row["source_id"],
                "raw_url": row.get("raw_url", ""),
                "domain": dom,
                "title": row.get("title", ""),
                "drop_stage": "rule_blacklist",
                "drop_reason": f"Blacklisted content farm / low-signal domain: {dom}",
            })
            continue
        item = dict(row)
        item["domain"] = dom
        item["source_family"] = item.get("source_family") or extract_source_family(item.get("raw_url", ""), item.get("publisher"))
        tier, auth_pts = _authority_score(dom, item.get("raw_url", ""), tier_map)
        item["domain_tier"] = tier
        item["_auth_pts"] = auth_pts
        eligible.append(item)

    # Pass 2: CJK-aware near-duplicate clustering (keep highest-authority copy, merge corroboration)
    # Sort so highest-authority & richer snippet items become cluster anchors first
    eligible.sort(
        key=lambda x: (-x["_auth_pts"], -int(x.get("corroboration_count", 1)), -len(x.get("snippet", "")), x["source_id"])
    )
    clustered: list[dict[str, Any]] = []
    for item in eligible:
        cand_text = f"{item.get('title', '')} {item.get('snippet', '')[:160]}".strip()
        merged_into = None
        if cand_text:
            for rep in clustered:
                rep_text = f"{rep.get('title', '')} {rep.get('snippet', '')[:160]}".strip()
                if text_similarity(cand_text, rep_text) >= dedup_threshold:
                    merged_into = rep
                    break
        if merged_into is not None:
            merged_into["corroboration_count"] = int(merged_into.get("corroboration_count", 1)) + 1
            for ch in item.get("channels_seen", []):
                if ch not in merged_into["channels_seen"]:
                    merged_into["channels_seen"].append(ch)
            for p in item.get("perspectives_seen", []):
                if p not in merged_into["perspectives_seen"]:
                    merged_into["perspectives_seen"].append(p)
            for sk, rk in (item.get("stream_ranks") or {}).items():
                prev_rk = merged_into.setdefault("stream_ranks", {}).get(sk)
                if prev_rk is None or rk < prev_rk:
                    merged_into["stream_ranks"][sk] = rk
            dropped.append({
                "source_id": item["source_id"],
                "raw_url": item.get("raw_url", ""),
                "domain": item.get("domain", ""),
                "title": item.get("title", ""),
                "drop_stage": "near_duplicate",
                "drop_reason": f"Near-duplicate collapsed into {merged_into['source_id']} ({merged_into['domain']})",
            })
        else:
            clustered.append(item)

    # Pass 3: RRF + deterministic 50-point rule_score
    rrf_map = _compute_rrf_scores(clustered)
    scored: list[dict[str, Any]] = []
    for item in clustered:
        sid = item["source_id"]
        auth_pts = float(item.pop("_auth_pts"))
        rec_pts = recency_decay_score(item.get("published_at"), anchor_date, half_life_days=half_life, max_points=10.0)
        rrf_pts = rrf_map.get(sid, 0.0)
        eng_pts = _engagement_score(item, max_points=8.0)
        corrob_eng_pts = round(min(15.0, rrf_pts + eng_pts), 2)
        sig_pts = _signal_density_score(item, max_points=5.0)
        rule_total = round(min(50.0, auth_pts + rec_pts + corrob_eng_pts + sig_pts), 2)

        item["rule_score"] = rule_total
        item["rule_score_breakdown"] = {
            "authority": auth_pts,
            "recency": rec_pts,
            "rrf_corroboration": rrf_pts,
            "engagement": eng_pts,
            "corroboration_engagement_capped": corrob_eng_pts,
            "signal_density": sig_pts,
        }
        item["selected_for_fetch"] = False
        scored.append(item)

    scored.sort(key=lambda x: (-x["rule_score"], -int(x.get("corroboration_count", 1)), x["source_id"]))

    # Pass 4: Diversity-preserving Top-K selection (adapted from last30days/cluster_diversity.py)
    selected_ids: set[str] = set()
    family_counts: dict[str, int] = {}

    def _try_select(cand: dict[str, Any]) -> bool:
        sid = cand["source_id"]
        if sid in selected_ids or len(selected_ids) >= top_k:
            return False
        fam = cand.get("source_family") or cand.get("domain", "")
        if family_counts.get(fam, 0) >= max_per_domain:
            return False
        selected_ids.add(sid)
        family_counts[fam] = family_counts.get(fam, 0) + 1
        return True

    # First reserve min_per_perspective slots for every orthogonal perspective
    for persp in PERSPECTIVES:
        taken = 0
        for cand in scored:
            if persp in (cand.get("perspectives_seen") or []):
                if _try_select(cand):
                    taken += 1
                    if taken >= min_per_persp:
                        break

    # Fill remaining Top-K slots globally by rule_score
    for cand in scored:
        if len(selected_ids) >= top_k:
            break
        _try_select(cand)

    for rank_idx, cand in enumerate(scored, 1):
        cand["rule_rank"] = rank_idx
        cand["selected_for_fetch"] = cand["source_id"] in selected_ids

    return scored, dropped


def cmd_score(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = read_json(run_dir / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")

    raw_items = read_jsonl(run_dir / "raw_items.jsonl")
    if not raw_items:
        raise SystemExit(f"ERROR: raw_items.jsonl is empty in {run_dir}. Ingest items first.")

    scored, dropped = score_and_select(
        raw_items,
        mode=manifest["mode"],
        anchor_date=manifest["anchor_date"],
        tiers_path=Path(args.domain_tiers) if args.domain_tiers else RESOURCES_DIR / "domain_tiers.yaml",
        registry_path=Path(args.registry) if args.registry else RESOURCES_DIR / "sources_registry.yaml",
        profile_path=Path(args.profile) if args.profile else RESOURCES_DIR / "profile.yaml",
        half_life_override=args.half_life,
        dedup_threshold=args.dedup_threshold,
        top_k_override=args.top_k,
    )

    write_jsonl(run_dir / "scored_candidates.jsonl", scored)
    write_jsonl(run_dir / "dropped_items.jsonl", dropped)
    manifest["current_stage"] = "stage_3a_rule_scored"
    write_json(run_dir / "run_manifest.json", manifest)

    selected = [s for s in scored if s["selected_for_fetch"]]
    persp_counts: dict[str, int] = {}
    for s in selected:
        for p in s.get("perspectives_seen", []):
            persp_counts[p] = persp_counts.get(p, 0) + 1

    print(json.dumps({
        "status": "ok",
        "raw_input_count": len(raw_items),
        "dropped_blacklist": sum(1 for d in dropped if d["drop_stage"] == "rule_blacklist"),
        "dropped_near_duplicate": sum(1 for d in dropped if d["drop_stage"] == "near_duplicate"),
        "scored_unique_count": len(scored),
        "selected_for_fetch": len(selected),
        "selected_perspectives": persp_counts,
        "top_5_preview": [
            {
                "source_id": s["source_id"],
                "rule_score": s["rule_score"],
                "tier": s["domain_tier"],
                "domain": s["domain"],
                "title": s["title"][:70],
            }
            for s in selected[:5]
        ],
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scorer.py", description="Deterministic rule scoring, dedup, RRF, and diversity selection")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("score", help="Score raw_items.jsonl and select Top-K candidates for fulltext fetch")
    ps.add_argument("--run-dir", required=True)
    ps.add_argument("--half-life", type=float, help="Override recency half-life in days")
    ps.add_argument("--dedup-threshold", type=float, default=0.72)
    ps.add_argument("--top-k", type=int, help="Override Top-K selection count")
    ps.add_argument("--domain-tiers", help="Custom domain_tiers.yaml path")
    ps.add_argument("--registry", help="Custom sources_registry.yaml path")
    ps.add_argument("--profile", help="Custom profile.yaml path")
    ps.set_defaults(func=cmd_score)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
