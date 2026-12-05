#!/usr/bin/env python3
"""Deep Intel Curator — Single Unified CLI Entrypoint.

Commands:
  init       Initialize a clean run directory (`README.md` + `_workspace/`)
  plan       Generate discovery/breadth plan or register sources & query matrix
  harvest    Run Channel A concurrent bilingual collectors & auto-ingest
  ingest     Ingest Channel B results (and optionally record retrieval hop in one call)
  score      Run 7-factor scoring, CJK/EN dedup, RRF fusion & Top-K selection
  fetch      Extract fulltext Markdown (run Top-K or single URL) or discover links/sitemap
  grade      Pull next archetype-balanced batch OR record graded Evidence Cards
  check      Run tri-stage hard gates (`breadth` -> `coverage` -> `report`) + integrity audit
  render     Render bilingual visual HTML report, export AI Handoff & auto-finalize
  finalize   Archive internal files to `_workspace/`, clean temp inputs & refresh `README.md`
  status     Inspect run state, list runs, or inspect 7-factor source rankings
  diff       Compare two research runs (JSON or Markdown)
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from _core import (
    ARCHETYPES,
    INTENTS,
    INTERNAL_STATE_DIRS,
    INTERNAL_STATE_FILES,
    MODE_CONFIGS,
    PERSPECTIVES,
    SOURCE_ROLES,
    WORKSPACE_DIR_NAME,
    append_jsonl,
    canonicalize_locator,
    compute_source_id,
    contains_secret,
    detect_domain_pack,
    emit_text_output,
    ensure_utf8_stdio,
    extract_domain,
    extract_source_family,
    grade_from_score,
    is_temp_input_file,
    load_effective_source_matrix,
    load_json_payload,
    normalize_archetype,
    now_utc_iso,
    read_json,
    read_jsonl,
    run_state_dir,
    slugify,
    today_iso,
    write_json,
    write_jsonl,
    write_run_readme,
)
from fetch import MAX_CONTENT_CHARS, cmd_fetch as _fetch_cmd, cmd_links as _links_cmd
from harvest import (
    COLLECTORS,
    compute_platform_index,
    harvest_channels,
    infer_source_archetype,
    resolve_factor_weights,
    root_domain_of,
    score_and_select,
)
from render import STYLE_PRESETS, build_ai_handoff, render_visual_report

ensure_utf8_stdio()

FACTORS_7 = ("authority", "comprehensiveness", "discussion_volume", "info_volume", "signal_to_noise", "timeliness", "verifiability")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
ZH_ECOSYSTEM_DOMAINS = frozenset({
    "linux.do", "v2ex.com", "zhihu.com", "xiaohongshu.com", "juejin.cn", "bilibili.com", "mp.weixin.qq.com",
    "infoq.cn", "sspai.com", "caixin.com", "thepaper.cn", "jiqizhixin.com", "36kr.com", "qbitai.com",
    "oschina.net", "xueqiu.com", "jisilu.cn", "smzdm.com", "douban.com",
})
PLACEHOLDER_PATTERNS = [
    (r"\b(?:TODO|TBD|FIXME|XXX)\b", "Unresolved placeholder token (TODO/TBD/FIXME/XXX)"),
    (r"\[(?:citation needed|needs citation|placeholder|待补充|待完善|略|此处省略)\]", "Bracketed lazy placeholder"),
    (r"\[E\d+\s*[-–—~]\s*E?\d+\]", "Lazy citation range shortcut (e.g. [E1-E10])"),
    (r"(?:Additional citations|would be included|Content continues|Due to length|would continue)", "English truncation phrase"),
    (r"(?:篇幅所限|其余省略|此处略去|以下略|以此类推不再赘述|更多来源略)", "Chinese truncation phrase"),
]
_SEC_SUMMARY = ("Executive Summary / 核心结论", r"^##\s+.*(?:核心结论|速览|TL;DR|Executive Summary)")
_SEC_SYNTH = ("Deep Synthesis / 深度整合", r"^##\s+.*(?:深度|分析|整合|核心发现|Main Analysis|Synthesis)")
_SEC_BIB = ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|信源排行|Source Scoring|Bibliography)")
_SEC_GAPS = ("Information Gaps / 信息盲区与后续追踪", r"^##\s+.*(?:盲区|缺口|待核实|后续追踪|Gaps|Open Questions)")
REQUIRED_SECTIONS: dict[str, list[tuple[str, str]]] = {
    "deep-dive": [_SEC_SUMMARY, _SEC_SYNTH, ("Counterevidence & Disputes / 分歧与反面证据", r"^##\s+.*(?:分歧|争议|反面|质疑|风险|局限|Counterevidence|Limitations|Risks)"), _SEC_BIB, _SEC_GAPS],
    "ultra": [_SEC_SUMMARY, _SEC_SYNTH, ("Counterevidence & Red-Team Critique / 分歧与红蓝对抗审校", r"^##\s+.*(?:分歧|争议|反面|红蓝|对抗|审校|Counterevidence|Red[- ]?Team)"), _SEC_BIB, _SEC_GAPS],
    "radar": [("Trend Summary / 核心趋势速览", r"^##\s+.*(?:核心趋势|速览|TL;DR|Executive Summary)"), ("Top Signals / 精选高分资讯榜", r"^##\s+.*(?:精选|资讯|热点|Top Signals|Highlights)"), ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|信源|Source Scoring|Bibliography)")],
    "source-hunt": [("Source Map Overview / 信源图谱总览", r"^##\s+.*(?:总览|概览|TL;DR|Overview)"), ("Tiered Source Recommendations / 分级信源推荐", r"^##\s+.*(?:分级|推荐|S级|信源清单|Tiered Sources)"), ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|验证记录|Source Scoring|Bibliography)")],
}


def _load_manifest(run_dir: Path) -> dict[str, Any]:
    path = run_state_dir(run_dir) / "run_manifest.json"
    if not path.exists():
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}. Run `curator.py init` first.")
    return read_json(path)


def _save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    write_json(run_state_dir(run_dir) / "run_manifest.json", manifest)


# ---------------------------------------------------------------------------
# Run Init, Plan, Harvest, Ingest, Score, Grade
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    base = Path(args.out_dir).expanduser().resolve()
    anchor_date = args.anchor_date or today_iso()
    run_name = args.name or f"{anchor_date}_{slugify(args.topic)}"
    run_dir = base / run_name
    if run_dir.exists() and any(run_dir.iterdir()):
        if not args.force:
            raise SystemExit(f"ERROR: Run directory already exists and is non-empty: {run_dir} (use --force to reset)")
        shutil.rmtree(run_dir)

    state = run_state_dir(run_dir, create=True)
    (state / "fulltexts").mkdir(parents=True, exist_ok=True)
    (state / "tmp").mkdir(parents=True, exist_ok=True)
    mode = args.mode if args.mode in MODE_CONFIGS else "deep-dive"
    langs = [l.strip() for l in (args.languages or "zh,en").split(",") if l.strip()] or ["zh", "en"]
    pack = detect_domain_pack(args.topic, args.domain or "auto")
    mode_cfg = dict(MODE_CONFIGS[mode])

    manifest = {
        "schema_version": "3.0.0", "layout": "workspace_v2", "state_dir": WORKSPACE_DIR_NAME,
        "run_id": run_name, "topic": args.topic, "mode": mode, "intent": args.intent,
        "domain_pack": pack, "discovered_sources_count": 0, "languages": langs, "anchor_date": anchor_date,
        "created_utc": now_utc_iso(), "current_stage": "stage_0_anchored", "delta_rounds_completed": 0,
        "report_retries_completed": 0, "coverage_override_used": False, "thresholds": mode_cfg,
    }
    _save_manifest(run_dir, manifest)
    write_json(state / "discovered_sources.json", {"topic": args.topic, "domain_pack": pack, "sources": []})
    write_json(state / "query_matrix.json", {"topic": args.topic, "anchor_date": anchor_date, "intent": args.intent, "domain_pack": pack, "queries": []})
    for fn in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "dropped_items.jsonl", "evidence_cards.jsonl"):
        (state / fn).write_text("", encoding="utf-8")
    readme_path = write_run_readme(run_dir)

    print(json.dumps({
        "status": "ok", "run_dir": str(run_dir), "workspace_dir": str(state), "tmp_dir": str(state / "tmp"),
        "readme_path": str(readme_path), "anchor_date": anchor_date, "mode": mode, "intent": args.intent,
        "languages": langs, "domain_pack": pack, "dynamic_source_discovery_required": (pack == "universal"),
        "required_perspectives": mode_cfg["required_perspectives"],
        "min_raw_candidates": mode_cfg["min_raw_candidates"], "min_independent_domains": mode_cfg["min_independent_domains"],
    }, ensure_ascii=False, indent=2))
    return 0


def _register_discovered_sources(run_dir: Path, payload: Any) -> dict[str, Any]:
    manifest = _load_manifest(run_dir)
    disc_path = run_state_dir(run_dir) / "discovered_sources.json"
    current = read_json(disc_path, {})
    if not isinstance(current, dict):
        current = {}
    existing = {str(s.get("domain", "")).lower(): s for s in (current.get("sources") or []) if isinstance(s, dict) and s.get("domain")}
    rows = payload["sources"] if isinstance(payload, dict) and "sources" in payload else (payload if isinstance(payload, list) else [payload])
    if not rows:
        raise SystemExit("ERROR: sources payload must be a non-empty list of source objects.")

    added = updated = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        dom = extract_domain(str(row.get("domain") or "").strip() or str(row.get("url") or "").strip())
        if not dom:
            continue
        entry: dict[str, Any] = {
            "domain": dom, "name": str(row.get("name") or dom).strip(), "archetype": normalize_archetype(row.get("archetype")),
            "lang": str(row.get("lang") or "en").strip().lower(), "access": str(row.get("access") or "site_search").strip().lower(),
            "best_for": [str(x).strip() for x in (row.get("best_for") or [manifest.get("intent", "general")]) if str(x).strip()],
            "feed_url": str(row.get("feed_url") or "").strip(), "rationale": str(row.get("rationale") or row.get("notes") or "").strip(),
            "registered_utc": now_utc_iso(),
        }
        for fk in FACTORS_7:
            try:
                num = float(row.get(fk, 7.5))
            except (TypeError, ValueError):
                num = 7.5
            entry[fk] = round(min(10.0, max(1.0, num)), 2)
        updated += dom in existing
        added += dom not in existing
        existing[dom] = entry

    all_src = list(existing.values())
    arch_dist: dict[str, int] = {}
    for s in all_src:
        arch_dist[s["archetype"]] = arch_dist.get(s["archetype"], 0) + 1
    write_json(disc_path, {"topic": manifest["topic"], "domain_pack": manifest.get("domain_pack", "universal"), "updated_utc": now_utc_iso(), "sources": all_src})
    manifest["discovered_sources_count"] = len(all_src)
    if manifest.get("current_stage") == "stage_0_anchored":
        manifest["current_stage"] = "stage_1a_sources_discovered"
    _save_manifest(run_dir, manifest)
    return {"added": added, "updated": updated, "total_discovered_sources": len(all_src), "archetypes": arch_dist}


def _register_query_matrix(run_dir: Path, payload: Any, *, allow_partial: bool = False) -> tuple[int, dict[str, Any]]:
    manifest = _load_manifest(run_dir)
    required = set(manifest["thresholds"]["required_perspectives"])
    queries = payload["queries"] if isinstance(payload, dict) and "queries" in payload else payload
    if not isinstance(queries, list) or not queries:
        raise SystemExit("ERROR: queries payload must be a non-empty JSON array of query objects.")

    normalized, covered, langs = [], set(), set()
    for idx, q in enumerate(queries, 1):
        persp, qtext = str(q.get("perspective", "")).strip(), str(q.get("query", "")).strip()
        if persp not in PERSPECTIVES:
            raise SystemExit(f"ERROR: query #{idx} has invalid perspective '{persp}'. Valid: {PERSPECTIVES}")
        if not qtext:
            raise SystemExit(f"ERROR: query #{idx} missing 'query' text.")
        lang = str(q.get("lang", "en")).strip().lower()
        covered.add(persp)
        langs.add(lang)
        entry: dict[str, Any] = {
            "query_id": q.get("query_id") or f"Q{idx:02d}", "perspective": persp, "lang": lang,
            "channel": str(q.get("channel", "web")).strip().lower(), "query": qtext,
            "rationale": str(q.get("rationale", "")).strip(), "status": q.get("status", "planned"),
        }
        for opt_k in ("archetype", "sop_step"):
            if q.get(opt_k):
                entry[opt_k] = str(q[opt_k]).strip()
        if q.get("target_platforms"):
            entry["target_platforms"] = list(q["target_platforms"])
        normalized.append(entry)

    missing = sorted(required - covered)
    if missing and not allow_partial:
        return 2, {"status": "rejected", "error": "Query matrix missing required perspectives.", "missing_perspectives": missing, "covered_perspectives": sorted(covered)}

    write_json(run_state_dir(run_dir) / "query_matrix.json", {"topic": manifest["topic"], "anchor_date": manifest["anchor_date"], "updated_utc": now_utc_iso(), "covered_perspectives": sorted(covered), "languages_covered": sorted(langs), "queries": normalized})
    manifest["current_stage"] = "stage_1_planned"
    _save_manifest(run_dir, manifest)
    return 0, {"status": "ok", "query_count": len(normalized), "covered_perspectives": sorted(covered), "languages_covered": sorted(langs), "warnings": [f"Missing perspectives: {missing}"] if missing else []}


def _site_or(domains: list[str], limit: int = 4) -> str:
    picked = [f"site:{d}" for d in domains[:limit] if d]
    return "" if not picked else (f"({' OR '.join(picked)})" if len(picked) > 1 else picked[0])


def _generate_plan(run_dir: Path, *, en_topic: str | None = None, intent_override: str | None = None) -> dict[str, Any]:
    manifest = _load_manifest(run_dir)
    tzh = str(manifest.get("topic") or "").strip()
    ten = (en_topic or tzh).strip()
    pack = manifest.get("domain_pack") or detect_domain_pack(f"{tzh} {ten}", "auto")
    eff = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    intent = intent_override or manifest.get("intent") or "general"
    weights, platforms, discovered = resolve_factor_weights(eff, intent), eff["platforms"], eff["discovered_platforms"]

    def _top(arch: str, lang_pref: str | None = None, limit: int = 4) -> list[str]:
        rows = [(1 if d in discovered else 0, compute_platform_index(p, weights, intent=intent)[0], d) for d, p in platforms.items() if isinstance(p, dict) and p.get("archetype") == arch and (not lang_pref or str(p.get("lang") or "en").lower() in {lang_pref, "both"})]
        rows.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return [d for _, _, d in rows[:limit]]

    ch_a_list = ((eff.get("intent_bundles") or {}).get(intent) or {}).get("channel_a") or (["openalex", "rss"] if pack == "universal" else ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"])
    ch_a = ",".join(ch_a_list)
    _pref = lambda doms, body: f"{expr} {body}".strip() if (expr := _site_or(doms, 4)) else body

    prim_en, prim_zh, data_en = _top("primary_authoritative", "en", 3), _top("primary_authoritative", "zh", 3), _top("structured_data_artifacts", "en", 3)
    edit_en, edit_zh = _top("deep_editorial", "en", 3), _top("deep_editorial", "zh", 4)
    comm_en, comm_zh = _top("community_practitioner", "en", 3), _top("community_practitioner", "zh", 4)
    breadth_specs = [
        ("B1_primary_en", "primary_authoritative", "primary_official", "en", ch_a, prim_en, _pref(prim_en, f"{ten} official guidelines report standards research")),
        ("B2_artifacts_en", "structured_data_artifacts", "primary_official", "en", ch_a if pack != "universal" else "web", data_en, _pref(data_en, f"{ten} dataset benchmark specifications open data")),
        ("B3_primary_zh", "primary_authoritative", "primary_official", "zh", "web", prim_zh, _pref(prim_zh, f"{tzh} 官方标准 白皮书 报告 权威发布")),
        ("B4_editorial_en", "deep_editorial", "domain_analysis", "en", "rss,web", edit_en, _pref(edit_en, f"{ten} deep dive analysis trade-offs comparison")),
        ("B5_editorial_zh", "deep_editorial", "domain_analysis", "zh", "web,rss", edit_zh, _pref(edit_zh, f"{tzh} 深度分析 行业研报 对比 拆解")),
        ("B6_community_en", "community_practitioner", "community_feedback", "en", "hackernews,web" if pack != "universal" else "web", comm_en, _pref(comm_en, f"{ten} experience review recommendation")),
        ("B7_community_zh", "community_practitioner", "community_feedback", "zh", "v2ex,juejin,web" if pack != "universal" else "web", comm_zh, _pref(comm_zh, f"{tzh} 真实体验 实测 推荐 口碑")),
        ("B8_benchmarks", "structured_data_artifacts", "data_benchmarks", "en", "web", data_en, f"{ten} quantitative data benchmark cost comparison evaluation"),
        ("B9_counter_en", "community_practitioner", "counterevidence", "en", "web", comm_en, _pref(comm_en, f"{ten} limitations failures pitfalls criticism risks")),
        ("B10_counter_zh", "community_practitioner", "counterevidence", "zh", "web", comm_zh, _pref(comm_zh, f"{tzh} 缺点 避坑 踩坑 争议 风险")),
    ]
    disc_queries = [
        {"step": "D1_primary", "archetype": "primary_authoritative", "zh_query": f"{tzh} 权威机构 官方标准 行业协会 官网", "en_query": f"{ten} authoritative organizations official standards journals"},
        {"step": "D2_data", "archetype": "structured_data_artifacts", "zh_query": f"{tzh} 公开数据库 行业数据 权威评测 排行榜", "en_query": f"{ten} public database benchmark registry dataset statistics"},
        {"step": "D3_editorial", "archetype": "deep_editorial", "zh_query": f"{tzh} 权威垂直媒体 深度研报 专家博客", "en_query": f"{ten} best trade publications independent newsletters research blogs"},
        {"step": "D4_community", "archetype": "community_practitioner", "zh_query": f"{tzh} 专业论坛 活跃社区 真实口碑 避坑", "en_query": f"{ten} best practitioner forum subreddit community reviews"},
    ]
    return {
        "domain_pack": eff["active_domain_pack"], "intent": intent,
        "discovery_required": (eff["active_domain_pack"] == "universal" and len(discovered) < 4),
        "discovered_sources_used": sorted(discovered), "recommended_channel_a": ch_a_list,
        "discovery_queries": disc_queries,
        "queries": [{"sop_step": s, "archetype": a, "perspective": p, "lang": lg, "channel": ch, "target_platforms": tp, "query": q} for s, a, p, lg, ch, tp, q in breadth_specs],
    }


def cmd_plan(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    out: dict[str, Any] = {"status": "ok"}
    acted = False
    if args.sources or args.sources_json:
        payload = load_json_payload(file_path=args.sources, json_str=args.sources_json)
        out["sources_registered"] = _register_discovered_sources(run_dir, payload)
        acted = True
    if args.queries or args.queries_json:
        payload = load_json_payload(file_path=args.queries, json_str=args.queries_json)
        code, res = _register_query_matrix(run_dir, payload, allow_partial=args.allow_partial)
        if code != 0:
            print(json.dumps(res, ensure_ascii=False, indent=2), file=sys.stderr)
            return code
        out["query_matrix"] = res
        acted = True
    if not acted or args.register or args.out:
        plan_doc = _generate_plan(run_dir, en_topic=args.en_topic, intent_override=args.intent)
        if args.register:
            code, res = _register_query_matrix(run_dir, plan_doc["queries"], allow_partial=args.allow_partial)
            if code != 0:
                print(json.dumps(res, ensure_ascii=False, indent=2), file=sys.stderr)
                return code
            plan_doc["registered"] = res
        if args.out:
            emit_text_output(json.dumps(plan_doc, ensure_ascii=False, indent=2) + "\n", args.out, {"status": "ok", "query_count": len(plan_doc["queries"])})
            return 0
        if not acted:
            print(json.dumps(plan_doc, ensure_ascii=False, indent=2))
            return 0
        out["plan"] = plan_doc
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _append_hop(run_dir: Path, *, hop_type: str, perspective: str, channel: str, query: str, hits_count: int, summary: str = "", status: str = "done") -> int:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    hops = read_jsonl(state / "hops.jsonl")
    hop_num = max((int(h.get("hop", 0)) for h in hops), default=0) + 1
    append_jsonl(state / "hops.jsonl", {"hop": hop_num, "timestamp_utc": now_utc_iso(), "parent_hop": None, "hop_type": hop_type, "perspective": perspective, "channel": channel, "query": query, "hits_count": hits_count, "summary": summary, "status": status})
    if hop_type == "delta":
        manifest["delta_rounds_completed"] = int(manifest.get("delta_rounds_completed", 0)) + 1
    manifest["current_stage"] = "stage_2_harvesting"
    _save_manifest(run_dir, manifest)
    return hop_num


def _ingest_items(run_dir: Path, incoming: list[dict[str, Any]], *, default_channel: str, default_perspective: str) -> dict[str, Any]:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    raw_path = state / "raw_items.jsonl"
    existing = read_jsonl(raw_path)
    by_id = {r["source_id"]: r for r in existing}
    added = merged = skipped = 0
    for idx, raw in enumerate(incoming, 1):
        url = str(raw.get("url") or raw.get("raw_url") or raw.get("link") or "").strip()
        if not url:
            skipped += 1
            continue
        canonical = canonicalize_locator(url)
        ch = str(raw.get("channel") or raw.get("source") or default_channel).strip().lower()
        persp = str(raw.get("perspective") or default_perspective).strip()
        if persp not in PERSPECTIVES:
            persp = default_perspective
        eng = raw.get("engagement") if isinstance(raw.get("engagement"), dict) else {}
        norm = {
            "source_id": compute_source_id(canonical), "canonical_locator": canonical, "raw_url": url,
            "domain": extract_domain(url) or extract_domain(canonical), "source_family": extract_source_family(url, raw.get("publisher")),
            "title": str(raw.get("title") or "").strip(), "snippet": str(raw.get("snippet") or raw.get("summary") or raw.get("description") or "").strip()[:1200],
            "author": str(raw.get("author") or "").strip(), "publisher": str(raw.get("publisher") or raw.get("source_name") or "").strip(),
            "published_at": str(raw.get("published_at") or raw.get("date") or raw.get("time") or "").strip(),
            "lang": str(raw.get("lang") or "").strip().lower(), "channels_seen": [ch], "perspectives_seen": [persp],
            "stream_ranks": {f"{ch}:{persp}": int(raw.get("rank", idx))}, "engagement": eng, "corroboration_count": 1, "ingested_utc": now_utc_iso(),
        }
        sid = norm["source_id"]
        if sid not in by_id:
            by_id[sid] = norm
            existing.append(norm)
            added += 1
        else:
            ex = by_id[sid]
            for lk in ("channels_seen", "perspectives_seen"):
                for val in norm[lk]:
                    if val not in ex[lk]:
                        ex[lk].append(val)
            for sk, rk in norm["stream_ranks"].items():
                if sk not in ex["stream_ranks"] or rk < ex["stream_ranks"][sk]:
                    ex["stream_ranks"][sk] = rk
            for tk in ("title", "snippet"):
                if len(norm[tk]) > len(ex.get(tk, "")):
                    ex[tk] = norm[tk]
            if not ex.get("published_at") and norm.get("published_at"):
                ex["published_at"] = norm["published_at"]
            for ek, ev in norm.get("engagement", {}).items():
                if isinstance(ev, (int, float)) and ev > ex.get("engagement", {}).get(ek, 0):
                    ex.setdefault("engagement", {})[ek] = ev
            ex["corroboration_count"] = max(len(ex["channels_seen"]), len(ex["stream_ranks"]))
            merged += 1

    write_jsonl(raw_path, existing)
    manifest["current_stage"] = "stage_2_harvesting"
    _save_manifest(run_dir, manifest)
    return {"added": added, "merged_duplicates": merged, "skipped_invalid": skipped, "total_unique_raw": len(existing), "unique_domains": len({r["domain"] for r in existing if r.get("domain")})}


def cmd_harvest(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve() if args.run_dir else None
    man = read_json(run_state_dir(run_dir) / "run_manifest.json", {}) if run_dir else {}
    intent = args.intent or (man or {}).get("intent") or "general"
    pack = args.domain if args.domain and args.domain != "auto" else ((man or {}).get("domain_pack") or detect_domain_pack(args.query, "auto"))
    res = harvest_channels(args.query, zh_query=args.zh_query, channels_arg=args.channels, intent=intent, domain_pack=pack, run_dir=run_dir, limit=args.limit, days=args.days, perspective=args.perspective, no_rss_filter=args.no_rss_filter)
    out: dict[str, Any] = {"status": "ok", "query": args.query, "domain_pack": res["domain_pack"], "intent": intent, "total_items": len(res["items"]), "channels": res["channel_report"]}
    if res["recommended_channel_b"]:
        out["recommended_channel_b"] = res["recommended_channel_b"]
    if run_dir:
        if res["items"]:
            out["ingest"] = _ingest_items(run_dir, res["items"], default_channel="harvester", default_perspective=args.perspective or "domain_analysis")
        out["hop"] = _append_hop(run_dir, hop_type=args.hop_type, perspective=args.perspective or "domain_analysis", channel=",".join(res["channels"]), query=args.query, hits_count=len(res["items"]), summary=f"Channel A harvest -> {len(res['items'])} items")
    if args.out:
        Path(args.out).write_text(json.dumps(res["items"], ensure_ascii=False, indent=2), encoding="utf-8")
    elif not run_dir:
        out["items"] = res["items"]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    incoming: list[dict[str, Any]] = []
    if args.file or args.json or not sys.stdin.isatty():
        parsed = load_json_payload(file_path=args.file, json_str=args.json, allow_jsonl=True)
        incoming = parsed.get("items", [parsed]) if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
    res = _ingest_items(run_dir, incoming, default_channel=args.channel, default_perspective=args.perspective) if incoming else {"added": 0, "merged_duplicates": 0, "total_unique_raw": len(read_jsonl(run_state_dir(run_dir) / "raw_items.jsonl"))}
    out: dict[str, Any] = {"status": "ok", **res}
    if args.query:
        out["hop"] = _append_hop(run_dir, hop_type=args.hop_type, perspective=args.perspective, channel=args.channel, query=args.query, hits_count=args.hits_count if args.hits_count is not None else len(incoming), summary=args.summary or "")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _run_score(run_dir: Path, *, intent: str | None = None, domain: str | None = None, half_life: float | None = None, dedup_threshold: float = 0.72, top_k: int | None = None) -> dict[str, Any]:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    raw_items = read_jsonl(state / "raw_items.jsonl")
    if not raw_items:
        raise SystemExit(f"ERROR: raw_items.jsonl is empty in {state}. Harvest or ingest items first.")
    eff_intent = intent or manifest.get("intent") or "general"
    pack = domain or manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")
    scored, dropped = score_and_select(raw_items, mode=manifest["mode"], anchor_date=manifest["anchor_date"], intent=eff_intent, domain_pack=pack, run_dir=run_dir, half_life_override=half_life, dedup_threshold=dedup_threshold, top_k_override=top_k)
    write_jsonl(state / "scored_candidates.jsonl", scored)
    write_jsonl(state / "dropped_items.jsonl", dropped)
    manifest["current_stage"] = "stage_3a_rule_scored"
    _save_manifest(run_dir, manifest)
    selected = [s for s in scored if s["selected_for_fetch"]]
    return {
        "status": "ok", "domain_pack": pack, "intent": eff_intent, "raw_input_count": len(raw_items),
        "dropped_blacklist": sum(1 for d in dropped if d["drop_stage"] == "rule_blacklist"),
        "dropped_near_duplicate": sum(1 for d in dropped if d["drop_stage"] == "near_duplicate"),
        "scored_unique_count": len(scored), "selected_for_fetch": len(selected),
        "top_5": [{"source_id": s["source_id"], "rule_score": s["rule_score"], "tier": s["domain_tier"], "archetype": s["source_archetype"], "domain": s["domain"], "title": s["title"][:70]} for s in selected[:5]],
    }


def cmd_score(args: argparse.Namespace) -> int:
    res = _run_score(Path(args.run_dir).expanduser().resolve(), intent=args.intent, domain=args.domain, half_life=args.half_life, dedup_threshold=args.dedup_threshold, top_k=args.top_k)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    if args.links:
        ns = argparse.Namespace(url=args.links, same_domain=args.same_domain, sitemap=args.sitemap, allow=args.allow, deny=args.deny, limit=args.limit, timeout=args.timeout)
        return _links_cmd(ns)
    if not args.run_dir and not args.url:
        raise SystemExit("ERROR: `fetch` requires --run-dir, --url, or --links.")
    return _fetch_cmd(args)


def _clamp(val: Any, hi: float, name: str) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise SystemExit(f"ERROR: {name} must be a number in [0, {hi}].")
    if not (0 <= num <= hi):
        raise SystemExit(f"ERROR: {name}={num} out of range [0, {hi}].")
    return round(num, 2)


def cmd_grade(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    has_payload = bool(args.file or args.json or (args.record and not sys.stdin.isatty()))

    if not has_payload:
        scored = read_jsonl(state / "scored_candidates.jsonl")
        graded = {c.get("source_id") for c in read_jsonl(state / "evidence_cards.jsonl") if c.get("source_id")}
        fetch_meta = read_json(state / "fetch_manifest.json", {}) or {}
        selected = [s for s in scored if s.get("selected_for_fetch")]
        remaining = [s for s in selected if s.get("source_id") not in graded]
        buckets: dict[str, list[dict[str, Any]]] = {a: [] for a in ARCHETYPES}
        for s in remaining:
            buckets[normalize_archetype(s.get("source_archetype"))].append(s)
        interleaved = []
        while any(buckets.values()):
            for a in ARCHETYPES:
                if buckets[a]:
                    interleaved.append(buckets[a].pop(0))
        batch = []
        for cand in interleaved[: args.size]:
            sid = cand["source_id"]
            ft_p = state / "fulltexts" / f"{sid}.md"
            ft_ok = ft_p.exists() and ft_p.stat().st_size >= 150
            fe = fetch_meta.get(sid, {}) if isinstance(fetch_meta, dict) else {}
            row = {
                "source_id": sid, "rule_rank": cand.get("rule_rank"), "rule_score": cand.get("rule_score"),
                "domain": cand.get("domain"), "archetype": cand.get("source_archetype"), "perspectives_seen": cand.get("perspectives_seen") or [],
                "published_at": cand.get("published_at") or fe.get("published_at_detected") or "", "title": cand.get("title", ""),
                "raw_url": cand.get("raw_url", ""), "fulltext_ready": ft_ok, "fulltext_path": str(ft_p) if ft_ok else "",
                "injection_warning": bool(fe.get("injection_warning")),
            }
            if args.include_preview and ft_ok:
                row["preview"] = ft_p.read_text(encoding="utf-8", errors="replace")[:800]
            batch.append(row)
        print(json.dumps({"status": "ok", "selected_total": len(selected), "already_graded": len(selected) - len(remaining), "remaining_to_grade": len(remaining), "batch_size": len(batch), "batch": batch}, ensure_ascii=False, indent=2))
        return 0

    payload = load_json_payload(file_path=args.file, json_str=args.json)
    items = payload if isinstance(payload, list) else [payload]
    scored_rows = {r["source_id"]: r for r in read_jsonl(state / "scored_candidates.jsonl")}
    raw_rows = {r["source_id"]: r for r in read_jsonl(state / "raw_items.jsonl")}
    fetch_meta = read_json(state / "fetch_manifest.json", {}) or {}
    cards = read_jsonl(state / "evidence_cards.jsonl")
    cards_by_sid = {c["source_id"]: idx for idx, c in enumerate(cards)}
    max_eid = max((int(m.group(1)) for c in cards if (m := re.fullmatch(r"E(\d+)", str(c.get("evidence_id", ""))))), default=0)

    recorded, warnings = [], []
    for item in items:
        url = str(item.get("url") or item.get("raw_url") or "").strip()
        sid = str(item.get("source_id") or "").strip() or (compute_source_id(canonicalize_locator(url)) if url else "")
        if not sid:
            raise SystemExit("ERROR: Evidence item requires 'source_id' or 'url'.")
        base = scored_rows.get(sid) or raw_rows.get(sid) or {}
        final_url = url or base.get("raw_url", "")
        if not final_url:
            raise SystemExit(f"ERROR: Unknown source_id={sid} and no url provided.")
        role = str(item.get("source_role", "secondary")).strip().lower()
        if role not in SOURCE_ROLES:
            raise SystemExit(f"ERROR: Invalid source_role '{role}'. Valid: {SOURCE_ROLES}")
        persp = str(item.get("perspective") or (base.get("perspectives_seen") or ["domain_analysis"])[0]).strip()
        if persp not in PERSPECTIVES:
            raise SystemExit(f"ERROR: Invalid perspective '{persp}'. Valid: {PERSPECTIVES}")

        ft_p = state / "fulltexts" / f"{sid}.md"
        ft_exists = ft_p.exists() and ft_p.stat().st_size >= 150
        via_browser = bool(item.get("fulltext_via_browser_or_local"))
        ft_read = bool(item.get("fulltext_read", ft_exists))
        if ft_read and not ft_exists and not via_browser:
            warnings.append(f"{sid}: fulltext_read=true asserted without fulltexts/{sid}.md on disk.")

        ig, rigor, depth = _clamp(item.get("information_gain", 0), 20.0, "information_gain"), _clamp(item.get("evidence_rigor", 0), 15.0, "evidence_rigor"), _clamp(item.get("depth_actionability", 0), 15.0, "depth_actionability")
        if not ft_read and rigor > 8.0:
            warnings.append(f"{sid}: fulltext_read=false -> auto-capped evidence_rigor from {rigor} to 8.0.")
            rigor = 8.0
        sem_sc = round(ig + rigor + depth, 2)
        rule_sc = round(min(50.0, max(0.0, float(item.get("rule_score", base.get("rule_score", 20.0))))), 2)
        tot_sc = round(rule_sc + sem_sc, 2)
        grade = grade_from_score(tot_sc)
        fe = fetch_meta.get(sid, {}) if isinstance(fetch_meta, dict) else {}
        inj_hits = item.get("injection_hits") or fe.get("injection_hits") or []
        kf, qs = item.get("key_facts") or [], item.get("quotes") or []
        if sid in cards_by_sid:
            eid = cards[cards_by_sid[sid]]["evidence_id"]
        else:
            max_eid += 1
            eid = f"E{max_eid}"
        card = {
            "evidence_id": eid, "source_id": sid, "raw_url": final_url, "domain": extract_domain(final_url),
            "source_family": extract_source_family(final_url, item.get("publisher") or base.get("publisher")),
            "title": str(item.get("title") or base.get("title") or "Untitled").strip(),
            "published_at": str(item.get("published_at") or base.get("published_at") or fe.get("published_at_detected") or "").strip(),
            "perspective": persp, "source_role": role, "fulltext_read": ft_read, "fulltext_via_browser_or_local": via_browser,
            "injection_warning": bool(item.get("injection_warning") or inj_hits), "injection_hits": inj_hits,
            "rule_score": rule_sc, "semantic_score": sem_sc,
            "semantic_breakdown": {"information_gain": ig, "evidence_rigor": rigor, "depth_actionability": depth},
            "total_score": tot_sc, "grade": grade,
            "key_facts": [kf] if isinstance(kf, str) else kf, "quotes": [qs] if isinstance(qs, str) else qs,
            "limitations": str(item.get("limitations") or "").strip(),
            "drop_reason": str(item.get("drop_reason") or ("score < 55" if grade == "DROP" else "")).strip(),
            "recorded_utc": now_utc_iso(),
        }
        if contains_secret(json.dumps(card, ensure_ascii=False)):
            warnings.append(f"{eid} ({sid}): possible secret/token detected; redact immediately!")
        if sid in cards_by_sid:
            cards[cards_by_sid[sid]] = card
        else:
            cards_by_sid[sid] = len(cards)
            cards.append(card)
        recorded.append({"evidence_id": eid, "source_id": sid, "total_score": tot_sc, "grade": grade})

    write_jsonl(state / "evidence_cards.jsonl", cards)
    manifest["current_stage"] = "stage_3b_evidence_graded"
    _save_manifest(run_dir, manifest)
    print(json.dumps({"status": "ok", "recorded": recorded, "total_evidence_cards": len(cards), "warnings": warnings}, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Tri-Stage Hard Verification Gates + Auto-Export Bib/Brief + Integrity Audit
# ---------------------------------------------------------------------------

def export_bib_and_brief(run_dir: Path) -> tuple[Path, Path]:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    cards, dropped_auto = read_jsonl(state / "evidence_cards.jsonl"), read_jsonl(state / "dropped_items.jsonl")
    kept = sorted([c for c in cards if c.get("grade") != "DROP"], key=lambda c: (-float(c.get("total_score", 0)), c["evidence_id"]))
    dropped_llm = [c for c in cards if c.get("grade") == "DROP"]

    bib_lines = [
        "## 信息源评分排行榜与筛选透明表", "", "### 入选高价值信源（按综合总分排序）", "",
        "| ID | 等级 | 总分 (规则+深度) | 角色 | 视角 | 全文精读 | 标题与来源 |",
        "| :--- | :---: | :---: | :--- | :--- | :---: | :--- |",
    ]
    for c in kept:
        title = c.get("title", "Untitled").replace("|", "\\|")
        inj = " [含疑似注入文本已隔离]" if c.get("injection_warning") else ""
        bib_lines.append(f"| [{c['evidence_id']}] | **{c['grade']}** | {c['total_score']:.1f} ({c['rule_score']:.1f}+{c['semantic_score']:.1f}) | `{c['source_role']}` | `{c['perspective']}` | {'是' if c.get('fulltext_read') else '否'} | [{title}]({c.get('raw_url', '')}) (`{c.get('domain', '')}`){inj} |")
    bib_lines.extend(["", "### 淘汰与降噪统计", "", f"- 规则层自动过滤（黑名单 / 近重复去重）：**{len(dropped_auto)}** 条", f"- 精读阶段低分淘汰（总分 < 55）：**{len(dropped_llm)}** 条"])
    if dropped_llm:
        bib_lines.extend(["", "典型淘汰样本：", *(f"- `{d.get('domain', '')}` — {d.get('title', '')[:60]}（总分 {d['total_score']:.1f}，原因：{d.get('drop_reason') or '信息增量低'}）" for d in dropped_llm[:8])])
    bib_lines.extend(["", "## 参考信源索引", ""])
    for c in sorted(kept, key=lambda x: int(x["evidence_id"][1:])):
        inj_note = " [疑似 Prompt Injection 已隔离]" if c.get("injection_warning") else ""
        bib_lines.append(f"- [{c['evidence_id']}] ({c.get('published_at') or 'n.d.'}, {c['grade']}级/{c['total_score']:.1f}分) [{c['title']}]({c['raw_url']}) — `{c['domain']}`{inj_note}")
    bib_path = state / "bib_appendix.md"
    bib_path.write_text("\n".join(bib_lines) + "\n", encoding="utf-8")

    s_cards = [c for c in kept if c.get("grade") == "S"]
    counter = [c for c in kept if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence"]
    inj = [c for c in kept if c.get("injection_warning")]
    families = {c.get("source_family") or c.get("domain", "") for c in kept if c.get("domain")}
    brief = [
        f"# Synthesis Brief — {manifest.get('topic', run_dir.name)}", "",
        f"- Mode: `{manifest.get('mode')}` | Domain Pack: `{manifest.get('domain_pack')}` | Anchor: `{manifest.get('anchor_date')}`",
        f"- Valid Evidence: **{len(kept)}** (S: {len(s_cards)}, A: {sum(1 for c in kept if c.get('grade') == 'A')}, B: {sum(1 for c in kept if c.get('grade') == 'B')}) | Independent Families: **{len(families)}** | Counterevidence: **{len(counter)}**", "",
    ]
    if inj:
        brief.extend(["## Prompt-Injection Alerts (MUST Disclose)", *(f"- **[{c['evidence_id']}]** `{c.get('domain')}` — {c.get('title')} ({c.get('injection_hits')})" for c in inj), ""])
    if s_cards:
        brief.append("## S-Tier Core Pillars")
        for c in s_cards:
            brief.append(f"- **[{c['evidence_id']}]** ({c['total_score']:.1f}, `{c.get('domain')}`, {c.get('published_at') or 'n.d.'}) {c.get('title')}")
            brief.extend(f"  - Fact: {f}" for f in (c.get("key_facts") or [])[:3])
        brief.append("")
    brief.append("## Evidence by Perspective")
    for p in PERSPECTIVES:
        grp = [c for c in kept if c.get("perspective") == p]
        brief.append(f"### `{p}` ({len(grp)})")
        brief.extend([f"- **[{c['evidence_id']}]** [{c['grade']}/{c['total_score']:.1f}] `{c.get('domain')}` — {c.get('title')} :: {' ; '.join((c.get('key_facts') or [])[:2]) or '(no key facts)'}" for c in grp] or ["- *(none)*"])
        brief.append("")
    brief_path = state / "synthesis_brief.md"
    brief_path.write_text("\n".join(brief) + "\n", encoding="utf-8")
    return bib_path, brief_path


def verify_integrity(run_dir: Path) -> list[str]:
    state = run_state_dir(run_dir)
    issues = []
    for fn in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "dropped_items.jsonl", "evidence_cards.jsonl"):
        if not (fp := state / fn).exists():
            continue
        bad = []
        with fp.open("r", encoding="utf-8") as f:
            for idx, ln in enumerate(f, 1):
                if ln.strip():
                    try:
                        json.loads(ln)
                    except json.JSONDecodeError:
                        bad.append(idx)
        if bad:
            issues.append(f"Corrupt JSONL line(s) in {fn}: {bad}")
    cards = read_jsonl(state / "evidence_cards.jsonl")
    seen_e, seen_s, missing_ft = set(), set(), []
    for c in cards:
        eid, sid = str(c.get("evidence_id") or ""), str(c.get("source_id") or "")
        if eid in seen_e:
            issues.append(f"Duplicate evidence_id: {eid}")
        if sid in seen_s:
            issues.append(f"Duplicate source_id: {sid}")
        seen_e.add(eid)
        seen_s.add(sid)
        if c.get("fulltext_read") and not c.get("fulltext_via_browser_or_local"):
            ft_p = state / "fulltexts" / f"{sid}.md"
            if not ft_p.exists() or ft_p.stat().st_size < 150:
                missing_ft.append(eid or sid)
        if contains_secret(json.dumps(c, ensure_ascii=False)):
            issues.append(f"Potential secret detected inside evidence card {eid}")
    if missing_ft:
        issues.append(f"Evidence card(s) claiming fulltext_read without disk artifact: {missing_ft}")
    return issues


def check_breadth(run_dir: Path) -> tuple[int, dict[str, Any]]:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    raw_items, scored = read_jsonl(state / "raw_items.jsonl"), read_jsonl(state / "scored_candidates.jsonl")
    if raw_items and not scored:
        _run_score(run_dir)
        scored = read_jsonl(state / "scored_candidates.jsonl")
    mode = manifest["mode"]
    cfg = {**MODE_CONFIGS.get(mode, MODE_CONFIGS["deep-dive"]), **(manifest.get("thresholds") or {})}
    qmatrix = read_json(state / "query_matrix.json", {"queries": []}) or {"queries": []}
    eff = load_effective_source_matrix(domain_pack=manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto"), run_dir=run_dir)
    active_pack, platforms, discovered = eff["active_domain_pack"], eff["platforms"], eff["discovered_platforms"]

    planned_persp = {q.get("perspective") for q in (qmatrix.get("queries") or []) if q.get("perspective")}
    missing_plan = sorted(set(cfg["required_perspectives"]) - planned_persp)
    raw_roots = {root_domain_of(r.get("domain", "")) for r in raw_items if r.get("domain")}
    raw_persps = {p for r in raw_items for p in (r.get("perspectives_seen") or []) if p}
    raw_arches = {infer_source_archetype(r.get("domain", ""), r.get("raw_url", ""), platforms) for r in raw_items if r.get("domain")}
    zh_cnt = sum(1 for r in raw_items if (r.get("lang") or "").lower() == "zh" or (d := (r.get("domain") or "").lower()) in ZH_ECOSYSTEM_DOMAINS or root_domain_of(d) in ZH_ECOSYSTEM_DOMAINS or bool(CJK_CHAR_RE.search(f"{r.get('title', '')} {r.get('snippet', '')}")))
    en_cnt = len(raw_items) - zh_cnt

    selected = [s for s in scored if s.get("selected_for_fetch")]
    sel_roots: dict[str, int] = {}
    for s in selected:
        if rd := (s.get("root_domain") or root_domain_of(s.get("domain", ""))):
            sel_roots[rd] = sel_roots.get(rd, 0) + 1
    max_root, max_share = ("", 0.0)
    if selected and sel_roots:
        max_root, mc = max(sel_roots.items(), key=lambda kv: kv[1])
        max_share = round(mc / len(selected), 3)

    failures, actions = [], []
    disc_arches = {normalize_archetype(p.get("archetype")) for p in discovered.values()}
    if active_pack == "universal" and (len(discovered) < 4 or len(disc_arches) < 2):
        failures.append({"check": "dynamic_sources_discovered", "actual_sources": len(discovered), "required_sources": 4, "actual_archetypes": len(disc_arches), "required_archetypes": 2})
        actions.append("Register >= 4 vetted domain authorities across >= 2 archetypes via `curator.py plan --sources ...`.")
    if missing_plan:
        failures.append({"check": "query_matrix_planned", "missing_perspectives": missing_plan})
        actions.append("Register query matrix covering all required perspectives via `curator.py plan --register` or `--queries ...`.")
    if len(raw_items) < (min_raw := int(cfg.get("min_raw_candidates", 20))):
        failures.append({"check": "min_raw_candidates", "actual": len(raw_items), "required": min_raw})
        actions.append("Run `curator.py harvest` + Channel B web sweeps and `curator.py ingest`.")
    if len(raw_roots) < (min_roots := int(cfg.get("min_raw_root_domains", 8))):
        failures.append({"check": "min_raw_root_domains", "actual": len(raw_roots), "required": min_roots})
        actions.append("Expand distinct root platforms across primary, data/artifacts, editorial, and practitioner forums.")
    min_rp = min(3, len(cfg["required_perspectives"]))
    if len(raw_persps) < min_rp:
        failures.append({"check": "raw_perspectives_breadth", "actual": len(raw_persps), "required": min_rp, "missing": sorted(set(cfg["required_perspectives"]) - raw_persps)})
        actions.append("Ingest candidates across underrepresented perspectives.")
    if len(raw_arches) < (min_arch := int(cfg.get("min_archetypes", 3 if mode in {"deep-dive", "ultra", "source-hunt"} else 2))):
        failures.append({"check": "raw_archetype_breadth", "actual": len(raw_arches), "required": min_arch, "missing": sorted(set(ARCHETYPES) - raw_arches)})
        actions.append("Sweep missing source archetypes.")
    langs_req = [str(l).lower() for l in (manifest.get("languages") or [])]
    if "zh" in langs_req and "en" in langs_req and (zh_cnt == 0 or en_cnt == 0):
        failures.append({"check": "bilingual_breadth", "zh_items": zh_cnt, "en_items": en_cnt})
        actions.append("Ingest both Chinese and English candidates.")
    if len(selected) >= 8 and max_share > (cap_share := float(cfg.get("max_root_share", 0.35))):
        failures.append({"check": "max_single_root_share", "dominant_root": max_root, "actual_share": max_share, "max_allowed": cap_share})
        actions.append("Widen Channel B domains so no single platform monopolizes Top-K.")

    passed = not failures
    if passed:
        manifest["current_stage"] = "stage_2_breadth_passed"
        _save_manifest(run_dir, manifest)
    return (0 if passed else 2), {
        "stage": "breadth", "mode": mode, "domain_pack": active_pack, "passed": passed,
        "metrics": {"discovered_sources": len(discovered), "raw_candidates": len(raw_items), "raw_root_domains": len(raw_roots), "raw_archetypes": sorted(raw_arches), "zh_candidates": zh_cnt, "en_candidates": en_cnt, "selected_for_fetch": len(selected), "dominant_root": max_root, "dominant_share": max_share},
        "failures": failures, "next_actions": actions,
    }


def check_coverage(run_dir: Path, *, allow_override: bool = False) -> tuple[int, dict[str, Any]]:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    cfg = manifest["thresholds"]
    hops, cards = read_jsonl(state / "hops.jsonl"), read_jsonl(state / "evidence_cards.jsonl")
    valid = [c for c in cards if c.get("grade") != "DROP"]
    sa = [c for c in valid if c.get("grade") in {"S", "A"}]
    families = {c.get("source_family") or c.get("domain", "") for c in valid if c.get("domain")}
    primary = [c for c in valid if c.get("source_role") == "primary"]
    counter = [c for c in valid if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence"]
    persps = {c.get("perspective") for c in valid if c.get("perspective")}

    fetch_meta = read_json(state / "fetch_manifest.json", {}) or {}
    unverified_ft, sa_ft_cnt = [], 0
    for c in sa:
        if not c.get("fulltext_read"):
            continue
        sid = str(c.get("source_id") or "")
        ft_f = state / "fulltexts" / f"{sid}.md"
        if (sid and ft_f.exists() and ft_f.stat().st_size >= 150) or (isinstance(fetch_meta, dict) and (fetch_meta.get(sid) or {}).get("fetched_ok")) or c.get("fulltext_via_browser_or_local"):
            sa_ft_cnt += 1
        else:
            unverified_ft.append(c.get("evidence_id") or sid)

    platforms = load_effective_source_matrix(domain_pack=manifest.get("domain_pack") or "universal", run_dir=run_dir)["platforms"]
    arches = {infer_source_archetype(c.get("domain", ""), c.get("raw_url", ""), platforms) for c in valid if c.get("domain")}
    min_arch = int(cfg.get("min_archetypes", 3 if manifest["mode"] in {"deep-dive", "ultra"} else 2))
    prim_ratio, ft_ratio = (len(primary) / len(valid) if valid else 0.0), (sa_ft_cnt / len(sa) if sa else 0.0)

    failures, delta = [], []
    for chk, act, req, sug in (
        ("min_hops", len(hops), int(cfg["min_hops"]), "Execute additional targeted search hops."),
        ("min_independent_domains", len(families), int(cfg["min_independent_domains"]), "Broaden bilingual queries to gain independent source families."),
        ("min_sa_cards", len(sa), int(cfg["min_sa_cards"]), "Fetch and grade more high-authority fulltexts."),
        ("min_counterevidence", len(counter), int(cfg["min_counterevidence"]), f"Run counterevidence search: '{manifest['topic']} limitations criticism pitfalls 缺点 争议 避坑'."),
    ):
        if act < req:
            failures.append({"check": chk, "actual": act, "required": req})
            delta.append(sug)
    if prim_ratio < float(cfg["min_primary_ratio"]):
        failures.append({"check": "min_primary_ratio", "actual": round(prim_ratio, 3), "required": float(cfg["min_primary_ratio"])})
        delta.append("Add primary sources (official docs, papers, repos, filings).")
    if missing_p := sorted(set(cfg["required_perspectives"]) - persps):
        failures.append({"check": "required_perspectives", "missing": missing_p, "covered": sorted(persps)})
        delta.extend(f"Add evidence for missing perspective '{mp}'." for mp in missing_p)
    if sa and ft_ratio < float(cfg["min_fulltext_ratio"]):
        failures.append({"check": "min_fulltext_ratio", "actual": round(ft_ratio, 3), "required": float(cfg["min_fulltext_ratio"]), **({"unverified_fulltext_claims": unverified_ft} if unverified_ft else {})})
        delta.append("Run `curator.py fetch` and read fulltexts for S/A candidates.")
    if len(arches) < min_arch:
        failures.append({"check": "source_archetype_breadth", "actual": len(arches), "required": min_arch, "missing": sorted(set(ARCHETYPES) - arches)})
        delta.append("Broaden source archetypes.")
    if missing_kf := [c.get("evidence_id") or c.get("source_id") for c in sa if not [f for f in (c.get("key_facts") or []) if str(f).strip()]]:
        failures.append({"check": "sa_key_facts_populated", "missing_fact_cards": missing_kf})
        delta.append(f"Populate concrete key_facts for S/A cards: {missing_kf}.")

    cal_warn = []
    if len(valid) >= 6:
        sem_c: dict[float, int] = {}
        for c in valid:
            sv = round(float(c.get("semantic_score", 0)), 1)
            sem_c[sv] = sem_c.get(sv, 0) + 1
        top_sv, top_n = max(sem_c.items(), key=lambda kv: kv[1])
        if top_n / len(valid) >= 0.80:
            cal_warn.append(f"Score compression detected: {top_n}/{len(valid)} valid cards share semantic_score={top_sv}.")

    delta_done, max_delta = int(manifest.get("delta_rounds_completed", 0)), int(cfg["max_delta_rounds"])
    passed = not failures
    override = not passed and allow_override and delta_done >= max_delta
    auto_files: dict[str, str] = {}
    if override or passed:
        if override:
            manifest["coverage_override_used"] = True
            manifest["current_stage"] = "stage_4_coverage_overridden"
        else:
            manifest["current_stage"] = "stage_4_coverage_passed"
        _save_manifest(run_dir, manifest)
        bib_p, brief_p = export_bib_and_brief(run_dir)
        auto_files = {"bib_appendix": str(bib_p), "synthesis_brief": str(brief_p)}

    rep: dict[str, Any] = {
        "stage": "coverage", "mode": manifest["mode"], "passed": passed or override, "strict_passed": passed,
        "override_applied": override, "delta_rounds_completed": delta_done, "max_delta_rounds": max_delta,
        "metrics": {"hops": len(hops), "valid_cards": len(valid), "sa_cards": len(sa), "independent_source_families": len(families), "primary_ratio": round(prim_ratio, 3), "counterevidence_count": len(counter), "sa_fulltext_ratio": round(ft_ratio, 3), "perspectives_covered": sorted(persps), "archetypes_covered": sorted(arches)},
        "failures": failures, "calibration_warnings": cal_warn, "delta_suggestions": delta, **auto_files,
    }
    return (0 if (passed or override) else 2), rep


def _extract_cited(text: str) -> set[str]:
    return {eid for grp in re.findall(r"\[(E\d+(?:\s*,\s*E\d+)*)\]", text) for eid in re.findall(r"E\d+", grp)}


def check_report(run_dir: Path, report_path: Path) -> tuple[int, dict[str, Any]]:
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    if not report_path.exists():
        raise SystemExit(f"ERROR: Report file not found: {report_path}")
    text = report_path.read_text(encoding="utf-8")
    m_app = re.search(r"^##\s+.*(?:信息源评分|筛选透明|信源排行|参考信源|Source Scoring|Bibliography)", text, re.M | re.I)
    body_text = text[: m_app.start()] if m_app else text
    cards = read_jsonl(state / "evidence_cards.jsonl")
    valid = {c["evidence_id"]: c for c in cards if c.get("grade") != "DROP"}
    all_c = {c["evidence_id"]: c for c in cards}

    errors, warnings, mode = list(verify_integrity(run_dir)), [], manifest["mode"]
    for label, pat in REQUIRED_SECTIONS.get(mode, REQUIRED_SECTIONS["deep-dive"]):
        if not re.search(pat, text, re.M | re.I):
            errors.append(f"Missing required section: {label}")
    for pat, desc in PLACEHOLDER_PATTERNS:
        if m := re.search(pat, text, re.I):
            errors.append(f"Lazy placeholder or truncation ({desc}): '{m.group(0)}'")

    cited, body_cited = _extract_cited(text), _extract_cited(body_text)
    if not body_cited:
        errors.append("No inline [E#] citations found in main report body.")
    if unk := sorted(cited - set(all_c)):
        errors.append(f"Hallucinated / unknown evidence IDs cited: {unk}")
    if drop_b := sorted(eid for eid in body_cited if eid in all_c and all_c[eid].get("grade") == "DROP"):
        errors.append(f"Dropped (<55) evidence IDs cited in main body: {drop_b}")
    if no_url := sorted(eid for eid in cited if eid in all_c and not all_c[eid].get("raw_url")):
        errors.append(f"Cited evidence IDs missing raw_url: {no_url}")
    if uncited_s := sorted({eid for eid, c in valid.items() if c.get("grade") == "S"} - body_cited):
        warnings.append(f"S-grade evidence cards not cited in main body: {uncited_s}")
    if (inj := [eid for eid in cited if eid in all_c and all_c[eid].get("injection_warning")]) and not re.search(r"(?:注入|prompt\s*injection|操纵|不可信)", text, re.I):
        errors.append(f"Cited source(s) {inj} triggered prompt-injection warning without disclosure.")

    body_fams = {all_c[e].get("source_family") or all_c[e].get("domain", "") for e in body_cited if e in valid}
    valid_fams = {c.get("source_family") or c.get("domain", "") for c in valid.values() if c.get("domain")}
    hard_min = min(len(valid_fams), max(3, int(manifest["thresholds"]["min_independent_domains"] * 0.4)))
    if valid_fams and len(body_fams) < hard_min:
        errors.append(f"Main report body only cites {len(body_fams)} independent families (minimum {hard_min}).")
    if manifest.get("coverage_override_used") and not re.search(r"(?:覆盖度不足|数据不足|盲区|coverage gap|insufficient)", text, re.I):
        errors.append("Coverage override was used, but report does not disclose remaining gaps.")
    if contains_secret(text):
        errors.append("Potential API key / token / private key detected in report text!")
    non_ws = len(re.sub(r"\s+", "", text))
    min_chars = 600 if mode == "radar" else 1200
    if non_ws < min_chars:
        errors.append(f"Report too short ({non_ws} non-whitespace chars; min {min_chars}).")

    passed = not errors
    if passed:
        manifest["current_stage"] = "stage_5_report_verified"
    else:
        manifest["report_retries_completed"] = int(manifest.get("report_retries_completed", 0)) + 1
    _save_manifest(run_dir, manifest)
    if passed:
        write_run_readme(run_dir)
    return (0 if passed else 1), {
        "stage": "report", "mode": mode, "report_path": str(report_path), "passed": passed,
        "cited_evidence_count": len(cited), "body_cited_evidence_count": len(body_cited),
        "cited_independent_families": len(body_fams), "non_ws_chars": non_ws, "errors": errors, "warnings": warnings,
    }


def cmd_check(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    if args.stage == "breadth":
        code, payload = check_breadth(run_dir)
    elif args.stage == "coverage":
        code, payload = check_coverage(run_dir, allow_override=args.allow_override_after_max)
    else:
        rep = Path(args.report).expanduser().resolve() if args.report else (run_dir / "report.md")
        code, payload = check_report(run_dir, rep)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


# ---------------------------------------------------------------------------
# Render, Finalize, Status, Diff
# ---------------------------------------------------------------------------

def _merge_move_dir(src: Path, dst: Path) -> None:
    if not dst.exists():
        shutil.move(str(src), str(dst))
        return
    dst.mkdir(parents=True, exist_ok=True)
    for item in list(src.iterdir()):
        target = dst / item.name
        if item.is_dir():
            _merge_move_dir(item, target)
        else:
            if target.exists():
                target.unlink()
            shutil.move(str(item), str(target))
    shutil.rmtree(src, ignore_errors=True)


def finalize_run(run_dir: Path, *, keep_tmp: bool = False) -> dict[str, Any]:
    manifest = _load_manifest(run_dir)
    ws = run_dir / WORKSPACE_DIR_NAME
    ws.mkdir(parents=True, exist_ok=True)
    moved, cleaned = [], []

    for fn in INTERNAL_STATE_FILES:
        if (src := run_dir / fn).is_file():
            dst = ws / fn
            if dst.exists():
                dst.unlink()
            shutil.move(str(src), str(dst))
            moved.append(fn)
    for dn in INTERNAL_STATE_DIRS:
        if (src_d := run_dir / dn).is_dir():
            _merge_move_dir(src_d, ws / dn)
            moved.append(f"{dn}/")
    for entry in sorted(run_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_file() and is_temp_input_file(entry.name):
            if keep_tmp:
                tmp_d = ws / "tmp"
                tmp_d.mkdir(parents=True, exist_ok=True)
                dst = tmp_d / entry.name
                if dst.exists():
                    dst.unlink()
                shutil.move(str(entry), str(dst))
                moved.append(f"tmp/{entry.name}")
            else:
                entry.unlink()
                cleaned.append(entry.name)
    if not keep_tmp and (ws_tmp := ws / "tmp").is_dir():
        for tf in sorted(ws_tmp.iterdir(), key=lambda p: p.name.lower()):
            if tf.is_file():
                tf.unlink()
                cleaned.append(f"{WORKSPACE_DIR_NAME}/tmp/{tf.name}")
        try:
            ws_tmp.rmdir()
        except OSError:
            pass
    if (fm_p := ws / "fetch_manifest.json").is_file() and isinstance(fm := read_json(fm_p, {}), dict):
        changed = False
        for e in fm.values():
            if isinstance(e, dict) and isinstance(e.get("fulltext_path"), str):
                norm_p = e["fulltext_path"].replace("\\", "/")
                if norm_p.startswith("fulltexts/"):
                    e["fulltext_path"] = f"{WORKSPACE_DIR_NAME}/{norm_p}"
                    changed = True
        if changed:
            write_json(fm_p, fm)

    manifest["layout"], manifest["state_dir"], manifest["finalized_utc"] = "workspace_v2", WORKSPACE_DIR_NAME, now_utc_iso()
    if manifest.get("current_stage") == "stage_5_report_verified":
        manifest["current_stage"] = "stage_6_finalized"
    write_json(ws / "run_manifest.json", manifest)
    readme = write_run_readme(run_dir)
    deliverables = [p.name for p in sorted(run_dir.iterdir(), key=lambda x: x.name.lower()) if p.is_file()]
    return {"status": "ok", "run_dir": str(run_dir), "workspace_dir": str(ws), "readme_path": str(readme), "user_deliverables": deliverables, "moved_to_workspace": moved, "cleaned_temp_files": cleaned}


def cmd_finalize(args: argparse.Namespace) -> int:
    print(json.dumps(finalize_run(Path(args.run_dir).expanduser().resolve(), keep_tmp=args.keep_tmp), ensure_ascii=False, indent=2))
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    rep_p = Path(args.report).expanduser().resolve() if args.report else None
    res = render_visual_report(
        run_dir, report_path=rep_p,
        report_en_path=Path(args.report_en).expanduser().resolve() if args.report_en else None,
        report_zh_path=Path(args.report_zh).expanduser().resolve() if args.report_zh else None,
        out_path=Path(args.out).expanduser().resolve() if args.out else None,
        title_override=args.title, default_theme=args.theme, default_style=args.style, default_lang=args.lang,
    )
    if not args.no_handoff:
        pkg = build_ai_handoff(run_dir, report_path=rep_p)
        ext = "json" if args.ai_format == "json" else "md"
        hf_out = run_dir / f"ai_handoff.{ext}"
        hf_txt = json.dumps({k: v for k, v in pkg.items() if k != "markdown_handoff"}, ensure_ascii=False, indent=2) + "\n" if ext == "json" else pkg["markdown_handoff"]
        hf_out.write_text(hf_txt, encoding="utf-8")
        res["ai_handoff"] = str(hf_out)
    if not args.no_finalize and (run_state_dir(run_dir) / "run_manifest.json").exists():
        fin = finalize_run(run_dir, keep_tmp=args.keep_tmp)
        res["readme_path"] = fin["readme_path"]
        res["user_deliverables"] = fin["user_deliverables"]
        res["cleaned_temp_files"] = fin["cleaned_temp_files"]
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    if args.list_runs:
        base = Path(args.list_runs).expanduser().resolve()
        runs = []
        if base.exists():
            for ch in sorted(base.iterdir(), reverse=True):
                if not ch.is_dir():
                    continue
                st = run_state_dir(ch)
                if not (mp := st / "run_manifest.json").exists():
                    continue
                man, cards = read_json(mp, {}) or {}, read_jsonl(st / "evidence_cards.jsonl")
                runs.append({"run_id": man.get("run_id", ch.name), "path": str(ch), "topic": man.get("topic", ""), "mode": man.get("mode", ""), "domain_pack": man.get("domain_pack", "universal"), "anchor_date": man.get("anchor_date", ""), "current_stage": man.get("current_stage", ""), "valid_cards": sum(1 for c in cards if c.get("grade") != "DROP"), "has_readme": (ch / "README.md").exists(), "has_report": (ch / "report.md").exists(), "has_visual_html": (ch / "report_visual.html").exists()})
        print(json.dumps({"base_dir": str(base), "total_runs": len(runs), "runs": runs}, ensure_ascii=False, indent=2))
        return 0

    if args.matrix:
        rd = Path(args.run_dir).expanduser().resolve() if args.run_dir else None
        pack = args.domain or (read_json(run_state_dir(rd) / "run_manifest.json", {}).get("domain_pack") if rd else "universal") or "universal"
        eff = load_effective_source_matrix(domain_pack=pack, run_dir=rd)
        weights = resolve_factor_weights(eff, args.intent)
        rows = sorted(
            ({"domain": d, "name": p.get("name", d), "origin": p.get("origin"), "archetype": p.get("archetype"), "lang": p.get("lang"), "composite_100": compute_platform_index(p, weights, intent=args.intent)[0]} for d, p in eff["platforms"].items() if isinstance(p, dict)),
            key=lambda r: (-r["composite_100"], r["domain"]),
        )[: args.limit]
        print(json.dumps({"domain_pack": eff["active_domain_pack"], "intent": args.intent, "platforms": rows}, ensure_ascii=False, indent=2))
        return 0

    if not args.run_dir:
        raise SystemExit("ERROR: Provide --run-dir, --list-runs <DIR>, or --matrix.")
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    matrix = read_json(state / "query_matrix.json", {"queries": []}) or {"queries": []}
    hops, raw_items, scored, cards = (read_jsonl(state / f) for f in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "evidence_cards.jsonl"))
    grades = {"S": 0, "A": 0, "B": 0, "DROP": 0}
    families: set[str] = set()
    sa_ft = sa_tot = 0
    for c in cards:
        g = c.get("grade", "DROP")
        grades[g] = grades.get(g, 0) + 1
        if g != "DROP":
            families.add(c.get("source_family") or c.get("domain", ""))
        if g in {"S", "A"}:
            sa_tot += 1
            sa_ft += bool(c.get("fulltext_read"))
    ft_cnt = len(list((state / "fulltexts").glob("*.md"))) if (state / "fulltexts").exists() else 0
    disc_cnt = len((read_json(state / "discovered_sources.json", {"sources": []}) or {}).get("sources") or [])
    pack = manifest.get("domain_pack") or "universal"
    if pack == "universal" and disc_cnt < 4 and not matrix.get("queries"):
        nxt = "Run `curator.py plan --run-dir <R>`, search domain authorities, then `curator.py plan --run-dir <R> --sources ...`."
    elif not matrix.get("queries"):
        nxt = "Run `curator.py plan --run-dir <R> --register`."
    elif not raw_items:
        nxt = "Run `curator.py harvest` + `curator.py ingest`."
    elif manifest.get("current_stage") != "stage_2_breadth_passed" and not ft_cnt:
        nxt = "Run `curator.py check --stage breadth --run-dir <R>`."
    elif not ft_cnt:
        nxt = "Run `curator.py fetch --run-dir <R>`."
    elif not cards:
        nxt = "Run `curator.py grade --run-dir <R> --size 6`."
    else:
        nxt = "Run `curator.py check --stage coverage --run-dir <R>`."
    print(json.dumps({
        "run_id": manifest["run_id"], "topic": manifest["topic"], "mode": manifest["mode"], "domain_pack": pack,
        "workspace_dir": str(state), "anchor_date": manifest["anchor_date"], "current_stage": manifest["current_stage"],
        "discovered_sources": disc_cnt, "queries_planned": len(matrix.get("queries", [])), "hops": len(hops),
        "raw_items": len(raw_items), "scored_candidates": len(scored), "fulltexts": ft_cnt, "evidence_cards": len(cards),
        "grades": grades, "valid_independent_families": len(families), "sa_fulltext_ratio": round(sa_ft / sa_tot, 2) if sa_tot else 0.0,
        "next_suggested_step": nxt,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    old_dir, new_dir = Path(args.old).expanduser().resolve(), Path(args.new).expanduser().resolve()
    old_man, new_man = _load_manifest(old_dir), _load_manifest(new_dir)
    _pool = lambda rd: [c for c in read_jsonl(run_state_dir(rd) / "evidence_cards.jsonl") if c.get("grade") != "DROP"] or [s for s in read_jsonl(run_state_dir(rd) / "scored_candidates.jsonl") if s.get("selected_for_fetch")]
    old_items, new_items = _pool(old_dir), _pool(new_dir)
    old_map, new_map = {r["source_id"]: r for r in old_items if r.get("source_id")}, {r["source_id"]: r for r in new_items if r.get("source_id")}
    _sc = lambda r: float(r.get("total_score", r.get("rule_score", 0)))
    added = sorted(({"source_id": sid, "domain": r.get("domain", ""), "title": r.get("title", ""), "score": _sc(r), "published_at": r.get("published_at", ""), "raw_url": r.get("raw_url", "")} for sid, r in new_map.items() if sid not in old_map), key=lambda x: (-x["score"], x["domain"]))
    persisting = sorted(({"source_id": sid, "domain": r.get("domain", ""), "title": r.get("title", ""), "score_delta": round(_sc(r) - _sc(old_map[sid]), 2)} for sid, r in new_map.items() if sid in old_map), key=lambda x: -abs(x["score_delta"]))
    faded = [{"source_id": sid, "domain": r.get("domain", ""), "title": r.get("title", ""), "old_score": _sc(r)} for sid, r in old_map.items() if sid not in new_map]
    if args.format == "md":
        lines = [f"# Intelligence Delta: `{old_man.get('anchor_date')}` -> `{new_man.get('anchor_date')}`", "", f"- New: **{len(added)}** | Persisting: **{len(persisting)}** | Faded: **{len(faded)}**", "", "## New High-Signal Entries", *([f"- ({a['score']:.1f}) [{a['title']}]({a['raw_url']}) — `{a['domain']}`" for a in added[:20]] or ["- *(none)*"])]
        out_txt = "\n".join(lines) + "\n"
    else:
        out_txt = json.dumps({"status": "ok", "summary": {"new_signals": len(added), "persisting_signals": len(persisting), "faded_signals": len(faded)}, "new_items": added, "persisting_items": persisting, "faded_items": faded}, ensure_ascii=False, indent=2) + "\n"
    emit_text_output(out_txt, args.out, {"status": "ok", "new_signals": len(added)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="curator.py", description="Deep Intel Curator — Unified Intelligence Curation CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init", help="Initialize a clean research run directory")
    pi.add_argument("--topic", required=True)
    pi.add_argument("--mode", choices=sorted(MODE_CONFIGS), default="deep-dive")
    pi.add_argument("--intent", choices=INTENTS, default="general")
    pi.add_argument("--domain", default="auto")
    pi.add_argument("--out-dir", default="runs")
    pi.add_argument("--name")
    pi.add_argument("--languages", default="zh,en")
    pi.add_argument("--anchor-date")
    pi.add_argument("--force", action="store_true")
    pi.set_defaults(func=cmd_init)

    pp = sub.add_parser("plan", help="Generate discovery/breadth queries or register sources & query matrix")
    pp.add_argument("--run-dir", required=True)
    pp.add_argument("--en-topic")
    pp.add_argument("--intent", choices=INTENTS)
    pp.add_argument("--sources", help="JSON file of discovered domain authorities")
    pp.add_argument("--sources-json", help="Inline JSON of discovered domain authorities")
    pp.add_argument("--queries", help="JSON file of query matrix")
    pp.add_argument("--queries-json", help="Inline JSON of query matrix")
    pp.add_argument("--register", action="store_true", help="Auto-register generated breadth queries")
    pp.add_argument("--allow-partial", action="store_true")
    pp.add_argument("--out")
    pp.set_defaults(func=cmd_plan)

    ph = sub.add_parser("harvest", help="Run Channel A concurrent bilingual collectors")
    ph.add_argument("--query", required=True)
    ph.add_argument("--zh-query")
    ph.add_argument("--channels", default="default", help="default, all, or comma list of: " + ",".join(sorted(COLLECTORS)))
    ph.add_argument("--intent", choices=INTENTS)
    ph.add_argument("--domain", default="auto")
    ph.add_argument("--limit", type=int, default=10)
    ph.add_argument("--days", type=int)
    ph.add_argument("--no-rss-filter", action="store_true")
    ph.add_argument("--perspective", choices=PERSPECTIVES)
    ph.add_argument("--hop-type", choices=["seed", "expand", "verify", "contradict", "delta"], default="seed")
    ph.add_argument("--run-dir")
    ph.add_argument("--out")
    ph.set_defaults(func=cmd_harvest)

    pg = sub.add_parser("ingest", help="Ingest Channel B results (and optionally log hop with --query)")
    pg.add_argument("--run-dir", required=True)
    pg.add_argument("--file")
    pg.add_argument("--json")
    pg.add_argument("--channel", default="web")
    pg.add_argument("--perspective", choices=PERSPECTIVES, default="domain_analysis")
    pg.add_argument("--query", help="Optional query string to auto-record a retrieval hop")
    pg.add_argument("--hop-type", choices=["seed", "expand", "verify", "contradict", "delta"], default="seed")
    pg.add_argument("--hits-count", type=int)
    pg.add_argument("--summary", default="")
    pg.set_defaults(func=cmd_ingest)

    ps = sub.add_parser("score", help="Run 7-factor scoring, dedup, RRF & Top-K selection")
    ps.add_argument("--run-dir", required=True)
    ps.add_argument("--intent", choices=INTENTS)
    ps.add_argument("--domain")
    ps.add_argument("--half-life", type=float)
    ps.add_argument("--dedup-threshold", type=float, default=0.72)
    ps.add_argument("--top-k", type=int)
    ps.set_defaults(func=cmd_score)

    pf = sub.add_parser("fetch", help="Extract fulltext Markdown (run Top-K or URL) or discover links/sitemap")
    pf.add_argument("--run-dir")
    pf.add_argument("--url")
    pf.add_argument("--links", help="Extract canonical links from webpage or sitemap.xml")
    pf.add_argument("--out")
    pf.add_argument("--top", type=int)
    pf.add_argument("--workers", type=int, default=6)
    pf.add_argument("--per-domain-concurrency", type=int, default=2)
    pf.add_argument("--domain-delay", type=float, default=0.1)
    pf.add_argument("--timeout", type=int, default=15)
    pf.add_argument("--max-chars", type=int, default=MAX_CONTENT_CHARS)
    pf.add_argument("--no-jina", action="store_true")
    pf.add_argument("--use-scrapling", action="store_true")
    pf.add_argument("--use-crawl4ai", action="store_true")
    pf.add_argument("--respect-robots", action="store_true")
    pf.add_argument("--cache-html", action="store_true")
    pf.add_argument("--replay-cache", action="store_true")
    pf.add_argument("--force", action="store_true")
    pf.add_argument("--same-domain", action="store_true")
    pf.add_argument("--sitemap", action="store_true")
    pf.add_argument("--allow", default="")
    pf.add_argument("--deny", default="")
    pf.add_argument("--limit", type=int, default=80)
    pf.set_defaults(func=cmd_fetch)

    pgr = sub.add_parser("grade", help="Pull next archetype-balanced batch OR record graded Evidence Cards")
    pgr.add_argument("--run-dir", required=True)
    pgr.add_argument("--file")
    pgr.add_argument("--json")
    pgr.add_argument("--record", action="store_true", help="Read Evidence Cards JSON from stdin")
    pgr.add_argument("--size", type=int, default=6)
    pgr.add_argument("--include-preview", action="store_true")
    pgr.set_defaults(func=cmd_grade)

    pc = sub.add_parser("check", help="Run hard verification gate (breadth | coverage | report)")
    pc.add_argument("--run-dir", required=True)
    pc.add_argument("--stage", choices=["breadth", "coverage", "report"], required=True)
    pc.add_argument("--report")
    pc.add_argument("--allow-override-after-max", action="store_true")
    pc.set_defaults(func=cmd_check)

    pr = sub.add_parser("render", help="Render bilingual HTML report, export AI handoff & auto-finalize")
    pr.add_argument("--run-dir", required=True)
    pr.add_argument("--report")
    pr.add_argument("--report-en")
    pr.add_argument("--report-zh")
    pr.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    pr.add_argument("--out")
    pr.add_argument("--title")
    pr.add_argument("--theme", choices=["system", "light", "dark"], default="system")
    pr.add_argument("--style", choices=list(STYLE_PRESETS), default="paper")
    pr.add_argument("--ai-format", choices=["md", "json"], default="md")
    pr.add_argument("--no-handoff", action="store_true")
    pr.add_argument("--no-finalize", action="store_true")
    pr.add_argument("--keep-tmp", action="store_true")
    pr.set_defaults(func=cmd_render)

    pfin = sub.add_parser("finalize", help="Archive internals into _workspace/, clean temp files & refresh README.md")
    pfin.add_argument("--run-dir", required=True)
    pfin.add_argument("--keep-tmp", action="store_true")
    pfin.set_defaults(func=cmd_finalize)

    pst = sub.add_parser("status", help="Show run status, list runs, or inspect 7-factor platform matrix")
    pst.add_argument("--run-dir")
    pst.add_argument("--list-runs", help="List all research runs inside directory")
    pst.add_argument("--matrix", action="store_true")
    pst.add_argument("--intent", choices=INTENTS, default="general")
    pst.add_argument("--domain")
    pst.add_argument("--limit", type=int, default=15)
    pst.set_defaults(func=cmd_status)

    pdf = sub.add_parser("diff", help="Compare two research runs")
    pdf.add_argument("--old", required=True)
    pdf.add_argument("--new", required=True)
    pdf.add_argument("--format", choices=["json", "md"], default="json")
    pdf.add_argument("--out")
    pdf.set_defaults(func=cmd_diff)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
