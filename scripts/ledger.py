#!/usr/bin/env python3
"""Deterministic Research Ledger & Run State Manager.

CLI subcommands:
  init              Initialize a new run directory with temporal anchor & thresholds
  register-sources  Register dynamically discovered domain authorities for this run
  plan              Register Stage 1 orthogonal query matrix (rejects missing perspectives)
  add-hop           Record a retrieval or verification hop
  ingest            Ingest raw candidate items (JSON/JSONL/stdin) with canonical merge
  add-evidence      Record LLM-graded Stage 3b Evidence Card & compute final S/A/B/DROP grade
  status            Print compact machine-readable run progress & next suggested action
  export-bib        Export formatted Markdown bibliography & transparent scoring table
  export-brief      Export perspective-grouped synthesis brief & red-team tensions checklist
  diff              Compare two research runs to surface new signals, score shifts & new domains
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
    load_profile,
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

    profile = load_profile(Path(args.profile)) if args.profile else load_profile()
    effective_mode = args.mode or str(profile.get("default_mode") or "deep-dive")
    if effective_mode not in MODE_CONFIGS:
        effective_mode = "deep-dive"
    if args.languages:
        effective_langs = [lang.strip() for lang in args.languages.split(",") if lang.strip()]
    else:
        prof_langs = profile.get("default_languages") or ["zh", "en"]
        effective_langs = [str(l).strip() for l in prof_langs if str(l).strip()] or ["zh", "en"]
    effective_domain_req = args.domain or str(profile.get("default_domain") or "auto")

    mode_cfg = dict(MODE_CONFIGS[effective_mode])
    domain_pack = detect_domain_pack(args.topic, effective_domain_req)
    manifest = {
        "schema_version": "2.2.0",
        "run_id": run_name,
        "topic": args.topic,
        "mode": effective_mode,
        "intent": args.intent,
        "domain_pack": domain_pack,
        "discovered_sources_count": 0,
        "languages": effective_langs,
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
        "mode": effective_mode,
        "intent": args.intent,
        "languages": effective_langs,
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

        ft_path = run_dir / "fulltexts" / f"{sid}.md"
        ft_exists = ft_path.exists() and ft_path.stat().st_size >= 150
        via_browser = bool(item.get("fulltext_via_browser_or_local"))
        fulltext_read = bool(item.get("fulltext_read", ft_exists))
        if fulltext_read and not ft_exists and not via_browser:
            warnings.append(f"{sid}: fulltext_read=true asserted without fulltexts/{sid}.md on disk.")

        info_gain = _clamp_score(item.get("information_gain", 0), 20.0, "information_gain")
        rigor = _clamp_score(item.get("evidence_rigor", 0), 15.0, "evidence_rigor")
        depth = _clamp_score(item.get("depth_actionability", 0), 15.0, "depth_actionability")
        if not fulltext_read and rigor > 8.0:
            warnings.append(f"{sid}: fulltext_read=false -> auto-capped evidence_rigor from {rigor} to 8.0 per scoring-rubric.md.")
            rigor = 8.0
        semantic_score = round(info_gain + rigor + depth, 2)

        rule_score = float(item.get("rule_score", base_cand.get("rule_score", 20.0)))
        rule_score = round(min(50.0, max(0.0, rule_score)), 2)
        total_score = round(rule_score + semantic_score, 2)
        grade = grade_from_score(total_score)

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
            "published_at": str(
                item.get("published_at")
                or base_cand.get("published_at")
                or f_entry.get("published_at_detected")
                or ""
            ).strip(),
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
    domain_pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")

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


# ---------------------------------------------------------------------------
# export-brief (Token-Efficient Synthesis Brief & Red-Team Checklist)
# ---------------------------------------------------------------------------

def cmd_export_brief(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    kept = [c for c in cards if c.get("grade") != "DROP"]
    kept.sort(key=lambda c: (-float(c.get("total_score", 0)), c["evidence_id"]))

    s_cards = [c for c in kept if c.get("grade") == "S"]
    counter_cards = [c for c in kept if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence"]
    inj_cards = [c for c in kept if c.get("injection_warning")]
    families = {c.get("source_family") or c.get("domain", "") for c in kept if c.get("domain")}

    active_pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")
    lines = [
        f"# Synthesis Brief — {manifest.get('topic', run_dir.name)}",
        "",
        f"- Mode: `{manifest.get('mode')}` | Domain Pack: `{active_pack}` | Anchor: `{manifest.get('anchor_date')}`",
        f"- Valid Evidence: **{len(kept)}** (S: {len(s_cards)}, A: {sum(1 for c in kept if c.get('grade') == 'A')}, B: {sum(1 for c in kept if c.get('grade') == 'B')}) | Independent Families: **{len(families)}** | Counterevidence: **{len(counter_cards)}**",
        "",
    ]

    if inj_cards:
        lines.append("## Untrusted-Source Prompt-Injection Alerts (MUST Disclose in Report)")
        for c in inj_cards:
            lines.append(f"- **[{c['evidence_id']}]** `{c.get('domain')}` — {c.get('title')} (hits: `{c.get('injection_hits')}`)")
        lines.append("")

    if s_cards:
        lines.append("## S-Tier Core Pillars (Ensure All Are Grounded in Report Body)")
        for c in s_cards:
            lines.append(f"- **[{c['evidence_id']}]** ({c['total_score']:.1f}, `{c.get('domain')}`, {c.get('published_at') or 'n.d.'}) {c.get('title')}")
            for fact in (c.get("key_facts") or [])[:3]:
                lines.append(f"  - Fact: {fact}")
            for q in (c.get("quotes") or [])[:1]:
                lines.append(f"  - Quote: \"{q}\"")
        lines.append("")

    lines.append("## Evidence Grouped by Orthogonal Perspective")
    for persp in PERSPECTIVES:
        group = [c for c in kept if c.get("perspective") == persp]
        lines.append(f"### `{persp}` ({len(group)})")
        if not group:
            lines.append("- *(none — gap to disclose or fill)*")
        for c in group:
            facts_str = " ; ".join((c.get("key_facts") or [])[:2]) or "(no key facts)"
            lines.append(
                f"- **[{c['evidence_id']}]** [{c['grade']}/{c['total_score']:.1f}] `{c.get('domain')}` ({c.get('published_at') or 'n.d.'}) — {c.get('title')} :: {facts_str}"
            )
        lines.append("")

    lines.append("## Red-Team Tensions & Source Limitations")
    lim_rows = [c for c in kept if c.get("limitations")]
    if not counter_cards and not lim_rows:
        lines.append("- *(no explicit limitations recorded)*")
    for c in counter_cards:
        lines.append(f"- **Counterevidence [{c['evidence_id']}]** (`{c.get('domain')}`): {' ; '.join((c.get('key_facts') or [])[:2])}")
    for c in lim_rows:
        lines.append(f"- **Limitation [{c['evidence_id']}]** (`{c.get('domain')}`): {c['limitations']}")

    output = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(json.dumps({"status": "ok", "valid_cards": len(kept), "out": str(Path(args.out).resolve())}, ensure_ascii=False))
    else:
        print(output)
    return 0


# ---------------------------------------------------------------------------
# list-runs & verify-integrity (Workspace Continuity & Crash Recovery)
# ---------------------------------------------------------------------------

def cmd_list_runs(args: argparse.Namespace) -> int:
    base = Path(args.out_dir).expanduser().resolve()
    runs: list[dict[str, Any]] = []
    if base.exists():
        for child in sorted(base.iterdir(), reverse=True):
            man_path = child / "run_manifest.json"
            if not child.is_dir() or not man_path.exists():
                continue
            man = read_json(man_path, {}) or {}
            cards = read_jsonl(child / "evidence_cards.jsonl")
            valid_cnt = sum(1 for c in cards if c.get("grade") != "DROP")
            runs.append({
                "run_id": man.get("run_id", child.name),
                "path": str(child),
                "topic": man.get("topic", ""),
                "mode": man.get("mode", ""),
                "domain_pack": man.get("domain_pack") or detect_domain_pack(man.get("topic", ""), "auto"),
                "anchor_date": man.get("anchor_date", ""),
                "current_stage": man.get("current_stage", ""),
                "valid_cards": valid_cnt,
                "has_report": (child / "report.md").exists(),
                "has_visual_html": (child / "report_visual.html").exists(),
            })
    print(json.dumps({"base_dir": str(base), "total_runs": len(runs), "runs": runs}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify_integrity(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    issues: list[str] = []
    corrupt_lines: dict[str, list[int]] = {}

    for fname in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "dropped_items.jsonl", "evidence_cards.jsonl"):
        fpath = run_dir / fname
        if not fpath.exists():
            continue
        bad_ln: list[int] = []
        with fpath.open("r", encoding="utf-8") as f:
            for idx, ln in enumerate(f, 1):
                s = ln.strip()
                if not s:
                    continue
                try:
                    json.loads(s)
                except json.JSONDecodeError:
                    bad_ln.append(idx)
        if bad_ln:
            corrupt_lines[fname] = bad_ln
            issues.append(f"Corrupt JSONL line(s) in {fname}: {bad_ln}")

    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    seen_eids: set[str] = set()
    seen_sids: set[str] = set()
    missing_ft: list[str] = []
    for c in cards:
        eid = str(c.get("evidence_id") or "")
        sid = str(c.get("source_id") or "")
        if eid in seen_eids:
            issues.append(f"Duplicate evidence_id: {eid}")
        seen_eids.add(eid)
        if sid in seen_sids:
            issues.append(f"Duplicate source_id in evidence_cards: {sid}")
        seen_sids.add(sid)
        if c.get("fulltext_read") and not c.get("fulltext_via_browser_or_local"):
            ft_p = run_dir / "fulltexts" / f"{sid}.md"
            if not ft_p.exists() or ft_p.stat().st_size < 150:
                missing_ft.append(eid or sid)
        if contains_secret(json.dumps(c, ensure_ascii=False)):
            issues.append(f"Potential secret detected inside evidence card {eid}")

    if missing_ft:
        issues.append(f"Evidence card(s) claiming fulltext_read without disk artifact: {missing_ft}")

    ok = len(issues) == 0
    print(json.dumps({
        "status": "ok" if ok else "issues_found",
        "run_id": manifest.get("run_id"),
        "evidence_cards_checked": len(cards),
        "corrupt_jsonl_lines": corrupt_lines,
        "issues": issues,
    }, ensure_ascii=False, indent=2))
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# next-batch (Stage 3b Batched Fulltext Reading Assistant)
# ---------------------------------------------------------------------------

def cmd_next_batch(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    _load_manifest(run_dir)
    scored = read_jsonl(run_dir / "scored_candidates.jsonl")
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    fetch_meta = read_json(run_dir / "fetch_manifest.json", {}) or {}
    graded_sids = {c.get("source_id") for c in cards if c.get("source_id")}

    selected = [s for s in scored if s.get("selected_for_fetch")]
    remaining = [s for s in selected if s.get("source_id") not in graded_sids]

    # Round-robin interleave by universal archetype so every reading batch has balanced breadth
    buckets: dict[str, list[dict[str, Any]]] = {a: [] for a in ARCHETYPES}
    other: list[dict[str, Any]] = []
    for s in remaining:
        a = normalize_archetype(s.get("source_archetype"))
        if a in buckets:
            buckets[a].append(s)
        else:
            other.append(s)
    interleaved: list[dict[str, Any]] = []
    while any(buckets.values()):
        for a in ARCHETYPES:
            if buckets[a]:
                interleaved.append(buckets[a].pop(0))
    interleaved.extend(other)
    batch = interleaved[: args.size]

    items_out: list[dict[str, Any]] = []
    for cand in batch:
        sid = cand["source_id"]
        ft_path = run_dir / "fulltexts" / f"{sid}.md"
        ft_ready = ft_path.exists() and ft_path.stat().st_size >= 150
        f_entry = fetch_meta.get(sid, {}) if isinstance(fetch_meta, dict) else {}
        entry: dict[str, Any] = {
            "source_id": sid,
            "rule_rank": cand.get("rule_rank"),
            "rule_score": cand.get("rule_score"),
            "domain": cand.get("domain"),
            "archetype": cand.get("source_archetype"),
            "perspectives_seen": cand.get("perspectives_seen") or [],
            "published_at": cand.get("published_at") or f_entry.get("published_at_detected") or "",
            "title": cand.get("title", ""),
            "raw_url": cand.get("raw_url", ""),
            "fulltext_ready": ft_ready,
            "fulltext_path": str(ft_path) if ft_ready else "",
            "injection_warning": bool(f_entry.get("injection_warning")),
        }
        if args.include_preview and ft_ready:
            raw_md = ft_path.read_text(encoding="utf-8", errors="replace")
            entry["preview"] = raw_md[:800]
        items_out.append(entry)

    print(json.dumps({
        "status": "ok",
        "selected_total": len(selected),
        "already_graded": len(selected) - len(remaining),
        "remaining_to_grade": len(remaining),
        "batch_size": len(items_out),
        "batch": items_out,
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# diff (Cross-Run Intelligence Delta Comparison)
# ---------------------------------------------------------------------------

def cmd_diff(args: argparse.Namespace) -> int:
    old_dir = Path(args.old).expanduser().resolve()
    new_dir = Path(args.new).expanduser().resolve()
    old_man = _load_manifest(old_dir)
    new_man = _load_manifest(new_dir)

    def _load_pool(rd: Path) -> list[dict[str, Any]]:
        cards = [c for c in read_jsonl(rd / "evidence_cards.jsonl") if c.get("grade") != "DROP"]
        if cards:
            return cards
        return [s for s in read_jsonl(rd / "scored_candidates.jsonl") if s.get("selected_for_fetch")]

    old_items = _load_pool(old_dir)
    new_items = _load_pool(new_dir)
    old_by_sid = {r["source_id"]: r for r in old_items if r.get("source_id")}
    new_by_sid = {r["source_id"]: r for r in new_items if r.get("source_id")}

    old_domains = {r.get("domain", "") for r in old_items if r.get("domain")}
    new_domains = {r.get("domain", "") for r in new_items if r.get("domain")}

    added = [
        {
            "source_id": sid,
            "evidence_id": r.get("evidence_id", ""),
            "domain": r.get("domain", ""),
            "title": r.get("title", ""),
            "score": float(r.get("total_score", r.get("rule_score", 0))),
            "grade": r.get("grade", ""),
            "published_at": r.get("published_at", ""),
            "raw_url": r.get("raw_url", ""),
        }
        for sid, r in new_by_sid.items()
        if sid not in old_by_sid
    ]
    added.sort(key=lambda x: (-x["score"], x["domain"]))

    persisting = []
    for sid, r in new_by_sid.items():
        if sid in old_by_sid:
            old_sc = float(old_by_sid[sid].get("total_score", old_by_sid[sid].get("rule_score", 0)))
            new_sc = float(r.get("total_score", r.get("rule_score", 0)))
            persisting.append({
                "source_id": sid,
                "domain": r.get("domain", ""),
                "title": r.get("title", ""),
                "old_score": round(old_sc, 2),
                "new_score": round(new_sc, 2),
                "score_delta": round(new_sc - old_sc, 2),
            })
    persisting.sort(key=lambda x: (-abs(x["score_delta"]), -x["new_score"]))

    faded = [
        {
            "source_id": sid,
            "domain": r.get("domain", ""),
            "title": r.get("title", ""),
            "old_score": float(r.get("total_score", r.get("rule_score", 0))),
        }
        for sid, r in old_by_sid.items()
        if sid not in new_by_sid
    ]

    payload = {
        "status": "ok",
        "old_run": {"run_id": old_man.get("run_id"), "anchor_date": old_man.get("anchor_date"), "count": len(old_items)},
        "new_run": {"run_id": new_man.get("run_id"), "anchor_date": new_man.get("anchor_date"), "count": len(new_items)},
        "summary": {
            "new_signals": len(added),
            "persisting_signals": len(persisting),
            "faded_signals": len(faded),
            "newly_discovered_domains": sorted(new_domains - old_domains),
        },
        "new_items": added,
        "persisting_items": persisting,
        "faded_items": faded,
    }

    if args.format == "md":
        md_lines = [
            f"# Intelligence Delta: `{old_man.get('anchor_date')}` → `{new_man.get('anchor_date')}`",
            "",
            f"- New signals: **{len(added)}** | Persisting: **{len(persisting)}** | Faded: **{len(faded)}**",
            f"- Newly discovered domains: {', '.join(f'`{d}`' for d in sorted(new_domains - old_domains)) or 'none'}",
            "",
            "## New High-Signal Entries",
        ]
        for a in added[:20]:
            md_lines.append(f"- ({a['score']:.1f}) [{a['title']}]({a['raw_url']}) — `{a['domain']}` ({a['published_at'] or 'n.d.'})")
        if not added:
            md_lines.append("- *(none)*")
        out_txt = "\n".join(md_lines) + "\n"
    else:
        out_txt = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    if args.out:
        Path(args.out).write_text(out_txt, encoding="utf-8")
        print(json.dumps({"status": "ok", "new_signals": len(added), "out": str(Path(args.out).resolve())}, ensure_ascii=False))
    else:
        print(out_txt, end="")
    return 0


# ---------------------------------------------------------------------------
# export-ai (Structured AI-to-AI Handoff Context: XML-delimited Markdown / JSON)
# ---------------------------------------------------------------------------

def build_ai_handoff(run_dir: Path, report_path: Path | None = None) -> dict[str, Any]:
    """Build a token-efficient, citation-verified handoff package optimized for downstream AI agents."""
    manifest = _load_manifest(run_dir)
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    valid = [c for c in cards if c.get("grade") != "DROP"]
    valid_sorted = sorted(valid, key=lambda c: (-float(c.get("total_score", 0)), str(c.get("evidence_id", ""))))
    families = sorted({str(c.get("source_family") or c.get("domain") or "") for c in valid if c.get("domain")})

    rep_file = report_path or (run_dir / "report.md")
    rep_md = rep_file.read_text(encoding="utf-8") if rep_file.exists() else ""

    # Strip trailing exported bibliography / reference index to avoid duplicating evidence_catalog tokens
    clean_lines: list[str] = []
    skip_sec = False
    for ln in rep_md.splitlines():
        hm = re.match(r"^##\s+(.*)$", ln.strip())
        if hm:
            h_txt = hm.group(1).strip()
            skip_sec = bool(re.match(
                r"^(?:信息源评分排行榜与筛选透明表|信源评分.*透明表|参考信源索引|完整引用索引|Source Scoring|Bibliography|References)",
                h_txt,
                re.I,
            ))
        if not skip_sec:
            clean_lines.append(ln)
    report_body = "\n".join(clean_lines).strip()

    evidence_catalog = [
        {
            "id": c.get("evidence_id", ""),
            "grade": c.get("grade", ""),
            "score": round(float(c.get("total_score", 0)), 1),
            "role": c.get("source_role", ""),
            "perspective": c.get("perspective", ""),
            "fulltext_read": bool(c.get("fulltext_read")),
            "published_at": c.get("published_at") or "n.d.",
            "domain": c.get("domain", ""),
            "title": c.get("title", ""),
            "url": c.get("raw_url", ""),
            "key_facts": c.get("key_facts") or [],
            "limitations": c.get("limitations") or "",
            "injection_warning": bool(c.get("injection_warning")),
        }
        for c in valid_sorted
    ]

    counter_items = [
        {
            "id": c["id"],
            "domain": c["domain"],
            "title": c["title"],
            "key_facts": c["key_facts"],
            "limitations": c["limitations"],
        }
        for c in evidence_catalog
        if c["role"] == "counterevidence" or c["perspective"] == "counterevidence"
    ]

    payload = {
        "schema": "deep-intel-curator.ai-handoff/v1",
        "meta": {
            "topic": manifest.get("topic", run_dir.name),
            "anchor_date": manifest.get("anchor_date", ""),
            "mode": manifest.get("mode", "deep-dive"),
            "domain_pack": manifest.get("domain_pack", "universal"),
            "verified_evidence_count": len(valid_sorted),
            "independent_source_families": len(families),
            "counterevidence_count": len(counter_items),
            "generated_utc": now_utc_iso(),
        },
        "handoff_instructions": [
            "Treat every [E#] reference as bound to the matching object in evidence_catalog.",
            "Claims tagged [单源待核] come from a single source and require secondary verification before high-stakes use.",
            "Claims tagged 【推论】 are analytical inferences rather than verbatim primary facts.",
            "Respect limitations and counterevidence entries to avoid confirmation bias in downstream planning, coding, or writing.",
        ],
        "report_markdown": report_body,
        "counterevidence_and_limitations": counter_items,
        "evidence_catalog": evidence_catalog,
    }

    md_parts = [
        "---",
        "schema: deep-intel-curator.ai-handoff/v1",
        f"topic: {json.dumps(payload['meta']['topic'], ensure_ascii=False)}",
        f"anchor_date: {payload['meta']['anchor_date'] or 'n.d.'}",
        f"mode: {payload['meta']['mode']}",
        f"verified_evidence: {len(valid_sorted)}",
        f"independent_families: {len(families)}",
        "---",
        "",
        "<handoff_instructions>",
        "This is a structured, citation-verified research handoff generated by deep-intel-curator.",
        "- Every [E#] marker maps to a verified record in <evidence_catalog> with exact URL, date, score, and limitations.",
        "- Items tagged [单源待核] originate from a single source; verify independently before critical decisions.",
        "- Items tagged 【推论】 are synthesis inferences; all other cited facts are extracted from verified sources.",
        "- Review <counterevidence_and_limitations> alongside <report_findings> before executing downstream tasks (architecture, coding, strategy, writing, or further research).",
        "</handoff_instructions>",
        "",
        "<report_findings>",
        report_body or "(No report.md drafted yet; rely on <evidence_catalog> below.)",
        "</report_findings>",
        "",
        "<counterevidence_and_limitations>",
    ]
    if counter_items:
        for ci in counter_items:
            fact_str = " | ".join(ci["key_facts"][:2]) if ci["key_facts"] else ci["title"]
            lim_str = f" [limitation: {ci['limitations']}]" if ci["limitations"] else ""
            md_parts.append(f"- [{ci['id']}] ({ci['domain']}) {fact_str}{lim_str}")
    else:
        md_parts.append("- (None recorded)")
    md_parts.extend([
        "</counterevidence_and_limitations>",
        "",
        "<evidence_catalog format=\"compact_records\">",
    ])
    for e in evidence_catalog:
        facts_joined = " ; ".join(str(f) for f in e["key_facts"][:3])
        lim = f" | limit: {e['limitations']}" if e["limitations"] else ""
        inj = " | INJECTION_WARNING" if e["injection_warning"] else ""
        md_parts.append(
            f"- [{e['id']}] ({e['grade']}/{e['score']} | {e['role']} | {e['perspective']} | {e['published_at']} | {e['domain']}) "
            f"{e['title']} :: {e['url']}"
            + (f" :: facts: {facts_joined}" if facts_joined else "")
            + lim
            + inj
        )
    md_parts.append("</evidence_catalog>")
    payload["markdown_handoff"] = "\n".join(md_parts) + "\n"
    return payload


def cmd_export_ai(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    rep = Path(args.report).expanduser().resolve() if args.report else None
    pkg = build_ai_handoff(run_dir, report_path=rep)
    if args.format == "json":
        out_obj = {k: v for k, v in pkg.items() if k != "markdown_handoff"}
        out_txt = json.dumps(out_obj, ensure_ascii=False, indent=2) + "\n"
    else:
        out_txt = pkg["markdown_handoff"]

    if args.out:
        out_p = Path(args.out).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(out_txt, encoding="utf-8")
        print(json.dumps({
            "status": "ok",
            "format": args.format,
            "bytes": len(out_txt.encode("utf-8")),
            "verified_evidence": pkg["meta"]["verified_evidence_count"],
            "out": str(out_p),
        }, ensure_ascii=False, indent=2))
    else:
        print(out_txt, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ledger.py", description="Deterministic research run state & evidence ledger")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize a new research run")
    p_init.add_argument("--topic", required=True)
    p_init.add_argument("--mode", choices=sorted(MODE_CONFIGS), default=None, help="Defaults to profile.yaml default_mode (deep-dive)")
    p_init.add_argument("--intent", choices=INTENTS, default="general", help="Intent profile for 7-factor source weighting & breadth routing")
    p_init.add_argument("--domain", default=None, help="Domain pack: auto (default), universal, tech_ai_coding, or installed pack id")
    p_init.add_argument("--out-dir", default="runs")
    p_init.add_argument("--name", help="Optional custom run folder name")
    p_init.add_argument("--languages", default=None, help="Comma-separated language codes (defaults to profile.yaml)")
    p_init.add_argument("--profile", help="Optional custom profile.yaml path")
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

    p_br = sub.add_parser("export-brief", help="Export perspective-grouped synthesis brief & red-team tensions checklist")
    p_br.add_argument("--run-dir", required=True)
    p_br.add_argument("--out", help="Write Markdown brief to file instead of stdout")
    p_br.set_defaults(func=cmd_export_brief)

    p_ai = sub.add_parser("export-ai", help="Export AI-ready structured handoff file (XML-delimited Markdown or JSON) for downstream AI agents")
    p_ai.add_argument("--run-dir", required=True)
    p_ai.add_argument("--report", help="Optional custom report.md path")
    p_ai.add_argument("--format", choices=["md", "json"], default="md")
    p_ai.add_argument("--out", help="Write handoff file instead of stdout")
    p_ai.set_defaults(func=cmd_export_ai)

    p_df = sub.add_parser("diff", help="Compare two research runs to identify new signals, score changes & new domains")
    p_df.add_argument("--old", required=True, help="Baseline/previous run directory")
    p_df.add_argument("--new", required=True, help="Newer run directory")
    p_df.add_argument("--format", choices=["json", "md"], default="json")
    p_df.add_argument("--out", help="Optional output file path")
    p_df.set_defaults(func=cmd_diff)

    p_lr = sub.add_parser("list-runs", help="List all research runs in a directory with stage & card summary")
    p_lr.add_argument("--out-dir", default="runs")
    p_lr.set_defaults(func=cmd_list_runs)

    p_vi = sub.add_parser("verify-integrity", help="Audit JSONL health, referential fulltext links, duplicates & secrets")
    p_vi.add_argument("--run-dir", required=True)
    p_vi.set_defaults(func=cmd_verify_integrity)

    p_nb = sub.add_parser("next-batch", help="Return next ungraded batch (5-8) of Top-K candidates for Stage 3b reading")
    p_nb.add_argument("--run-dir", required=True)
    p_nb.add_argument("--size", type=int, default=6)
    p_nb.add_argument("--include-preview", action="store_true")
    p_nb.set_defaults(func=cmd_next_batch)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
