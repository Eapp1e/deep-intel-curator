#!/usr/bin/env python3
"""Universal Dynamic Source Discovery, Domain Pack Matrix & OPML Registry CLI.

CLI subcommands:
  packs          List available optional hot-domain accelerator packs (resources/domain_packs/)
  discover-plan  Stage 1a: generate domain-agnostic meta-queries to discover authoritative sources for ANY field
  breadth-plan   Stage 1b: generate a Breadth-First 5-perspective x 4-archetype query matrix
                 dynamically driven by <RUN_DIR>/discovered_sources.json + optional domain pack
  matrix         Audit 7-factor intent-weighted platform scores (universal, pack, or run-specific)
  list           List curated RSS/official sources in sources_registry.yaml
  nominate       Inspect a completed run to nominate high-scoring new sources & flag noisy domains
  promote        Add a vetted source into resources/sources_registry.yaml (deduped by domain)
  block          Add a content-farm / low-signal domain to resources/domain_tiers.yaml blacklist
  export-opml    Export RSS/Atom feeds to standard OPML 2.0 (importable into Folo / Inoreader)
  import-opml    Import RSS/Atom feeds from an OPML file (e.g. Folo / RSSHub export)
"""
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
    resolve_feed_url,
    save_yaml,
)
from harvester import HEADERS as HARVESTER_HEADERS, _parse_feed_xml
from scorer import compute_platform_index, resolve_factor_weights

ensure_utf8_stdio()

DEFAULT_REGISTRY = RESOURCES_DIR / "sources_registry.yaml"
DEFAULT_TIERS = RESOURCES_DIR / "domain_tiers.yaml"


def _load_registry(path: Path) -> dict[str, Any]:
    data = load_yaml(path, {"version": "1.0", "sources": []}) or {"version": "1.0", "sources": []}
    if "sources" not in data or data["sources"] is None:
        data["sources"] = []
    return data


def _resolve_pack_and_dir(
    *,
    topic: str = "",
    domain_arg: str = "auto",
    run_dir_arg: str | None = None,
) -> tuple[str, Path | None]:
    run_dir = Path(run_dir_arg).expanduser().resolve() if run_dir_arg else None
    if domain_arg and domain_arg != "auto":
        return detect_domain_pack(topic, domain_arg), run_dir
    if run_dir is not None:
        man = read_json(run_dir / "run_manifest.json", {}) or {}
        if man.get("domain_pack"):
            return str(man["domain_pack"]), run_dir
        if not topic and man.get("topic"):
            topic = str(man["topic"])
    return detect_domain_pack(topic, "auto"), run_dir


def cmd_profile(args: argparse.Namespace) -> int:
    """Inspect active profile.yaml preferences & L1 optional integration status (redacts secrets)."""
    prof = load_profile(Path(args.profile)) if args.profile else load_profile()
    integ = prof.get("integrations") or {}
    env_checks = {
        "SEARXNG_URL": bool(os.environ.get("SEARXNG_URL", "").strip()),
        "TAVILY_API_KEY": bool(os.environ.get("TAVILY_API_KEY", "").strip()),
        "EXA_API_KEY": bool(os.environ.get("EXA_API_KEY", "").strip()),
        "BRAVE_API_KEY": bool(os.environ.get("BRAVE_API_KEY", "").strip()),
        "GITHUB_TOKEN": bool((os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()),
        "RSSHUB_BASE_URL": bool(os.environ.get("RSSHUB_BASE_URL", "").strip() or str(integ.get("rsshub_base_url") or "").strip()),
    }
    print(json.dumps({
        "default_mode": prof.get("default_mode", "deep-dive"),
        "default_domain": prof.get("default_domain", "auto"),
        "default_languages": prof.get("default_languages", ["zh", "en"]),
        "report_language": prof.get("report_language", "zh-CN"),
        "blocked_domains_count": len(prof.get("blocked_domains") or []),
        "integrations_configured": env_checks,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_packs(args: argparse.Namespace) -> int:
    packs = list_domain_packs()
    out = [
        {
            "pack_id": pid,
            "name": pdata.get("name", pid),
            "description": pdata.get("description", ""),
            "platforms_count": len(pdata.get("platforms") or {}),
        }
        for pid, pdata in packs.items()
    ]
    print(json.dumps({"universal_default": True, "optional_packs": out}, ensure_ascii=False, indent=2))
    return 0


def cmd_health_check(args: argparse.Namespace) -> int:
    """Live-probe RSS/Atom feeds in sources_registry.yaml to detect broken or stale feeds."""
    reg = _load_registry(Path(args.registry))
    sources = [s for s in reg["sources"] if s.get("feed_url")]
    if args.category:
        cat_l = args.category.lower()
        sources = [s for s in sources if cat_l in str(s.get("category", "")).lower()]

    now = datetime.now(timezone.utc)
    stale_days = int(args.stale_days)

    def _probe(src: dict[str, Any]) -> dict[str, Any]:
        t0 = time.time()
        f_url = str(src.get("feed_url", "")).strip()
        try:
            r = requests.get(f_url, headers=HARVESTER_HEADERS, timeout=args.timeout)
            ms = int((time.time() - t0) * 1000)
            if r.status_code >= 400:
                return {"name": src.get("name"), "feed_url": f_url, "status": "broken", "http": r.status_code, "items": 0, "latest": "", "latency_ms": ms, "error": f"HTTP {r.status_code}"}
            r.encoding = r.apparent_encoding or "utf-8"
            items = _parse_feed_xml(r.text, src.get("name", ""), src.get("lang", "en"))
            if not items:
                return {"name": src.get("name"), "feed_url": f_url, "status": "empty", "http": r.status_code, "items": 0, "latest": "", "latency_ms": ms, "error": "Parsed 0 entries"}
            latest = max((it.get("published_at") or "" for it in items), default="")
            status = "alive"
            if latest and stale_days > 0:
                dt = parse_date_utc(latest)
                if dt and (now - dt).days > stale_days:
                    status = "stale"
            return {"name": src.get("name"), "feed_url": f_url, "status": status, "http": r.status_code, "items": len(items), "latest": latest, "latency_ms": ms, "error": ""}
        except Exception as exc:
            ms = int((time.time() - t0) * 1000)
            return {"name": src.get("name"), "feed_url": f_url, "status": "broken", "http": 0, "items": 0, "latest": "", "latency_ms": ms, "error": str(exc)[:100]}

    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, max(1, len(sources)))) as pool:
        results = list(pool.map(_probe, sources))

    alive = sum(1 for r in results if r["status"] == "alive")
    stale = sum(1 for r in results if r["status"] == "stale")
    broken = [r for r in results if r["status"] in {"broken", "empty"}]
    print(json.dumps({
        "status": "ok" if not broken else "degraded",
        "total_checked": len(results),
        "alive": alive,
        "stale": stale,
        "broken_or_empty": len(broken),
        "broken_details": broken,
        "results": results,
    }, ensure_ascii=False, indent=2))
    return 0 if not broken else 1


def cmd_list(args: argparse.Namespace) -> int:
    reg = _load_registry(Path(args.registry))
    sources = reg["sources"]
    out = []
    for s in sources:
        if args.category and args.category.lower() not in str(s.get("category", "")).lower():
            continue
        if args.lang and args.lang.lower() != str(s.get("lang", "")).lower():
            continue
        if args.tier and args.tier.upper() != str(s.get("tier", "")).upper():
            continue
        if args.keyword:
            kw = args.keyword.lower()
            blob = f"{s.get('name', '')} {s.get('url', '')} {' '.join(s.get('tags') or [])}".lower()
            if kw not in blob:
                continue
        out.append(s)

    print(json.dumps({"total": len(out), "sources": out}, ensure_ascii=False, indent=2))
    return 0


def cmd_nominate(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    fetch_meta = read_json(run_dir / "fetch_manifest.json", {}) or {}
    reg = _load_registry(Path(args.registry))
    tiers = load_yaml(Path(args.domain_tiers), {}) or {}

    feeds_by_domain: dict[str, str] = {}
    if isinstance(fetch_meta, dict):
        for entry in fetch_meta.values():
            if not isinstance(entry, dict):
                continue
            fdom = str(entry.get("domain") or "").lower()
            flist = entry.get("discovered_feeds") or []
            if fdom and flist and fdom not in feeds_by_domain:
                feeds_by_domain[fdom] = str(flist[0])

    existing_domains = {
        extract_domain(s.get("url") or s.get("feed_url") or "")
        for s in reg["sources"]
    }
    existing_blacklist = {str(d).lower() for d in (tiers.get("blacklist") or [])}
    protected_tiers = {
        str(d).lower()
        for d in ((tiers.get("tier_s") or []) + (tiers.get("tier_a") or []))
    }

    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in cards:
        dom = c.get("domain") or extract_domain(c.get("raw_url", ""))
        if dom:
            by_domain[dom].append(c)

    promote_candidates: list[dict[str, Any]] = []
    blacklist_candidates: list[dict[str, Any]] = []

    for dom, dcards in by_domain.items():
        scores = [float(c.get("total_score", 0)) for c in dcards]
        avg_score = round(sum(scores) / len(scores), 2)
        has_s = any(c.get("grade") == "S" for c in dcards)
        all_dropped = all(c.get("grade") == "DROP" for c in dcards)
        verified_fulltext_drops = sum(1 for c in dcards if c.get("grade") == "DROP" and c.get("fulltext_read"))

        if dom not in existing_domains and (has_s or (len(dcards) >= 2 and avg_score >= 78.0)):
            best = max(dcards, key=lambda x: float(x.get("total_score", 0)))
            promote_candidates.append({
                "domain": dom,
                "sample_url": best.get("raw_url", ""),
                "sample_title": best.get("title", ""),
                "discovered_feed_url": feeds_by_domain.get(dom, ""),
                "suggested_tier": "S" if has_s else "A",
                "avg_score": avg_score,
                "appearances": len(dcards),
                "source_role": best.get("source_role", "secondary"),
            })
        elif (
            dom not in existing_blacklist
            and dom not in protected_tiers
            and all_dropped
            and verified_fulltext_drops >= 2
            and avg_score < 45.0
        ):
            blacklist_candidates.append({
                "domain": dom,
                "avg_score": avg_score,
                "appearances": len(dcards),
                "verified_fulltext_drops": verified_fulltext_drops,
                "reasons": list({c.get("drop_reason", "") for c in dcards if c.get("drop_reason")}),
            })

    promote_candidates.sort(key=lambda x: (-x["avg_score"], -x["appearances"]))
    print(json.dumps({
        "status": "ok",
        "run_dir": str(run_dir),
        "promote_candidates": promote_candidates,
        "blacklist_candidates": blacklist_candidates,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_promote(args: argparse.Namespace) -> int:
    reg_path = Path(args.registry)
    reg = _load_registry(reg_path)
    dom = extract_domain(args.url or args.feed_url or "")
    if not dom:
        raise SystemExit("ERROR: Valid --url or --feed-url is required.")

    for existing in reg["sources"]:
        ex_dom = extract_domain(existing.get("url") or existing.get("feed_url") or "")
        if ex_dom == dom:
            if args.feed_url and not existing.get("feed_url"):
                existing["feed_url"] = args.feed_url
                save_yaml(reg_path, reg)
                print(json.dumps({"status": "updated_feed_url", "domain": dom}, ensure_ascii=False))
                return 0
            print(json.dumps({"status": "already_exists", "domain": dom, "name": existing.get("name")}, ensure_ascii=False))
            return 0

    entry = {
        "name": args.name,
        "url": args.url or args.feed_url,
        "feed_url": args.feed_url or "",
        "category": args.category,
        "lang": args.lang.lower(),
        "tier": args.tier.upper(),
        "tags": [t.strip() for t in args.tags.split(",") if t.strip()],
        "added_utc": now_utc_iso(),
    }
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
        bl.append(dom)
        tiers["blacklist"] = sorted(set(bl))
        save_yaml(tiers_path, tiers)
        print(json.dumps({"status": "blocked", "domain": dom, "blacklist_count": len(tiers["blacklist"])}))
    else:
        print(json.dumps({"status": "already_blocked", "domain": dom}))
    return 0


def cmd_export_opml(args: argparse.Namespace) -> int:
    reg = _load_registry(Path(args.registry))
    sources = [s for s in reg["sources"] if s.get("feed_url")]
    if args.category:
        cat_l = args.category.lower()
        sources = [s for s in sources if cat_l in str(s.get("category", "")).lower()]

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
            ET.SubElement(
                folder,
                "outline",
                {
                    "type": "rss",
                    "text": str(s.get("name", "")),
                    "title": str(s.get("name", "")),
                    "xmlUrl": str(s.get("feed_url", "")),
                    "htmlUrl": str(s.get("url", "")),
                },
            )

    ET.indent(opml, space="  ")
    xml_out = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(opml, encoding="unicode") + "\n"
    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(xml_out, encoding="utf-8")
    print(json.dumps({"status": "ok", "exported_feeds": len(sources), "path": str(out_path)}, ensure_ascii=False))
    return 0


def cmd_import_opml(args: argparse.Namespace) -> int:
    in_path = Path(args.file).expanduser().resolve()
    reg_path = Path(args.registry)
    reg = _load_registry(reg_path)
    existing_feeds = {str(s.get("feed_url", "")).strip().lower() for s in reg["sources"] if s.get("feed_url")}

    root = ET.fromstring(in_path.read_text(encoding="utf-8"))
    added = 0
    skipped = 0

    def _walk(node: ET.Element, parent_cat: str = "imported") -> None:
        nonlocal added, skipped
        for child in node.findall("outline"):
            xml_url = (child.attrib.get("xmlUrl") or "").strip()
            name = (child.attrib.get("title") or child.attrib.get("text") or "").strip()
            if xml_url:
                if xml_url.lower() in existing_feeds:
                    skipped += 1
                else:
                    existing_feeds.add(xml_url.lower())
                    reg["sources"].append({
                        "name": name or extract_domain(xml_url),
                        "url": (child.attrib.get("htmlUrl") or xml_url).strip(),
                        "feed_url": xml_url,
                        "category": parent_cat,
                        "lang": args.default_lang,
                        "tier": args.default_tier.upper(),
                        "tags": [parent_cat, "opml-imported"],
                        "added_utc": now_utc_iso(),
                    })
                    added += 1
            else:
                _walk(child, name or parent_cat)

    body = root.find("body")
    if body is not None:
        _walk(body)

    if added:
        save_yaml(reg_path, reg)
    print(json.dumps({"status": "ok", "added": added, "skipped_duplicates": skipped, "total": len(reg["sources"])}))
    return 0


def cmd_matrix(args: argparse.Namespace) -> int:
    """Audit 7-factor intent-weighted platform rankings (universal base + optional pack + run-discovered)."""
    pack, run_dir = _resolve_pack_and_dir(domain_arg=args.domain, run_dir_arg=args.run_dir)
    effective = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    weights = resolve_factor_weights(effective, args.intent)
    platforms = effective["platforms"]

    rows: list[dict[str, Any]] = []
    for dom, prof in platforms.items():
        if not isinstance(prof, dict):
            continue
        arch = str(prof.get("archetype") or "")
        lang = str(prof.get("lang") or "")
        if args.archetype and arch != args.archetype:
            continue
        if args.lang and lang not in {args.lang, "both"}:
            continue
        comp_100, pts_20, factors = compute_platform_index(prof, weights, intent=args.intent)
        rows.append({
            "domain": dom,
            "name": prof.get("name", dom),
            "origin": prof.get("origin", "universal_base"),
            "archetype": arch,
            "lang": lang,
            "access": prof.get("access", "site_search"),
            "composite_100": comp_100,
            "rule_source_pts_20": pts_20,
            "factors": factors,
        })

    rows.sort(key=lambda r: (-r["composite_100"], r["domain"]))
    if args.limit:
        rows = rows[: args.limit]

    print(json.dumps({
        "domain_pack": effective["active_domain_pack"],
        "intent": args.intent,
        "weights": {k: round(v, 3) for k, v in weights.items()},
        "total_platforms": len(rows),
        "platforms": rows,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_discover_plan(args: argparse.Namespace) -> int:
    """Stage 1a: Generate domain-agnostic meta-queries to discover authoritative sources for ANY field."""
    pack, _ = _resolve_pack_and_dir(topic=f"{args.topic} {args.en_topic or ''}", domain_arg=args.domain, run_dir_arg=args.run_dir)
    topic_zh = args.topic.strip()
    topic_en = (args.en_topic or args.topic).strip()

    discovery_queries = [
        {
            "step": "D1_primary_authoritative",
            "archetype": "primary_authoritative",
            "lang": "both",
            "zh_query": f"{topic_zh} 权威机构 官方标准 行业协会 顶级期刊 官网 推荐",
            "en_query": f"{topic_en} authoritative organizations official standards top journals guidelines",
            "goal": "Find first-hand regulators, standards bodies, flagship associations, and peer-reviewed journals for this field.",
        },
        {
            "step": "D2_structured_data_artifacts",
            "archetype": "structured_data_artifacts",
            "lang": "both",
            "zh_query": f"{topic_zh} 公开数据库 行业数据 权威评测 排行榜 统计平台",
            "en_query": f"{topic_en} public database benchmark registry dataset official statistics",
            "goal": "Find empirical databases, benchmarks, registries, filings, or open artifact hubs in this domain.",
        },
        {
            "step": "D3_deep_editorial",
            "archetype": "deep_editorial",
            "lang": "both",
            "zh_query": f"{topic_zh} 权威垂直媒体 专业杂志 深度研报 优质公众号 博客推荐",
            "en_query": f"{topic_en} best trade publications independent newsletters expert blogs research reports",
            "goal": "Find respected vertical journalism, domain newsletters, and independent analyst blogs.",
        },
        {
            "step": "D4_community_practitioner",
            "archetype": "community_practitioner",
            "lang": "both",
            "zh_query": f"{topic_zh} 专业论坛 活跃社区 从业者交流 真实口碑 避坑网站 推荐",
            "en_query": f"{topic_en} best practitioner forum subreddit active community candid reviews",
            "goal": "Find where real practitioners and experienced users debate pitfalls and share hands-on experience.",
        },
    ]

    payload = {
        "stage": "stage_1a_dynamic_source_discovery",
        "topic": topic_zh,
        "en_topic": topic_en,
        "detected_domain_pack": pack,
        "mandatory_before_breadth_plan": (pack == "universal"),
        "instructions": (
            "Execute these meta-discovery queries via search_web, evaluate the discovered domain authorities "
            "across the 7 universal factors (authority, comprehensiveness, discussion_volume, info_volume, "
            "signal_to_noise, timeliness, verifiability), and register them with `ledger.py register-sources --run-dir <RUN_DIR>`."
        ),
        "discovery_queries": discovery_queries,
    }
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "ok", "detected_domain_pack": pack, "out": str(Path(args.out).resolve())}, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _site_or_expr(domains: list[str], limit: int = 4) -> str:
    picked = [f"site:{d}" for d in domains[:limit] if d]
    if not picked:
        return ""
    return f"({' OR '.join(picked)})" if len(picked) > 1 else picked[0]


def cmd_breadth_plan(args: argparse.Namespace) -> int:
    """Stage 1b: Generate a standardized 5-perspective x 4-archetype bilingual query matrix dynamically."""
    pack, run_dir = _resolve_pack_and_dir(
        topic=f"{args.topic} {args.en_topic or ''}",
        domain_arg=args.domain,
        run_dir_arg=args.run_dir,
    )
    effective = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    bundles = effective.get("intent_bundles") or {}
    intent = args.intent if args.intent in bundles else "general"
    bundle = bundles.get(intent, {})
    weights = resolve_factor_weights(effective, intent)
    platforms = effective["platforms"]
    discovered = effective["discovered_platforms"]

    # Rank platforms per universal archetype & language; prioritize run-discovered sources first!
    def _top_domains(archetype: str, lang_pref: str | None = None, limit: int = 4) -> list[str]:
        scored_rows: list[tuple[int, float, str]] = []
        for dom, prof in platforms.items():
            if not isinstance(prof, dict):
                continue
            if prof.get("archetype") != archetype:
                continue
            plang = str(prof.get("lang") or "en").lower()
            if lang_pref and plang not in {lang_pref, "both"}:
                continue
            comp, _, _ = compute_platform_index(prof, weights, intent=intent)
            is_disc = 1 if dom in discovered else 0
            scored_rows.append((is_disc, comp, dom))
        scored_rows.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return [d for _, _, d in scored_rows[:limit]]

    top_by_arch = {a: _top_domains(a, limit=5) for a in ARCHETYPES}
    prim_en = _top_domains("primary_authoritative", "en", 3)
    data_en = _top_domains("structured_data_artifacts", "en", 3)
    edit_en = _top_domains("deep_editorial", "en", 3)
    edit_zh = _top_domains("deep_editorial", "zh", 4)
    comm_en = _top_domains("community_practitioner", "en", 3)
    comm_zh = _top_domains("community_practitioner", "zh", 4)

    topic_zh = args.topic.strip()
    topic_en = (args.en_topic or args.topic).strip()
    ch_a_list = bundle.get("channel_a") or (["rss"] if pack == "universal" else ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"])
    ch_a = ",".join(ch_a_list)

    def _prefixed(domains: list[str], body: str) -> str:
        expr = _site_or_expr(domains, limit=4)
        return f"{expr} {body}".strip() if expr else body

    queries = [
        {
            "sop_step": "B1_primary_en",
            "archetype": "primary_authoritative",
            "perspective": "primary_official",
            "lang": "en",
            "channel": ch_a,
            "target_platforms": prim_en,
            "query": _prefixed(prim_en, f"{topic_en} official guidelines report standards research"),
            "rationale": "Sweep first-hand authoritative institutions, standards, papers, and official releases.",
        },
        {
            "sop_step": "B2_artifacts_en",
            "archetype": "structured_data_artifacts",
            "perspective": "primary_official",
            "lang": "en",
            "channel": ch_a if pack != "universal" else "web",
            "target_platforms": data_en,
            "query": _prefixed(data_en, f"{topic_en} dataset benchmark specifications open data"),
            "rationale": "Sweep domain-authoritative structured datasets, benchmarks, registries, or open artifacts.",
        },
        {
            "sop_step": "B3_primary_zh",
            "archetype": "primary_authoritative",
            "perspective": "primary_official",
            "lang": "zh",
            "channel": "web",
            "target_platforms": _top_domains("primary_authoritative", "zh", 3),
            "query": _prefixed(_top_domains("primary_authoritative", "zh", 3), f"{topic_zh} 官方标准 白皮书 报告 权威发布"),
            "rationale": "Capture Chinese primary official announcements, policies, standards, and research releases.",
        },
        {
            "sop_step": "B4_editorial_en",
            "archetype": "deep_editorial",
            "perspective": "domain_analysis",
            "lang": "en",
            "channel": "rss,web",
            "target_platforms": edit_en,
            "query": _prefixed(edit_en, f"{topic_en} deep dive analysis trade-offs comparison"),
            "rationale": "Sweep authoritative vertical publications, independent blogs, and investigative reporting.",
        },
        {
            "sop_step": "B5_editorial_zh",
            "archetype": "deep_editorial",
            "perspective": "domain_analysis",
            "lang": "zh",
            "channel": "web,rss",
            "target_platforms": edit_zh,
            "query": _prefixed(edit_zh, f"{topic_zh} 深度分析 行业研报 对比 拆解"),
            "rationale": "Sweep Chinese authoritative vertical media and long-form expert analyses.",
        },
        {
            "sop_step": "B6_community_en",
            "archetype": "community_practitioner",
            "perspective": "community_feedback",
            "lang": "en",
            "channel": "hackernews,web" if pack != "universal" else "web",
            "target_platforms": comm_en,
            "query": _prefixed(comm_en, f"{topic_en} experience review recommendation"),
            "rationale": "Sweep high-discussion global practitioner forums and real user communities.",
        },
        {
            "sop_step": "B7_community_zh",
            "archetype": "community_practitioner",
            "perspective": "community_feedback",
            "lang": "zh",
            "channel": "v2ex,juejin,web" if pack != "universal" else "web",
            "target_platforms": comm_zh,
            "query": _prefixed(comm_zh, f"{topic_zh} 真实体验 实测 推荐 口碑"),
            "rationale": "Sweep high-volume Chinese domain communities and cross-domain practitioner hubs.",
        },
        {
            "sop_step": "B8_benchmarks",
            "archetype": "structured_data_artifacts",
            "perspective": "data_benchmarks",
            "lang": "en",
            "channel": "web",
            "target_platforms": data_en,
            "query": f"{topic_en} quantitative data benchmark cost comparison evaluation",
            "rationale": "Collect empirical metrics, quantitative comparisons, and verifiable numbers.",
        },
        {
            "sop_step": "B9_counter_en",
            "archetype": "community_practitioner",
            "perspective": "counterevidence",
            "lang": "en",
            "channel": "web",
            "target_platforms": comm_en,
            "query": _prefixed(comm_en, f"{topic_en} limitations failures pitfalls criticism risks"),
            "rationale": "Actively search failure cases, controversies, and critical perspectives.",
        },
        {
            "sop_step": "B10_counter_zh",
            "archetype": "community_practitioner",
            "perspective": "counterevidence",
            "lang": "zh",
            "channel": "web",
            "target_platforms": comm_zh,
            "query": _prefixed(comm_zh, f"{topic_zh} 缺点 避坑 踩坑 争议 风险"),
            "rationale": "Capture candid Chinese practitioner pitfalls, hidden costs, and criticisms.",
        },
    ]

    payload = {
        "domain_pack": effective["active_domain_pack"],
        "discovered_sources_used": sorted(discovered.keys()),
        "intent": intent,
        "factor_weights": {k: round(v, 3) for k, v in weights.items()},
        "top_platforms_by_archetype": top_by_arch,
        "recommended_channel_a": ch_a_list,
        "queries": queries,
    }
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": "ok",
            "domain_pack": effective["active_domain_pack"],
            "discovered_sources_used": len(discovered),
            "intent": intent,
            "query_count": len(queries),
            "out": str(Path(args.out).resolve()),
        }, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="registry_cli.py", description="Universal dynamic source discovery, breadth planner & OPML registry CLI")
    p.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    p.add_argument("--domain-tiers", default=str(DEFAULT_TIERS))
    sub = p.add_subparsers(dest="cmd", required=True)

    ppk = sub.add_parser("packs", help="List available optional hot-domain accelerator packs")
    ppk.set_defaults(func=cmd_packs)

    ppr = sub.add_parser("profile", help="Inspect effective profile.yaml preferences & L1 adapter readiness")
    ppr.add_argument("--profile", help="Optional custom profile.yaml path")
    ppr.set_defaults(func=cmd_profile)

    pdp = sub.add_parser("discover-plan", help="Stage 1a: Generate domain-agnostic meta-queries to discover authoritative sources for ANY field")
    pdp.add_argument("--topic", required=True, help="Topic in Chinese or primary language")
    pdp.add_argument("--en-topic", help="Optional English topic keywords")
    pdp.add_argument("--domain", default="auto", help="auto, universal, or domain pack id")
    pdp.add_argument("--run-dir", help="Optional run directory to read manifest domain_pack")
    pdp.add_argument("--out", help="Write discovery plan JSON to file")
    pdp.set_defaults(func=cmd_discover_plan)

    pm = sub.add_parser("matrix", help="Inspect 7-factor intent-weighted platform rankings")
    pm.add_argument("--intent", default="general", choices=INTENTS)
    pm.add_argument("--domain", default="universal", help="universal, tech_ai_coding, or auto (when --run-dir set)")
    pm.add_argument("--run-dir", help="Optional run directory to merge run-discovered sources")
    pm.add_argument("--archetype", choices=ARCHETYPES)
    pm.add_argument("--lang", choices=["zh", "en", "both"])
    pm.add_argument("--limit", type=int)
    pm.set_defaults(func=cmd_matrix)

    pbp = sub.add_parser("breadth-plan", help="Stage 1b: Generate a dynamic Breadth-First bilingual query matrix")
    pbp.add_argument("--topic", required=True, help="Topic in Chinese or primary language")
    pbp.add_argument("--en-topic", help="Optional English topic keywords for bilingual sweep")
    pbp.add_argument("--intent", default="general", choices=INTENTS)
    pbp.add_argument("--domain", default="auto", help="auto (default), universal, or installed pack id")
    pbp.add_argument("--run-dir", help="Run directory containing discovered_sources.json and run_manifest.json")
    pbp.add_argument("--out", help="Write query matrix JSON directly to file (consumable by ledger.py plan)")
    pbp.set_defaults(func=cmd_breadth_plan)

    phc = sub.add_parser("health-check", help="Live-probe all RSS/Atom feeds in sources_registry.yaml for liveness & freshness")
    phc.add_argument("--category", help="Optional category filter")
    phc.add_argument("--timeout", type=int, default=10)
    phc.add_argument("--stale-days", type=int, default=365, help="Flag feeds older than N days as stale")
    phc.set_defaults(func=cmd_health_check)

    pl = sub.add_parser("list", help="List registered sources")
    pl.add_argument("--category")
    pl.add_argument("--lang")
    pl.add_argument("--tier")
    pl.add_argument("--keyword")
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
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
