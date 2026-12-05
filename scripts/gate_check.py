#!/usr/bin/env python3
"""Tri-Stage Anti-Laziness Hard Verification Gate (breadth -> coverage -> report)."""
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
    run_state_dir,
    write_json,
    write_run_readme,
)
from scorer import infer_source_archetype, root_domain_of

ensure_utf8_stdio()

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
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
ZH_ECOSYSTEM_DOMAINS = frozenset({
    "linux.do", "v2ex.com", "zhihu.com", "xiaohongshu.com", "juejin.cn", "bilibili.com", "mp.weixin.qq.com",
    "infoq.cn", "sspai.com", "caixin.com", "thepaper.cn", "jiqizhixin.com", "36kr.com", "qbitai.com",
    "oschina.net", "xueqiu.com", "jisilu.cn", "smzdm.com", "douban.com",
})


def _load_matrix_platforms(run_dir: Path, manifest: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    eff = load_effective_source_matrix(domain_pack=manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto"), run_dir=run_dir)
    return eff["active_domain_pack"], eff["platforms"], eff["discovered_platforms"]


def check_breadth(run_dir: Path) -> tuple[int, dict[str, Any]]:
    state = run_state_dir(run_dir)
    manifest = read_json(state / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")
    mode = manifest["mode"]
    cfg = {**MODE_CONFIGS.get(mode, MODE_CONFIGS["deep-dive"]), **(manifest.get("thresholds") or {})}
    qmatrix = read_json(state / "query_matrix.json", {"queries": []}) or {"queries": []}
    raw_items, scored = read_jsonl(state / "raw_items.jsonl"), read_jsonl(state / "scored_candidates.jsonl")
    active_pack, platforms, discovered = _load_matrix_platforms(run_dir, manifest)

    planned_persp = {q.get("perspective") for q in (qmatrix.get("queries") or []) if q.get("perspective")}
    missing_plan = sorted(set(cfg["required_perspectives"]) - planned_persp)
    raw_roots = {root_domain_of(r.get("domain", "")) for r in raw_items if r.get("domain")}
    raw_persps = {p for r in raw_items for p in (r.get("perspectives_seen") or []) if p}
    raw_arches = {infer_source_archetype(r.get("domain", ""), r.get("raw_url", ""), platforms) for r in raw_items if r.get("domain")}

    zh_cnt = sum(
        1 for r in raw_items
        if (r.get("lang") or "").lower() == "zh" or (d := (r.get("domain") or "").lower()) in ZH_ECOSYSTEM_DOMAINS
        or root_domain_of(d) in ZH_ECOSYSTEM_DOMAINS or bool(CJK_CHAR_RE.search(f"{r.get('title', '')} {r.get('snippet', '')}"))
    )
    en_cnt = len(raw_items) - zh_cnt

    selected = [s for s in scored if s.get("selected_for_fetch")]
    sel_roots: dict[str, int] = {}
    sel_arches: set[str] = set()
    for s in selected:
        if rd := (s.get("root_domain") or root_domain_of(s.get("domain", ""))):
            sel_roots[rd] = sel_roots.get(rd, 0) + 1
        if s.get("domain"):
            sel_arches.add(normalize_archetype(s["source_archetype"]) if s.get("source_archetype") else infer_source_archetype(s["domain"], s.get("raw_url", ""), platforms))
    max_root, max_share = ("", 0.0)
    if selected and sel_roots:
        max_root, mc = max(sel_roots.items(), key=lambda kv: kv[1])
        max_share = round(mc / len(selected), 3)

    failures, actions = [], []
    disc_arches = {normalize_archetype(p.get("archetype")) for p in discovered.values()}
    if active_pack == "universal" and (len(discovered) < 4 or len(disc_arches) < 2):
        failures.append({"check": "dynamic_sources_discovered", "actual_sources": len(discovered), "required_sources": 4, "actual_archetypes": len(disc_arches), "required_archetypes": 2})
        actions.append("Universal domain requires Stage 1a dynamic source discovery: run `registry_cli.py discover-plan`, search this field's authoritative sites, and register >= 4 vetted sources across >= 2 archetypes via `ledger.py register-sources`.")
    if missing_plan:
        failures.append({"check": "query_matrix_planned", "missing_perspectives": missing_plan, "planned_queries": len(qmatrix.get("queries") or [])})
        actions.append("Run `registry_cli.py breadth-plan --run-dir <RUN_DIR>` then `ledger.py plan` covering all required perspectives.")
    if len(raw_items) < (min_raw := int(cfg.get("min_raw_candidates", 20))):
        failures.append({"check": "min_raw_candidates", "actual": len(raw_items), "required": min_raw})
        actions.append("Run Channel A (`harvester.py`) + Channel B bilingual site sweeps before scoring.")
    if len(raw_roots) < (min_roots := int(cfg.get("min_raw_root_domains", 8))):
        failures.append({"check": "min_raw_root_domains", "actual": len(raw_roots), "required": min_roots})
        actions.append("Expand distinct root platforms across primary authoritative, structured data, deep editorial, and practitioner communities.")
    min_rp = min(3, len(cfg["required_perspectives"]))
    if len(raw_persps) < min_rp:
        mrp = sorted(set(cfg["required_perspectives"]) - raw_persps)
        failures.append({"check": "raw_perspectives_breadth", "actual": len(raw_persps), "required": min_rp, "covered": sorted(raw_persps), "missing": mrp})
        actions.append(f"Actually ingest candidates across underrepresented perspectives {mrp} (not only in query_matrix.json).")
    if len(raw_arches) < (min_arch := int(cfg.get("min_archetypes", 3 if mode in {"deep-dive", "ultra", "source-hunt"} else 2))):
        ma = sorted(set(ARCHETYPES) - raw_arches)
        failures.append({"check": "raw_archetype_breadth", "actual": len(raw_arches), "required": min_arch, "missing": ma})
        actions.append(f"Sweep missing universal source archetypes {ma} via `registry_cli.py breadth-plan --run-dir <RUN_DIR>`.")
    langs_req = [str(l).lower() for l in (manifest.get("languages") or [])]
    if "zh" in langs_req and "en" in langs_req and (zh_cnt == 0 or en_cnt == 0):
        failures.append({"check": "bilingual_breadth", "zh_items": zh_cnt, "en_items": en_cnt})
        actions.append("Ingest both Chinese and English authoritative/community candidates for bilingual breadth.")
    if len(selected) >= 8 and max_share > (cap_share := float(cfg.get("max_root_share", 0.35))):
        failures.append({"check": "max_single_root_share", "dominant_root": max_root, "actual_share": max_share, "max_allowed": cap_share})
        actions.append("Re-run `scorer.py score` or widen Channel B domains so no single root platform monopolizes Top-K.")

    passed = not failures
    if passed:
        manifest["current_stage"] = "stage_2_breadth_passed"
        write_json(state / "run_manifest.json", manifest)
    return (0 if passed else 2), {
        "stage": "breadth", "mode": mode, "domain_pack": active_pack, "intent": manifest.get("intent", "general"), "passed": passed,
        "metrics": {"discovered_sources": len(discovered), "planned_queries": len(qmatrix.get("queries") or []), "raw_candidates": len(raw_items), "raw_root_domains": len(raw_roots), "raw_perspectives_covered": sorted(raw_persps), "raw_archetypes_covered": sorted(raw_arches), "zh_candidates": zh_cnt, "en_candidates": en_cnt, "selected_for_fetch": len(selected), "selected_archetypes_covered": sorted(sel_arches), "dominant_selected_root": max_root, "dominant_selected_share": max_share},
        "failures": failures, "next_actions": actions,
    }


def check_coverage(run_dir: Path, allow_override_after_max: bool = False) -> tuple[int, dict[str, Any]]:
    state = run_state_dir(run_dir)
    manifest = read_json(state / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")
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

    _, platforms, _ = _load_matrix_platforms(run_dir, manifest)
    arches = {infer_source_archetype(c.get("domain", ""), c.get("raw_url", ""), platforms) for c in valid if c.get("domain")}
    min_arch = int(cfg.get("min_archetypes", 3 if manifest["mode"] in {"deep-dive", "ultra"} else 2))
    prim_ratio = len(primary) / len(valid) if valid else 0.0
    ft_ratio = sa_ft_cnt / len(sa) if sa else 0.0

    failures, delta = [], []
    for chk, act, req, sug in (
        ("min_hops", len(hops), int(cfg["min_hops"]), "Execute additional targeted search hops across underrepresented channels."),
        ("min_independent_domains", len(families), int(cfg["min_independent_domains"]), "Broaden search with bilingual queries and RSS/academic/community channels to gain independent domains."),
        ("min_sa_cards", len(sa), int(cfg["min_sa_cards"]), "Fetch and grade more high-authority fulltext sources to reach required S/A evidence card count."),
        ("min_counterevidence", len(counter), int(cfg["min_counterevidence"]), f"Run explicit adversarial/counterevidence search: '{manifest['topic']} limitations criticism failure pitfalls 缺点 争议 避坑'."),
    ):
        if act < req:
            failures.append({"check": chk, "actual": act, "required": req})
            delta.append(sug)
    if prim_ratio < float(cfg["min_primary_ratio"]):
        failures.append({"check": "min_primary_ratio", "actual": round(prim_ratio, 3), "required": float(cfg["min_primary_ratio"])})
        delta.append(f"Run primary-source queries (official docs, arXiv papers, GitHub repos/releases, filings) for topic '{manifest['topic']}'.")
    if missing_p := sorted(set(cfg["required_perspectives"]) - persps):
        failures.append({"check": "required_perspectives", "missing": missing_p, "covered": sorted(persps)})
        delta.extend(f"Add targeted query and evidence card(s) for missing perspective '{mp}'." for mp in missing_p)
    if sa and ft_ratio < float(cfg["min_fulltext_ratio"]):
        failures.append({"check": "min_fulltext_ratio", "actual": round(ft_ratio, 3), "required": float(cfg["min_fulltext_ratio"]), **({"unverified_fulltext_claims": unverified_ft} if unverified_ft else {})})
        delta.append("Run `fetcher.py fetch` and read actual fulltext Markdown on disk for S/A candidates instead of asserting fulltext_read without artifacts.")
    if len(arches) < min_arch:
        ma = sorted(set(ARCHETYPES) - arches)
        failures.append({"check": "source_archetype_breadth", "actual": len(arches), "required": min_arch, "covered": sorted(arches), "missing": ma})
        delta.append(f"Broaden universal source archetypes ({ma}): sweep primary authoritative, structured data/artifacts, deep editorial, and practitioner communities.")
    if missing_kf := [c.get("evidence_id") or c.get("source_id") for c in sa if not [f for f in (c.get("key_facts") or []) if str(f).strip()]]:
        failures.append({"check": "sa_key_facts_populated", "missing_fact_cards": missing_kf})
        delta.append(f"Populate concrete verifiable key_facts for S/A evidence cards: {missing_kf}.")

    cal_warn = []
    if len(valid) >= 6:
        sem_c: dict[float, int] = {}
        for c in valid:
            sv = round(float(c.get("semantic_score", 0)), 1)
            sem_c[sv] = sem_c.get(sv, 0) + 1
        top_sv, top_n = max(sem_c.items(), key=lambda kv: kv[1])
        if top_n / len(valid) >= 0.80:
            cal_warn.append(f"Score compression detected: {top_n}/{len(valid)} valid cards share identical semantic_score={top_sv}. Re-check rubric differentiation.")

    delta_done, max_delta = int(manifest.get("delta_rounds_completed", 0)), int(cfg["max_delta_rounds"])
    passed = not failures
    override = not passed and allow_override_after_max and delta_done >= max_delta
    if override:
        manifest["coverage_override_used"] = True
        manifest["current_stage"] = "stage_4_coverage_overridden"
        write_json(state / "run_manifest.json", manifest)
    elif passed:
        manifest["current_stage"] = "stage_4_coverage_passed"
        write_json(state / "run_manifest.json", manifest)

    rep: dict[str, Any] = {
        "stage": "coverage", "mode": manifest["mode"], "passed": passed or override, "strict_passed": passed,
        "override_applied": override, "delta_rounds_completed": delta_done, "max_delta_rounds": max_delta,
        "metrics": {"hops": len(hops), "valid_cards": len(valid), "sa_cards": len(sa), "independent_source_families": len(families), "primary_ratio": round(prim_ratio, 3), "counterevidence_count": len(counter), "sa_fulltext_ratio": round(ft_ratio, 3), "perspectives_covered": sorted(persps), "archetypes_covered": sorted(arches)},
        "failures": failures, "calibration_warnings": cal_warn, "delta_suggestions": delta,
    }
    if override:
        rep["mandatory_report_warning"] = "Max delta search rounds reached with remaining coverage gaps. Report MUST explicitly disclose these gaps in the Information Gaps section."
    return (0 if (passed or override) else 2), rep


def _extract_cited_ids(text: str) -> set[str]:
    return {eid for grp in re.findall(r"\[(E\d+(?:\s*,\s*E\d+)*)\]", text) for eid in re.findall(r"E\d+", grp)}


def _split_report_body_and_appendix(text: str) -> tuple[str, str]:
    m = re.search(r"^##\s+.*(?:信息源评分|筛选透明|信源排行|参考信源|Source Scoring|Bibliography)", text, re.M | re.I)
    return (text[: m.start()], text[m.start() :]) if m else (text, "")


def check_report(run_dir: Path, report_path: Path) -> tuple[int, dict[str, Any]]:
    state = run_state_dir(run_dir)
    manifest = read_json(state / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")
    if not report_path.exists():
        raise SystemExit(f"ERROR: Report file not found: {report_path}")
    text = report_path.read_text(encoding="utf-8")
    body_text, _ = _split_report_body_and_appendix(text)
    cards = read_jsonl(state / "evidence_cards.jsonl")
    valid = {c["evidence_id"]: c for c in cards if c.get("grade") != "DROP"}
    all_c = {c["evidence_id"]: c for c in cards}

    errors, warnings, mode = [], [], manifest["mode"]
    for label, pat in REQUIRED_SECTIONS.get(mode, REQUIRED_SECTIONS["deep-dive"]):
        if not re.search(pat, text, re.M | re.I):
            errors.append(f"Missing required section: {label}")
    for pat, desc in PLACEHOLDER_PATTERNS:
        if m := re.search(pat, text, re.I):
            errors.append(f"Lazy placeholder or truncation detected ({desc}): '{m.group(0)}'")

    cited, body_cited = _extract_cited_ids(text), _extract_cited_ids(body_text)
    if not body_cited:
        errors.append("No inline evidence citations like [E1] found in main report body (bibliography-only mentions do not count).")
    if unk := sorted(cited - set(all_c)):
        errors.append(f"Hallucinated / unknown evidence IDs cited: {unk}")
    if drop_b := sorted(eid for eid in body_cited if eid in all_c and all_c[eid].get("grade") == "DROP"):
        errors.append(f"Dropped (<55) evidence IDs cited as evidence in main synthesis body: {drop_b}")
    if no_url := sorted(eid for eid in cited if eid in all_c and not all_c[eid].get("raw_url")):
        errors.append(f"Cited evidence IDs missing raw_url in ledger: {no_url}")
    if uncited_s := sorted({eid for eid, c in valid.items() if c.get("grade") == "S"} - body_cited):
        warnings.append(f"High-priority S-grade evidence cards were not cited in main body: {uncited_s}")
    if (inj := [eid for eid in cited if eid in all_c and all_c[eid].get("injection_warning")]) and not re.search(r"(?:注入|prompt\s*injection|操纵|不可信)", text, re.I):
        errors.append(f"Cited source(s) {inj} triggered prompt-injection warning, but report does not flag/disclose it.")

    body_fams = {all_c[e].get("source_family") or all_c[e].get("domain", "") for e in body_cited if e in valid}
    valid_fams = {c.get("source_family") or c.get("domain", "") for c in valid.values() if c.get("domain")}
    hard_min = min(len(valid_fams), max(3, int(manifest["thresholds"]["min_independent_domains"] * 0.4)))
    rec_min = min(len(valid_fams), max(3, int(manifest["thresholds"]["min_independent_domains"] * 0.6)))
    if valid_fams and len(body_fams) < hard_min:
        errors.append(f"Main report body only cites {len(body_fams)} independent source families (minimum required in prose is {hard_min}; bibliography table does not count).")
    elif len(body_fams) < rec_min:
        warnings.append(f"Main report body cites {len(body_fams)} independent source families (recommended >= {rec_min}).")
    if manifest.get("coverage_override_used") and not re.search(r"(?:覆盖度不足|数据不足|盲区|coverage gap|insufficient)", text, re.I):
        errors.append("Coverage override was used, but report does not disclose remaining data/coverage gaps.")
    if contains_secret(text):
        errors.append("Potential API key / token / private key detected in report text. Redact immediately!")
    non_ws = len(re.sub(r"\s+", "", text))
    min_chars = 600 if mode == "radar" else 1200
    if non_ws < min_chars:
        errors.append(f"Report is suspiciously short ({non_ws} non-whitespace chars; minimum for {mode} is {min_chars}).")

    passed = not errors
    if passed:
        manifest["current_stage"] = "stage_5_report_verified"
    else:
        manifest["report_retries_completed"] = int(manifest.get("report_retries_completed", 0)) + 1
    write_json(state / "run_manifest.json", manifest)
    if passed:
        write_run_readme(run_dir)
    return (0 if passed else 1), {
        "stage": "report", "mode": mode, "report_path": str(report_path), "passed": passed,
        "cited_evidence_count": len(cited), "body_cited_evidence_count": len(body_cited),
        "cited_independent_families": len(body_fams), "non_ws_chars": non_ws, "errors": errors, "warnings": warnings,
    }


def main() -> int:
    p = argparse.ArgumentParser(prog="gate_check.py", description="Tri-stage anti-laziness verification gate (breadth -> coverage -> report)")
    p.add_argument("--stage", choices=["breadth", "coverage", "report"], required=True)
    p.add_argument("--run-dir", required=True)
    p.add_argument("--report")
    p.add_argument("--allow-override-after-max", action="store_true")
    args = p.parse_args()
    run_dir = Path(args.run_dir).expanduser().resolve()
    if args.stage == "breadth":
        code, payload = check_breadth(run_dir)
    elif args.stage == "coverage":
        code, payload = check_coverage(run_dir, allow_override_after_max=args.allow_override_after_max)
    else:
        code, payload = check_report(run_dir, Path(args.report).expanduser().resolve() if args.report else (run_dir / "report.md"))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
