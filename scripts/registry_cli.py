#!/usr/bin/env python3
"""Self-Evolving Source Registry & OPML Interop CLI (RSSHub / Folo Compatible).

CLI subcommands:
  list         List curated sources filtered by category / lang / tier / keyword
  nominate     Inspect a completed run to nominate high-scoring new sources & flag noisy domains
  promote      Add a vetted source into resources/sources_registry.yaml (deduped by domain)
  block        Add a content-farm / low-signal domain to resources/domain_tiers.yaml blacklist
  export-opml  Export RSS/Atom feeds to standard OPML 2.0 (importable into Folo / Inoreader)
  import-opml  Import RSS/Atom feeds from an OPML file (e.g. Folo / RSSHub export)
"""
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

from _common import (
    INTENTS,
    RESOURCES_DIR,
    ensure_utf8_stdio,
    extract_domain,
    load_yaml,
    now_utc_iso,
    read_jsonl,
    save_yaml,
)
from scorer import ARCHETYPES, compute_platform_index, resolve_factor_weights

ensure_utf8_stdio()

DEFAULT_REGISTRY = RESOURCES_DIR / "sources_registry.yaml"
DEFAULT_TIERS = RESOURCES_DIR / "domain_tiers.yaml"


def _load_registry(path: Path) -> dict[str, Any]:
    data = load_yaml(path, {"version": "1.0", "sources": []}) or {"version": "1.0", "sources": []}
    if "sources" not in data or data["sources"] is None:
        data["sources"] = []
    return data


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
    reg = _load_registry(Path(args.registry))
    tiers = load_yaml(Path(args.domain_tiers), {}) or {}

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
    """Audit and rank configured platforms under the 7-factor intent-weighted model."""
    matrix = load_yaml(RESOURCES_DIR / "source_matrix.yaml", {}) or {}
    weights = resolve_factor_weights(matrix, args.intent)
    platforms = matrix.get("platforms") or {}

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
        "intent": args.intent,
        "weights": {k: round(v, 3) for k, v in weights.items()},
        "total_platforms": len(rows),
        "platforms": rows,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_breadth_plan(args: argparse.Namespace) -> int:
    """Generate a standardized Breadth-First 5-perspective x 4-archetype bilingual query matrix."""
    matrix = load_yaml(RESOURCES_DIR / "source_matrix.yaml", {}) or {}
    bundles = matrix.get("intent_bundles") or {}
    intent = args.intent if args.intent in bundles else "general"
    bundle = bundles.get(intent, {})
    weights = resolve_factor_weights(matrix, intent)
    platforms = matrix.get("platforms") or {}

    # Rank top platforms per archetype for transparent SOP target selection
    top_by_arch: dict[str, list[str]] = {a: [] for a in ARCHETYPES}
    scored_plats: list[tuple[float, str, str]] = []
    for dom, prof in platforms.items():
        if isinstance(prof, dict):
            comp, _, _ = compute_platform_index(prof, weights, intent=intent)
            arch = str(prof.get("archetype") or "deep_editorial")
            scored_plats.append((comp, dom, arch))
    scored_plats.sort(key=lambda x: (-x[0], x[1]))
    for _, dom, arch in scored_plats:
        if arch in top_by_arch and len(top_by_arch[arch]) < 5:
            top_by_arch[arch].append(dom)

    topic_zh = args.topic.strip()
    topic_en = (args.en_topic or args.topic).strip()
    ch_a = ",".join(bundle.get("channel_a") or ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"])
    sites = bundle.get("channel_b_sites") or {}

    queries = [
        {
            "sop_step": "B1_primary_academic",
            "archetype": "official_academic",
            "perspective": "primary_official",
            "lang": "en",
            "channel": ch_a,
            "target_platforms": top_by_arch["official_academic"],
            "query": f"{topic_en} official documentation paper technical report",
            "rationale": "Sweep first-hand academic preprints, peer-reviewed papers, and official lab releases.",
        },
        {
            "sop_step": "B2_code_ecosystem",
            "archetype": "code_ecosystem",
            "perspective": "primary_official",
            "lang": "en",
            "channel": "github,hf_papers,web",
            "target_platforms": top_by_arch["code_ecosystem"],
            "query": f"(site:github.com OR site:huggingface.co) {topic_en} open source benchmark release",
            "rationale": "Sweep authoritative open-source repositories, weights, datasets, and changelogs.",
        },
        {
            "sop_step": "B3_primary_zh",
            "archetype": "official_academic",
            "perspective": "primary_official",
            "lang": "zh",
            "channel": "web,github",
            "target_platforms": ["github.com", "huggingface.co"],
            "query": f"{topic_zh} 官方文档 论文 开源项目 技术报告",
            "rationale": "Capture Chinese primary releases, open-source ecosystems, and official announcements.",
        },
        {
            "sop_step": "B4_editorial_en",
            "archetype": "deep_editorial",
            "perspective": "domain_analysis",
            "lang": "en",
            "channel": "rss,web",
            "target_platforms": top_by_arch["deep_editorial"],
            "query": f"{topic_en} deep dive architecture analysis trade-offs",
            "rationale": "Sweep curated engineering newsletters, independent blogs, and authoritative tech press.",
        },
        {
            "sop_step": "B5_editorial_zh",
            "archetype": "deep_editorial",
            "perspective": "domain_analysis",
            "lang": "zh",
            "channel": "web,rss",
            "target_platforms": ["zhihu.com", "infoq.cn", "mp.weixin.qq.com", "caixin.com", "jiqizhixin.com"],
            "query": f"(site:zhihu.com OR site:infoq.cn OR site:mp.weixin.qq.com OR site:jiqizhixin.com) {topic_zh} 深度分析 架构 对比",
            "rationale": "Sweep Chinese long-form analytical writing and vertical tech media.",
        },
        {
            "sop_step": "B6_community_en",
            "archetype": "high_discussion_community",
            "perspective": "community_feedback",
            "lang": "en",
            "channel": "hackernews,web",
            "target_platforms": ["news.ycombinator.com", "reddit.com", "lobste.rs"],
            "query": f"({' OR '.join(sites.get('en') or ['site:news.ycombinator.com', 'site:reddit.com'])}) {topic_en}",
            "rationale": "Sweep high-discussion global engineering communities for unfiltered practitioner feedback.",
        },
        {
            "sop_step": "B7_community_zh",
            "archetype": "high_discussion_community",
            "perspective": "community_feedback",
            "lang": "zh",
            "channel": "v2ex,juejin,web",
            "target_platforms": ["linux.do", "v2ex.com", "zhihu.com", "xiaohongshu.com", "bilibili.com"],
            "query": f"(site:linux.do OR site:v2ex.com OR site:zhihu.com OR site:xiaohongshu.com) {topic_zh} 体验 推荐 实测",
            "rationale": "Sweep high-volume Chinese hubs (Linux.do, V2EX, Zhihu, Xiaohongshu) for real-world experience.",
        },
        {
            "sop_step": "B8_benchmarks",
            "archetype": "code_ecosystem",
            "perspective": "data_benchmarks",
            "lang": "en",
            "channel": "web,arxiv,github",
            "target_platforms": ["arxiv.org", "paperswithcode.com", "github.com"],
            "query": f"{topic_en} benchmark evaluation latency cost comparison",
            "rationale": "Collect quantitative comparisons, reproducible evaluations, and cost/latency tables.",
        },
        {
            "sop_step": "B9_counter_en",
            "archetype": "high_discussion_community",
            "perspective": "counterevidence",
            "lang": "en",
            "channel": "web,hackernews",
            "target_platforms": ["news.ycombinator.com", "reddit.com", "github.com"],
            "query": f"{topic_en} limitations failures pitfalls criticism problems",
            "rationale": "Actively search failure cases and critical perspectives to counter confirmation bias.",
        },
        {
            "sop_step": "B10_counter_zh",
            "archetype": "high_discussion_community",
            "perspective": "counterevidence",
            "lang": "zh",
            "channel": "web",
            "target_platforms": ["linux.do", "v2ex.com", "zhihu.com", "xiaohongshu.com"],
            "query": f"(site:linux.do OR site:v2ex.com OR site:zhihu.com OR site:xiaohongshu.com) {topic_zh} 缺点 避坑 踩坑 争议",
            "rationale": "Capture candid Chinese community pitfalls, regressions, and criticisms.",
        },
    ]

    payload = {
        "intent": intent,
        "factor_weights": {k: round(v, 3) for k, v in weights.items()},
        "top_platforms_by_archetype": top_by_arch,
        "recommended_channel_a": bundle.get("channel_a") or [],
        "recommended_channel_b_sites": sites,
        "queries": queries,
    }
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "ok", "intent": intent, "query_count": len(queries), "out": str(Path(args.out).resolve())}, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="registry_cli.py", description="Self-evolving source registry, breadth planner & OPML manager")
    p.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    p.add_argument("--domain-tiers", default=str(DEFAULT_TIERS))
    sub = p.add_subparsers(dest="cmd", required=True)

    pm = sub.add_parser("matrix", help="Inspect 7-factor intent-weighted platform rankings from source_matrix.yaml")
    pm.add_argument("--intent", default="general", choices=INTENTS)
    pm.add_argument("--archetype", choices=ARCHETYPES)
    pm.add_argument("--lang", choices=["zh", "en", "both"])
    pm.add_argument("--limit", type=int)
    pm.set_defaults(func=cmd_matrix)

    pbp = sub.add_parser("breadth-plan", help="Generate a Breadth-First bilingual query matrix (incl. Linux.do, V2EX, Zhihu, Xiaohongshu, GitHub, HN)")
    pbp.add_argument("--topic", required=True, help="Topic in Chinese or primary language")
    pbp.add_argument("--en-topic", help="Optional English topic keywords for bilingual sweep")
    pbp.add_argument("--intent", default="general", choices=INTENTS)
    pbp.add_argument("--out", help="Write query matrix JSON directly to file (consumable by ledger.py plan)")
    pbp.set_defaults(func=cmd_breadth_plan)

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
    pp.add_argument("--category", default="tech")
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
