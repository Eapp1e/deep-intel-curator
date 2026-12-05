#!/usr/bin/env python3
"""Universal Dynamic Source Discovery, Domain Pack Matrix & OPML Registry CLI."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from _common import (
    ARCHETYPES,
    INTENTS,
    RESOURCES_DIR,
    detect_domain_pack,
    emit_text_output,
    ensure_utf8_stdio,
    extract_domain,
    list_domain_packs,
    load_effective_source_matrix,
    load_profile,
    load_yaml,
    now_utc_iso,
    parse_date_utc,
    read_json,
    read_jsonl,
    run_state_dir,
    save_yaml,
)
from harvester import HEADERS as HARVESTER_HEADERS, _parse_feed_xml
from scorer import compute_platform_index, resolve_factor_weights

ensure_utf8_stdio()

DEFAULT_REGISTRY = RESOURCES_DIR / "sources_registry.yaml"
DEFAULT_TIERS = RESOURCES_DIR / "domain_tiers.yaml"


def _load_registry(path: Path) -> dict[str, Any]:
    data = load_yaml(path, {"version": "1.0", "sources": []}) or {"version": "1.0", "sources": []}
    if not data.get("sources"):
        data["sources"] = []
    return data


def _resolve_pack_and_dir(*, topic: str = "", domain_arg: str = "auto", run_dir_arg: str | None = None) -> tuple[str, Path | None]:
    run_dir = Path(run_dir_arg).expanduser().resolve() if run_dir_arg else None
    if domain_arg and domain_arg != "auto":
        return detect_domain_pack(topic, domain_arg), run_dir
    if run_dir is not None:
        man = read_json(run_state_dir(run_dir) / "run_manifest.json", {}) or {}
        if man.get("domain_pack"):
            return str(man["domain_pack"]), run_dir
        topic = topic or str(man.get("topic") or "")
    return detect_domain_pack(topic, "auto"), run_dir


def cmd_profile(args: argparse.Namespace) -> int:
    prof = load_profile(Path(args.profile)) if args.profile else load_profile()
    integ = prof.get("integrations") or {}
    env_checks = {
        **{k: bool(os.environ.get(k, "").strip()) for k in ("SEARXNG_URL", "TAVILY_API_KEY", "EXA_API_KEY", "BRAVE_API_KEY")},
        "GITHUB_TOKEN": bool((os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()),
        "RSSHUB_BASE_URL": bool(os.environ.get("RSSHUB_BASE_URL", "").strip() or str(integ.get("rsshub_base_url") or "").strip()),
    }
    print(json.dumps({
        "default_mode": prof.get("default_mode", "deep-dive"), "default_domain": prof.get("default_domain", "auto"),
        "default_languages": prof.get("default_languages", ["zh", "en"]), "report_language": prof.get("report_language", "zh-CN"),
        "blocked_domains_count": len(prof.get("blocked_domains") or []), "integrations_configured": env_checks,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_packs(args: argparse.Namespace) -> int:
    out = [{"pack_id": pid, "name": p.get("name", pid), "description": p.get("description", ""), "platforms_count": len(p.get("platforms") or {})} for pid, p in list_domain_packs().items()]
    print(json.dumps({"universal_default": True, "optional_packs": out}, ensure_ascii=False, indent=2))
    return 0


def cmd_health_check(args: argparse.Namespace) -> int:
    sources = [s for s in _load_registry(Path(args.registry))["sources"] if s.get("feed_url")]
    if args.category:
        sources = [s for s in sources if args.category.lower() in str(s.get("category", "")).lower()]
    now, stale_days = datetime.now(timezone.utc), int(args.stale_days)

    def _probe(src: dict[str, Any]) -> dict[str, Any]:
        t0, fu = time.time(), str(src.get("feed_url", "")).strip()
        try:
            r = requests.get(fu, headers=HARVESTER_HEADERS, timeout=args.timeout)
            ms = int((time.time() - t0) * 1000)
            if r.status_code >= 400:
                return {"name": src.get("name"), "feed_url": fu, "status": "broken", "http": r.status_code, "items": 0, "latest": "", "latency_ms": ms, "error": f"HTTP {r.status_code}"}
            r.encoding = r.apparent_encoding or "utf-8"
            items = _parse_feed_xml(r.text, src.get("name", ""), src.get("lang", "en"))
            if not items:
                return {"name": src.get("name"), "feed_url": fu, "status": "empty", "http": r.status_code, "items": 0, "latest": "", "latency_ms": ms, "error": "Parsed 0 entries"}
            latest = max((it.get("published_at") or "" for it in items), default="")
            st = "stale" if (latest and stale_days > 0 and (dt := parse_date_utc(latest)) and (now - dt).days > stale_days) else "alive"
            return {"name": src.get("name"), "feed_url": fu, "status": st, "http": r.status_code, "items": len(items), "latest": latest, "latency_ms": ms, "error": ""}
        except Exception as exc:
            return {"name": src.get("name"), "feed_url": fu, "status": "broken", "http": 0, "items": 0, "latest": "", "latency_ms": int((time.time() - t0) * 1000), "error": str(exc)[:100]}

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, max(1, len(sources)))) as pool:
        results = list(pool.map(_probe, sources))
    broken = [r for r in results if r["status"] in {"broken", "empty"}]
    print(json.dumps({"status": "ok" if not broken else "degraded", "total_checked": len(results), "alive": sum(r["status"] == "alive" for r in results), "stale": sum(r["status"] == "stale" for r in results), "broken_or_empty": len(broken), "broken_details": broken, "results": results}, ensure_ascii=False, indent=2))
    return 0 if not broken else 1


def cmd_list(args: argparse.Namespace) -> int:
    out = [
        s for s in _load_registry(Path(args.registry))["sources"]
        if (not args.category or args.category.lower() in str(s.get("category", "")).lower())
        and (not args.lang or args.lang.lower() == str(s.get("lang", "")).lower())
        and (not args.tier or args.tier.upper() == str(s.get("tier", "")).upper())
        and (not args.keyword or args.keyword.lower() in f"{s.get('name', '')} {s.get('url', '')} {' '.join(s.get('tags') or [])}".lower())
    ]
    print(json.dumps({"total": len(out), "sources": out}, ensure_ascii=False, indent=2))
    return 0


def cmd_nominate(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    cards = read_jsonl(state / "evidence_cards.jsonl")
    fetch_meta = read_json(state / "fetch_manifest.json", {}) or {}
    reg, tiers = _load_registry(Path(args.registry)), load_yaml(Path(args.domain_tiers), {}) or {}

    feeds_by_dom = {}
    if isinstance(fetch_meta, dict):
        for e in fetch_meta.values():
            if isinstance(e, dict) and (fd := str(e.get("domain") or "").lower()) and (fl := e.get("discovered_feeds") or []) and fd not in feeds_by_dom:
                feeds_by_dom[fd] = str(fl[0])

    existing_doms = {extract_domain(s.get("url") or s.get("feed_url") or "") for s in reg["sources"]}
    existing_bl = {str(d).lower() for d in (tiers.get("blacklist") or [])}
    protected = {str(d).lower() for d in ((tiers.get("tier_s") or []) + (tiers.get("tier_a") or []))}

    by_dom: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in cards:
        if dom := (c.get("domain") or extract_domain(c.get("raw_url", ""))):
            by_dom[dom].append(c)

    promote, blacklist = [], []
    for dom, dcards in by_dom.items():
        avg_sc = round(sum(float(c.get("total_score", 0)) for c in dcards) / len(dcards), 2)
        has_s = any(c.get("grade") == "S" for c in dcards)
        ft_drops = sum(1 for c in dcards if c.get("grade") == "DROP" and c.get("fulltext_read"))
        if dom not in existing_doms and (has_s or (len(dcards) >= 2 and avg_sc >= 78.0)):
            best = max(dcards, key=lambda x: float(x.get("total_score", 0)))
            promote.append({"domain": dom, "sample_url": best.get("raw_url", ""), "sample_title": best.get("title", ""), "discovered_feed_url": feeds_by_dom.get(dom, ""), "suggested_tier": "S" if has_s else "A", "avg_score": avg_sc, "appearances": len(dcards), "source_role": best.get("source_role", "secondary")})
        elif dom not in existing_bl and dom not in protected and all(c.get("grade") == "DROP" for c in dcards) and ft_drops >= 2 and avg_sc < 45.0:
            blacklist.append({"domain": dom, "avg_score": avg_sc, "appearances": len(dcards), "verified_fulltext_drops": ft_drops, "reasons": list({c.get("drop_reason", "") for c in dcards if c.get("drop_reason")})})

    promote.sort(key=lambda x: (-x["avg_score"], -x["appearances"]))
    print(json.dumps({"status": "ok", "run_dir": str(run_dir), "promote_candidates": promote, "blacklist_candidates": blacklist}, ensure_ascii=False, indent=2))
    return 0


def cmd_promote(args: argparse.Namespace) -> int:
    reg_path = Path(args.registry)
    reg = _load_registry(reg_path)
    dom = extract_domain(args.url or args.feed_url or "")
    if not dom:
        raise SystemExit("ERROR: Valid --url or --feed-url is required.")
    for ex in reg["sources"]:
        if extract_domain(ex.get("url") or ex.get("feed_url") or "") == dom:
            if args.feed_url and not ex.get("feed_url"):
                ex["feed_url"] = args.feed_url
                save_yaml(reg_path, reg)
                print(json.dumps({"status": "updated_feed_url", "domain": dom}, ensure_ascii=False))
                return 0
            print(json.dumps({"status": "already_exists", "domain": dom, "name": ex.get("name")}, ensure_ascii=False))
            return 0
    entry = {"name": args.name, "url": args.url or args.feed_url, "feed_url": args.feed_url or "", "category": args.category, "lang": args.lang.lower(), "tier": args.tier.upper(), "tags": [t.strip() for t in args.tags.split(",") if t.strip()], "added_utc": now_utc_iso()}
    reg["sources"].append(entry)
    save_yaml(reg_path, reg)
    print(json.dumps({"status": "promoted", "domain": dom, "entry": entry}, ensure_ascii=False, indent=2))
    return 0


def cmd_block(args: argparse.Namespace) -> int:
    tiers_path = Path(args.domain_tiers)
    tiers = load_yaml(tiers_path, {}) or {}
    dom = extract_domain(args.domain) or args.domain.strip().lower()
    bl = [str(d).strip().lower() for d in (tiers.get("blacklist") or [])]
    if dom not in bl:
        tiers["blacklist"] = sorted({*bl, dom})
        save_yaml(tiers_path, tiers)
        print(json.dumps({"status": "blocked", "domain": dom, "blacklist_count": len(tiers["blacklist"])}))
    else:
        print(json.dumps({"status": "already_blocked", "domain": dom}))
    return 0


def cmd_export_opml(args: argparse.Namespace) -> int:
    sources = [s for s in _load_registry(Path(args.registry))["sources"] if s.get("feed_url") and (not args.category or args.category.lower() in str(s.get("category", "")).lower())]
    opml = ET.Element("opml", {"version": "2.0"})
    head = ET.SubElement(opml, "head")
    ET.SubElement(head, "title").text = args.title
    ET.SubElement(head, "dateCreated").text = now_utc_iso()
    body = ET.SubElement(opml, "body")
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in sources:
        by_cat[str(s.get("category") or "general")].append(s)
    for cat, items in sorted(by_cat.items()):
        folder = ET.SubElement(body, "outline", {"text": cat, "title": cat})
        for s in items:
            ET.SubElement(folder, "outline", {"type": "rss", "text": str(s.get("name", "")), "title": str(s.get("name", "")), "xmlUrl": str(s.get("feed_url", "")), "htmlUrl": str(s.get("url", ""))})
    ET.indent(opml, space="  ")
    out_p = Path(args.out).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(opml, encoding="unicode") + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "exported_feeds": len(sources), "path": str(out_p)}, ensure_ascii=False))
    return 0


def cmd_import_opml(args: argparse.Namespace) -> int:
    reg_path = Path(args.registry)
    reg = _load_registry(reg_path)
    existing = {str(s.get("feed_url", "")).strip().lower() for s in reg["sources"] if s.get("feed_url")}
    added = skipped = 0

    def _walk(node: ET.Element, cat: str = "imported") -> None:
        nonlocal added, skipped
        for ch in node.findall("outline"):
            xu, name = (ch.attrib.get("xmlUrl") or "").strip(), (ch.attrib.get("title") or ch.attrib.get("text") or "").strip()
            if xu:
                if xu.lower() in existing:
                    skipped += 1
                else:
                    existing.add(xu.lower())
                    reg["sources"].append({"name": name or extract_domain(xu), "url": (ch.attrib.get("htmlUrl") or xu).strip(), "feed_url": xu, "category": cat, "lang": args.default_lang, "tier": args.default_tier.upper(), "tags": [cat, "opml-imported"], "added_utc": now_utc_iso()})
                    added += 1
            else:
                _walk(ch, name or cat)

    if (body := ET.fromstring(Path(args.file).expanduser().resolve().read_text(encoding="utf-8")).find("body")) is not None:
        _walk(body)
    if added:
        save_yaml(reg_path, reg)
    print(json.dumps({"status": "ok", "added": added, "skipped_duplicates": skipped, "total": len(reg["sources"])}))
    return 0


def cmd_matrix(args: argparse.Namespace) -> int:
    pack, run_dir = _resolve_pack_and_dir(domain_arg=args.domain, run_dir_arg=args.run_dir)
    eff = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    weights = resolve_factor_weights(eff, args.intent)
    rows = []
    for dom, prof in eff["platforms"].items():
        if not isinstance(prof, dict):
            continue
        arch, lang = str(prof.get("archetype") or ""), str(prof.get("lang") or "")
        if (args.archetype and arch != args.archetype) or (args.lang and lang not in {args.lang, "both"}):
            continue
        c100, pts20, factors = compute_platform_index(prof, weights, intent=args.intent)
        rows.append({"domain": dom, "name": prof.get("name", dom), "origin": prof.get("origin", "universal_base"), "archetype": arch, "lang": lang, "access": prof.get("access", "site_search"), "composite_100": c100, "rule_source_pts_20": pts20, "factors": factors})
    rows.sort(key=lambda r: (-r["composite_100"], r["domain"]))
    rows = rows[: args.limit] if args.limit else rows
    print(json.dumps({"domain_pack": eff["active_domain_pack"], "intent": args.intent, "weights": {k: round(v, 3) for k, v in weights.items()}, "total_platforms": len(rows), "platforms": rows}, ensure_ascii=False, indent=2))
    return 0


def cmd_discover_plan(args: argparse.Namespace) -> int:
    pack, _ = _resolve_pack_and_dir(topic=f"{args.topic} {args.en_topic or ''}", domain_arg=args.domain, run_dir_arg=args.run_dir)
    tzh, ten = args.topic.strip(), (args.en_topic or args.topic).strip()
    specs = [
        ("D1_primary_authoritative", "primary_authoritative", f"{tzh} 权威机构 官方标准 行业协会 顶级期刊 官网 推荐", f"{ten} authoritative organizations official standards top journals guidelines", "Find first-hand regulators, standards bodies, flagship associations, and peer-reviewed journals."),
        ("D2_structured_data_artifacts", "structured_data_artifacts", f"{tzh} 公开数据库 行业数据 权威评测 排行榜 统计平台", f"{ten} public database benchmark registry dataset official statistics", "Find empirical databases, benchmarks, registries, filings, or open artifact hubs."),
        ("D3_deep_editorial", "deep_editorial", f"{tzh} 权威垂直媒体 专业杂志 深度研报 优质公众号 博客推荐", f"{ten} best trade publications independent newsletters expert blogs research reports", "Find respected vertical journalism, domain newsletters, and independent analyst blogs."),
        ("D4_community_practitioner", "community_practitioner", f"{tzh} 专业论坛 活跃社区 从业者交流 真实口碑 避坑网站 推荐", f"{ten} best practitioner forum subreddit active community candid reviews", "Find where real practitioners debate pitfalls and share hands-on experience."),
    ]
    payload = {
        "stage": "stage_1a_dynamic_source_discovery", "topic": tzh, "en_topic": ten, "detected_domain_pack": pack,
        "mandatory_before_breadth_plan": (pack == "universal"),
        "instructions": "Execute these meta-discovery queries via search_web, evaluate discovered authorities across the 7 universal factors, and register them with `ledger.py register-sources --run-dir <RUN_DIR>`.",
        "discovery_queries": [{"step": s, "archetype": a, "lang": "both", "zh_query": zq, "en_query": eq, "goal": g} for s, a, zq, eq, g in specs],
    }
    emit_text_output(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", args.out, {"status": "ok", "detected_domain_pack": pack})
    return 0


def _site_or_expr(domains: list[str], limit: int = 4) -> str:
    picked = [f"site:{d}" for d in domains[:limit] if d]
    return "" if not picked else (f"({' OR '.join(picked)})" if len(picked) > 1 else picked[0])


def cmd_breadth_plan(args: argparse.Namespace) -> int:
    pack, run_dir = _resolve_pack_and_dir(topic=f"{args.topic} {args.en_topic or ''}", domain_arg=args.domain, run_dir_arg=args.run_dir)
    eff = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    bundles = eff.get("intent_bundles") or {}
    intent = args.intent if args.intent in bundles else "general"
    weights, platforms, discovered = resolve_factor_weights(eff, intent), eff["platforms"], eff["discovered_platforms"]

    def _top(arch: str, lang_pref: str | None = None, limit: int = 4) -> list[str]:
        rows = [
            (1 if d in discovered else 0, compute_platform_index(p, weights, intent=intent)[0], d)
            for d, p in platforms.items()
            if isinstance(p, dict) and p.get("archetype") == arch and (not lang_pref or str(p.get("lang") or "en").lower() in {lang_pref, "both"})
        ]
        rows.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return [d for _, _, d in rows[:limit]]

    tzh, ten = args.topic.strip(), (args.en_topic or args.topic).strip()
    ch_a_list = (bundles.get(intent) or {}).get("channel_a") or (["rss"] if pack == "universal" else ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"])
    ch_a = ",".join(ch_a_list)
    _pref = lambda doms, body: f"{expr} {body}".strip() if (expr := _site_or_expr(doms, 4)) else body

    prim_en, prim_zh, data_en = _top("primary_authoritative", "en", 3), _top("primary_authoritative", "zh", 3), _top("structured_data_artifacts", "en", 3)
    edit_en, edit_zh = _top("deep_editorial", "en", 3), _top("deep_editorial", "zh", 4)
    comm_en, comm_zh = _top("community_practitioner", "en", 3), _top("community_practitioner", "zh", 4)
    specs = [
        ("B1_primary_en", "primary_authoritative", "primary_official", "en", ch_a, prim_en, _pref(prim_en, f"{ten} official guidelines report standards research"), "Sweep first-hand authoritative institutions, standards, papers, and official releases."),
        ("B2_artifacts_en", "structured_data_artifacts", "primary_official", "en", ch_a if pack != "universal" else "web", data_en, _pref(data_en, f"{ten} dataset benchmark specifications open data"), "Sweep structured datasets, benchmarks, registries, or open artifacts."),
        ("B3_primary_zh", "primary_authoritative", "primary_official", "zh", "web", prim_zh, _pref(prim_zh, f"{tzh} 官方标准 白皮书 报告 权威发布"), "Capture Chinese primary official announcements, policies, standards, and research."),
        ("B4_editorial_en", "deep_editorial", "domain_analysis", "en", "rss,web", edit_en, _pref(edit_en, f"{ten} deep dive analysis trade-offs comparison"), "Sweep authoritative vertical publications, independent blogs, and investigative reporting."),
        ("B5_editorial_zh", "deep_editorial", "domain_analysis", "zh", "web,rss", edit_zh, _pref(edit_zh, f"{tzh} 深度分析 行业研报 对比 拆解"), "Sweep Chinese authoritative vertical media and long-form expert analyses."),
        ("B6_community_en", "community_practitioner", "community_feedback", "en", "hackernews,web" if pack != "universal" else "web", comm_en, _pref(comm_en, f"{ten} experience review recommendation"), "Sweep high-discussion global practitioner forums and real user communities."),
        ("B7_community_zh", "community_practitioner", "community_feedback", "zh", "v2ex,juejin,web" if pack != "universal" else "web", comm_zh, _pref(comm_zh, f"{tzh} 真实体验 实测 推荐 口碑"), "Sweep high-volume Chinese domain communities and practitioner hubs."),
        ("B8_benchmarks", "structured_data_artifacts", "data_benchmarks", "en", "web", data_en, f"{ten} quantitative data benchmark cost comparison evaluation", "Collect empirical metrics, quantitative comparisons, and verifiable numbers."),
        ("B9_counter_en", "community_practitioner", "counterevidence", "en", "web", comm_en, _pref(comm_en, f"{ten} limitations failures pitfalls criticism risks"), "Actively search failure cases, controversies, and critical perspectives."),
        ("B10_counter_zh", "community_practitioner", "counterevidence", "zh", "web", comm_zh, _pref(comm_zh, f"{tzh} 缺点 避坑 踩坑 争议 风险"), "Capture candid Chinese practitioner pitfalls, hidden costs, and criticisms."),
    ]
    queries = [{"sop_step": s, "archetype": a, "perspective": p, "lang": lg, "channel": ch, "target_platforms": tp, "query": q, "rationale": r} for s, a, p, lg, ch, tp, q, r in specs]
    payload = {
        "domain_pack": eff["active_domain_pack"], "discovered_sources_used": sorted(discovered), "intent": intent,
        "factor_weights": {k: round(v, 3) for k, v in weights.items()}, "top_platforms_by_archetype": {a: _top(a, limit=5) for a in ARCHETYPES},
        "recommended_channel_a": ch_a_list, "queries": queries,
    }
    emit_text_output(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", args.out, {"status": "ok", "domain_pack": eff["active_domain_pack"], "discovered_sources_used": len(discovered), "intent": intent, "query_count": len(queries)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="registry_cli.py", description="Universal dynamic source discovery, breadth planner & OPML registry CLI")
    p.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    p.add_argument("--domain-tiers", default=str(DEFAULT_TIERS))
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("packs", help="List available domain packs").set_defaults(func=cmd_packs)
    ppr = sub.add_parser("profile", help="Inspect effective profile.yaml preferences")
    ppr.add_argument("--profile")
    ppr.set_defaults(func=cmd_profile)

    for name, fn, help_s, extra in (
        ("discover-plan", cmd_discover_plan, "Stage 1a: Generate source discovery queries", False),
        ("breadth-plan", cmd_breadth_plan, "Stage 1b: Generate bilingual query matrix", True),
    ):
        sp = sub.add_parser(name, help=help_s)
        sp.add_argument("--topic", required=True)
        sp.add_argument("--en-topic")
        if extra:
            sp.add_argument("--intent", default="general", choices=INTENTS)
        sp.add_argument("--domain", default="auto")
        sp.add_argument("--run-dir")
        sp.add_argument("--out")
        sp.set_defaults(func=fn)

    pm = sub.add_parser("matrix", help="Inspect 7-factor intent-weighted platform rankings")
    pm.add_argument("--intent", default="general", choices=INTENTS)
    pm.add_argument("--domain", default="universal")
    pm.add_argument("--run-dir")
    pm.add_argument("--archetype", choices=ARCHETYPES)
    pm.add_argument("--lang", choices=["zh", "en", "both"])
    pm.add_argument("--limit", type=int)
    pm.set_defaults(func=cmd_matrix)

    phc = sub.add_parser("health-check", help="Live-probe RSS/Atom feeds")
    phc.add_argument("--category")
    phc.add_argument("--timeout", type=int, default=10)
    phc.add_argument("--stale-days", type=int, default=365)
    phc.set_defaults(func=cmd_health_check)

    pl = sub.add_parser("list", help="List registered sources")
    for fl in ("--category", "--lang", "--tier", "--keyword"):
        pl.add_argument(fl)
    pl.set_defaults(func=cmd_list)

    pn = sub.add_parser("nominate", help="Nominate high-scoring new sources from a run")
    pn.add_argument("--run-dir", required=True)
    pn.set_defaults(func=cmd_nominate)

    pp = sub.add_parser("promote", help="Promote a vetted source into sources_registry.yaml")
    pp.add_argument("--name", required=True)
    pp.add_argument("--url", required=True)
    pp.add_argument("--feed-url", default="")
    pp.add_argument("--category", default="general")
    pp.add_argument("--lang", default="en")
    pp.add_argument("--tier", default="A", choices=["S", "A", "B", "C"])
    pp.add_argument("--tags", default="")
    pp.set_defaults(func=cmd_promote)

    pb = sub.add_parser("block", help="Add a noisy domain to blacklist")
    pb.add_argument("--domain", required=True)
    pb.set_defaults(func=cmd_block)

    pe = sub.add_parser("export-opml", help="Export feeds to OPML 2.0")
    pe.add_argument("--out", required=True)
    pe.add_argument("--category")
    pe.add_argument("--title", default="deep-intel-curator Curated Sources")
    pe.set_defaults(func=cmd_export_opml)

    pi = sub.add_parser("import-opml", help="Import feeds from an OPML file")
    pi.add_argument("--file", required=True)
    pi.add_argument("--default-lang", default="en")
    pi.add_argument("--default-tier", default="A")
    pi.set_defaults(func=cmd_import_opml)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
