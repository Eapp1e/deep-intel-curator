#!/usr/bin/env python3
"""Deterministic Research Ledger & Run State Manager.

CLI subcommands:
  init            Initialize a new run directory with temporal anchor & thresholds
  plan            Register Stage 1 orthogonal query matrix (rejects missing perspectives)
  add-hop         Record a retrieval or verification hop
  ingest          Ingest raw candidate items (JSON/JSONL/stdin) with canonical merge
  add-evidence    Record LLM-graded Stage 3b Evidence Card & compute final S/A/B/DROP grade
  status          Print compact machine-readable run progress & next suggested action
  export-bib      Export formatted Markdown bibliography & transparent scoring table
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from _common import (
    ARCHETYPES,
    INTENTS,
    MODE_CONFIGS,
    PERSPECTIVES,
    SOURCE_ROLES,
    append_jsonl,
    canonicalize_locator,
    compute_source_id,
    contains_secret,
    detect_domain_pack,
    ensure_utf8_stdio,
    extract_domain,
    extract_source_family,
    grade_from_score,
    normalize_archetype,
    now_utc_iso,
    read_json,
    read_jsonl,
    slugify,
    today_iso,
    write_json,
    write_jsonl,
)

ensure_utf8_stdio()


def _load_manifest(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "run_manifest.json"
    if not path.exists():
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}. Run `ledger.py init` first.")
    return read_json(path)


def _save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    write_json(run_dir / "run_manifest.json", manifest)


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    base = Path(args.out_dir).expanduser().resolve()
    anchor_date = args.anchor_date or today_iso()
    run_name = args.name or f"{anchor_date}_{slugify(args.topic)}"
    run_dir = base / run_name

    if run_dir.exists() and any(run_dir.iterdir()):
        if not args.force:
            raise SystemExit(
                f"ERROR: Run directory already exists and is non-empty: {run_dir} (use --force to reset)"
            )
        shutil.rmtree(run_dir)

    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "fulltexts").mkdir(exist_ok=True)

    mode_cfg = dict(MODE_CONFIGS[args.mode])
    domain_pack = detect_domain_pack(args.topic, args.domain)
    manifest = {
        "schema_version": "2.2.0",
        "run_id": run_name,
        "topic": args.topic,
        "mode": args.mode,
        "intent": args.intent,
        "domain_pack": domain_pack,
        "discovered_sources_count": 0,
        "languages": [lang.strip() for lang in args.languages.split(",") if lang.strip()],
        "anchor_date": anchor_date,
        "created_utc": now_utc_iso(),
        "current_stage": "stage_0_anchored",
        "delta_rounds_completed": 0,
        "report_retries_completed": 0,
        "coverage_override_used": False,
        "thresholds": mode_cfg,
        "artifacts": {
            "discovered_sources": "discovered_sources.json",
            "query_matrix": "query_matrix.json",
            "hops": "hops.jsonl",
            "raw_items": "raw_items.jsonl",
            "scored_candidates": "scored_candidates.jsonl",
            "dropped_items": "dropped_items.jsonl",
            "fetch_manifest": "fetch_manifest.json",
            "evidence_cards": "evidence_cards.jsonl",
            "report": "report.md",
        },
    }
    _save_manifest(run_dir, manifest)

    write_json(run_dir / "discovered_sources.json", {"topic": args.topic, "domain_pack": domain_pack, "sources": []})
    write_json(run_dir / "query_matrix.json", {"topic": args.topic, "anchor_date": anchor_date, "intent": args.intent, "domain_pack": domain_pack, "queries": []})
    for fname in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "dropped_items.jsonl", "evidence_cards.jsonl"):
        (run_dir / fname).write_text("", encoding="utf-8")

    print(json.dumps({
        "status": "ok",
        "run_dir": str(run_dir),
        "anchor_date": anchor_date,
        "mode": args.mode,
        "intent": args.intent,
        "domain_pack": domain_pack,
        "dynamic_source_discovery_required": (domain_pack == "universal"),
        "required_perspectives": mode_cfg["required_perspectives"],
        "min_raw_candidates": mode_cfg["min_raw_candidates"],
        "min_archetypes": mode_cfg["min_archetypes"],
        "min_independent_domains": mode_cfg["min_independent_domains"],
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# register-sources (Stage 1a Dynamic Domain Authority Landscape)
# ---------------------------------------------------------------------------

def cmd_register_sources(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    disc_path = run_dir / "discovered_sources.json"
    current = read_json(disc_path, {"topic": manifest["topic"], "domain_pack": manifest.get("domain_pack", "universal"), "sources": []}) or {}
    existing_map: dict[str, dict[str, Any]] = {
        str(s.get("domain", "")).lower(): s for s in (current.get("sources") or []) if s.get("domain")
    }

    if args.file:
        payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.json:
        payload = json.loads(args.json)
    else:
        payload = json.loads(sys.stdin.read())

    rows = payload["sources"] if isinstance(payload, dict) and "sources" in payload else (payload if isinstance(payload, list) else [payload])
    if not rows:
        raise SystemExit("ERROR: register-sources payload must be a non-empty list of source objects.")

    factors_7 = ("authority", "comprehensiveness", "discussion_volume", "info_volume", "signal_to_noise", "timeliness", "verifiability")
    added = 0
    updated = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_dom = str(row.get("domain") or "").strip()
        url_val = str(row.get("url") or "").strip()
        dom = extract_domain(raw_dom or url_val)
        if not dom:
            continue
        arch = normalize_archetype(row.get("archetype"))
        entry: dict[str, Any] = {
            "domain": dom,
            "name": str(row.get("name") or dom).strip(),
            "archetype": arch,
            "lang": str(row.get("lang") or "en").strip().lower(),
            "access": str(row.get("access") or "site_search").strip().lower(),
            "best_for": [str(x).strip() for x in (row.get("best_for") or [manifest.get("intent", "general")]) if str(x).strip()],
            "feed_url": str(row.get("feed_url") or "").strip(),
            "rationale": str(row.get("rationale") or row.get("notes") or "").strip(),
            "registered_utc": now_utc_iso(),
        }
        for fk in factors_7:
            raw_val = row.get(fk, 7.5)
            try:
                num = float(raw_val)
            except (TypeError, ValueError):
                num = 7.5
            entry[fk] = round(min(10.0, max(1.0, num)), 2)

        if dom in existing_map:
            updated += 1
        else:
            added += 1
        existing_map[dom] = entry

    all_sources = list(existing_map.values())
    arch_dist: dict[str, int] = {}
    for s in all_sources:
        a = s["archetype"]
        arch_dist[a] = arch_dist.get(a, 0) + 1

    write_json(disc_path, {
        "topic": manifest["topic"],
        "domain_pack": manifest.get("domain_pack", "universal"),
        "updated_utc": now_utc_iso(),
        "sources": all_sources,
    })
    manifest["discovered_sources_count"] = len(all_sources)
    if manifest.get("current_stage") == "stage_0_anchored":
        manifest["current_stage"] = "stage_1a_sources_discovered"
    _save_manifest(run_dir, manifest)

    print(json.dumps({
        "status": "ok",
        "added": added,
        "updated": updated,
        "total_discovered_sources": len(all_sources),
        "archetypes": arch_dist,
        "file": str(disc_path),
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# plan (Stage 1 Orthogonal Query Matrix)
# ---------------------------------------------------------------------------

def cmd_plan(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    required = set(manifest["thresholds"]["required_perspectives"])

    if args.file:
        payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.json:
        payload = json.loads(args.json)
    else:
        payload = json.loads(sys.stdin.read())

    queries = payload["queries"] if isinstance(payload, dict) and "queries" in payload else payload
    if not isinstance(queries, list) or not queries:
        raise SystemExit("ERROR: plan payload must be a non-empty JSON array of query objects.")

    normalized: list[dict[str, Any]] = []
    covered: set[str] = set()
    langs_seen: set[str] = set()
    for idx, q in enumerate(queries, 1):
        perspective = str(q.get("perspective", "")).strip()
        query_text = str(q.get("query", "")).strip()
        if perspective not in PERSPECTIVES:
            raise SystemExit(f"ERROR: query #{idx} has invalid perspective '{perspective}'. Valid: {PERSPECTIVES}")
        if not query_text:
            raise SystemExit(f"ERROR: query #{idx} missing 'query' text.")
        lang = str(q.get("lang", "en")).strip().lower()
        channel = str(q.get("channel", "web")).strip().lower()
        covered.add(perspective)
        langs_seen.add(lang)
        entry: dict[str, Any] = {
            "query_id": q.get("query_id") or f"Q{idx:02d}",
            "perspective": perspective,
            "lang": lang,
            "channel": channel,
            "query": query_text,
            "rationale": str(q.get("rationale", "")).strip(),
            "status": q.get("status", "planned"),
        }
        if q.get("archetype"):
            entry["archetype"] = str(q["archetype"]).strip()
        if q.get("target_platforms"):
            entry["target_platforms"] = list(q["target_platforms"])
        if q.get("sop_step"):
            entry["sop_step"] = str(q["sop_step"]).strip()
        normalized.append(entry)

    missing = sorted(required - covered)
    if missing and not args.allow_partial:
        print(json.dumps({
            "status": "rejected",
            "error": "Query matrix missing required orthogonal perspectives for this mode.",
            "missing_perspectives": missing,
            "covered_perspectives": sorted(covered),
        }, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2

    matrix = {
        "topic": manifest["topic"],
        "anchor_date": manifest["anchor_date"],
        "updated_utc": now_utc_iso(),
        "covered_perspectives": sorted(covered),
        "languages_covered": sorted(langs_seen),
        "queries": normalized,
    }
    write_json(run_dir / "query_matrix.json", matrix)
    manifest["current_stage"] = "stage_1_planned"
    _save_manifest(run_dir, manifest)

    print(json.dumps({
        "status": "ok",
        "query_count": len(normalized),
        "covered_perspectives": sorted(covered),
        "languages_covered": sorted(langs_seen),
        "warnings": [f"Missing perspectives: {missing}"] if missing else [],
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# add-hop
# ---------------------------------------------------------------------------

def cmd_add_hop(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    hops = read_jsonl(run_dir / "hops.jsonl")
    hop_num = args.hop if args.hop is not None else (len(hops) + 1)

    if any(int(h.get("hop", -1)) == hop_num for h in hops):
        raise SystemExit(f"ERROR: hop {hop_num} already exists.")
    if args.parent_hop is not None:
        if args.parent_hop == hop_num:
            raise SystemExit("ERROR: parent_hop cannot equal hop.")
        if not any(int(h.get("hop", -1)) == args.parent_hop for h in hops):
            raise SystemExit(f"ERROR: parent_hop {args.parent_hop} does not exist.")

    row = {
        "hop": hop_num,
        "timestamp_utc": now_utc_iso(),
        "parent_hop": args.parent_hop,
        "hop_type": args.hop_type,
        "perspective": args.perspective,
        "channel": args.channel,
        "query": args.query,
        "hits_count": args.hits_count,
        "summary": args.summary or "",
        "status": args.status,
    }
    append_jsonl(run_dir / "hops.jsonl", row)
    if args.hop_type == "delta":
        manifest["delta_rounds_completed"] = int(manifest.get("delta_rounds_completed", 0)) + 1
    manifest["current_stage"] = "stage_2_harvesting"
    _save_manifest(run_dir, manifest)
    print(json.dumps({"status": "ok", "hop": hop_num, "total_hops": len(hops) + 1}, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# ingest (Raw items ingestion with canonical identity & cross-channel merge)
# ---------------------------------------------------------------------------

def _normalize_raw_item(raw: dict[str, Any], default_channel: str, default_perspective: str) -> dict[str, Any] | None:
    url = str(raw.get("url") or raw.get("raw_url") or raw.get("link") or "").strip()
    if not url:
        return None
    canonical = canonicalize_locator(url)
    source_id = compute_source_id(canonical)
    domain = extract_domain(url) or extract_domain(canonical)
    channel = str(raw.get("channel") or raw.get("source") or default_channel).strip().lower()
    perspective = str(raw.get("perspective") or default_perspective).strip()
    if perspective not in PERSPECTIVES:
        perspective = default_perspective

    engagement = raw.get("engagement")
    if not isinstance(engagement, dict):
        engagement = {}
        heat = str(raw.get("heat") or "").strip()
        if heat:
            m = re.search(r"([\d,.]+)\s*([kKmM]?)", heat)
            if m:
                val = float(m.group(1).replace(",", ""))
                suffix = m.group(2).lower()
                if suffix == "k":
                    val *= 1000
                elif suffix == "m":
                    val *= 1_000_000
                engagement["score"] = int(val)

    return {
        "source_id": source_id,
        "canonical_locator": canonical,
        "raw_url": url,
        "domain": domain,
        "source_family": extract_source_family(url, raw.get("publisher")),
        "title": str(raw.get("title") or "").strip(),
        "snippet": str(raw.get("snippet") or raw.get("summary") or raw.get("description") or "").strip()[:1200],
        "author": str(raw.get("author") or "").strip(),
        "publisher": str(raw.get("publisher") or raw.get("source_name") or "").strip(),
        "published_at": str(raw.get("published_at") or raw.get("date") or raw.get("time") or "").strip(),
        "lang": str(raw.get("lang") or "").strip().lower(),
        "channels_seen": [channel],
        "perspectives_seen": [perspective],
        "stream_ranks": {f"{channel}:{perspective}": int(raw.get("rank", 1))},
        "engagement": engagement,
        "corroboration_count": 1,
        "ingested_utc": now_utc_iso(),
    }


def cmd_ingest(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    raw_path = run_dir / "raw_items.jsonl"

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8").strip()
    elif args.json:
        text = args.json.strip()
    else:
        text = sys.stdin.read().strip()

    if not text:
        print(json.dumps({"status": "ok", "added": 0, "merged_duplicates": 0, "total_unique_raw": len(read_jsonl(raw_path))}))
        return 0

    incoming_raw: list[dict[str, Any]] = []
    if text.startswith("[") or text.startswith("{"):
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            incoming_raw = parsed.get("items", [parsed])
        else:
            incoming_raw = parsed
    else:
        for line in text.splitlines():
            line = line.strip()
            if line:
                incoming_raw.append(json.loads(line))

    existing_rows = read_jsonl(raw_path)
    by_id: dict[str, dict[str, Any]] = {row["source_id"]: row for row in existing_rows}

    added = 0
    merged = 0
    skipped = 0
    for idx, raw in enumerate(incoming_raw, 1):
        if "rank" not in raw:
            raw = dict(raw)
            raw["rank"] = idx
        norm = _normalize_raw_item(raw, args.channel, args.perspective)
        if norm is None:
            skipped += 1
            continue
        sid = norm["source_id"]
        if sid not in by_id:
            by_id[sid] = norm
            existing_rows.append(norm)
            added += 1
        else:
            ex = by_id[sid]
            for ch in norm["channels_seen"]:
                if ch not in ex["channels_seen"]:
                    ex["channels_seen"].append(ch)
            for p in norm["perspectives_seen"]:
                if p not in ex["perspectives_seen"]:
                    ex["perspectives_seen"].append(p)
            for stream_key, rank in norm["stream_ranks"].items():
                prev_rank = ex["stream_ranks"].get(stream_key)
                if prev_rank is None or rank < prev_rank:
                    ex["stream_ranks"][stream_key] = rank
            if len(norm["title"]) > len(ex.get("title", "")):
                ex["title"] = norm["title"]
            if len(norm["snippet"]) > len(ex.get("snippet", "")):
                ex["snippet"] = norm["snippet"]
            if not ex.get("published_at") and norm.get("published_at"):
                ex["published_at"] = norm["published_at"]
            for ek, ev in norm.get("engagement", {}).items():
                if isinstance(ev, (int, float)) and ev > ex.get("engagement", {}).get(ek, 0):
                    ex.setdefault("engagement", {})[ek] = ev
            ex["corroboration_count"] = max(len(ex["channels_seen"]), len(ex["stream_ranks"]))
            merged += 1

    write_jsonl(raw_path, existing_rows)
    manifest["current_stage"] = "stage_2_harvesting"
    _save_manifest(run_dir, manifest)

    print(json.dumps({
        "status": "ok",
        "added": added,
        "merged_duplicates": merged,
        "skipped_invalid": skipped,
        "total_unique_raw": len(existing_rows),
        "unique_domains": len({r["domain"] for r in existing_rows if r.get("domain")}),
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# add-evidence (Stage 3b LLM-graded Evidence Card)
# ---------------------------------------------------------------------------

def _next_evidence_id(cards: list[dict[str, Any]]) -> str:
    max_num = 0
    for c in cards:
        m = re.fullmatch(r"E(\d+)", str(c.get("evidence_id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"E{max_num + 1}"


def _clamp_score(val: Any, hi: float, name: str) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise SystemExit(f"ERROR: {name} must be a number in [0, {hi}].")
    if num < 0 or num > hi:
        raise SystemExit(f"ERROR: {name}={num} out of range [0, {hi}].")
    return round(num, 2)


def cmd_add_evidence(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)

    if args.file:
        payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.json:
        payload = json.loads(args.json)
    else:
        payload = json.loads(sys.stdin.read())

    items = payload if isinstance(payload, list) else [payload]

    scored_rows = {r["source_id"]: r for r in read_jsonl(run_dir / "scored_candidates.jsonl")}
    raw_rows = {r["source_id"]: r for r in read_jsonl(run_dir / "raw_items.jsonl")}
    fetch_meta = read_json(run_dir / "fetch_manifest.json", {}) or {}
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    cards_by_sid = {c["source_id"]: idx for idx, c in enumerate(cards)}

    recorded: list[dict[str, Any]] = []
    warnings: list[str] = []

    for item in items:
        sid = str(item.get("source_id") or "").strip()
        url = str(item.get("url") or item.get("raw_url") or "").strip()
        if not sid and url:
            sid = compute_source_id(canonicalize_locator(url))
        if not sid:
            raise SystemExit("ERROR: Evidence item requires either 'source_id' or 'url'.")

        base_cand = scored_rows.get(sid) or raw_rows.get(sid) or {}
        final_url = url or base_cand.get("raw_url", "")
        if not final_url:
            raise SystemExit(f"ERROR: Unknown source_id={sid} and no url provided.")

        source_role = str(item.get("source_role", "secondary")).strip().lower()
        if source_role not in SOURCE_ROLES:
            raise SystemExit(f"ERROR: Invalid source_role '{source_role}'. Valid: {SOURCE_ROLES}")

        perspective = str(
            item.get("perspective") or (base_cand.get("perspectives_seen") or ["domain_analysis"])[0]
        ).strip()
        if perspective not in PERSPECTIVES:
            raise SystemExit(f"ERROR: Invalid perspective '{perspective}'. Valid: {PERSPECTIVES}")

        info_gain = _clamp_score(item.get("information_gain", 0), 20.0, "information_gain")
        rigor = _clamp_score(item.get("evidence_rigor", 0), 15.0, "evidence_rigor")
        depth = _clamp_score(item.get("depth_actionability", 0), 15.0, "depth_actionability")
        semantic_score = round(info_gain + rigor + depth, 2)

        rule_score = float(item.get("rule_score", base_cand.get("rule_score", 20.0)))
        rule_score = round(min(50.0, max(0.0, rule_score)), 2)
        total_score = round(rule_score + semantic_score, 2)
        grade = grade_from_score(total_score)

        ft_path = run_dir / "fulltexts" / f"{sid}.md"
        ft_exists = ft_path.exists() and ft_path.stat().st_size >= 150
        via_browser = bool(item.get("fulltext_via_browser_or_local"))
        fulltext_read = bool(item.get("fulltext_read", ft_exists))
        if fulltext_read and not ft_exists and not via_browser:
            warnings.append(f"{sid}: fulltext_read=true asserted without fulltexts/{sid}.md on disk.")

        f_entry = fetch_meta.get(sid, {}) if isinstance(fetch_meta, dict) else {}
        injection_hits = item.get("injection_hits") or f_entry.get("injection_hits") or []
        injection_warning = bool(item.get("injection_warning") or injection_hits)

        key_facts = item.get("key_facts") or []
        if isinstance(key_facts, str):
            key_facts = [key_facts]
        quotes = item.get("quotes") or []
        if isinstance(quotes, str):
            quotes = [quotes]

        if sid in cards_by_sid:
            eid = cards[cards_by_sid[sid]]["evidence_id"]
        else:
            eid = _next_evidence_id(cards)

        card = {
            "evidence_id": eid,
            "source_id": sid,
            "raw_url": final_url,
            "domain": extract_domain(final_url),
            "source_family": extract_source_family(final_url, item.get("publisher") or base_cand.get("publisher")),
            "title": str(item.get("title") or base_cand.get("title") or "Untitled").strip(),
            "published_at": str(item.get("published_at") or base_cand.get("published_at") or "").strip(),
            "perspective": perspective,
            "source_role": source_role,
            "fulltext_read": fulltext_read,
            "fulltext_via_browser_or_local": via_browser,
            "injection_warning": injection_warning,
            "injection_hits": injection_hits,
            "rule_score": rule_score,
            "semantic_score": semantic_score,
            "semantic_breakdown": {
                "information_gain": info_gain,
                "evidence_rigor": rigor,
                "depth_actionability": depth,
            },
            "total_score": total_score,
            "grade": grade,
            "key_facts": key_facts,
            "quotes": quotes,
            "limitations": str(item.get("limitations") or "").strip(),
            "drop_reason": str(item.get("drop_reason") or ("score < 55" if grade == "DROP" else "")).strip(),
            "recorded_utc": now_utc_iso(),
        }

        if contains_secret(json.dumps(card, ensure_ascii=False)):
            warnings.append(f"{eid} ({sid}): possible secret/token detected; redact before sharing!")

        if sid in cards_by_sid:
            cards[cards_by_sid[sid]] = card
        else:
            cards_by_sid[sid] = len(cards)
            cards.append(card)
        recorded.append({"evidence_id": eid, "source_id": sid, "total_score": total_score, "grade": grade})

    write_jsonl(run_dir / "evidence_cards.jsonl", cards)
    manifest["current_stage"] = "stage_3b_evidence_graded"
    _save_manifest(run_dir, manifest)

    print(json.dumps({
        "status": "ok",
        "recorded": recorded,
        "total_evidence_cards": len(cards),
        "warnings": warnings,
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    matrix = read_json(run_dir / "query_matrix.json", {"queries": []})
    hops = read_jsonl(run_dir / "hops.jsonl")
    raw_items = read_jsonl(run_dir / "raw_items.jsonl")
    scored = read_jsonl(run_dir / "scored_candidates.jsonl")
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")

    grades = {"S": 0, "A": 0, "B": 0, "DROP": 0}
    roles: dict[str, int] = {}
    perspectives: dict[str, int] = {}
    families: set[str] = set()
    sa_fulltext = 0
    sa_total = 0

    for c in cards:
        g = c.get("grade", "DROP")
        grades[g] = grades.get(g, 0) + 1
        if g != "DROP":
            families.add(c.get("source_family") or c.get("domain", ""))
            r = c.get("source_role", "secondary")
            roles[r] = roles.get(r, 0) + 1
            p = c.get("perspective", "domain_analysis")
            perspectives[p] = perspectives.get(p, 0) + 1
        if g in {"S", "A"}:
            sa_total += 1
            if c.get("fulltext_read"):
                sa_fulltext += 1

    ft_files = list((run_dir / "fulltexts").glob("*.md")) if (run_dir / "fulltexts").exists() else []

    disc = read_json(run_dir / "discovered_sources.json", {"sources": []}) or {"sources": []}
    disc_cnt = len(disc.get("sources") or [])
    domain_pack = manifest.get("domain_pack", "universal")

    if domain_pack == "universal" and disc_cnt < 4 and not matrix.get("queries"):
        next_step = "Run Stage 1a: `registry_cli.py discover-plan`, search domain authorities, then `ledger.py register-sources`."
    elif not matrix.get("queries"):
        next_step = "Run `registry_cli.py breadth-plan --run-dir <run_dir>` then `ledger.py plan`."
    elif not raw_items:
        next_step = "Execute Channel A (`harvester.py`) + Channel B (`search_web` site sweeps) and run `ledger.py ingest`."
    elif not scored:
        next_step = "Run `scorer.py score --run-dir <run_dir>` for 7-factor scoring, dedup, RRF, and breadth-balanced Top-K."
    elif not ft_files:
        if manifest.get("current_stage") != "stage_2_breadth_passed":
            next_step = "Run `gate_check.py --stage breadth --run-dir <run_dir>`, then `fetcher.py fetch --run-dir <run_dir>`."
        else:
            next_step = "Run `fetcher.py fetch --run-dir <run_dir>` to extract fulltext Markdown for Top-K candidates."
    elif not cards:
        next_step = "Read extracted fulltexts in batches of 5-8 and call `ledger.py add-evidence`."
    else:
        next_step = "Run `gate_check.py --stage coverage --run-dir <run_dir>` before writing report.md."

    print(json.dumps({
        "run_id": manifest["run_id"],
        "topic": manifest["topic"],
        "mode": manifest["mode"],
        "intent": manifest.get("intent", "general"),
        "domain_pack": domain_pack,
        "discovered_sources_count": disc_cnt,
        "anchor_date": manifest["anchor_date"],
        "current_stage": manifest["current_stage"],
        "queries_planned": len(matrix.get("queries", [])),
        "hops_recorded": len(hops),
        "raw_items": len(raw_items),
        "scored_candidates": len(scored),
        "selected_for_fetch": sum(1 for s in scored if s.get("selected_for_fetch")),
        "fulltexts_downloaded": len(ft_files),
        "evidence_cards": len(cards),
        "grades": grades,
        "valid_independent_families": len(families),
        "roles": roles,
        "perspectives_covered": perspectives,
        "sa_fulltext_ratio": round(sa_fulltext / sa_total, 2) if sa_total else 0.0,
        "next_suggested_step": next_step,
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# export-bib
# ---------------------------------------------------------------------------

def cmd_export_bib(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    dropped_auto = read_jsonl(run_dir / "dropped_items.jsonl")

    kept = [c for c in cards if c.get("grade") != "DROP"]
    kept.sort(key=lambda c: (-float(c.get("total_score", 0)), c["evidence_id"]))
    dropped_llm = [c for c in cards if c.get("grade") == "DROP"]

    lines = [
        "## 信息源评分排行榜与筛选透明表",
        "",
        "### 入选高价值信源（按综合总分排序）",
        "",
        "| ID | 等级 | 总分 (规则+深度) | 角色 | 视角 | 全文精读 | 标题与来源 |",
        "| :--- | :---: | :---: | :--- | :--- | :---: | :--- |",
    ]
    for c in kept:
        score_str = f"{c['total_score']:.1f} ({c['rule_score']:.1f}+{c['semantic_score']:.1f})"
        ft = "是" if c.get("fulltext_read") else "否"
        title = c.get("title", "Untitled").replace("|", "\\|")
        inj = " [含疑似注入文本已隔离]" if c.get("injection_warning") else ""
        url = c.get("raw_url", "")
        domain = c.get("domain", "")
        lines.append(
            f"| [{c['evidence_id']}] | **{c['grade']}** | {score_str} | `{c['source_role']}` | "
            f"`{c['perspective']}` | {ft} | [{title}]({url}) (`{domain}`){inj} |"
        )

    lines.extend(["", "### 淘汰与降噪统计", ""])
    lines.append(f"- 规则层自动过滤（黑名单 / 近重复去重）：**{len(dropped_auto)}** 条")
    lines.append(f"- 精读阶段低分淘汰（总分 < 55）：**{len(dropped_llm)}** 条")
    if dropped_llm:
        lines.append("")
        lines.append("典型淘汰样本：")
        for d in dropped_llm[:8]:
            reason = d.get("drop_reason") or "信息增量低"
            lines.append(f"- `{d.get('domain', '')}` — {d.get('title', '')[:60]}（总分 {d['total_score']:.1f}，原因：{reason}）")

    lines.extend(["", "## 参考信源索引", ""])
    for c in sorted(kept, key=lambda x: int(x["evidence_id"][1:])):
        pub = c.get("published_at") or "n.d."
        inj_note = " ⚠️ 检测到疑似 Prompt Injection，已作不可信数据隔离" if c.get("injection_warning") else ""
        lines.append(
            f"- [{c['evidence_id']}] ({pub}, {c['grade']}级/{c['total_score']:.1f}分) "
            f"[{c['title']}]({c['raw_url']}) — `{c['domain']}`{inj_note}"
        )

    output = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
    else:
        print(output)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ledger.py", description="Deterministic research run state & evidence ledger")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize a new research run")
    p_init.add_argument("--topic", required=True)
    p_init.add_argument("--mode", choices=sorted(MODE_CONFIGS), default="deep-dive")
    p_init.add_argument("--intent", choices=INTENTS, default="general", help="Intent profile for 7-factor source weighting & breadth routing")
    p_init.add_argument("--domain", default="auto", help="Domain pack: auto (default), universal, tech_ai_coding, or installed pack id")
    p_init.add_argument("--out-dir", default="runs")
    p_init.add_argument("--name", help="Optional custom run folder name")
    p_init.add_argument("--languages", default="zh,en", help="Comma-separated language codes")
    p_init.add_argument("--anchor-date", help="Override YYYY-MM-DD temporal anchor")
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_rs = sub.add_parser("register-sources", help="Register dynamically discovered domain-specific authoritative sources for this run")
    p_rs.add_argument("--run-dir", required=True)
    p_rs.add_argument("--file", help="Path to JSON file of discovered sources")
    p_rs.add_argument("--json", help="Inline JSON string of discovered sources")
    p_rs.set_defaults(func=cmd_register_sources)

    p_plan = sub.add_parser("plan", help="Register Stage 1 orthogonal query matrix")
    p_plan.add_argument("--run-dir", required=True)
    p_plan.add_argument("--file", help="Path to JSON query matrix file")
    p_plan.add_argument("--json", help="Inline JSON query matrix string")
    p_plan.add_argument("--allow-partial", action="store_true")
    p_plan.set_defaults(func=cmd_plan)

    p_hop = sub.add_parser("add-hop", help="Record a retrieval/verification hop")
    p_hop.add_argument("--run-dir", required=True)
    p_hop.add_argument("--hop", type=int)
    p_hop.add_argument("--parent-hop", type=int)
    p_hop.add_argument("--hop-type", choices=["seed", "expand", "verify", "contradict", "delta"], default="seed")
    p_hop.add_argument("--perspective", choices=PERSPECTIVES, default="primary_official")
    p_hop.add_argument("--channel", required=True)
    p_hop.add_argument("--query", required=True)
    p_hop.add_argument("--hits-count", type=int, default=0)
    p_hop.add_argument("--summary", default="")
    p_hop.add_argument("--status", choices=["done", "empty", "blocked", "needs-followup"], default="done")
    p_hop.set_defaults(func=cmd_add_hop)

    p_ing = sub.add_parser("ingest", help="Ingest raw search/harvester results into raw_items.jsonl")
    p_ing.add_argument("--run-dir", required=True)
    p_ing.add_argument("--file", help="JSON or JSONL file path")
    p_ing.add_argument("--json", help="Inline JSON string")
    p_ing.add_argument("--channel", default="web")
    p_ing.add_argument("--perspective", choices=PERSPECTIVES, default="domain_analysis")
    p_ing.set_defaults(func=cmd_ingest)

    p_ev = sub.add_parser("add-evidence", help="Record Stage 3b LLM-graded Evidence Card(s)")
    p_ev.add_argument("--run-dir", required=True)
    p_ev.add_argument("--file", help="JSON file of evidence card or array of cards")
    p_ev.add_argument("--json", help="Inline JSON string")
    p_ev.set_defaults(func=cmd_add_evidence)

    p_st = sub.add_parser("status", help="Show run state summary")
    p_st.add_argument("--run-dir", required=True)
    p_st.set_defaults(func=cmd_status)

    p_bib = sub.add_parser("export-bib", help="Export Markdown bibliography & scoring table")
    p_bib.add_argument("--run-dir", required=True)
    p_bib.add_argument("--out", help="Write Markdown to file instead of stdout")
    p_bib.set_defaults(func=cmd_export_bib)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
