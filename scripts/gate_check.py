#!/usr/bin/env python3
"""Dual-Stage Anti-Laziness Hard Verification Gate (Verification-Before-Completion).

Enforces deterministic quality thresholds inspired by:
- obra/superpowers (no completion claim without passing verification output)
- bytedance/deer-flow (multi-dimension diversity & synthesis readiness checks)
- affaan-m/ECC (zero unsourced assertions, untrusted-source manipulation disclosure)

Stages:
  --stage coverage   Exit 0 = ready for synthesis; Exit 2 = coverage gaps -> must run Delta search
  --stage report     Exit 0 = report verified;     Exit 1 = citation/structure/truncation failure -> fix & retry
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from _common import (
    RESOURCES_DIR,
    contains_secret,
    ensure_utf8_stdio,
    load_yaml,
    read_json,
    read_jsonl,
    write_json,
)
from scorer import ARCHETYPES, infer_source_archetype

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
    sa_fulltext_count = sum(1 for c in sa_cards if c.get("fulltext_read"))

    matrix = load_yaml(RESOURCES_DIR / "source_matrix.yaml", {}) or {}
    platforms = {
        str(k).strip().lower(): v
        for k, v in (matrix.get("platforms") or {}).items()
        if isinstance(v, dict)
    }
    archetypes_covered = {
        infer_source_archetype(c.get("domain", ""), c.get("raw_url", ""), platforms)
        for c in valid_cards
        if c.get("domain")
    }
    min_archetypes = 3 if manifest["mode"] in {"deep-dive", "ultra"} else 2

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
        failures.append({
            "check": "min_fulltext_ratio",
            "actual": round(sa_ft_ratio, 3),
            "required": float(cfg["min_fulltext_ratio"]),
        })
        delta_suggestions.append("Run `fetcher.py fetch` and read actual fulltext Markdown for S/A candidates instead of relying on snippets.")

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
            f"Broaden source archetypes ({missing_arch}): run `registry_cli.py breadth-plan` to sweep official/papers, GitHub/HF, deep editorial, and high-discussion communities (Linux.do, V2EX, HN, Zhihu, Xiaohongshu)."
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
        "delta_suggestions": delta_suggestions,
    }
    if override_applied:
        report["mandatory_report_warning"] = (
            "Max delta search rounds reached with remaining coverage gaps. "
            "Report MUST explicitly disclose these gaps in the Information Gaps section."
        )

    return (0 if (passed or override_applied) else 2), report


def check_report(run_dir: Path, report_path: Path) -> tuple[int, dict[str, Any]]:
    manifest = read_json(run_dir / "run_manifest.json")
    if not manifest:
        raise SystemExit(f"ERROR: run_manifest.json not found in {run_dir}")
    if not report_path.exists():
        raise SystemExit(f"ERROR: Report file not found: {report_path}")

    text = report_path.read_text(encoding="utf-8")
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

    # 3. Inline citation grounding: every [E#] MUST exist in evidence_cards.jsonl with valid URL
    cited_ids = set(re.findall(r"\[(E\d+)\]", text))
    if not cited_ids:
        errors.append("No inline evidence citations like [E1] found in report.")
    unknown_ids = sorted(cited_ids - set(all_cards.keys()))
    if unknown_ids:
        errors.append(f"Hallucinated / unknown evidence IDs cited: {unknown_ids}")

    dropped_cited = sorted(eid for eid in cited_ids if eid in all_cards and all_cards[eid].get("grade") == "DROP")
    if dropped_cited:
        warnings.append(f"Dropped (<55) evidence IDs cited in main body (ensure they appear only in Drop appendix): {dropped_cited}")

    broken_url_ids = sorted(eid for eid in cited_ids if eid in all_cards and not all_cards[eid].get("raw_url"))
    if broken_url_ids:
        errors.append(f"Cited evidence IDs missing raw_url in ledger: {broken_url_ids}")

    # 4. Ensure S-grade core sources were not silently ignored
    s_grade_ids = {eid for eid, c in valid_cards.items() if c.get("grade") == "S"}
    uncited_s = sorted(s_grade_ids - cited_ids)
    if uncited_s:
        warnings.append(f"High-priority S-grade evidence cards were not cited: {uncited_s}")

    # 5. ECC Untrusted Source guardrail: if any cited source had prompt-injection flag, verify report notes it
    inj_cited = [eid for eid in cited_ids if eid in all_cards and all_cards[eid].get("injection_warning")]
    if inj_cited and not re.search(r"(?:注入|prompt\s*injection|操纵|不可信)", text, re.IGNORECASE):
        errors.append(
            f"Cited source(s) {inj_cited} triggered prompt-injection warning, but report does not flag/disclose it."
        )

    # 6. Minimum cited independent families check
    cited_families = {
        (all_cards[eid].get("source_family") or all_cards[eid].get("domain", ""))
        for eid in cited_ids
        if eid in valid_cards
    }
    min_cited_fam = max(3, int(manifest["thresholds"]["min_independent_domains"] * 0.6))
    if len(cited_families) < min_cited_fam:
        warnings.append(
            f"Report only cites {len(cited_families)} independent source families (recommended >= {min_cited_fam})."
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
        "cited_independent_families": len(cited_families),
        "non_ws_chars": non_ws_chars,
        "errors": errors,
        "warnings": warnings,
    }
    return (0 if passed else 1), result


def main() -> int:
    parser = argparse.ArgumentParser(prog="gate_check.py", description="Hard anti-laziness verification gate")
    parser.add_argument("--stage", choices=["coverage", "report"], required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--report", help="Path to report.md (defaults to <run-dir>/report.md)")
    parser.add_argument(
        "--allow-override-after-max",
        action="store_true",
        help="Allow coverage gate pass after max_delta_rounds with mandatory gap disclosure",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir).expanduser().resolve()
    if args.stage == "coverage":
        code, payload = check_coverage(run_dir, allow_override_after_max=args.allow_override_after_max)
    else:
        report_path = Path(args.report).expanduser().resolve() if args.report else (run_dir / "report.md")
        code, payload = check_report(run_dir, report_path)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
