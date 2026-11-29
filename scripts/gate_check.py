#!/usr/bin/env python3
"""Tri-Stage Anti-Laziness Hard Verification Gate (Verification-Before-Completion).

Enforces deterministic quality thresholds across the standardized SOP:
  --stage breadth    Gate 1 (Pre-Fetch): Exit 0 = breadth ready; Exit 2 = raw/scored breadth too narrow
  --stage coverage   Gate 2 (Pre-Draft): Exit 0 = ready for synthesis; Exit 2 = coverage gaps -> Delta search
  --stage report     Gate 3 (Pre-Ship):  Exit 0 = report verified; Exit 1 = citation/structure failure -> fix
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from _common import (
    ARCHETYPES,
    MODE_CONFIGS,
    contains_secret,
    detect_domain_pack,
    ensure_utf8_stdio,
    load_effective_source_matrix,
    normalize_archetype,
    read_json,
    read_jsonl,
    write_json,
)
from scorer import infer_source_archetype, root_domain_of

ensure_utf8_stdio()

# Bilingual anti-laziness & truncation patterns
PLACEHOLDER_PATTERNS = [
    (r"\b(?:TODO|TBD|FIXME|XXX)\b", "Unresolved placeholder token (TODO/TBD/FIXME/XXX)"),
    (r"\[(?:citation needed|needs citation|placeholder|待补充|待完善|略|此处省略)\]", "Bracketed lazy placeholder"),
    (r"\[E\d+\s*[-–—~]\s*E?\d+\]", "Lazy citation range shortcut (e.g. [E1-E10])"),
    (r"(?:Additional citations|would be included|Content continues|Due to length|would continue)", "English truncation phrase"),
    (r"(?:篇幅所限|其余省略|此处略去|以下略|以此类推不再赘述|更多来源略)", "Chinese truncation phrase"),
]

# Required section regex patterns per mode (accepts Chinese or English headings)
REQUIRED_SECTIONS: dict[str, list[tuple[str, str]]] = {
    "deep-dive": [
        ("Executive Summary / 核心结论", r"^##\s+.*(?:核心结论|速览|TL;DR|Executive Summary)"),
        ("Deep Synthesis / 深度整合", r"^##\s+.*(?:深度|分析|整合|核心发现|Main Analysis|Synthesis)"),
        ("Counterevidence & Disputes / 分歧与反面证据", r"^##\s+.*(?:分歧|争议|反面|质疑|风险|局限|Counterevidence|Limitations|Risks)"),
        ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|信源排行|Source Scoring|Bibliography)"),
        ("Information Gaps / 信息盲区与后续追踪", r"^##\s+.*(?:盲区|缺口|待核实|后续追踪|Gaps|Open Questions)"),
    ],
    "ultra": [
        ("Executive Summary / 核心结论", r"^##\s+.*(?:核心结论|速览|TL;DR|Executive Summary)"),
        ("Deep Synthesis / 深度整合", r"^##\s+.*(?:深度|分析|整合|核心发现|Main Analysis|Synthesis)"),
        ("Counterevidence & Red-Team Critique / 分歧与红蓝对抗审校", r"^##\s+.*(?:分歧|争议|反面|红蓝|对抗|审校|Counterevidence|Red[- ]?Team)"),
        ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|信源排行|Source Scoring|Bibliography)"),
        ("Information Gaps / 信息盲区与后续追踪", r"^##\s+.*(?:盲区|缺口|待核实|后续追踪|Gaps|Open Questions)"),
    ],
    "radar": [
        ("Trend Summary / 核心趋势速览", r"^##\s+.*(?:核心趋势|速览|TL;DR|Executive Summary)"),
        ("Top Signals / 精选高分资讯榜", r"^##\s+.*(?:精选|资讯|热点|Top Signals|Highlights)"),
        ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|信源|Source Scoring|Bibliography)"),
    ],
    "source-hunt": [
        ("Source Map Overview / 信源图谱总览", r"^##\s+.*(?:总览|概览|TL;DR|Overview)"),
        ("Tiered Source Recommendations / 分级信源推荐", r"^##\s+.*(?:分级|推荐|S级|信源清单|Tiered Sources)"),
        ("Source Scoring Transparency / 信息源评分与筛选透明表", r"^##\s+.*(?:信息源评分|筛选透明|验证记录|Source Scoring|Bibliography)"),
    ],
}


CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
ZH_ECOSYSTEM_DOMAINS = frozenset({
    "linux.do", "v2ex.com", "zhihu.com", "xiaohongshu.com", "juejin.cn",
    "bilibili.com", "mp.weixin.qq.com", "infoq.cn", "sspai.com", "caixin.com",
    "thepaper.cn", "jiqizhixin.com", "36kr.com", "qbitai.com", "oschina.net",
    "xueqiu.com", "jisilu.cn", "smzdm.com", "douban.com",
})


def _load_matrix_platforms(run_dir: Path, manifest: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")
    effective = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    return effective["active_domain_pack"], effective["platforms"], effective["discovered_platforms"]


def check_breadth(run_dir: Path) -> tuple[int, dict[str, Any]]:
    """Gate 1: Enforce standardized dynamic discovery & Breadth-First sweep BEFORE deep fulltext reads."""
    manifest = read_json(run_dir / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")

    mode = manifest["mode"]
    defaults = MODE_CONFIGS.get(mode, MODE_CONFIGS["deep-dive"])
    cfg = {**defaults, **(manifest.get("thresholds") or {})}

    qmatrix = read_json(run_dir / "query_matrix.json", {"queries": []}) or {"queries": []}
    raw_items = read_jsonl(run_dir / "raw_items.jsonl")
    scored = read_jsonl(run_dir / "scored_candidates.jsonl")
    active_pack, platforms, discovered = _load_matrix_platforms(run_dir, manifest)

    planned_persp = {q.get("perspective") for q in (qmatrix.get("queries") or []) if q.get("perspective")}
    missing_plan_persp = sorted(set(cfg["required_perspectives"]) - planned_persp)

    raw_roots = {root_domain_of(r.get("domain", "")) for r in raw_items if r.get("domain")}
    raw_perspectives = {p for r in raw_items for p in (r.get("perspectives_seen") or []) if p}
    raw_archetypes = {
        infer_source_archetype(r.get("domain", ""), r.get("raw_url", ""), platforms)
        for r in raw_items
        if r.get("domain")
    }

    zh_count = 0
    en_count = 0
    for r in raw_items:
        dom = (r.get("domain") or "").lower()
        root = root_domain_of(dom)
        lang = (r.get("lang") or "").lower()
        blob = f"{r.get('title', '')} {r.get('snippet', '')}"
        is_zh = lang == "zh" or dom in ZH_ECOSYSTEM_DOMAINS or root in ZH_ECOSYSTEM_DOMAINS or bool(CJK_CHAR_RE.search(blob))
        if is_zh:
            zh_count += 1
        else:
            en_count += 1

    selected = [s for s in scored if s.get("selected_for_fetch")]
    selected_roots: dict[str, int] = {}
    selected_archetypes: set[str] = set()
    for s in selected:
        rd = s.get("root_domain") or root_domain_of(s.get("domain", ""))
        if rd:
            selected_roots[rd] = selected_roots.get(rd, 0) + 1
        if s.get("domain"):
            arch = s.get("source_archetype")
            selected_archetypes.add(
                normalize_archetype(arch) if arch else infer_source_archetype(s.get("domain", ""), s.get("raw_url", ""), platforms)
            )

    max_root_name = ""
    max_root_share = 0.0
    if selected and selected_roots:
        max_root_name, max_cnt = max(selected_roots.items(), key=lambda kv: kv[1])
        max_root_share = round(max_cnt / len(selected), 3)

    min_raw = int(cfg.get("min_raw_candidates", 20))
    min_roots = int(cfg.get("min_raw_root_domains", 8))
    min_arch = int(cfg.get("min_archetypes", 3 if mode in {"deep-dive", "ultra", "source-hunt"} else 2))
    cap_share = float(cfg.get("max_root_share", 0.35))
    langs_req = [str(l).lower() for l in (manifest.get("languages") or [])]

    failures: list[dict[str, Any]] = []
    next_actions: list[str] = []

    disc_arches = {normalize_archetype(p.get("archetype")) for p in discovered.values()}
    if active_pack == "universal" and (len(discovered) < 4 or len(disc_arches) < 2):
        failures.append({
            "check": "dynamic_sources_discovered",
            "actual_sources": len(discovered),
            "required_sources": 4,
            "actual_archetypes": len(disc_arches),
            "required_archetypes": 2,
        })
        next_actions.append(
            "Universal domain requires Stage 1a dynamic source discovery: run `registry_cli.py discover-plan`, "
            "search this field's authoritative sites, and register >= 4 vetted sources across >= 2 archetypes via `ledger.py register-sources`."
        )

    if missing_plan_persp:
        failures.append({
            "check": "query_matrix_planned",
            "missing_perspectives": missing_plan_persp,
            "planned_queries": len(qmatrix.get("queries") or []),
        })
        next_actions.append("Run `registry_cli.py breadth-plan --run-dir <RUN_DIR>` then `ledger.py plan` covering all required perspectives.")

    if len(raw_items) < min_raw:
        failures.append({"check": "min_raw_candidates", "actual": len(raw_items), "required": min_raw})
        next_actions.append("Run Channel A (`harvester.py`) + Channel B bilingual site sweeps before scoring.")

    if len(raw_roots) < min_roots:
        failures.append({"check": "min_raw_root_domains", "actual": len(raw_roots), "required": min_roots})
        next_actions.append("Expand distinct root platforms across primary authoritative, structured data, deep editorial, and practitioner communities.")

    min_raw_persp = min(3, len(cfg["required_perspectives"]))
    if len(raw_perspectives) < min_raw_persp:
        missing_rp = sorted(set(cfg["required_perspectives"]) - raw_perspectives)
        failures.append({
            "check": "raw_perspectives_breadth",
            "actual": len(raw_perspectives),
            "required": min_raw_persp,
            "covered": sorted(raw_perspectives),
            "missing": missing_rp,
        })
        next_actions.append(f"Actually ingest candidates across underrepresented perspectives {missing_rp} (not only in query_matrix.json).")

    if len(raw_archetypes) < min_arch:
        missing_arch = sorted(set(ARCHETYPES) - raw_archetypes)
        failures.append({
            "check": "raw_archetype_breadth",
            "actual": len(raw_archetypes),
            "required": min_arch,
            "missing": missing_arch,
        })
        next_actions.append(f"Sweep missing universal source archetypes {missing_arch} via `registry_cli.py breadth-plan --run-dir <RUN_DIR>`.")

    if "zh" in langs_req and "en" in langs_req:
        if zh_count == 0 or en_count == 0:
            failures.append({
                "check": "bilingual_breadth",
                "zh_items": zh_count,
                "en_items": en_count,
            })
            next_actions.append("Ingest both Chinese and English authoritative/community candidates for bilingual breadth.")

    if len(selected) >= 8 and max_root_share > cap_share:
        failures.append({
            "check": "max_single_root_share",
            "dominant_root": max_root_name,
            "actual_share": max_root_share,
            "max_allowed": cap_share,
        })
        next_actions.append("Re-run `scorer.py score` or widen Channel B domains so no single root platform monopolizes Top-K.")

    passed = len(failures) == 0
    if passed:
        manifest["current_stage"] = "stage_2_breadth_passed"
        write_json(run_dir / "run_manifest.json", manifest)

    payload = {
        "stage": "breadth",
        "mode": mode,
        "domain_pack": active_pack,
        "intent": manifest.get("intent", "general"),
        "passed": passed,
        "metrics": {
            "discovered_sources": len(discovered),
            "planned_queries": len(qmatrix.get("queries") or []),
            "raw_candidates": len(raw_items),
            "raw_root_domains": len(raw_roots),
            "raw_perspectives_covered": sorted(raw_perspectives),
            "raw_archetypes_covered": sorted(raw_archetypes),
            "zh_candidates": zh_count,
            "en_candidates": en_count,
            "selected_for_fetch": len(selected),
            "selected_archetypes_covered": sorted(selected_archetypes),
            "dominant_selected_root": max_root_name,
            "dominant_selected_share": max_root_share,
        },
        "failures": failures,
        "next_actions": next_actions,
    }
    return (0 if passed else 2), payload


def check_coverage(run_dir: Path, allow_override_after_max: bool = False) -> tuple[int, dict[str, Any]]:
    manifest = read_json(run_dir / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")

    cfg = manifest["thresholds"]
    hops = read_jsonl(run_dir / "hops.jsonl")
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")

    valid_cards = [c for c in cards if c.get("grade") != "DROP"]
    sa_cards = [c for c in valid_cards if c.get("grade") in {"S", "A"}]
    families = {c.get("source_family") or c.get("domain", "") for c in valid_cards if c.get("domain")}
    primary_cards = [c for c in valid_cards if c.get("source_role") == "primary"]
    counter_cards = [
        c for c in valid_cards
        if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence"
    ]
    perspectives_covered = {c.get("perspective") for c in valid_cards if c.get("perspective")}

    # Anti-cheat verification: S/A fulltext_read must be backed by disk artifact, fetch_manifest, or explicit browser/local flag
    fetch_meta = read_json(run_dir / "fetch_manifest.json", {}) or {}
    unverified_ft_claims: list[str] = []
    sa_fulltext_count = 0
    for c in sa_cards:
        if not c.get("fulltext_read"):
            continue
        sid = str(c.get("source_id") or "")
        ft_file = run_dir / "fulltexts" / f"{sid}.md"
        on_disk = bool(sid) and ft_file.exists() and ft_file.stat().st_size >= 150
        in_manifest = bool((fetch_meta.get(sid) or {}).get("fetched_ok")) if isinstance(fetch_meta, dict) else False
        via_browser = bool(c.get("fulltext_via_browser_or_local"))
        if on_disk or in_manifest or via_browser:
            sa_fulltext_count += 1
        else:
            unverified_ft_claims.append(c.get("evidence_id") or sid)

    _, platforms, _ = _load_matrix_platforms(run_dir, manifest)
    archetypes_covered = {
        infer_source_archetype(c.get("domain", ""), c.get("raw_url", ""), platforms)
        for c in valid_cards
        if c.get("domain")
    }
    min_archetypes = int(cfg.get("min_archetypes", 3 if manifest["mode"] in {"deep-dive", "ultra"} else 2))

    primary_ratio = (len(primary_cards) / len(valid_cards)) if valid_cards else 0.0
    sa_ft_ratio = (sa_fulltext_count / len(sa_cards)) if sa_cards else 0.0

    failures: list[dict[str, Any]] = []
    delta_suggestions: list[str] = []

    if len(hops) < int(cfg["min_hops"]):
        failures.append({
            "check": "min_hops",
            "actual": len(hops),
            "required": int(cfg["min_hops"]),
        })
        delta_suggestions.append("Execute additional targeted search hops across underrepresented channels.")

    if len(families) < int(cfg["min_independent_domains"]):
        failures.append({
            "check": "min_independent_domains",
            "actual": len(families),
            "required": int(cfg["min_independent_domains"]),
        })
        delta_suggestions.append("Broaden search with bilingual queries and RSS/academic/community channels to gain independent domains.")

    if len(sa_cards) < int(cfg["min_sa_cards"]):
        failures.append({
            "check": "min_sa_cards",
            "actual": len(sa_cards),
            "required": int(cfg["min_sa_cards"]),
        })
        delta_suggestions.append("Fetch and grade more high-authority fulltext sources to reach required S/A evidence card count.")

    if primary_ratio < float(cfg["min_primary_ratio"]):
        failures.append({
            "check": "min_primary_ratio",
            "actual": round(primary_ratio, 3),
            "required": float(cfg["min_primary_ratio"]),
        })
        delta_suggestions.append(
            f"Run primary-source queries (official docs, arXiv papers, GitHub repos/releases, filings) for topic '{manifest['topic']}'."
        )

    missing_persp = sorted(set(cfg["required_perspectives"]) - perspectives_covered)
    if missing_persp:
        failures.append({
            "check": "required_perspectives",
            "missing": missing_persp,
            "covered": sorted(perspectives_covered),
        })
        for mp in missing_persp:
            delta_suggestions.append(f"Add targeted query and evidence card(s) for missing perspective '{mp}'.")

    if len(counter_cards) < int(cfg["min_counterevidence"]):
        failures.append({
            "check": "min_counterevidence",
            "actual": len(counter_cards),
            "required": int(cfg["min_counterevidence"]),
        })
        delta_suggestions.append(
            f"Run explicit adversarial/counterevidence search: '{manifest['topic']} limitations criticism failure pitfalls 缺点 争议 避坑'."
        )

    if sa_cards and sa_ft_ratio < float(cfg["min_fulltext_ratio"]):
        fail_entry: dict[str, Any] = {
            "check": "min_fulltext_ratio",
            "actual": round(sa_ft_ratio, 3),
            "required": float(cfg["min_fulltext_ratio"]),
        }
        if unverified_ft_claims:
            fail_entry["unverified_fulltext_claims"] = unverified_ft_claims
        failures.append(fail_entry)
        delta_suggestions.append("Run `fetcher.py fetch` and read actual fulltext Markdown on disk for S/A candidates instead of asserting fulltext_read without artifacts.")

    if len(archetypes_covered) < min_archetypes:
        missing_arch = sorted(set(ARCHETYPES) - archetypes_covered)
        failures.append({
            "check": "source_archetype_breadth",
            "actual": len(archetypes_covered),
            "required": min_archetypes,
            "covered": sorted(archetypes_covered),
            "missing": missing_arch,
        })
        delta_suggestions.append(
            f"Broaden universal source archetypes ({missing_arch}): sweep primary authoritative, structured data/artifacts, deep editorial, and practitioner communities for this domain."
        )

    sa_missing_facts = [
        c.get("evidence_id") or c.get("source_id")
        for c in sa_cards
        if not [f for f in (c.get("key_facts") or []) if str(f).strip()]
    ]
    if sa_missing_facts:
        failures.append({
            "check": "sa_key_facts_populated",
            "missing_fact_cards": sa_missing_facts,
        })
        delta_suggestions.append(f"Populate concrete verifiable key_facts for S/A evidence cards: {sa_missing_facts}.")

    calibration_warnings: list[str] = []
    if len(valid_cards) >= 6:
        sem_counts: dict[float, int] = {}
        for c in valid_cards:
            sv = round(float(c.get("semantic_score", 0)), 1)
            sem_counts[sv] = sem_counts.get(sv, 0) + 1
        top_sv, top_cnt = max(sem_counts.items(), key=lambda kv: kv[1])
        if top_cnt / len(valid_cards) >= 0.80:
            calibration_warnings.append(
                f"Score compression detected: {top_cnt}/{len(valid_cards)} valid cards share identical semantic_score={top_sv}. Re-check rubric differentiation."
            )

    delta_done = int(manifest.get("delta_rounds_completed", 0))
    max_delta = int(cfg["max_delta_rounds"])

    passed = len(failures) == 0
    override_applied = False
    if not passed and allow_override_after_max and delta_done >= max_delta:
        override_applied = True
        manifest["coverage_override_used"] = True
        manifest["current_stage"] = "stage_4_coverage_overridden"
        write_json(run_dir / "run_manifest.json", manifest)
    elif passed:
        manifest["current_stage"] = "stage_4_coverage_passed"
        write_json(run_dir / "run_manifest.json", manifest)

    report = {
        "stage": "coverage",
        "mode": manifest["mode"],
        "passed": passed or override_applied,
        "strict_passed": passed,
        "override_applied": override_applied,
        "delta_rounds_completed": delta_done,
        "max_delta_rounds": max_delta,
        "metrics": {
            "hops": len(hops),
            "valid_cards": len(valid_cards),
            "sa_cards": len(sa_cards),
            "independent_source_families": len(families),
            "primary_ratio": round(primary_ratio, 3),
            "counterevidence_count": len(counter_cards),
            "sa_fulltext_ratio": round(sa_ft_ratio, 3),
            "perspectives_covered": sorted(perspectives_covered),
            "archetypes_covered": sorted(archetypes_covered),
        },
        "failures": failures,
        "calibration_warnings": calibration_warnings,
        "delta_suggestions": delta_suggestions,
    }
    if override_applied:
        report["mandatory_report_warning"] = (
            "Max delta search rounds reached with remaining coverage gaps. "
            "Report MUST explicitly disclose these gaps in the Information Gaps section."
        )

    return (0 if (passed or override_applied) else 2), report


def _extract_cited_ids(text: str) -> set[str]:
    """Extract all E# IDs from valid inline citations like [E1], [E2][E3], or [E1, E2]."""
    ids: set[str] = set()
    for grp in re.findall(r"\[(E\d+(?:\s*,\s*E\d+)*)\]", text):
        for eid in re.findall(r"E\d+", grp):
            ids.add(eid)
    return ids


def _split_report_body_and_appendix(text: str) -> tuple[str, str]:
    """Separate main synthesis prose from the bibliography/scoring table appendix."""
    m = re.search(
        r"^##\s+.*(?:信息源评分|筛选透明|信源排行|参考信源|Source Scoring|Bibliography)",
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    if not m:
        return text, ""
    return text[: m.start()], text[m.start() :]


def check_report(run_dir: Path, report_path: Path) -> tuple[int, dict[str, Any]]:
    manifest = read_json(run_dir / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")
    if not report_path.exists():
        raise SystemExit(f"ERROR: Report file not found: {report_path}")

    text = report_path.read_text(encoding="utf-8")
    body_text, _ = _split_report_body_and_appendix(text)
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")
    valid_cards = {c["evidence_id"]: c for c in cards if c.get("grade") != "DROP"}
    all_cards = {c["evidence_id"]: c for c in cards}

    errors: list[str] = []
    warnings: list[str] = []

    # 1. Required sections for active mode
    mode = manifest["mode"]
    for label, pat in REQUIRED_SECTIONS.get(mode, REQUIRED_SECTIONS["deep-dive"]):
        if not re.search(pat, text, re.MULTILINE | re.IGNORECASE):
            errors.append(f"Missing required section: {label}")

    # 2. Anti-truncation & lazy placeholder check
    for pat, desc in PLACEHOLDER_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            errors.append(f"Lazy placeholder or truncation detected ({desc}): '{m.group(0)}'")

    # 3. Inline citation grounding: separate body citations from bibliography appendix to stop bib-only gaming!
    cited_ids = _extract_cited_ids(text)
    body_cited_ids = _extract_cited_ids(body_text)
    if not body_cited_ids:
        errors.append("No inline evidence citations like [E1] found in main report body (bibliography-only mentions do not count).")
    unknown_ids = sorted(cited_ids - set(all_cards.keys()))
    if unknown_ids:
        errors.append(f"Hallucinated / unknown evidence IDs cited: {unknown_ids}")

    body_dropped_cited = sorted(eid for eid in body_cited_ids if eid in all_cards and all_cards[eid].get("grade") == "DROP")
    if body_dropped_cited:
        errors.append(f"Dropped (<55) evidence IDs cited as evidence in main synthesis body: {body_dropped_cited}")

    broken_url_ids = sorted(eid for eid in cited_ids if eid in all_cards and not all_cards[eid].get("raw_url"))
    if broken_url_ids:
        errors.append(f"Cited evidence IDs missing raw_url in ledger: {broken_url_ids}")

    # 4. Ensure S-grade core sources were not silently ignored in main body
    s_grade_ids = {eid for eid, c in valid_cards.items() if c.get("grade") == "S"}
    uncited_s = sorted(s_grade_ids - body_cited_ids)
    if uncited_s:
        warnings.append(f"High-priority S-grade evidence cards were not cited in main body: {uncited_s}")

    # 5. Untrusted Source guardrail: if any cited source had prompt-injection flag, verify report notes it
    inj_cited = [eid for eid in cited_ids if eid in all_cards and all_cards[eid].get("injection_warning")]
    if inj_cited and not re.search(r"(?:注入|prompt\s*injection|操纵|不可信)", text, re.IGNORECASE):
        errors.append(
            f"Cited source(s) {inj_cited} triggered prompt-injection warning, but report does not flag/disclose it."
        )

    # 6. Minimum cited independent families IN MAIN BODY (prevents citing only [E1] + pasting bib table!)
    body_cited_families = {
        (all_cards[eid].get("source_family") or all_cards[eid].get("domain", ""))
        for eid in body_cited_ids
        if eid in valid_cards
    }
    valid_families_total = {
        (c.get("source_family") or c.get("domain", ""))
        for c in valid_cards.values()
        if c.get("domain")
    }
    hard_min_body_fam = min(len(valid_families_total), max(3, int(manifest["thresholds"]["min_independent_domains"] * 0.4)))
    rec_body_fam = min(len(valid_families_total), max(3, int(manifest["thresholds"]["min_independent_domains"] * 0.6)))
    if valid_families_total and len(body_cited_families) < hard_min_body_fam:
        errors.append(
            f"Main report body only cites {len(body_cited_families)} independent source families "
            f"(minimum required in prose is {hard_min_body_fam}; bibliography table does not count)."
        )
    elif len(body_cited_families) < rec_body_fam:
        warnings.append(
            f"Main report body cites {len(body_cited_families)} independent source families (recommended >= {rec_body_fam})."
        )

    # 7. Coverage override disclosure check
    if manifest.get("coverage_override_used"):
        if not re.search(r"(?:覆盖度不足|数据不足|盲区|coverage gap|insufficient)", text, re.IGNORECASE):
            errors.append("Coverage override was used, but report does not disclose remaining data/coverage gaps.")

    # 8. Secret leakage check
    if contains_secret(text):
        errors.append("Potential API key / token / private key detected in report text. Redact immediately!")

    # 9. Minimum substantive length (avoid superficial 3-bullet summaries)
    non_ws_chars = len(re.sub(r"\s+", "", text))
    min_chars = 600 if mode == "radar" else 1200
    if non_ws_chars < min_chars:
        errors.append(f"Report is suspiciously short ({non_ws_chars} non-whitespace chars; minimum for {mode} is {min_chars}).")

    passed = len(errors) == 0
    if passed:
        manifest["current_stage"] = "stage_5_report_verified"
    else:
        manifest["report_retries_completed"] = int(manifest.get("report_retries_completed", 0)) + 1
    write_json(run_dir / "run_manifest.json", manifest)

    result = {
        "stage": "report",
        "mode": mode,
        "report_path": str(report_path),
        "passed": passed,
        "cited_evidence_count": len(cited_ids),
        "body_cited_evidence_count": len(body_cited_ids),
        "cited_independent_families": len(body_cited_families),
        "non_ws_chars": non_ws_chars,
        "errors": errors,
        "warnings": warnings,
    }
    return (0 if passed else 1), result


def main() -> int:
    parser = argparse.ArgumentParser(prog="gate_check.py", description="Tri-stage anti-laziness verification gate (breadth -> coverage -> report)")
    parser.add_argument("--stage", choices=["breadth", "coverage", "report"], required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--report", help="Path to report.md (defaults to <run-dir>/report.md)")
    parser.add_argument(
        "--allow-override-after-max",
        action="store_true",
        help="Allow coverage gate pass after max_delta_rounds with mandatory gap disclosure",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir).expanduser().resolve()
    if args.stage == "breadth":
        code, payload = check_breadth(run_dir)
    elif args.stage == "coverage":
        code, payload = check_coverage(run_dir, allow_override_after_max=args.allow_override_after_max)
    else:
        report_path = Path(args.report).expanduser().resolve() if args.report else (run_dir / "report.md")
        code, payload = check_report(run_dir, report_path)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
