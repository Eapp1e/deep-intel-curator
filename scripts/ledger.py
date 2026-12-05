#!/usr/bin/env python3
"""Deterministic Research Ledger & Run State Manager.

CLI subcommands: init, register-sources, plan, add-hop, ingest, add-evidence, status,
export-bib, export-brief, export-ai, diff, list-runs, verify-integrity, next-batch, finalize.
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
    load_json_input,
    load_profile,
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

ensure_utf8_stdio()

FACTORS_7 = ("authority", "comprehensiveness", "discussion_volume", "info_volume", "signal_to_noise", "timeliness", "verifiability")
BIB_STRIP_RE = re.compile(r"^(?:信息源评分排行榜与筛选透明表|信源评分.*透明表|参考信源索引|完整引用索引|Source Scoring|Bibliography|References)", re.I)


def _load_manifest(run_dir: Path) -> dict[str, Any]:
    path = run_state_dir(run_dir) / "run_manifest.json"
    if not path.exists():
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}. Run `ledger.py init` first.")
    return read_json(path)


def _save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    write_json(run_state_dir(run_dir) / "run_manifest.json", manifest)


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
    profile = load_profile(Path(args.profile)) if args.profile else load_profile()
    mode = args.mode or str(profile.get("default_mode") or "deep-dive")
    if mode not in MODE_CONFIGS:
        mode = "deep-dive"
    raw_langs = args.languages.split(",") if args.languages else (profile.get("default_languages") or ["zh", "en"])
    langs = [str(l).strip() for l in raw_langs if str(l).strip()] or ["zh", "en"]
    domain_pack = detect_domain_pack(args.topic, args.domain or str(profile.get("default_domain") or "auto"))
    mode_cfg = dict(MODE_CONFIGS[mode])

    manifest = {
        "schema_version": "2.3.0", "layout": "workspace_v2", "state_dir": WORKSPACE_DIR_NAME,
        "run_id": run_name, "topic": args.topic, "mode": mode, "intent": args.intent,
        "domain_pack": domain_pack, "discovered_sources_count": 0, "languages": langs, "anchor_date": anchor_date,
        "created_utc": now_utc_iso(), "current_stage": "stage_0_anchored", "delta_rounds_completed": 0,
        "report_retries_completed": 0, "coverage_override_used": False, "thresholds": mode_cfg,
        "artifacts": {
            "readme": "README.md", "report": "report.md", "visual_report": "report_visual.html",
            "discovered_sources": f"{WORKSPACE_DIR_NAME}/discovered_sources.json",
            "query_matrix": f"{WORKSPACE_DIR_NAME}/query_matrix.json",
            "hops": f"{WORKSPACE_DIR_NAME}/hops.jsonl",
            "raw_items": f"{WORKSPACE_DIR_NAME}/raw_items.jsonl",
            "scored_candidates": f"{WORKSPACE_DIR_NAME}/scored_candidates.jsonl",
            "dropped_items": f"{WORKSPACE_DIR_NAME}/dropped_items.jsonl",
            "fetch_manifest": f"{WORKSPACE_DIR_NAME}/fetch_manifest.json",
            "evidence_cards": f"{WORKSPACE_DIR_NAME}/evidence_cards.jsonl",
        },
    }
    _save_manifest(run_dir, manifest)
    write_json(state / "discovered_sources.json", {"topic": args.topic, "domain_pack": domain_pack, "sources": []})
    write_json(state / "query_matrix.json", {"topic": args.topic, "anchor_date": anchor_date, "intent": args.intent, "domain_pack": domain_pack, "queries": []})
    for fn in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "dropped_items.jsonl", "evidence_cards.jsonl"):
        (state / fn).write_text("", encoding="utf-8")
    readme_path = write_run_readme(run_dir)

    print(json.dumps({
        "status": "ok", "run_dir": str(run_dir), "workspace_dir": str(state), "tmp_dir": str(state / "tmp"),
        "readme_path": str(readme_path), "anchor_date": anchor_date, "mode": mode, "intent": args.intent,
        "languages": langs, "domain_pack": domain_pack, "dynamic_source_discovery_required": (domain_pack == "universal"),
        "required_perspectives": mode_cfg["required_perspectives"], "min_raw_candidates": mode_cfg["min_raw_candidates"],
        "min_archetypes": mode_cfg["min_archetypes"], "min_independent_domains": mode_cfg["min_independent_domains"],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_register_sources(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    disc_path = run_state_dir(run_dir) / "discovered_sources.json"
    current = read_json(disc_path, {"topic": manifest["topic"], "domain_pack": manifest.get("domain_pack", "universal"), "sources": []})
    if not isinstance(current, dict):
        current = {}
    existing = {str(s.get("domain", "")).lower(): s for s in (current.get("sources") or []) if isinstance(s, dict) and s.get("domain")}

    payload = load_json_input(args)
    rows = payload["sources"] if isinstance(payload, dict) and "sources" in payload else (payload if isinstance(payload, list) else [payload])
    if not rows:
        raise SystemExit("ERROR: register-sources payload must be a non-empty list of source objects.")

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

    all_sources = list(existing.values())
    arch_dist: dict[str, int] = {}
    for s in all_sources:
        arch_dist[s["archetype"]] = arch_dist.get(s["archetype"], 0) + 1
    write_json(disc_path, {"topic": manifest["topic"], "domain_pack": manifest.get("domain_pack", "universal"), "updated_utc": now_utc_iso(), "sources": all_sources})
    manifest["discovered_sources_count"] = len(all_sources)
    if manifest.get("current_stage") == "stage_0_anchored":
        manifest["current_stage"] = "stage_1a_sources_discovered"
    _save_manifest(run_dir, manifest)
    print(json.dumps({"status": "ok", "added": added, "updated": updated, "total_discovered_sources": len(all_sources), "archetypes": arch_dist, "file": str(disc_path)}, ensure_ascii=False, indent=2))
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    required = set(manifest["thresholds"]["required_perspectives"])
    payload = load_json_input(args)
    queries = payload["queries"] if isinstance(payload, dict) and "queries" in payload else payload
    if not isinstance(queries, list) or not queries:
        raise SystemExit("ERROR: plan payload must be a non-empty JSON array of query objects.")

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
    if missing and not args.allow_partial:
        print(json.dumps({"status": "rejected", "error": "Query matrix missing required orthogonal perspectives for this mode.", "missing_perspectives": missing, "covered_perspectives": sorted(covered)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2

    state = run_state_dir(run_dir)
    write_json(state / "query_matrix.json", {"topic": manifest["topic"], "anchor_date": manifest["anchor_date"], "updated_utc": now_utc_iso(), "covered_perspectives": sorted(covered), "languages_covered": sorted(langs), "queries": normalized})
    manifest["current_stage"] = "stage_1_planned"
    _save_manifest(run_dir, manifest)
    print(json.dumps({"status": "ok", "query_count": len(normalized), "covered_perspectives": sorted(covered), "languages_covered": sorted(langs), "warnings": [f"Missing perspectives: {missing}"] if missing else []}, ensure_ascii=False, indent=2))
    return 0


def cmd_add_hop(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    hops = read_jsonl(state / "hops.jsonl")
    hop_num = args.hop if args.hop is not None else (len(hops) + 1)
    existing_nums = {int(h.get("hop", -1)) for h in hops}
    if hop_num in existing_nums:
        raise SystemExit(f"ERROR: hop {hop_num} already exists.")
    if args.parent_hop is not None and (args.parent_hop == hop_num or args.parent_hop not in existing_nums):
        raise SystemExit(f"ERROR: invalid parent_hop {args.parent_hop}.")

    append_jsonl(state / "hops.jsonl", {
        "hop": hop_num, "timestamp_utc": now_utc_iso(), "parent_hop": args.parent_hop, "hop_type": args.hop_type,
        "perspective": args.perspective, "channel": args.channel, "query": args.query,
        "hits_count": args.hits_count, "summary": args.summary or "", "status": args.status,
    })
    if args.hop_type == "delta":
        manifest["delta_rounds_completed"] = int(manifest.get("delta_rounds_completed", 0)) + 1
    manifest["current_stage"] = "stage_2_harvesting"
    _save_manifest(run_dir, manifest)
    print(json.dumps({"status": "ok", "hop": hop_num, "total_hops": len(hops) + 1}, ensure_ascii=False))
    return 0


def _normalize_raw_item(raw: dict[str, Any], default_channel: str, default_perspective: str) -> dict[str, Any] | None:
    url = str(raw.get("url") or raw.get("raw_url") or raw.get("link") or "").strip()
    if not url:
        return None
    canonical = canonicalize_locator(url)
    channel = str(raw.get("channel") or raw.get("source") or default_channel).strip().lower()
    persp = str(raw.get("perspective") or default_perspective).strip()
    if persp not in PERSPECTIVES:
        persp = default_perspective
    eng = raw.get("engagement") if isinstance(raw.get("engagement"), dict) else {}
    if not eng and (heat := str(raw.get("heat") or "").strip()) and (m := re.search(r"([\d,.]+)\s*([kKmM]?)", heat)):
        mult = {"k": 1000, "m": 1_000_000}.get(m.group(2).lower(), 1)
        eng = {"score": int(float(m.group(1).replace(",", "")) * mult)}
    return {
        "source_id": compute_source_id(canonical), "canonical_locator": canonical, "raw_url": url,
        "domain": extract_domain(url) or extract_domain(canonical), "source_family": extract_source_family(url, raw.get("publisher")),
        "title": str(raw.get("title") or "").strip(), "snippet": str(raw.get("snippet") or raw.get("summary") or raw.get("description") or "").strip()[:1200],
        "author": str(raw.get("author") or "").strip(), "publisher": str(raw.get("publisher") or raw.get("source_name") or "").strip(),
        "published_at": str(raw.get("published_at") or raw.get("date") or raw.get("time") or "").strip(),
        "lang": str(raw.get("lang") or "").strip().lower(), "channels_seen": [channel], "perspectives_seen": [persp],
        "stream_ranks": {f"{channel}:{persp}": int(raw.get("rank", 1))}, "engagement": eng, "corroboration_count": 1, "ingested_utc": now_utc_iso(),
    }


def cmd_ingest(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    raw_path = run_state_dir(run_dir) / "raw_items.jsonl"
    parsed = load_json_input(args, allow_jsonl=True)
    incoming = parsed.get("items", [parsed]) if isinstance(parsed, dict) else parsed
    if not incoming:
        print(json.dumps({"status": "ok", "added": 0, "merged_duplicates": 0, "total_unique_raw": len(read_jsonl(raw_path))}))
        return 0

    existing = read_jsonl(raw_path)
    by_id = {r["source_id"]: r for r in existing}
    added = merged = skipped = 0
    for idx, raw in enumerate(incoming, 1):
        norm = _normalize_raw_item({**raw, "rank": raw.get("rank", idx)}, args.channel, args.perspective)
        if norm is None:
            skipped += 1
            continue
        sid = norm["source_id"]
        if sid not in by_id:
            by_id[sid] = norm
            existing.append(norm)
            added += 1
        else:
            ex = by_id[sid]
            for list_k in ("channels_seen", "perspectives_seen"):
                for val in norm[list_k]:
                    if val not in ex[list_k]:
                        ex[list_k].append(val)
            for sk, rk in norm["stream_ranks"].items():
                if sk not in ex["stream_ranks"] or rk < ex["stream_ranks"][sk]:
                    ex["stream_ranks"][sk] = rk
            for text_k in ("title", "snippet"):
                if len(norm[text_k]) > len(ex.get(text_k, "")):
                    ex[text_k] = norm[text_k]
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
    print(json.dumps({"status": "ok", "added": added, "merged_duplicates": merged, "skipped_invalid": skipped, "total_unique_raw": len(existing), "unique_domains": len({r["domain"] for r in existing if r.get("domain")})}, ensure_ascii=False, indent=2))
    return 0


def _clamp_score(val: Any, hi: float, name: str) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise SystemExit(f"ERROR: {name} must be a number in [0, {hi}].")
    if not (0 <= num <= hi):
        raise SystemExit(f"ERROR: {name}={num} out of range [0, {hi}].")
    return round(num, 2)


def cmd_add_evidence(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    payload = load_json_input(args)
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
            raise SystemExit("ERROR: Evidence item requires either 'source_id' or 'url'.")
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

        ft_path = state / "fulltexts" / f"{sid}.md"
        ft_exists = ft_path.exists() and ft_path.stat().st_size >= 150
        via_browser = bool(item.get("fulltext_via_browser_or_local"))
        ft_read = bool(item.get("fulltext_read", ft_exists))
        if ft_read and not ft_exists and not via_browser:
            warnings.append(f"{sid}: fulltext_read=true asserted without fulltexts/{sid}.md on disk.")

        ig = _clamp_score(item.get("information_gain", 0), 20.0, "information_gain")
        rigor = _clamp_score(item.get("evidence_rigor", 0), 15.0, "evidence_rigor")
        depth = _clamp_score(item.get("depth_actionability", 0), 15.0, "depth_actionability")
        if not ft_read and rigor > 8.0:
            warnings.append(f"{sid}: fulltext_read=false -> auto-capped evidence_rigor from {rigor} to 8.0 per scoring-rubric.md.")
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
            warnings.append(f"{eid} ({sid}): possible secret/token detected; redact before sharing!")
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


def cmd_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    matrix = read_json(state / "query_matrix.json", {"queries": []})
    hops, raw_items, scored, cards = (read_jsonl(state / f) for f in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "evidence_cards.jsonl"))
    grades = {"S": 0, "A": 0, "B": 0, "DROP": 0}
    roles: dict[str, int] = {}
    persps: dict[str, int] = {}
    families: set[str] = set()
    sa_ft = sa_tot = 0
    for c in cards:
        g = c.get("grade", "DROP")
        grades[g] = grades.get(g, 0) + 1
        if g != "DROP":
            families.add(c.get("source_family") or c.get("domain", ""))
            roles[c.get("source_role", "secondary")] = roles.get(c.get("source_role", "secondary"), 0) + 1
            persps[c.get("perspective", "domain_analysis")] = persps.get(c.get("perspective", "domain_analysis"), 0) + 1
        if g in {"S", "A"}:
            sa_tot += 1
            sa_ft += bool(c.get("fulltext_read"))
    ft_files = list((state / "fulltexts").glob("*.md")) if (state / "fulltexts").exists() else []
    disc_cnt = len((read_json(state / "discovered_sources.json", {"sources": []}) or {}).get("sources") or [])
    pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")

    if pack == "universal" and disc_cnt < 4 and not matrix.get("queries"):
        nxt = "Run Stage 1a: `registry_cli.py discover-plan`, search domain authorities, then `ledger.py register-sources`."
    elif not matrix.get("queries"):
        nxt = "Run `registry_cli.py breadth-plan --run-dir <run_dir>` then `ledger.py plan`."
    elif not raw_items:
        nxt = "Execute Channel A (`harvester.py`) + Channel B (`search_web` site sweeps) and run `ledger.py ingest`."
    elif not scored:
        nxt = "Run `scorer.py score --run-dir <run_dir>` for 7-factor scoring, dedup, RRF, and breadth-balanced Top-K."
    elif not ft_files:
        nxt = "Run `fetcher.py fetch --run-dir <run_dir>` to extract fulltext Markdown for Top-K candidates." if manifest.get("current_stage") == "stage_2_breadth_passed" else "Run `gate_check.py --stage breadth --run-dir <run_dir>`, then `fetcher.py fetch --run-dir <run_dir>`."
    elif not cards:
        nxt = "Read extracted fulltexts in batches of 5-8 and call `ledger.py add-evidence`."
    else:
        nxt = "Run `gate_check.py --stage coverage --run-dir <run_dir>` before writing report.md."

    print(json.dumps({
        "run_id": manifest["run_id"], "topic": manifest["topic"], "mode": manifest["mode"], "intent": manifest.get("intent", "general"),
        "domain_pack": pack, "workspace_dir": str(state), "discovered_sources_count": disc_cnt, "anchor_date": manifest["anchor_date"], "current_stage": manifest["current_stage"],
        "queries_planned": len(matrix.get("queries", [])), "hops_recorded": len(hops), "raw_items": len(raw_items),
        "scored_candidates": len(scored), "selected_for_fetch": sum(1 for s in scored if s.get("selected_for_fetch")),
        "fulltexts_downloaded": len(ft_files), "evidence_cards": len(cards), "grades": grades,
        "valid_independent_families": len(families), "roles": roles, "perspectives_covered": persps,
        "sa_fulltext_ratio": round(sa_ft / sa_tot, 2) if sa_tot else 0.0, "next_suggested_step": nxt,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_export_bib(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    cards, dropped_auto = read_jsonl(state / "evidence_cards.jsonl"), read_jsonl(state / "dropped_items.jsonl")
    kept = sorted([c for c in cards if c.get("grade") != "DROP"], key=lambda c: (-float(c.get("total_score", 0)), c["evidence_id"]))
    dropped_llm = [c for c in cards if c.get("grade") == "DROP"]
    lines = [
        "## 信息源评分排行榜与筛选透明表", "", "### 入选高价值信源（按综合总分排序）", "",
        "| ID | 等级 | 总分 (规则+深度) | 角色 | 视角 | 全文精读 | 标题与来源 |",
        "| :--- | :---: | :---: | :--- | :--- | :---: | :--- |",
    ]
    for c in kept:
        title = c.get("title", "Untitled").replace("|", "\\|")
        inj = " [含疑似注入文本已隔离]" if c.get("injection_warning") else ""
        lines.append(f"| [{c['evidence_id']}] | **{c['grade']}** | {c['total_score']:.1f} ({c['rule_score']:.1f}+{c['semantic_score']:.1f}) | `{c['source_role']}` | `{c['perspective']}` | {'是' if c.get('fulltext_read') else '否'} | [{title}]({c.get('raw_url', '')}) (`{c.get('domain', '')}`){inj} |")
    lines.extend(["", "### 淘汰与降噪统计", "", f"- 规则层自动过滤（黑名单 / 近重复去重）：**{len(dropped_auto)}** 条", f"- 精读阶段低分淘汰（总分 < 55）：**{len(dropped_llm)}** 条"])
    if dropped_llm:
        lines.extend(["", "典型淘汰样本：", *(f"- `{d.get('domain', '')}` — {d.get('title', '')[:60]}（总分 {d['total_score']:.1f}，原因：{d.get('drop_reason') or '信息增量低'}）" for d in dropped_llm[:8])])
    lines.extend(["", "## 参考信源索引", ""])
    for c in sorted(kept, key=lambda x: int(x["evidence_id"][1:])):
        inj_note = " ⚠️ 检测到疑似 Prompt Injection，已作不可信数据隔离" if c.get("injection_warning") else ""
        lines.append(f"- [{c['evidence_id']}] ({c.get('published_at') or 'n.d.'}, {c['grade']}级/{c['total_score']:.1f}分) [{c['title']}]({c['raw_url']}) — `{c['domain']}`{inj_note}")
    output = "\n".join(lines) + "\n"
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(output, encoding="utf-8")
    else:
        print(output)
    return 0


def cmd_export_brief(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    kept = sorted([c for c in read_jsonl(state / "evidence_cards.jsonl") if c.get("grade") != "DROP"], key=lambda c: (-float(c.get("total_score", 0)), c["evidence_id"]))
    s_cards = [c for c in kept if c.get("grade") == "S"]
    counter = [c for c in kept if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence"]
    inj = [c for c in kept if c.get("injection_warning")]
    families = {c.get("source_family") or c.get("domain", "") for c in kept if c.get("domain")}
    pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")

    lines = [
        f"# Synthesis Brief — {manifest.get('topic', run_dir.name)}", "",
        f"- Mode: `{manifest.get('mode')}` | Domain Pack: `{pack}` | Anchor: `{manifest.get('anchor_date')}`",
        f"- Valid Evidence: **{len(kept)}** (S: {len(s_cards)}, A: {sum(1 for c in kept if c.get('grade') == 'A')}, B: {sum(1 for c in kept if c.get('grade') == 'B')}) | Independent Families: **{len(families)}** | Counterevidence: **{len(counter)}**", "",
    ]
    if inj:
        lines.extend(["## Untrusted-Source Prompt-Injection Alerts (MUST Disclose in Report)", *(f"- **[{c['evidence_id']}]** `{c.get('domain')}` — {c.get('title')} (hits: `{c.get('injection_hits')}`)" for c in inj), ""])
    if s_cards:
        lines.append("## S-Tier Core Pillars (Ensure All Are Grounded in Report Body)")
        for c in s_cards:
            lines.append(f"- **[{c['evidence_id']}]** ({c['total_score']:.1f}, `{c.get('domain')}`, {c.get('published_at') or 'n.d.'}) {c.get('title')}")
            lines.extend(f"  - Fact: {f}" for f in (c.get("key_facts") or [])[:3])
            lines.extend(f'  - Quote: "{q}"' for q in (c.get("quotes") or [])[:1])
        lines.append("")
    lines.append("## Evidence Grouped by Orthogonal Perspective")
    for p in PERSPECTIVES:
        grp = [c for c in kept if c.get("perspective") == p]
        lines.append(f"### `{p}` ({len(grp)})")
        lines.extend([f"- **[{c['evidence_id']}]** [{c['grade']}/{c['total_score']:.1f}] `{c.get('domain')}` ({c.get('published_at') or 'n.d.'}) — {c.get('title')} :: {' ; '.join((c.get('key_facts') or [])[:2]) or '(no key facts)'}" for c in grp] or ["- *(none — gap to disclose or fill)*"])
        lines.append("")
    lines.append("## Red-Team Tensions & Source Limitations")
    lims = [c for c in kept if c.get("limitations")]
    if not counter and not lims:
        lines.append("- *(no explicit limitations recorded)*")
    lines.extend(f"- **Counterevidence [{c['evidence_id']}]** (`{c.get('domain')}`): {' ; '.join((c.get('key_facts') or [])[:2])}" for c in counter)
    lines.extend(f"- **Limitation [{c['evidence_id']}]** (`{c.get('domain')}`): {c['limitations']}" for c in lims)
    emit_text_output("\n".join(lines) + "\n", args.out, {"status": "ok", "valid_cards": len(kept)})
    return 0


def cmd_list_runs(args: argparse.Namespace) -> int:
    base = Path(args.out_dir).expanduser().resolve()
    runs = []
    if base.exists():
        for ch in sorted(base.iterdir(), reverse=True):
            if not ch.is_dir():
                continue
            st = run_state_dir(ch)
            mp = st / "run_manifest.json"
            if not mp.exists():
                continue
            man = read_json(mp, {}) or {}
            cards = read_jsonl(st / "evidence_cards.jsonl")
            runs.append({
                "run_id": man.get("run_id", ch.name), "path": str(ch), "topic": man.get("topic", ""), "mode": man.get("mode", ""),
                "domain_pack": man.get("domain_pack") or detect_domain_pack(man.get("topic", ""), "auto"),
                "anchor_date": man.get("anchor_date", ""), "current_stage": man.get("current_stage", ""),
                "valid_cards": sum(1 for c in cards if c.get("grade") != "DROP"),
                "has_readme": (ch / "README.md").exists(),
                "has_report": (ch / "report.md").exists(), "has_visual_html": (ch / "report_visual.html").exists(),
            })
    print(json.dumps({"base_dir": str(base), "total_runs": len(runs), "runs": runs}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify_integrity(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    issues, corrupt = [], {}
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
            corrupt[fn] = bad
            issues.append(f"Corrupt JSONL line(s) in {fn}: {bad}")

    cards = read_jsonl(state / "evidence_cards.jsonl")
    seen_e, seen_s, missing_ft = set(), set(), []
    for c in cards:
        eid, sid = str(c.get("evidence_id") or ""), str(c.get("source_id") or "")
        if eid in seen_e:
            issues.append(f"Duplicate evidence_id: {eid}")
        if sid in seen_s:
            issues.append(f"Duplicate source_id in evidence_cards: {sid}")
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
    ok = not issues
    print(json.dumps({"status": "ok" if ok else "issues_found", "run_id": manifest.get("run_id"), "evidence_cards_checked": len(cards), "corrupt_jsonl_lines": corrupt, "issues": issues}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def cmd_next_batch(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = run_state_dir(run_dir)
    _load_manifest(run_dir)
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

    items_out = []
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
        items_out.append(row)
    print(json.dumps({"status": "ok", "selected_total": len(selected), "already_graded": len(selected) - len(remaining), "remaining_to_grade": len(remaining), "batch_size": len(items_out), "batch": items_out}, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    old_dir, new_dir = Path(args.old).expanduser().resolve(), Path(args.new).expanduser().resolve()
    old_man, new_man = _load_manifest(old_dir), _load_manifest(new_dir)
    _pool = lambda rd: [c for c in read_jsonl(run_state_dir(rd) / "evidence_cards.jsonl") if c.get("grade") != "DROP"] or [s for s in read_jsonl(run_state_dir(rd) / "scored_candidates.jsonl") if s.get("selected_for_fetch")]
    old_items, new_items = _pool(old_dir), _pool(new_dir)
    old_map = {r["source_id"]: r for r in old_items if r.get("source_id")}
    new_map = {r["source_id"]: r for r in new_items if r.get("source_id")}
    _sc = lambda r: float(r.get("total_score", r.get("rule_score", 0)))

    added = sorted(({"source_id": sid, "evidence_id": r.get("evidence_id", ""), "domain": r.get("domain", ""), "title": r.get("title", ""), "score": _sc(r), "grade": r.get("grade", ""), "published_at": r.get("published_at", ""), "raw_url": r.get("raw_url", "")} for sid, r in new_map.items() if sid not in old_map), key=lambda x: (-x["score"], x["domain"]))
    persisting = sorted(({"source_id": sid, "domain": r.get("domain", ""), "title": r.get("title", ""), "old_score": round(_sc(old_map[sid]), 2), "new_score": round(_sc(r), 2), "score_delta": round(_sc(r) - _sc(old_map[sid]), 2)} for sid, r in new_map.items() if sid in old_map), key=lambda x: (-abs(x["score_delta"]), -x["new_score"]))
    faded = [{"source_id": sid, "domain": r.get("domain", ""), "title": r.get("title", ""), "old_score": _sc(r)} for sid, r in old_map.items() if sid not in new_map]
    new_doms = sorted({r.get("domain", "") for r in new_items if r.get("domain")} - {r.get("domain", "") for r in old_items if r.get("domain")})

    if args.format == "md":
        lines = [
            f"# Intelligence Delta: `{old_man.get('anchor_date')}` → `{new_man.get('anchor_date')}`", "",
            f"- New signals: **{len(added)}** | Persisting: **{len(persisting)}** | Faded: **{len(faded)}**",
            f"- Newly discovered domains: {', '.join(f'`{d}`' for d in new_doms) or 'none'}", "", "## New High-Signal Entries",
            *([f"- ({a['score']:.1f}) [{a['title']}]({a['raw_url']}) — `{a['domain']}` ({a['published_at'] or 'n.d.'})" for a in added[:20]] or ["- *(none)*"]),
        ]
        out_txt = "\n".join(lines) + "\n"
    else:
        out_txt = json.dumps({
            "status": "ok", "old_run": {"run_id": old_man.get("run_id"), "anchor_date": old_man.get("anchor_date"), "count": len(old_items)},
            "new_run": {"run_id": new_man.get("run_id"), "anchor_date": new_man.get("anchor_date"), "count": len(new_items)},
            "summary": {"new_signals": len(added), "persisting_signals": len(persisting), "faded_signals": len(faded), "newly_discovered_domains": new_doms},
            "new_items": added, "persisting_items": persisting, "faded_items": faded,
        }, ensure_ascii=False, indent=2) + "\n"
    emit_text_output(out_txt, args.out, {"status": "ok", "new_signals": len(added)})
    return 0


def build_ai_handoff(run_dir: Path, report_path: Path | None = None) -> dict[str, Any]:
    """Build a token-efficient, citation-verified handoff package optimized for downstream AI agents."""
    state = run_state_dir(run_dir)
    manifest = _load_manifest(run_dir)
    valid = sorted([c for c in read_jsonl(state / "evidence_cards.jsonl") if c.get("grade") != "DROP"], key=lambda c: (-float(c.get("total_score", 0)), str(c.get("evidence_id", ""))))
    families = sorted({str(c.get("source_family") or c.get("domain") or "") for c in valid if c.get("domain")})
    rep_file = report_path or (run_dir / "report.md")
    rep_md = rep_file.read_text(encoding="utf-8") if rep_file.exists() else ""

    clean_lines, skip = [], False
    for ln in rep_md.splitlines():
        if hm := re.match(r"^##\s+(.*)$", ln.strip()):
            skip = bool(BIB_STRIP_RE.match(hm.group(1).strip()))
        if not skip:
            clean_lines.append(ln)
    report_body = "\n".join(clean_lines).strip()

    catalog = [
        {"id": c.get("evidence_id", ""), "grade": c.get("grade", ""), "score": round(float(c.get("total_score", 0)), 1), "role": c.get("source_role", ""), "perspective": c.get("perspective", ""), "fulltext_read": bool(c.get("fulltext_read")), "published_at": c.get("published_at") or "n.d.", "domain": c.get("domain", ""), "title": c.get("title", ""), "url": c.get("raw_url", ""), "key_facts": c.get("key_facts") or [], "limitations": c.get("limitations") or "", "injection_warning": bool(c.get("injection_warning"))}
        for c in valid
    ]
    counter = [{k: c[k] for k in ("id", "domain", "title", "key_facts", "limitations")} for c in catalog if c["role"] == "counterevidence" or c["perspective"] == "counterevidence"]
    payload: dict[str, Any] = {
        "schema": "deep-intel-curator.ai-handoff/v1",
        "meta": {"topic": manifest.get("topic", run_dir.name), "anchor_date": manifest.get("anchor_date", ""), "mode": manifest.get("mode", "deep-dive"), "domain_pack": manifest.get("domain_pack", "universal"), "verified_evidence_count": len(valid), "independent_source_families": len(families), "counterevidence_count": len(counter), "generated_utc": now_utc_iso()},
        "handoff_instructions": [
            "Treat every [E#] reference as bound to the matching object in evidence_catalog.",
            "Claims tagged [单源待核] come from a single source and require secondary verification before high-stakes use.",
            "Claims tagged 【推论】 are analytical inferences rather than verbatim primary facts.",
            "Respect limitations and counterevidence entries to avoid confirmation bias in downstream planning, coding, or writing.",
        ],
        "report_markdown": report_body, "counterevidence_and_limitations": counter, "evidence_catalog": catalog,
    }

    md_parts = [
        "---", "schema: deep-intel-curator.ai-handoff/v1", f"topic: {json.dumps(payload['meta']['topic'], ensure_ascii=False)}",
        f"anchor_date: {payload['meta']['anchor_date'] or 'n.d.'}", f"mode: {payload['meta']['mode']}",
        f"verified_evidence: {len(valid)}", f"independent_families: {len(families)}", "---", "",
        "<handoff_instructions>", "This is a structured, citation-verified research handoff generated by deep-intel-curator.",
        "- Every [E#] marker maps to a verified record in <evidence_catalog> with exact URL, date, score, and limitations.",
        "- Items tagged [单源待核] originate from a single source; verify independently before critical decisions.",
        "- Items tagged 【推论】 are synthesis inferences; all other cited facts are extracted from verified sources.",
        "- Review <counterevidence_and_limitations> alongside <report_findings> before executing downstream tasks.",
        "</handoff_instructions>", "", "<report_findings>", report_body or "(No report.md drafted yet; rely on <evidence_catalog> below.)", "</report_findings>", "",
        "<counterevidence_and_limitations>",
        *([f"- [{ci['id']}] ({ci['domain']}) {' | '.join(ci['key_facts'][:2]) if ci['key_facts'] else ci['title']}" + (f" [limitation: {ci['limitations']}]" if ci["limitations"] else "") for ci in counter] or ["- (None recorded)"]),
        "</counterevidence_and_limitations>", "", '<evidence_catalog format="compact_records">',
        *(
            f"- [{e['id']}] ({e['grade']}/{e['score']} | {e['role']} | {e['perspective']} | {e['published_at']} | {e['domain']}) {e['title']} :: {e['url']}"
            + (f" :: facts: {' ; '.join(str(f) for f in e['key_facts'][:3])}" if e["key_facts"] else "")
            + (f" | limit: {e['limitations']}" if e["limitations"] else "")
            + (" | INJECTION_WARNING" if e["injection_warning"] else "")
            for e in catalog
        ),
        "</evidence_catalog>",
    ]
    payload["markdown_handoff"] = "\n".join(md_parts) + "\n"
    return payload


def cmd_export_ai(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    pkg = build_ai_handoff(run_dir, report_path=Path(args.report).expanduser().resolve() if args.report else None)
    out_txt = json.dumps({k: v for k, v in pkg.items() if k != "markdown_handoff"}, ensure_ascii=False, indent=2) + "\n" if args.format == "json" else pkg["markdown_handoff"]
    emit_text_output(out_txt, args.out, {"status": "ok", "format": args.format, "bytes": len(out_txt.encode("utf-8")), "verified_evidence": pkg["meta"]["verified_evidence_count"]})
    if args.out and Path(args.out).expanduser().resolve().parent == run_dir:
        write_run_readme(run_dir)
    return 0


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
    try:
        src.rmdir()
    except OSError:
        shutil.rmtree(src, ignore_errors=True)


def cmd_finalize(args: argparse.Namespace) -> int:
    """Organize run folder so root holds only clean deliverables + README.md, isolating internals into `_workspace/`."""
    run_dir = Path(args.run_dir).expanduser().resolve()
    manifest = _load_manifest(run_dir)
    ws = run_dir / WORKSPACE_DIR_NAME
    ws.mkdir(parents=True, exist_ok=True)

    moved_to_ws: list[str] = []
    cleaned_tmp: list[str] = []

    for fn in INTERNAL_STATE_FILES:
        src = run_dir / fn
        if src.is_file():
            dst = ws / fn
            if dst.exists():
                dst.unlink()
            shutil.move(str(src), str(dst))
            moved_to_ws.append(fn)

    for dn in INTERNAL_STATE_DIRS:
        src_d = run_dir / dn
        if src_d.is_dir():
            _merge_move_dir(src_d, ws / dn)
            moved_to_ws.append(f"{dn}/")

    for entry in sorted(run_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_file() and is_temp_input_file(entry.name):
            if args.keep_tmp:
                tmp_dir = ws / "tmp"
                tmp_dir.mkdir(parents=True, exist_ok=True)
                dst = tmp_dir / entry.name
                if dst.exists():
                    dst.unlink()
                shutil.move(str(entry), str(dst))
                moved_to_ws.append(f"tmp/{entry.name}")
            else:
                entry.unlink()
                cleaned_tmp.append(entry.name)

    ws_tmp = ws / "tmp"
    if not args.keep_tmp and ws_tmp.is_dir():
        for tf in sorted(ws_tmp.iterdir(), key=lambda p: p.name.lower()):
            if tf.is_file():
                tf.unlink()
                cleaned_tmp.append(f"{WORKSPACE_DIR_NAME}/tmp/{tf.name}")
        try:
            ws_tmp.rmdir()
        except OSError:
            pass

    fm_path = ws / "fetch_manifest.json"
    if fm_path.is_file():
        fm = read_json(fm_path, {})
        if isinstance(fm, dict):
            changed = False
            for entry in fm.values():
                if isinstance(entry, dict) and isinstance(entry.get("fulltext_path"), str):
                    norm_p = entry["fulltext_path"].replace("\\", "/")
                    if norm_p.startswith("fulltexts/"):
                        entry["fulltext_path"] = f"{WORKSPACE_DIR_NAME}/{norm_p}"
                        changed = True
            if changed:
                write_json(fm_path, fm)

    manifest["layout"] = "workspace_v2"
    manifest["state_dir"] = WORKSPACE_DIR_NAME
    manifest["finalized_utc"] = now_utc_iso()
    if manifest.get("current_stage") == "stage_5_report_verified":
        manifest["current_stage"] = "stage_6_finalized"
    write_json(ws / "run_manifest.json", manifest)

    readme_path = write_run_readme(run_dir)
    deliverables = [p.name for p in sorted(run_dir.iterdir(), key=lambda x: x.name.lower()) if p.is_file()]
    print(json.dumps({
        "status": "ok", "run_dir": str(run_dir), "workspace_dir": str(ws), "readme_path": str(readme_path),
        "user_deliverables": deliverables, "moved_to_workspace": moved_to_ws, "cleaned_temp_files": cleaned_tmp,
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ledger.py", description="Deterministic research run state & evidence ledger")
    sub = p.add_subparsers(dest="cmd", required=True)

    def _add(name: str, fn: Any, help_s: str, *, run_dir: bool = True, json_in: bool = False) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_s)
        if run_dir:
            sp.add_argument("--run-dir", required=True)
        if json_in:
            sp.add_argument("--file")
            sp.add_argument("--json")
        sp.set_defaults(func=fn)
        return sp

    pi = _add("init", cmd_init, "Initialize a new research run", run_dir=False)
    pi.add_argument("--topic", required=True)
    pi.add_argument("--mode", choices=sorted(MODE_CONFIGS), default=None)
    pi.add_argument("--intent", choices=INTENTS, default="general")
    pi.add_argument("--domain", default=None)
    pi.add_argument("--out-dir", default="runs")
    pi.add_argument("--name")
    pi.add_argument("--languages", default=None)
    pi.add_argument("--profile")
    pi.add_argument("--anchor-date")
    pi.add_argument("--force", action="store_true")

    _add("register-sources", cmd_register_sources, "Register dynamically discovered domain authorities", json_in=True)
    pp = _add("plan", cmd_plan, "Register Stage 1 orthogonal query matrix", json_in=True)
    pp.add_argument("--allow-partial", action="store_true")

    ph = _add("add-hop", cmd_add_hop, "Record a retrieval/verification hop")
    ph.add_argument("--hop", type=int)
    ph.add_argument("--parent-hop", type=int)
    ph.add_argument("--hop-type", choices=["seed", "expand", "verify", "contradict", "delta"], default="seed")
    ph.add_argument("--perspective", choices=PERSPECTIVES, default="primary_official")
    ph.add_argument("--channel", required=True)
    ph.add_argument("--query", required=True)
    ph.add_argument("--hits-count", type=int, default=0)
    ph.add_argument("--summary", default="")
    ph.add_argument("--status", choices=["done", "empty", "blocked", "needs-followup"], default="done")

    pg = _add("ingest", cmd_ingest, "Ingest raw results into raw_items.jsonl", json_in=True)
    pg.add_argument("--channel", default="web")
    pg.add_argument("--perspective", choices=PERSPECTIVES, default="domain_analysis")

    _add("add-evidence", cmd_add_evidence, "Record Stage 3b LLM-graded Evidence Card(s)", json_in=True)
    _add("status", cmd_status, "Show run state summary")
    _add("export-bib", cmd_export_bib, "Export Markdown bibliography & scoring table").add_argument("--out")
    _add("export-brief", cmd_export_brief, "Export perspective-grouped synthesis brief").add_argument("--out")

    pai = _add("export-ai", cmd_export_ai, "Export AI-ready handoff file (XML-delimited Markdown or JSON)")
    pai.add_argument("--report")
    pai.add_argument("--format", choices=["md", "json"], default="md")
    pai.add_argument("--out")

    pdf = _add("diff", cmd_diff, "Compare two research runs", run_dir=False)
    pdf.add_argument("--old", required=True)
    pdf.add_argument("--new", required=True)
    pdf.add_argument("--format", choices=["json", "md"], default="json")
    pdf.add_argument("--out")

    _add("list-runs", cmd_list_runs, "List all research runs in a directory", run_dir=False).add_argument("--out-dir", default="runs")
    _add("verify-integrity", cmd_verify_integrity, "Audit JSONL health, fulltext links, duplicates & secrets")

    pnb = _add("next-batch", cmd_next_batch, "Return next ungraded archetype-balanced batch")
    pnb.add_argument("--size", type=int, default=6)
    pnb.add_argument("--include-preview", action="store_true")

    pfin = _add("finalize", cmd_finalize, "Archive internal state to _workspace/, clean temp inputs, and refresh README.md")
    pfin.add_argument("--keep-tmp", action="store_true", help="Move temporary batch/input JSONs to _workspace/tmp/ instead of deleting them")
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
