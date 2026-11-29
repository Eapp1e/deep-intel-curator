#!/usr/bin/env python3
"""Stage 3a Deterministic Rule Scoring, Deduplication, RRF Fusion, and Breadth-First Selection.

Upgraded features:
- 5-factor source intelligence scoring via resources/source_matrix.yaml
  (authority, comprehensiveness, discussion_volume, info_volume, signal_to_noise)
- Neutral engagement parity for no-vote primary academic/official domains (e.g. arXiv)
- Standard Reciprocal Rank Fusion (RRF, K=60) + CJK/EN near-duplicate clustering
- Two-layer diversity reservation (orthogonal perspectives + source archetypes)
- Per-root-domain soft cap so high-star platforms (e.g. GitHub) never crowd out papers/communities
"""
from __future__ import annotations

import argparse
import json
import math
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

ARCHETYPES = [
    "official_academic",
    "code_ecosystem",
    "deep_editorial",
    "high_discussion_community",
]

# Per-platform weighted log1p engagement formulas & upper reference ceilings
ENGAGEMENT_WEIGHTS: dict[str, list[tuple[str, float]]] = {
    "hackernews": [("points", 0.55), ("comments", 0.45)],
    "hf_papers": [("upvotes", 0.65), ("comments", 0.35)],
    "reddit": [("score", 0.55), ("num_comments", 0.45)],
    "github": [("stars", 0.65), ("forks", 0.20), ("comments", 0.15)],
    "v2ex": [("replies", 1.0)],
    "juejin": [("likes", 0.40), ("comments", 0.25), ("saves", 0.15), ("views", 0.20)],
    "devto": [("reactions", 0.60), ("comments", 0.40)],
    "x": [("likes", 0.55), ("reposts", 0.25), ("replies", 0.20)],
    "youtube": [("views", 0.50), ("likes", 0.35), ("comments", 0.15)],
}

PLATFORM_LOG_REF: dict[str, float] = {
    "hackernews": 6.2,
    "hf_papers": 4.8,
    "reddit": 7.6,
    "github": 9.2,
    "v2ex": 4.8,
    "juejin": 6.8,
    "devto": 5.5,
    "x": 9.2,
    "youtube": 10.3,
}

# Primary/editorial domains that have no public upvote/star counter receive fair engagement parity
NO_ENGAGEMENT_PARITY_DOMAINS = frozenset({
    "arxiv.org",
    "openreview.net",
    "openai.com",
    "deepmind.google",
    "anthropic.com",
    "ai.meta.com",
    "nature.com",
    "science.org",
    "ieee.org",
    "acm.org",
    "lilianweng.github.io",
    "martinfowler.com",
    "simonwillison.net",
    "interconnects.ai",
    "importai.substack.com",
    "metr.org",
    "reuters.com",
    "ft.com",
    "caixin.com",
})

CLICKBAIT_PATTERNS = [
    re.compile(r"(?i)\b(shocking|unbelievable|you won't believe|secret trick|10x overnight|miracle)\b"),
    re.compile(r"(震惊|重磅炸弹|彻夜难眠|全网疯传|不转不是|竟然|惊呆|割韭菜必看|太可怕了)"),
]

SIGNAL_DATA_PATTERNS = [
    re.compile(r"\b\d+(?:\.\d+)?%"),
    re.compile(r"\b(?:benchmark|ablation|latency|throughput|dataset|github\.com|arxiv|doi|rfc|v\d+\.\d+)\b", re.I),
    re.compile(r"(实测|基准测试|源码|架构|论文|财报|数据对比|吞吐|延迟|复现|避坑|测评)"),
]


def root_domain_of(domain: str) -> str:
    parts = [p for p in (domain or "").lower().split(".") if p]
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "edu", "ac", "net"}:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return domain.lower()


def _load_domain_rules(
    tiers_path: Path,
    registry_path: Path,
    profile_path: Path,
    matrix_path: Path,
) -> dict[str, Any]:
    tiers = load_yaml(tiers_path, {}) or {}
    registry = load_yaml(registry_path, {}) or {}
    profile = load_yaml(profile_path, {}) or {}
    matrix = load_yaml(matrix_path, {}) or {}

    tier_map: dict[str, str] = {}
    for tier_key, label in (("tier_s", "S"), ("tier_a", "A"), ("tier_b", "B"), ("tier_c", "C")):
        for dom in tiers.get(tier_key, []) or []:
            tier_map[str(dom).strip().lower()] = label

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

    platforms = {
        str(k).strip().lower(): v
        for k, v in (matrix.get("platforms") or {}).items()
        if isinstance(v, dict)
    }
    factor_weights = matrix.get("factor_weights") or {
        "authority": 0.30,
        "comprehensiveness": 0.20,
        "discussion_volume": 0.20,
        "info_volume": 0.15,
        "signal_to_noise": 0.15,
    }

    return {
        "tier_map": tier_map,
        "blacklist": blacklist,
        "profile": profile,
        "platforms": platforms,
        "factor_weights": factor_weights,
    }


def _match_domain_key(domain: str, mapping: dict[str, Any]) -> Any:
    if not domain:
        return None
    if domain in mapping:
        return mapping[domain]
    parts = domain.split(".")
    for i in range(1, len(parts) - 1):
        sub = ".".join(parts[i:])
        if sub in mapping:
            return mapping[sub]
    return None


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


def infer_source_archetype(domain: str, url: str, platforms: dict[str, dict[str, Any]]) -> str:
    prof = _match_domain_key(domain, platforms)
    if isinstance(prof, dict) and prof.get("archetype") in ARCHETYPES:
        return str(prof["archetype"])
    d = (domain or "").lower()
    if d in {"github.com", "gitlab.com", "huggingface.co", "paperswithcode.com"}:
        return "code_ecosystem"
    if (
        d in {"arxiv.org", "openreview.net", "semanticscholar.org", "nature.com", "science.org", "ieee.org", "acm.org"}
        or d.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk"))
        or d.startswith(("docs.", "developer.", "developers.", "spec.", "research."))
    ):
        return "official_academic"
    if d in {
        "news.ycombinator.com", "reddit.com", "v2ex.com", "linux.do", "zhihu.com",
        "xiaohongshu.com", "juejin.cn", "lobste.rs", "x.com", "twitter.com", "dev.to",
    }:
        return "high_discussion_community"
    return "deep_editorial"


def _authority_and_matrix_score(
    domain: str,
    url: str,
    tier_map: dict[str, str],
    platforms: dict[str, dict[str, Any]],
    factor_weights: dict[str, float],
) -> tuple[str, float, str, dict[str, float] | None]:
    archetype = infer_source_archetype(domain, url, platforms)
    matched_tier = _match_domain_key(domain, tier_map)
    if matched_tier is None:
        if domain.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk")):
            matched_tier = "S"
        elif domain.startswith(("docs.", "developer.", "developers.", "spec.", "research.")):
            matched_tier = "S"
        elif "/docs/" in url.lower() or "/whitepaper" in url.lower() or "/releases/tag/" in url.lower():
            matched_tier = "A"
        else:
            matched_tier = "C"

    prof = _match_domain_key(domain, platforms)
    if isinstance(prof, dict):
        factors = {
            k: float(prof.get(k, 7.0))
            for k in ("authority", "comprehensiveness", "discussion_volume", "info_volume", "signal_to_noise")
        }
        weighted_10 = sum(factors[k] * float(factor_weights.get(k, 0.2)) for k in factors)
        pts = round(min(20.0, max(5.0, weighted_10 * 2.0)), 2)
        return matched_tier, pts, archetype, factors

    tier_points = {"S": 19.0, "A": 15.0, "B": 11.0, "C": 6.0}[matched_tier]
    return matched_tier, tier_points, archetype, None


def _engagement_score(item: dict[str, Any], domain: str, max_points: float = 8.0) -> float:
    eng = item.get("engagement") or {}
    channels = item.get("channels_seen") or ["web"]
    best_norm = 0.0
    if eng:
        for ch in channels:
            weights = ENGAGEMENT_WEIGHTS.get(ch)
            if weights:
                weighted = sum(log1p_safe(eng.get(field)) * w for field, w in weights)
                if weighted > 0:
                    ref = PLATFORM_LOG_REF.get(ch, 7.6)
                    best_norm = max(best_norm, min(1.0, weighted / ref))
        if best_norm == 0.0:
            generic_val = max(
                (log1p_safe(eng.get(k)) for k in ("score", "points", "stars", "likes", "upvotes", "replies", "comments")),
                default=0.0,
            )
            if generic_val > 0:
                best_norm = min(1.0, generic_val / 7.6)
    if best_norm > 0.0:
        return round(best_norm * max_points, 2)
    # Engagement parity for authoritative primary/editorial platforms that have no star/vote counters
    if _match_domain_set(domain, set(NO_ENGAGEMENT_PARITY_DOMAINS)) or domain.endswith((".edu", ".gov")):
        return round(max_points * 0.40, 2)  # 3.2 pts parity baseline
    return 0.0


def _signal_density_score(item: dict[str, Any], max_points: float = 5.0) -> float:
    title = item.get("title", "")
    snippet = item.get("snippet", "")
    combined = f"{title} {snippet}"

    score = 2.5
    data_hits = sum(1 for pat in SIGNAL_DATA_PATTERNS if pat.search(combined))
    score += min(2.0, data_hits * 0.75)
    if len(snippet) >= 180:
        score += 0.5
    clickbait_hits = sum(1 for pat in CLICKBAIT_PATTERNS if pat.search(title))
    score -= min(2.5, clickbait_hits * 1.25)
    if len(title) < 8:
        score -= 0.75

    return round(min(max_points, max(0.0, score)), 2)


def _compute_rrf_scores(items: list[dict[str, Any]]) -> dict[str, float]:
    raw_rrf: dict[str, float] = {}
    for item in items:
        sid = item["source_id"]
        ranks = item.get("stream_ranks") or {"web:domain_analysis": 10}
        rrf_sum = sum(1.0 / (RRF_K + max(1, int(rank))) for rank in ranks.values())
        corrob = max(1, int(item.get("corroboration_count", 1)))
        rrf_sum *= 1.0 + 0.25 * min(3, corrob - 1)
        raw_rrf[sid] = rrf_sum

    max_val = max(raw_rrf.values(), default=1.0) or 1.0
    return {sid: round((val / max_val) * 7.0, 2) for sid, val in raw_rrf.items()}


def score_and_select(
    raw_items: list[dict[str, Any]],
    *,
    mode: str,
    anchor_date: str,
    tiers_path: Path = RESOURCES_DIR / "domain_tiers.yaml",
    registry_path: Path = RESOURCES_DIR / "sources_registry.yaml",
    profile_path: Path = RESOURCES_DIR / "profile.yaml",
    matrix_path: Path = RESOURCES_DIR / "source_matrix.yaml",
    half_life_override: float | None = None,
    dedup_threshold: float = 0.72,
    top_k_override: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cfg = MODE_CONFIGS[mode]
    half_life = half_life_override if half_life_override is not None else float(cfg["half_life_days"])
    top_k = top_k_override if top_k_override is not None else int(cfg["top_k_fetch"])
    min_per_persp = int(cfg["min_per_perspective"])
    max_per_family = int(cfg["max_per_domain"])
    # Soft cap per root platform (e.g. github.com or arxiv.org <= ~28% of Top-K, minimum 3)
    max_per_root = max(3, math.ceil(top_k * 0.28))

    rules = _load_domain_rules(tiers_path, registry_path, profile_path, matrix_path)
    tier_map = rules["tier_map"]
    blacklist = rules["blacklist"]
    platforms = rules["platforms"]
    factor_weights = rules["factor_weights"]

    dropped: list[dict[str, Any]] = []
    eligible: list[dict[str, Any]] = []

    # Pass 1: Blacklist filtering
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
        item["root_domain"] = root_domain_of(dom)
        item["source_family"] = item.get("source_family") or extract_source_family(item.get("raw_url", ""), item.get("publisher"))
        tier, auth_pts, archetype, factors = _authority_and_matrix_score(
            dom, item.get("raw_url", ""), tier_map, platforms, factor_weights
        )
        item["domain_tier"] = tier
        item["source_archetype"] = archetype
        if factors:
            item["source_factors"] = factors
        item["_auth_pts"] = auth_pts
        eligible.append(item)

    # Pass 2: CJK-aware near-duplicate clustering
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
        eng_pts = _engagement_score(item, item["domain"], max_points=8.0)
        corrob_eng_pts = round(min(15.0, rrf_pts + eng_pts), 2)
        sig_pts = _signal_density_score(item, max_points=5.0)
        rule_total = round(min(50.0, auth_pts + rec_pts + corrob_eng_pts + sig_pts), 2)

        item["rule_score"] = rule_total
        item["rule_score_breakdown"] = {
            "authority_5factor": auth_pts,
            "recency": rec_pts,
            "rrf_corroboration": rrf_pts,
            "engagement": eng_pts,
            "corroboration_engagement_capped": corrob_eng_pts,
            "signal_density": sig_pts,
        }
        item["selected_for_fetch"] = False
        scored.append(item)

    scored.sort(key=lambda x: (-x["rule_score"], -int(x.get("corroboration_count", 1)), x["source_id"]))

    # Pass 4: Breadth-First Two-Layer Diversity Reservation + Per-Root-Domain Cap
    selected_ids: set[str] = set()
    family_counts: dict[str, int] = {}
    root_counts: dict[str, int] = {}

    def _try_select(cand: dict[str, Any], *, enforce_root_cap: bool = True) -> bool:
        sid = cand["source_id"]
        if sid in selected_ids or len(selected_ids) >= top_k:
            return False
        fam = cand.get("source_family") or cand.get("domain", "")
        root = cand.get("root_domain") or root_domain_of(cand.get("domain", ""))
        if family_counts.get(fam, 0) >= max_per_family:
            return False
        if enforce_root_cap and root_counts.get(root, 0) >= max_per_root:
            return False
        selected_ids.add(sid)
        family_counts[fam] = family_counts.get(fam, 0) + 1
        root_counts[root] = root_counts.get(root, 0) + 1
        return True

    # Layer 1: Reserve seats across all 5 orthogonal perspectives
    for persp in PERSPECTIVES:
        taken = 0
        for cand in scored:
            if persp in (cand.get("perspectives_seen") or []):
                if _try_select(cand):
                    taken += 1
                    if taken >= min_per_persp:
                        break

    # Layer 2: Guarantee representation across all 4 source archetypes (Breadth-First!)
    for arch in ARCHETYPES:
        taken = sum(1 for c in scored if c["source_id"] in selected_ids and c.get("source_archetype") == arch)
        for cand in scored:
            if taken >= 2:
                break
            if cand.get("source_archetype") == arch:
                if _try_select(cand):
                    taken += 1

    # Layer 3: Fill remaining Top-K globally obeying root-domain cap
    for cand in scored:
        if len(selected_ids) >= top_k:
            break
        _try_select(cand, enforce_root_cap=True)

    # Layer 4: Only relax root cap for tiny single-domain corpora (< min(6, top_k))
    min_viable = min(6, top_k, len(scored))
    if len(selected_ids) < min_viable:
        for cand in scored:
            if len(selected_ids) >= min_viable:
                break
            _try_select(cand, enforce_root_cap=False)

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
        matrix_path=Path(args.source_matrix) if args.source_matrix else RESOURCES_DIR / "source_matrix.yaml",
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
    arch_counts: dict[str, int] = {}
    root_counts: dict[str, int] = {}
    for s in selected:
        for p in s.get("perspectives_seen", []):
            persp_counts[p] = persp_counts.get(p, 0) + 1
        a = s.get("source_archetype", "deep_editorial")
        arch_counts[a] = arch_counts.get(a, 0) + 1
        rd = s.get("root_domain", s.get("domain", ""))
        root_counts[rd] = root_counts.get(rd, 0) + 1

    print(json.dumps({
        "status": "ok",
        "raw_input_count": len(raw_items),
        "dropped_blacklist": sum(1 for d in dropped if d["drop_stage"] == "rule_blacklist"),
        "dropped_near_duplicate": sum(1 for d in dropped if d["drop_stage"] == "near_duplicate"),
        "scored_unique_count": len(scored),
        "selected_for_fetch": len(selected),
        "selected_perspectives": persp_counts,
        "selected_archetypes": arch_counts,
        "selected_root_domains": root_counts,
        "top_5_preview": [
            {
                "source_id": s["source_id"],
                "rule_score": s["rule_score"],
                "tier": s["domain_tier"],
                "archetype": s.get("source_archetype"),
                "domain": s["domain"],
                "title": s["title"][:70],
            }
            for s in selected[:5]
        ],
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scorer.py", description="Deterministic 5-factor rule scoring, dedup, RRF, and breadth-first selection")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("score", help="Score raw_items.jsonl and select balanced Top-K candidates for fulltext fetch")
    ps.add_argument("--run-dir", required=True)
    ps.add_argument("--half-life", type=float, help="Override recency half-life in days")
    ps.add_argument("--dedup-threshold", type=float, default=0.72)
    ps.add_argument("--top-k", type=int, help="Override Top-K selection count")
    ps.add_argument("--domain-tiers", help="Custom domain_tiers.yaml path")
    ps.add_argument("--registry", help="Custom sources_registry.yaml path")
    ps.add_argument("--profile", help="Custom profile.yaml path")
    ps.add_argument("--source-matrix", help="Custom source_matrix.yaml path")
    ps.set_defaults(func=cmd_score)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
