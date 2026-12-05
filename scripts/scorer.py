#!/usr/bin/env python3
"""Stage 3a Deterministic Rule Scoring, Deduplication, RRF Fusion, and Breadth-First Selection."""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

from _common import (
    ARCHETYPES,
    INTENTS,
    MODE_CONFIGS,
    PERSPECTIVES,
    RESOURCES_DIR,
    RRF_K,
    detect_domain_pack,
    ensure_utf8_stdio,
    extract_domain,
    extract_source_family,
    load_effective_source_matrix,
    load_yaml,
    log1p_safe,
    normalize_archetype,
    read_json,
    read_jsonl,
    recency_decay_score,
    run_state_dir,
    text_similarity,
    write_json,
    write_jsonl,
)

ensure_utf8_stdio()

SOURCE_FACTORS = ("authority", "comprehensiveness", "discussion_volume", "info_volume", "signal_to_noise", "timeliness", "verifiability")
DEFAULT_FACTOR_WEIGHTS = {"authority": 0.22, "comprehensiveness": 0.16, "discussion_volume": 0.14, "info_volume": 0.10, "signal_to_noise": 0.16, "timeliness": 0.10, "verifiability": 0.12}
ENGAGEMENT_WEIGHTS: dict[str, list[tuple[str, float]]] = {
    "hackernews": [("points", 0.55), ("comments", 0.45)], "hf_papers": [("upvotes", 0.65), ("comments", 0.35)],
    "openalex": [("citations", 1.0)], "reddit": [("score", 0.55), ("num_comments", 0.45)],
    "github": [("stars", 0.65), ("forks", 0.20), ("comments", 0.15)], "v2ex": [("replies", 1.0)],
    "juejin": [("likes", 0.40), ("comments", 0.25), ("saves", 0.15), ("views", 0.20)],
    "devto": [("reactions", 0.60), ("comments", 0.40)], "x": [("likes", 0.55), ("reposts", 0.25), ("replies", 0.20)],
    "youtube": [("views", 0.50), ("likes", 0.35), ("comments", 0.15)],
}
PLATFORM_LOG_REF = {"hackernews": 6.2, "hf_papers": 4.8, "openalex": 6.5, "reddit": 7.6, "github": 9.2, "v2ex": 4.8, "juejin": 6.8, "devto": 5.5, "x": 9.2, "youtube": 10.3}
NO_ENGAGEMENT_PARITY_DOMAINS = frozenset({
    "arxiv.org", "openreview.net", "semanticscholar.org", "paperswithcode.com", "pubmed.ncbi.nlm.nih.gov",
    "clinicaltrials.gov", "who.int", "sec.gov", "federalreserve.gov", "worldbank.org", "imf.org",
    "openai.com", "deepmind.google", "anthropic.com", "ai.meta.com", "nature.com", "science.org",
    "thelancet.com", "nejm.org", "ieee.org", "acm.org", "lilianweng.github.io", "martinfowler.com",
    "simonwillison.net", "interconnects.ai", "importai.substack.com", "semianalysis.com", "metr.org",
    "reuters.com", "arstechnica.com", "technologyreview.com", "ft.com", "caixin.com",
})
CLICKBAIT_PATTERNS = [
    re.compile(r"(?i)\b(shocking|unbelievable|you won't believe|secret trick|10x overnight|miracle)\b"),
    re.compile(r"(震惊|重磅炸弹|彻夜难眠|全网疯传|不转不是|竟然|惊呆|割韭菜必看|太可怕了)"),
]
PROMO_SPAM_PATTERNS = [
    re.compile(r"(?i)\b(promo code|coupon code|affiliate link|sponsored post|limited[- ]time offer|buy now)\b"),
    re.compile(r"(限时免费领取|私信领|回复领取|优惠码|加微信领|免费领资料|软广|推广合作|点击下方链接领)"),
]
SIGNAL_DATA_PATTERNS = [
    re.compile(r"\b\d+(?:\.\d+)?%"),
    re.compile(r"\b(?:benchmark|ablation|latency|throughput|dataset|github\.com|arxiv|doi|rfc|clinical|trial|filing|standard|iso\s*\d+|v\d+\.\d+)\b", re.I),
    re.compile(r"(实测|基准测试|源码|架构|论文|财报|年报|临床|国标|法条|数据对比|统计|复现|避坑|拆解|测评)"),
]
PRIMARY_ARTIFACT_URL_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf)/|openreview\.net/forum|github\.com/[^/]+/[^/]+(?:/releases)?|doi\.org/|pubmed\.ncbi|clinicaltrials\.gov|/whitepaper|/guidelines|/regulation|/annual[-_]report|/filing|/spec/|/rfc\d+)", re.I
)
_STRUCTURED_DOMS = frozenset({"github.com", "gitlab.com", "huggingface.co", "paperswithcode.com", "producthunt.com", "clinicaltrials.gov", "statista.com", "worldbank.org", "imf.org", "wikipedia.org"})
_PRIMARY_DOMS = frozenset({"arxiv.org", "openreview.net", "semanticscholar.org", "nature.com", "science.org", "thelancet.com", "nejm.org", "ieee.org", "acm.org", "pubmed.ncbi.nlm.nih.gov", "who.int", "sec.gov"})
_COMMUNITY_DOMS = frozenset({"news.ycombinator.com", "reddit.com", "v2ex.com", "linux.do", "zhihu.com", "xiaohongshu.com", "juejin.cn", "bilibili.com", "lobste.rs", "stackoverflow.com", "x.com", "twitter.com", "dev.to", "xueqiu.com", "jisilu.cn", "smzdm.com", "douban.com", "quora.com", "tieba.baidu.com"})


def root_domain_of(domain: str) -> str:
    parts = [p for p in (domain or "").lower().split(".") if p]
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "edu", "ac", "net"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else (domain or "").lower()


def resolve_factor_weights(matrix: dict[str, Any], intent: str = "general") -> dict[str, float]:
    raw_w = (matrix.get("intent_factor_weights") or {}).get(intent) or matrix.get("factor_weights") or DEFAULT_FACTOR_WEIGHTS
    weights = {f: float(raw_w.get(f, DEFAULT_FACTOR_WEIGHTS[f])) for f in SOURCE_FACTORS}
    total = sum(weights.values()) or 1.0
    return {f: weights[f] / total for f in SOURCE_FACTORS}


def compute_platform_index(prof: dict[str, Any], weights: dict[str, float], intent: str = "general") -> tuple[float, float, dict[str, float]]:
    factors = {k: float(prof.get(k, 7.0)) for k in SOURCE_FACTORS}
    weighted_10 = sum(factors[k] * float(weights.get(k, 0.0)) for k in SOURCE_FACTORS)
    affinity = 0.0
    if intent and intent != "general" and (bf := [str(x).strip() for x in (prof.get("best_for") or [])]):
        affinity = 0.45 if bf[0] == intent else (0.15 if intent in bf else -0.65)
    cal = min(10.0, max(1.0, weighted_10 + affinity))
    return round(cal * 10.0, 2), round(min(20.0, max(5.0, cal * 2.0)), 2), factors


def _domain_suffixes(domain: str) -> list[str]:
    if not domain:
        return []
    parts = domain.split(".")
    return [domain, *(".".join(parts[i:]) for i in range(1, len(parts) - 1))]


def _match_domain_key(domain: str, mapping: dict[str, Any]) -> Any:
    return next((mapping[k] for k in _domain_suffixes(domain) if k in mapping), None)


def _match_domain_set(domain: str, domain_set: set[str] | frozenset[str]) -> bool:
    return any(k in domain_set for k in _domain_suffixes(domain))


def _load_domain_rules(tiers_path: Path, registry_path: Path, profile_path: Path, matrix_path: Path, *, intent: str = "general", domain_pack: str = "universal", run_dir: Path | None = None) -> dict[str, Any]:
    tiers, registry, profile = load_yaml(tiers_path, {}) or {}, load_yaml(registry_path, {}) or {}, load_yaml(profile_path, {}) or {}
    effective = load_effective_source_matrix(domain_pack=domain_pack, run_dir=run_dir, matrix_path=matrix_path)
    tier_map: dict[str, str] = {str(dom).strip().lower(): lbl for tk, lbl in (("tier_s", "S"), ("tier_a", "A"), ("tier_b", "B"), ("tier_c", "C")) for dom in (tiers.get(tk) or [])}
    rank_order = {"S": 4, "A": 3, "B": 2, "C": 1}
    for src in registry.get("sources") or []:
        if dom := extract_domain(src.get("url") or src.get("feed_url") or ""):
            dec = str(src.get("tier", "A")).upper()
            dec = dec if dec in rank_order else "A"
            if dom not in tier_map or rank_order[dec] > rank_order[tier_map[dom]]:
                tier_map[dom] = dec
    blacklist = {str(d).strip().lower() for d in (tiers.get("blacklist") or []) + (profile.get("blocked_domains") or [])}
    return {
        "active_domain_pack": effective["active_domain_pack"], "tier_map": tier_map, "blacklist": blacklist,
        "profile": profile, "platforms": effective["platforms"], "discovered_platforms": effective["discovered_platforms"],
        "factor_weights": resolve_factor_weights(effective, intent),
    }


def infer_source_archetype(domain: str, url: str, platforms: dict[str, dict[str, Any]]) -> str:
    prof = _match_domain_key(domain, platforms)
    if isinstance(prof, dict) and prof.get("archetype"):
        return normalize_archetype(prof.get("archetype"))
    d, u = (domain or "").lower(), (url or "").lower()
    if d in _STRUCTURED_DOMS or any(t in u for t in ("/benchmark", "/dataset", "/filing", "/annual-report", "/specs", "/database", "/data/")):
        return "structured_data_artifacts"
    if d in _PRIMARY_DOMS or d.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk", ".int")) or d.startswith(("docs.", "developer.", "developers.", "spec.", "research.", "standards.")) or any(t in u for t in ("/whitepaper", "/guidelines", "/regulation", "/standard", "/rfc")):
        return "primary_authoritative"
    if d in _COMMUNITY_DOMS or any(t in u for t in ("/forum", "/community", "/discuss", "/t/topic", "/question/", "/comments/")):
        return "community_practitioner"
    return "deep_editorial"


def _authority_and_matrix_score(domain: str, url: str, tier_map: dict[str, str], platforms: dict[str, dict[str, Any]], factor_weights: dict[str, float], intent: str = "general") -> tuple[str, float, str, float, dict[str, float] | None]:
    arch = infer_source_archetype(domain, url, platforms)
    prof = _match_domain_key(domain, platforms)
    tier = _match_domain_key(domain, tier_map)
    if tier is None:
        if isinstance(prof, dict):
            af = float(prof.get("authority", 7.0))
            tier = "S" if af >= 9.0 else ("A" if af >= 7.6 else ("B" if af >= 6.0 else "C"))
        elif domain.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk", ".int")) or domain.startswith(("docs.", "developer.", "developers.", "spec.", "research.", "standards.")):
            tier = "S"
        elif any(t in url.lower() for t in ("/docs/", "/whitepaper", "/guidelines", "/releases/tag/", "/annual-report")):
            tier = "A"
        else:
            tier = "C"
    if isinstance(prof, dict):
        c100, pts, factors = compute_platform_index(prof, factor_weights, intent=intent)
        return tier, pts, arch, c100, factors
    pts = {"S": 19.0, "A": 15.0, "B": 11.0, "C": 6.0}[tier]
    return tier, pts, arch, round(pts * 5.0, 2), None


def _engagement_score(item: dict[str, Any], domain: str, platforms: dict[str, dict[str, Any]], max_points: float = 8.0) -> float:
    eng, best_norm = item.get("engagement") or {}, 0.0
    if eng:
        for ch in item.get("channels_seen") or ["web"]:
            if ws := ENGAGEMENT_WEIGHTS.get(ch):
                if (wsum := sum(log1p_safe(eng.get(f)) * w for f, w in ws)) > 0:
                    best_norm = max(best_norm, min(1.0, wsum / PLATFORM_LOG_REF.get(ch, 7.6)))
        if best_norm == 0.0 and (gv := max((log1p_safe(eng.get(k)) for k in ("score", "points", "stars", "likes", "upvotes", "replies", "comments")), default=0.0)) > 0:
            best_norm = min(1.0, gv / 7.6)
    if best_norm > 0.0:
        return round(best_norm * max_points, 2)
    prof = _match_domain_key(domain, platforms)
    no_vote = isinstance(prof, dict) and prof.get("archetype") in {"primary_authoritative", "structured_data_artifacts", "deep_editorial"} and prof.get("access") != "api_keyless" and float(prof.get("authority", 0)) >= 7.5
    if no_vote or _match_domain_set(domain, NO_ENGAGEMENT_PARITY_DOMAINS) or domain.endswith((".edu", ".edu.cn", ".gov", ".gov.cn", ".int", ".ac.uk")):
        return round(max_points * 0.40, 2)
    return 0.0


def _signal_density_score(item: dict[str, Any], max_points: float = 5.0) -> float:
    title, snippet, url = item.get("title", ""), item.get("snippet", ""), item.get("raw_url", "")
    combined = f"{title} {snippet}"
    score = 2.4 + min(1.8, sum(bool(p.search(combined)) for p in SIGNAL_DATA_PATTERNS) * 0.65)
    score += (0.45 if PRIMARY_ARTIFACT_URL_RE.search(url) else 0.0) + (0.35 if len(snippet) >= 180 else 0.0)
    score -= min(2.4, sum(bool(p.search(title)) for p in CLICKBAIT_PATTERNS) * 1.2) + min(2.4, sum(bool(p.search(combined)) for p in PROMO_SPAM_PATTERNS) * 1.2) + (0.75 if len(title) < 8 else 0.0)
    return round(min(max_points, max(0.0, score)), 2)


def _compute_rrf_scores(items: list[dict[str, Any]]) -> dict[str, float]:
    raw_rrf = {
        it["source_id"]: sum(1.0 / (RRF_K + max(1, int(rk))) for rk in (it.get("stream_ranks") or {"web:domain_analysis": 10}).values())
        * (1.0 + 0.25 * min(3, max(1, int(it.get("corroboration_count", 1))) - 1) + (0.15 if len(set(it.get("channels_seen") or [])) >= 2 else 0.0))
        for it in items
    }
    max_val = max(raw_rrf.values(), default=1.0) or 1.0
    return {sid: round((v / max_val) * 7.0, 2) for sid, v in raw_rrf.items()}


def score_and_select(
    raw_items: list[dict[str, Any]], *, mode: str, anchor_date: str, intent: str = "general", domain_pack: str = "auto",
    run_dir: Path | None = None, tiers_path: Path = RESOURCES_DIR / "domain_tiers.yaml", registry_path: Path = RESOURCES_DIR / "sources_registry.yaml",
    profile_path: Path = RESOURCES_DIR / "profile.yaml", matrix_path: Path = RESOURCES_DIR / "source_matrix.yaml",
    half_life_override: float | None = None, dedup_threshold: float = 0.72, top_k_override: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cfg = MODE_CONFIGS[mode]
    half_life = half_life_override if half_life_override is not None else float(cfg["half_life_days"])
    top_k = top_k_override if top_k_override is not None else int(cfg["top_k_fetch"])
    min_per_persp, max_per_family, max_per_root = int(cfg["min_per_perspective"]), int(cfg["max_per_domain"]), max(3, math.ceil(top_k * 0.28))

    pack = detect_domain_pack(" ".join(f"{r.get('title', '')} {r.get('domain', '')}" for r in raw_items[:15]), "auto") if domain_pack == "auto" else domain_pack
    rules = _load_domain_rules(tiers_path, registry_path, profile_path, matrix_path, intent=intent, domain_pack=pack, run_dir=run_dir)
    tier_map, blacklist, platforms, fweights = rules["tier_map"], rules["blacklist"], rules["platforms"], rules["factor_weights"]

    dropped, eligible = [], []
    for row in raw_items:
        dom = row.get("domain") or extract_domain(row.get("raw_url", ""))
        if _match_domain_set(dom, blacklist):
            dropped.append({"source_id": row["source_id"], "raw_url": row.get("raw_url", ""), "domain": dom, "title": row.get("title", ""), "drop_stage": "rule_blacklist", "drop_reason": f"Blacklisted content farm / low-signal domain: {dom}"})
            continue
        tier, auth_pts, arch, c100, factors = _authority_and_matrix_score(dom, row.get("raw_url", ""), tier_map, platforms, fweights, intent=intent)
        item = {
            **row, "domain": dom, "root_domain": root_domain_of(dom),
            "source_family": row.get("source_family") or extract_source_family(row.get("raw_url", ""), row.get("publisher")),
            "domain_tier": tier, "source_archetype": arch, "source_index_100": c100, "scoring_intent": intent, "_auth_pts": auth_pts,
            **({"source_factors": factors} if factors else {}),
        }
        eligible.append(item)

    eligible.sort(key=lambda x: (-x["_auth_pts"], -int(x.get("corroboration_count", 1)), -len(x.get("snippet", "")), x["source_id"]))
    clustered: list[dict[str, Any]] = []
    for item in eligible:
        ct = f"{item.get('title', '')} {item.get('snippet', '')[:160]}".strip()
        rep = next((r for r in clustered if ct and text_similarity(ct, f"{r.get('title', '')} {r.get('snippet', '')[:160]}".strip()) >= dedup_threshold), None)
        if rep is not None:
            new_ch = [ch for ch in item.get("channels_seen", []) if ch not in rep["channels_seen"]]
            if new_ch or item.get("domain_tier") in {"S", "A"}:
                rep["corroboration_count"] = int(rep.get("corroboration_count", 1)) + 1
            else:
                rep["syndicated_clones_collapsed"] = int(rep.get("syndicated_clones_collapsed", 0)) + 1
            rep["channels_seen"].extend(new_ch)
            rep["perspectives_seen"].extend(p for p in item.get("perspectives_seen", []) if p not in rep["perspectives_seen"])
            for sk, rk in (item.get("stream_ranks") or {}).items():
                if sk not in rep.setdefault("stream_ranks", {}) or rk < rep["stream_ranks"][sk]:
                    rep["stream_ranks"][sk] = rk
            dropped.append({"source_id": item["source_id"], "raw_url": item.get("raw_url", ""), "domain": item.get("domain", ""), "title": item.get("title", ""), "drop_stage": "near_duplicate", "drop_reason": f"Near-duplicate collapsed into {rep['source_id']} ({rep['domain']})"})
        else:
            clustered.append(item)

    rrf_map = _compute_rrf_scores(clustered)
    scored = []
    for item in clustered:
        auth_pts = float(item.pop("_auth_pts"))
        rec_pts = recency_decay_score(item.get("published_at"), anchor_date, half_life_days=half_life, max_points=10.0)
        rrf_pts = rrf_map.get(item["source_id"], 0.0)
        eng_pts = _engagement_score(item, item["domain"], platforms, max_points=8.0)
        ce_pts = round(min(15.0, rrf_pts + eng_pts), 2)
        sig_pts = _signal_density_score(item, max_points=5.0)
        item["rule_score"] = round(min(50.0, auth_pts + rec_pts + ce_pts + sig_pts), 2)
        item["rule_score_breakdown"] = {"authority_7factor": auth_pts, "recency": rec_pts, "rrf_corroboration": rrf_pts, "engagement": eng_pts, "corroboration_engagement_capped": ce_pts, "signal_density": sig_pts}
        item["selected_for_fetch"] = False
        scored.append(item)
    scored.sort(key=lambda x: (-x["rule_score"], -int(x.get("corroboration_count", 1)), x["source_id"]))

    selected_ids: set[str] = set()
    fam_cnt: dict[str, int] = {}
    root_cnt: dict[str, int] = {}

    def _try_select(cand: dict[str, Any], *, enforce_root: bool = True) -> bool:
        sid = cand["source_id"]
        fam, root = cand.get("source_family") or cand.get("domain", ""), cand.get("root_domain") or root_domain_of(cand.get("domain", ""))
        if sid in selected_ids or len(selected_ids) >= top_k or fam_cnt.get(fam, 0) >= max_per_family or (enforce_root and root_cnt.get(root, 0) >= max_per_root):
            return False
        selected_ids.add(sid)
        fam_cnt[fam] = fam_cnt.get(fam, 0) + 1
        root_cnt[root] = root_cnt.get(root, 0) + 1
        return True

    for persp in PERSPECTIVES:
        taken = 0
        for c in scored:
            if persp in (c.get("perspectives_seen") or []) and _try_select(c):
                taken += 1
                if taken >= min_per_persp:
                    break
    for arch in ARCHETYPES:
        taken = sum(1 for c in scored if c["source_id"] in selected_ids and c.get("source_archetype") == arch)
        for c in scored:
            if taken >= 2:
                break
            if c.get("source_archetype") == arch and _try_select(c):
                taken += 1
    for c in scored:
        if len(selected_ids) >= top_k:
            break
        _try_select(c, enforce_root=True)
    min_viable = min(6, top_k, len(scored))
    if len(selected_ids) < min_viable:
        for c in scored:
            if len(selected_ids) >= min_viable:
                break
            _try_select(c, enforce_root=False)

    for idx, c in enumerate(scored, 1):
        c["rule_rank"], c["selected_for_fetch"] = idx, (c["source_id"] in selected_ids)
    return scored, dropped


def cmd_score(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = read_json(state / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")
    raw_items = read_jsonl(state / "raw_items.jsonl")
    if not raw_items:
        raise SystemExit(f"ERROR: raw_items.jsonl is empty in {state}. Ingest items first.")
    intent = args.intent or manifest.get("intent") or "general"
    pack = args.domain or manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")

    scored, dropped = score_and_select(
        raw_items, mode=manifest["mode"], anchor_date=manifest["anchor_date"], intent=intent, domain_pack=pack, run_dir=run_dir,
        tiers_path=Path(args.domain_tiers) if args.domain_tiers else RESOURCES_DIR / "domain_tiers.yaml",
        registry_path=Path(args.registry) if args.registry else RESOURCES_DIR / "sources_registry.yaml",
        profile_path=Path(args.profile) if args.profile else RESOURCES_DIR / "profile.yaml",
        matrix_path=Path(args.source_matrix) if args.source_matrix else RESOURCES_DIR / "source_matrix.yaml",
        half_life_override=args.half_life, dedup_threshold=args.dedup_threshold, top_k_override=args.top_k,
    )
    write_jsonl(state / "scored_candidates.jsonl", scored)
    write_jsonl(state / "dropped_items.jsonl", dropped)
    manifest["current_stage"] = "stage_3a_rule_scored"
    write_json(state / "run_manifest.json", manifest)

    selected = [s for s in scored if s["selected_for_fetch"]]
    persp_c, arch_c, root_c = {}, {}, {}
    for s in selected:
        for p in s.get("perspectives_seen", []):
            persp_c[p] = persp_c.get(p, 0) + 1
        a = s.get("source_archetype", "deep_editorial")
        arch_c[a] = arch_c.get(a, 0) + 1
        rd = s.get("root_domain", s.get("domain", ""))
        root_c[rd] = root_c.get(rd, 0) + 1

    print(json.dumps({
        "status": "ok", "domain_pack": pack, "intent": intent, "raw_input_count": len(raw_items),
        "dropped_blacklist": sum(1 for d in dropped if d["drop_stage"] == "rule_blacklist"),
        "dropped_near_duplicate": sum(1 for d in dropped if d["drop_stage"] == "near_duplicate"),
        "scored_unique_count": len(scored), "selected_for_fetch": len(selected),
        "selected_perspectives": persp_c, "selected_archetypes": arch_c, "selected_root_domains": root_c,
        "top_5_preview": [{"source_id": s["source_id"], "rule_score": s["rule_score"], "source_index_100": s.get("source_index_100"), "tier": s["domain_tier"], "archetype": s.get("source_archetype"), "domain": s["domain"], "title": s["title"][:70]} for s in selected[:5]],
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scorer.py", description="Universal 7-factor intent-weighted rule scoring, dedup, RRF, and breadth-first selection")
    ps = p.add_subparsers(dest="cmd", required=True).add_parser("score", help="Score raw_items.jsonl and select balanced Top-K candidates")
    ps.add_argument("--run-dir", required=True)
    ps.add_argument("--intent", choices=INTENTS)
    ps.add_argument("--domain")
    ps.add_argument("--half-life", type=float)
    ps.add_argument("--dedup-threshold", type=float, default=0.72)
    ps.add_argument("--top-k", type=int)
    ps.add_argument("--domain-tiers")
    ps.add_argument("--registry")
    ps.add_argument("--profile")
    ps.add_argument("--source-matrix")
    ps.set_defaults(func=cmd_score)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
