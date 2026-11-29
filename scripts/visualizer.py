#!/usr/bin/env python3
"""Optional Publication-Grade Standalone Visual HTML Report Generator.

Transforms a verified deep-intel-curator run directory into a refined,
zero-CDN, 100% offline editorial web report (`report_visual.html`):

- Top sticky glassmorphic command bar with reading progress indicator & view tabs
  (Synthesis Report | Visual Analytics | Evidence Ledger | Audit & Provenance | Full View)
- Executive hero banner & 6-KPI ribbon with tabular numerals
- 5 pure inline SVG visualizations (trapezoidal gradient funnel, 5-perspective
  coverage radar, 4-archetype breadth bars, Top-12 two-stage stacked score bars
  with 70/85 tier guide lines, and role/grade ring charts)
- Editorial prose layout with sticky scroll-spied TOC, styled TL;DR executive
  callout, and interactive floating [E#] citation preview popovers
- Multi-dimensional Evidence Explorer (Grade + Archetype + Search + Sort + mini
  two-stage score bars + collapsible quotes/limitations drawers)
- Strict XSS escaping, safe JSON embedding, http/https URL allowlist, dark/light
  mode, and full-expansion @media print stylesheet for crisp PDF export
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
from pathlib import Path
from typing import Any

from _common import (
    PERSPECTIVES,
    RESOURCES_DIR,
    ensure_utf8_stdio,
    load_yaml,
    read_json,
    read_jsonl,
)
from scorer import ARCHETYPES, infer_source_archetype

ensure_utf8_stdio()

PERSPECTIVE_LABELS = {
    "primary_official": "一手官方",
    "domain_analysis": "垂直深度",
    "community_feedback": "社区体感",
    "data_benchmarks": "量化数据",
    "counterevidence": "反面质疑",
}

ARCHETYPE_LABELS = {
    "official_academic": "官方 / 学术论文",
    "code_ecosystem": "开源项目 / 代码",
    "deep_editorial": "深度媒体 / 博客",
    "high_discussion_community": "高讨论量社区",
}

ARCHETYPE_COLORS = {
    "official_academic": "#2563EB",
    "code_ecosystem": "#7C3AED",
    "deep_editorial": "#0EA5E9",
    "high_discussion_community": "#10B981",
}

ROLE_COLORS = {
    "primary": "#2563EB",
    "secondary": "#0EA5E9",
    "community": "#10B981",
    "counterevidence": "#F59E0B",
}

GRADE_COLORS = {
    "S": "#10B981",
    "A": "#2563EB",
    "B": "#6366F1",
    "DROP": "#94A3B8",
}


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _safe_url(url: str) -> str:
    cleaned = str(url or "").strip()
    if cleaned.lower().startswith(("http://", "https://")):
        return _esc(cleaned)
    return "#"


def _safe_json_for_script(obj: Any) -> str:
    """Safely serialize JSON for inline <script> without breaking </script> tags."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


# ---------------------------------------------------------------------------
# Publication-Grade Pure Inline SVG Visualizations (Zero CDN, Crisp PDF)
# ---------------------------------------------------------------------------

def _svg_trapezoid_funnel(stages: list[tuple[str, int, str, str]]) -> str:
    w, h = 540, 224
    max_val = max((v for _, v, _, _ in stages), default=1) or 1
    top_base = 270.0
    center_x = 305.0
    step_h = 46
    gap = 6

    defs = ['<defs>']
    for i, (_, _, c1, c2) in enumerate(stages):
        defs.append(
            f'<linearGradient id="fnGrad{i}" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0%" stop-color="{c1}"/><stop offset="100%" stop-color="{c2}"/>'
            f'</linearGradient>'
        )
    defs.append('</defs>')

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Information Screening Funnel">',
        "".join(defs),
    ]
    prev_w = top_base
    for idx, (label, val, _, _) in enumerate(stages):
        y1 = 10 + idx * (step_h + gap)
        y2 = y1 + step_h
        ratio = max(0.24, math.sqrt(val / max_val)) if val > 0 else 0.16
        cur_w = top_base * ratio
        next_ratio = (
            max(0.20, math.sqrt(stages[idx + 1][1] / max_val))
            if idx + 1 < len(stages) and stages[idx + 1][1] > 0
            else cur_w / top_base * 0.88
        )
        bot_w = min(cur_w, top_base * next_ratio) if idx < len(stages) - 1 else cur_w * 0.90
        top_w = cur_w if idx == 0 else min(prev_w, cur_w)
        prev_w = bot_w

        x1l, x1r = center_x - top_w / 2, center_x + top_w / 2
        x2l, x2r = center_x - bot_w / 2, center_x + bot_w / 2
        pct = round((val / max_val) * 100) if max_val else 0

        parts.append(
            f'<text x="152" y="{y1 + step_h / 2 + 4:.1f}" text-anchor="end" class="svg-label">{_esc(label)}</text>'
            f'<polygon points="{x1l:.1f},{y1} {x1r:.1f},{y1} {x2r:.1f},{y2} {x2l:.1f},{y2}" '
            f'fill="url(#fnGrad{idx})" opacity="0.92"/>'
            f'<text x="{center_x:.1f}" y="{y1 + step_h / 2 + 5:.1f}" text-anchor="middle" class="svg-bar-val">{val}</text>'
            f'<text x="462" y="{y1 + step_h / 2 + 4:.1f}" text-anchor="start" class="svg-pct">{pct}%</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_radar(perspective_counts: dict[str, int]) -> str:
    w, h = 360, 268
    cx, cy, r = 180.0, 140.0, 82.0
    n = len(PERSPECTIVES)
    max_v = max(list(perspective_counts.values()) + [3])

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="5-Perspective Coverage Radar">',
        '<defs><linearGradient id="radFill" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#2563EB" stop-opacity="0.30"/>'
        '<stop offset="100%" stop-color="#10B981" stop-opacity="0.22"/>'
        '</linearGradient></defs>',
    ]
    for ring in (0.33, 0.66, 1.0):
        pts = [
            f"{cx + r * ring * math.cos(-math.pi / 2 + 2 * math.pi * i / n):.1f},"
            f"{cy + r * ring * math.sin(-math.pi / 2 + 2 * math.pi * i / n):.1f}"
            for i in range(n)
        ]
        parts.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="var(--border)" stroke-width="1"/>')

    labels = [
        ("一手官方", 0, -18),
        ("垂直深度", 26, -2),
        ("社区体感", 18, 18),
        ("量化数据", -18, 18),
        ("反面质疑", -26, -2),
    ]
    data_pts = []
    for i, persp in enumerate(PERSPECTIVES):
        angle = -math.pi / 2 + (2 * math.pi * i / n)
        ax, ay = cx + r * math.cos(angle), cy + r * math.sin(angle)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{ax:.1f}" y2="{ay:.1f}" stroke="var(--border)" stroke-width="1"/>')

        cnt = perspective_counts.get(persp, 0)
        lbl, ox, oy = labels[i]
        lx, ly = cx + (r + 16) * math.cos(angle) + ox, cy + (r + 12) * math.sin(angle) + oy
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" class="svg-label">{_esc(lbl)} '
            f'<tspan class="svg-accent">({cnt})</tspan></text>'
        )

        vr = r * min(1.0, cnt / max_v)
        data_pts.append((cx + vr * math.cos(angle), cy + vr * math.sin(angle)))

    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in data_pts)
    parts.append(f'<polygon points="{poly}" fill="url(#radFill)" stroke="#2563EB" stroke-width="2.2" stroke-linejoin="round"/>')
    for x, y in data_pts:
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="#2563EB" stroke="var(--surface)" stroke-width="1.6"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_archetype_bars(arch_counts: dict[str, int]) -> str:
    w, h = 520, 176
    total = sum(arch_counts.values()) or 1
    max_v = max(list(arch_counts.values()) + [1])
    bar_x = 148
    bar_w = 290
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Source Archetype Breadth">']
    for idx, arch in enumerate(ARCHETYPES):
        y = 16 + idx * 38
        val = arch_counts.get(arch, 0)
        bw = bar_w * (val / max_v) if val > 0 else 4
        col = ARCHETYPE_COLORS.get(arch, "#2563EB")
        pct = round(val / total * 100) if sum(arch_counts.values()) else 0
        parts.append(
            f'<text x="{bar_x - 12}" y="{y + 16}" text-anchor="end" class="svg-label">{_esc(ARCHETYPE_LABELS[arch])}</text>'
            f'<rect x="{bar_x}" y="{y + 3}" width="{bar_w}" height="18" rx="9" fill="var(--surface-2)"/>'
            f'<rect x="{bar_x}" y="{y + 3}" width="{bw:.1f}" height="18" rx="9" fill="{col}" opacity="0.9"/>'
            f'<text x="{bar_x + bar_w + 10}" y="{y + 16}" class="svg-score">{val} ({pct}%)</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_stacked_scores(cards: list[dict[str, Any]]) -> str:
    top = sorted(
        [c for c in cards if c.get("grade") != "DROP"],
        key=lambda x: (-float(x.get("total_score", 0)), x.get("evidence_id", "")),
    )[:12]
    if not top:
        return '<div class="muted">No graded S/A/B evidence cards yet.</div>'

    row_h = 31
    width = 760
    height = 46 + len(top) * row_h + 18
    bar_x = 220
    bar_max_w = 440
    x70 = bar_x + bar_max_w * 0.70
    x85 = bar_x + bar_max_w * 0.85

    parts = [
        f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" aria-label="Top Evidence Two-Stage Scores">',
        '<defs>'
        '<linearGradient id="ruleGrad" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#3B82F6"/><stop offset="100%" stop-color="#6366F1"/>'
        '</linearGradient>'
        '<linearGradient id="semGrad" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#10B981"/><stop offset="100%" stop-color="#059669"/>'
        '</linearGradient>'
        '</defs>',
        '<rect x="220" y="6" width="12" height="12" rx="3" fill="url(#ruleGrad)"/>',
        '<text x="237" y="16" class="svg-axis">Rule Score 规则初筛分 (0–50)</text>',
        '<rect x="425" y="6" width="12" height="12" rx="3" fill="url(#semGrad)"/>',
        '<text x="442" y="16" class="svg-axis">LLM Semantic 精读深度分 (0–50)</text>',
        # Threshold dashed guides
        f'<line x1="{x70:.1f}" y1="28" x2="{x70:.1f}" y2="{height - 16}" stroke="var(--border-strong)" stroke-dasharray="3 3" stroke-width="1"/>',
        f'<text x="{x70:.1f}" y="{height - 4}" text-anchor="middle" class="svg-axis">A (70)</text>',
        f'<line x1="{x85:.1f}" y1="28" x2="{x85:.1f}" y2="{height - 16}" stroke="#10B981" stroke-dasharray="3 3" stroke-width="1" opacity="0.65"/>',
        f'<text x="{x85:.1f}" y="{height - 4}" text-anchor="middle" class="svg-axis">S (85)</text>',
    ]
    for idx, c in enumerate(top):
        y = 34 + idx * row_h
        eid = c.get("evidence_id", "")
        dom = c.get("domain", "")[:24]
        rule_sc = max(0.0, min(50.0, float(c.get("rule_score", 0))))
        sem_sc = max(0.0, min(50.0, float(c.get("semantic_score", 0))))
        tot = float(c.get("total_score", rule_sc + sem_sc))
        grade = c.get("grade", "B")

        rw = bar_max_w * (rule_sc / 100.0)
        sw = bar_max_w * (sem_sc / 100.0)
        parts.append(
            f'<text x="{bar_x - 12}" y="{y + 14}" text-anchor="end" class="svg-label">[{_esc(eid)}] {_esc(dom)}</text>'
            f'<rect x="{bar_x}" y="{y + 2}" width="{bar_max_w}" height="18" rx="6" fill="var(--surface-2)"/>'
            f'<rect x="{bar_x}" y="{y + 2}" width="{rw:.1f}" height="18" rx="4" fill="url(#ruleGrad)"/>'
            f'<rect x="{bar_x + rw:.1f}" y="{y + 2}" width="{sw:.1f}" height="18" rx="4" fill="url(#semGrad)"/>'
            f'<text x="{bar_x + bar_max_w + 10}" y="{y + 15}" class="svg-score">{tot:.1f} · {_esc(grade)}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_donut(counts: dict[str, int], colors: dict[str, str], center_label: str) -> str:
    total = sum(counts.values())
    cx, cy, r = 86, 94, 54
    circ = 2 * math.pi * r
    parts = [f'<svg viewBox="0 0 330 188" class="chart-svg" role="img" aria-label="{_esc(center_label)}">']
    if total == 0:
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--border)" stroke-width="18"/>'
            f'<text x="{cx}" y="{cy + 4}" text-anchor="middle" class="svg-label">0</text>'
        )
    else:
        offset = 0.0
        for key, val in counts.items():
            if val <= 0:
                continue
            seg = circ * (val / total)
            col = colors.get(key, "#64748B")
            parts.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="18" '
                f'stroke-dasharray="{max(0.1, seg - 1.5):.2f} {circ:.2f}" stroke-dashoffset="{-offset:.2f}" '
                f'transform="rotate(-90 {cx} {cy})"/>'
            )
            offset += seg
        parts.append(
            f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" class="svg-donut-num">{total}</text>'
            f'<text x="{cx}" y="{cy + 15}" text-anchor="middle" class="svg-axis">{_esc(center_label)}</text>'
        )

    ly = 42
    for key, val in counts.items():
        col = colors.get(key, "#64748B")
        pct = (val / total * 100.0) if total else 0.0
        parts.append(
            f'<rect x="172" y="{ly - 9}" width="10" height="10" rx="3" fill="{col}"/>'
            f'<text x="188" y="{ly}" class="svg-label">{_esc(key)}</text>'
            f'<text x="322" y="{ly}" text-anchor="end" class="svg-score">{val} ({pct:.0f}%)</text>'
        )
        ly += 29
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Editorial Markdown -> HTML Renderer with Floating Citation Hooks
# ---------------------------------------------------------------------------

def _render_inline_md(text: str, cards_by_id: dict[str, dict[str, Any]]) -> str:
    escaped = _esc(text)
    code_slots: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        code_slots.append(f"<code>{m.group(1)}</code>")
        return f"\x00CODE{len(code_slots) - 1}\x00"

    escaped = re.sub(r"`([^`]+)`", _stash_code, escaped)

    def _link_sub(m: re.Match[str]) -> str:
        lbl = m.group(1)
        raw_href = html.unescape(m.group(2))
        safe = _safe_url(raw_href)
        return f'<a href="{safe}" target="_blank" rel="noopener noreferrer">{lbl}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link_sub, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)

    escaped = escaped.replace("[单源待核]", '<span class="tag-warn">单源待核</span>')
    escaped = escaped.replace("【推论】", '<span class="tag-infer">推论</span>')

    def _cite_sub(m: re.Match[str]) -> str:
        eid = m.group(1)
        card = cards_by_id.get(eid)
        if not card:
            return f'<span class="cite-pill cite-missing">[{eid}]</span>'
        grade = str(card.get("grade", "B")).lower()
        return (
            f'<a href="#card-{_esc(eid)}" class="cite-pill cite-{_esc(grade)}" '
            f'data-cite="{_esc(eid)}" onclick="jumpToCard(\'{_esc(eid)}\'); return false;">[{_esc(eid)}]</a>'
        )

    escaped = re.sub(r"\[(E\d+)\]", _cite_sub, escaped)

    for idx, snippet in enumerate(code_slots):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", snippet)
    return escaped


def markdown_to_html(md_text: str, cards_by_id: dict[str, dict[str, Any]]) -> tuple[str, list[tuple[int, str, str]]]:
    lines = md_text.splitlines()
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    in_code = False
    code_buf: list[str] = []
    in_ul = False
    in_ol = False
    table_buf: list[str] = []
    sec_counter = 0
    in_tldr = False

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _close_tldr() -> None:
        nonlocal in_tldr
        if in_tldr:
            out.append("</div>")
            in_tldr = False

    def _flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in table_buf]
        if len(rows) >= 2 and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in rows[1]):
            out.append('<div class="table-wrap"><table><thead><tr>')
            for h_cell in rows[0]:
                out.append(f"<th>{_render_inline_md(h_cell, cards_by_id)}</th>")
            out.append("</tr></thead><tbody>")
            for b_row in rows[2:]:
                out.append("<tr>")
                for cell in b_row:
                    out.append(f"<td>{_render_inline_md(cell, cards_by_id)}</td>")
                out.append("</tr>")
            out.append("</tbody></table></div>")
        else:
            for raw_ln in table_buf:
                out.append(f"<p>{_render_inline_md(raw_ln, cards_by_id)}</p>")
        table_buf = []

    for line in lines:
        stripped = line.strip()

        if stripped.startswith("```"):
            _close_lists()
            _flush_table()
            if not in_code:
                in_code = True
                code_buf = []
            else:
                out.append(f"<pre><code>{_esc(chr(10).join(code_buf))}</code></pre>")
                in_code = False
            continue
        if in_code:
            code_buf.append(line)
            continue

        if stripped.startswith("|") and "|" in stripped[1:]:
            _close_lists()
            table_buf.append(line)
            continue
        _flush_table()

        if not stripped:
            _close_lists()
            continue

        if re.fullmatch(r"-{3,}|\*{3,}", stripped):
            _close_lists()
            _close_tldr()
            out.append("<hr/>")
            continue

        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            _close_lists()
            lvl = len(hm.group(1))
            raw_heading = hm.group(2).strip()
            if lvl == 1:
                # Top title is already displayed in the Hero Masthead
                continue
            if lvl == 2:
                _close_tldr()
            sec_counter += 1
            anchor = f"sec-{sec_counter}"
            if lvl in (2, 3):
                toc.append((lvl, anchor, raw_heading))
            if lvl == 2 and re.search(r"(?:TL;DR|核心结论|速览|Executive Summary)", raw_heading, re.I):
                out.append(f'<div class="tldr-box"><h2 id="{anchor}">{_render_inline_md(raw_heading, cards_by_id)}</h2>')
                in_tldr = True
            else:
                out.append(f'<h{lvl} id="{anchor}">{_render_inline_md(raw_heading, cards_by_id)}</h{lvl}>')
            continue

        if stripped.startswith("> "):
            _close_lists()
            out.append(f"<blockquote>{_render_inline_md(stripped[2:], cards_by_id)}</blockquote>")
            continue

        um = re.match(r"^[-*+]\s+(.*)$", stripped)
        if um:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_render_inline_md(um.group(1), cards_by_id)}</li>")
            continue

        om = re.match(r"^\d+\.\s+(.*)$", stripped)
        if om:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_render_inline_md(om.group(1), cards_by_id)}</li>")
            continue

        _close_lists()
        # Skip duplicate italicized metadata line right under H1
        if sec_counter == 0 and stripped.startswith("*") and stripped.endswith("*") and "|" in stripped:
            continue
        out.append(f"<p>{_render_inline_md(stripped, cards_by_id)}</p>")

    _close_lists()
    _flush_table()
    _close_tldr()
    if in_code:
        out.append(f"<pre><code>{_esc(chr(10).join(code_buf))}</code></pre>")
    return "\n".join(out), toc


# ---------------------------------------------------------------------------
# Full Standalone Editorial HTML Assembly
# ---------------------------------------------------------------------------

def render_visual_report(
    run_dir: Path,
    *,
    report_path: Path | None = None,
    out_path: Path | None = None,
    title_override: str | None = None,
    default_theme: str = "light",
) -> dict[str, Any]:
    manifest = read_json(run_dir / "run_manifest.json", {}) or {}
    hops = read_jsonl(run_dir / "hops.jsonl")
    raw_items = read_jsonl(run_dir / "raw_items.jsonl")
    scored = read_jsonl(run_dir / "scored_candidates.jsonl")
    dropped = read_jsonl(run_dir / "dropped_items.jsonl")
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")

    matrix = load_yaml(RESOURCES_DIR / "source_matrix.yaml", {}) or {}
    platforms = {
        str(k).strip().lower(): v
        for k, v in (matrix.get("platforms") or {}).items()
        if isinstance(v, dict)
    }

    md_path = report_path or (run_dir / "report.md")
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

    topic = title_override or manifest.get("topic") or run_dir.name
    mode = manifest.get("mode", "deep-dive")
    anchor_date = manifest.get("anchor_date", "")
    stage = manifest.get("current_stage", "")
    override_used = bool(manifest.get("coverage_override_used"))

    valid_cards = [c for c in cards if c.get("grade") != "DROP"]
    sa_cards = [c for c in valid_cards if c.get("grade") in {"S", "A"}]
    dropped_llm = [c for c in cards if c.get("grade") == "DROP"]
    families = {c.get("source_family") or c.get("domain", "") for c in valid_cards if c.get("domain")}
    primary_cnt = sum(1 for c in valid_cards if c.get("source_role") == "primary")
    counter_cnt = sum(
        1 for c in valid_cards
        if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence"
    )
    ft_cnt = sum(1 for c in sa_cards if c.get("fulltext_read"))
    avg_sa = round(sum(float(c.get("total_score", 0)) for c in sa_cards) / len(sa_cards), 1) if sa_cards else 0.0
    primary_pct = round(primary_cnt / len(valid_cards) * 100.0, 1) if valid_cards else 0.0
    ft_pct = round(ft_cnt / len(sa_cards) * 100.0, 1) if sa_cards else 0.0

    persp_counts = {p: 0 for p in PERSPECTIVES}
    arch_counts = {a: 0 for a in ARCHETYPES}
    role_counts = {"primary": 0, "secondary": 0, "community": 0, "counterevidence": 0}
    grade_counts = {"S": 0, "A": 0, "B": 0, "DROP": 0}

    card_arch: dict[str, str] = {}
    for c in cards:
        g = c.get("grade", "DROP")
        grade_counts[g] = grade_counts.get(g, 0) + 1
        arch = infer_source_archetype(c.get("domain", ""), c.get("raw_url", ""), platforms)
        card_arch[c.get("evidence_id", "")] = arch
        if g != "DROP":
            p = c.get("perspective", "domain_analysis")
            if p in persp_counts:
                persp_counts[p] += 1
            arch_counts[arch] = arch_counts.get(arch, 0) + 1
            r = c.get("source_role", "secondary")
            role_counts[r] = role_counts.get(r, 0) + 1

    selected_cnt = sum(1 for s in scored if s.get("selected_for_fetch")) or len(cards)
    ft_dir = run_dir / "fulltexts"
    ft_downloaded = len(list(ft_dir.glob("*.md"))) if ft_dir.exists() else ft_cnt

    funnel_svg = _svg_trapezoid_funnel([
        ("原始搜罗 Raw", max(len(raw_items), len(cards)), "#64748B", "#475569"),
        ("去重清洗 Unique", max(len(scored), len(cards)), "#3B82F6", "#2563EB"),
        ("原文抽取 Fulltext", max(ft_downloaded, ft_cnt), "#0EA5E9", "#0284C7"),
        ("高分入选 Verified", len(valid_cards), "#10B981", "#059669"),
    ])
    radar_svg = _svg_radar(persp_counts)
    arch_svg = _svg_archetype_bars(arch_counts)
    bars_svg = _svg_stacked_scores(cards)
    role_svg = _svg_donut(role_counts, ROLE_COLORS, "Roles")
    grade_svg = _svg_donut(grade_counts, GRADE_COLORS, "Grades")

    cards_by_id = {c["evidence_id"]: c for c in cards if c.get("evidence_id")}
    report_html, toc_items = markdown_to_html(md_text, cards_by_id)
    if not report_html.strip():
        report_html = '<p class="muted">No report.md found yet. Complete Stage 5 synthesis and re-run visualizer.py.</p>'

    # Compact citation metadata for interactive hover popover
    cite_preview_data: dict[str, Any] = {}
    for eid, c in cards_by_id.items():
        facts = c.get("key_facts") or []
        cite_preview_data[eid] = {
            "id": eid,
            "grade": c.get("grade", "B"),
            "total": round(float(c.get("total_score", 0)), 1),
            "rule": round(float(c.get("rule_score", 0)), 1),
            "sem": round(float(c.get("semantic_score", 0)), 1),
            "role": c.get("source_role", "secondary"),
            "arch": ARCHETYPE_LABELS.get(card_arch.get(eid, ""), ""),
            "domain": c.get("domain", ""),
            "date": c.get("published_at") or "n.d.",
            "title": str(c.get("title", ""))[:110],
            "fact": str(facts[0])[:180] if facts else "",
            "inj": bool(c.get("injection_warning")),
        }

    # Scroll-spied TOC links for Report tab
    toc_links: list[str] = []
    for lvl, anchor, heading in toc_items:
        cls = "toc-sub" if lvl == 3 else "toc-link"
        toc_links.append(f'<a href="#{anchor}" class="{cls}" data-toc="{anchor}">{_esc(heading[:36])}</a>')

    # Evidence Explorer Cards
    ev_cards_html: list[str] = []
    sorted_cards = sorted(cards, key=lambda c: (-float(c.get("total_score", 0)), c.get("evidence_id", "")))
    for c in sorted_cards:
        eid = _esc(c.get("evidence_id", ""))
        grade = _esc(c.get("grade", "DROP"))
        role = _esc(c.get("source_role", "secondary"))
        arch = card_arch.get(c.get("evidence_id", ""), "deep_editorial")
        persp_lbl = PERSPECTIVE_LABELS.get(c.get("perspective", ""), c.get("perspective", ""))
        dom = _esc(c.get("domain", ""))
        title = _esc(c.get("title", "Untitled"))
        url = _safe_url(c.get("raw_url", ""))
        tot = float(c.get("total_score", 0))
        rsc = float(c.get("rule_score", 0))
        ssc = float(c.get("semantic_score", 0))
        pub = _esc(c.get("published_at") or "n.d.")
        ft_txt = "全文精读" if c.get("fulltext_read") else "仅摘要"
        inj_badge = '<span class="tag-danger">Prompt-Injection Flagged</span>' if c.get("injection_warning") else ""
        facts_li = "".join(f"<li>{_esc(f)}</li>" for f in (c.get("key_facts") or []))
        quotes_html = "".join(f'<blockquote class="ev-quote">"{_esc(q)}"</blockquote>' for q in (c.get("quotes") or []))
        lim = _esc(c.get("limitations") or "")
        sem_bd = c.get("semantic_breakdown") or {}
        bd_detail = (
            f"规则初筛 {rsc:.1f}/50 + LLM深度 {ssc:.1f}/50 "
            f"（增量 {sem_bd.get('information_gain', 0)}/20 · 严谨 {sem_bd.get('evidence_rigor', 0)}/15 · 深度 {sem_bd.get('depth_actionability', 0)}/15）"
        )
        drawer_content = ""
        if quotes_html or lim:
            lim_html = f'<div class="ev-lim"><strong>局限与边界：</strong>{lim}</div>' if lim else ""
            drawer_content = (
                f'<details class="ev-drawer"><summary>查看原句引证与局限说明</summary>'
                f"{quotes_html}{lim_html}"
                f"</details>"
            )

        ev_cards_html.append(f"""
        <article id="card-{eid}" class="ev-card" data-grade="{grade}" data-arch="{_esc(arch)}" data-total="{tot:.2f}" data-rule="{rsc:.2f}" data-sem="{ssc:.2f}" data-date="{pub}" data-search="{_esc((c.get('title','') + ' ' + c.get('domain','') + ' ' + ' '.join(c.get('key_facts') or [])).lower())}">
          <div class="ev-top">
            <div class="ev-left">
              <span class="grade-pill grade-{grade.lower()}">{grade}</span>
              <span class="ev-id">[{eid}]</span>
              <span class="ev-meta">{_esc(ARCHETYPE_LABELS.get(arch, arch))} · {_esc(persp_lbl)} · {role} · {ft_txt}</span>
              {inj_badge}
            </div>
            <div class="ev-right">
              <span class="ev-score-num">{tot:.1f}</span><span class="ev-score-den">/100</span>
            </div>
          </div>
          <h4 class="ev-title"><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></h4>
          <div class="ev-subrow">
            <span><code>{dom}</code> · {pub}</span>
            <span class="ev-bd-text">{_esc(bd_detail)}</span>
          </div>
          <div class="mini-bar" aria-hidden="true">
            <span class="mini-rule" style="width:{min(50.0, rsc):.1f}%"></span>
            <span class="mini-sem" style="width:{min(50.0, ssc):.1f}%"></span>
          </div>
          {f'<ul class="ev-facts">{facts_li}</ul>' if facts_li else ''}
          {drawer_content}
        </article>""")

    drop_rows_html: list[str] = []
    for d in dropped:
        drop_rows_html.append(
            f"<tr><td><code>{_esc(d.get('drop_stage', ''))}</code></td>"
            f"<td><code>{_esc(d.get('domain', ''))}</code></td>"
            f"<td>{_esc(d.get('title', '')[:85])}</td>"
            f"<td>{_esc(d.get('drop_reason', ''))}</td></tr>"
        )
    for d in dropped_llm:
        drop_rows_html.append(
            f"<tr><td><code>llm_low_score</code></td>"
            f"<td><code>{_esc(d.get('domain', ''))}</code></td>"
            f"<td>{_esc(d.get('title', '')[:85])}</td>"
            f"<td>总分 {float(d.get('total_score', 0)):.1f} — {_esc(d.get('drop_reason', 'score < 55'))}</td></tr>"
        )
    drop_table_body = "\n".join(drop_rows_html) if drop_rows_html else '<tr><td colspan="4" class="muted">本轮无淘汰记录。</td></tr>'

    hop_rows_html: list[str] = []
    for h in hops:
        hop_rows_html.append(
            f"<tr><td><strong>H{int(h.get('hop', 0)):02d}</strong></td>"
            f"<td><code>{_esc(h.get('hop_type', 'seed'))}</code></td>"
            f"<td><code>{_esc(h.get('perspective', ''))}</code></td>"
            f"<td><code>{_esc(h.get('channel', ''))}</code></td>"
            f"<td>{_esc(h.get('query', ''))}</td>"
            f"<td class='num'>{int(h.get('hits_count', 0))}</td></tr>"
        )
    hop_table_body = "\n".join(hop_rows_html) if hop_rows_html else '<tr><td colspan="6" class="muted">暂无检索跳数记录。</td></tr>'

    gate_badge = (
        '<span class="status-pill status-warn">覆盖度豁免 · 已披露缺口</span>'
        if override_used
        else ('<span class="status-pill status-ok">双门禁已验收 · Verified</span>' if "verified" in stage or "passed" in stage else f'<span class="status-pill">{_esc(stage or "in-progress")}</span>')
    )

    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="{_esc(default_theme)}">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{_esc(topic)} — Deep Intel Curator</title>
<style>
  :root {{
    --bg: #F6F8FB;
    --surface: #FFFFFF;
    --surface-2: #EEF2F7;
    --surface-glass: rgba(255, 255, 255, 0.86);
    --text: #0F172A;
    --text-2: #334155;
    --muted: #64748B;
    --border: #E2E8F0;
    --border-strong: #CBD5E1;
    --accent: #2563EB;
    --accent-soft: rgba(37, 99, 235, 0.10);
    --ok: #059669;
    --ok-soft: rgba(16, 185, 129, 0.13);
    --warn: #D97706;
    --warn-soft: rgba(245, 158, 11, 0.15);
    --danger: #DC2626;
    --danger-soft: rgba(239, 68, 68, 0.14);
    --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
    --shadow-md: 0 4px 20px -4px rgba(15, 23, 42, 0.08), 0 1px 3px rgba(15, 23, 42, 0.05);
    --shadow-pop: 0 14px 36px -6px rgba(15, 23, 42, 0.22), 0 4px 12px rgba(15, 23, 42, 0.08);
    --radius: 14px;
  }}
  [data-theme="dark"] {{
    --bg: #090E1A;
    --surface: #111827;
    --surface-2: #1E293B;
    --surface-glass: rgba(17, 24, 39, 0.86);
    --text: #F1F5F9;
    --text-2: #CBD5E1;
    --muted: #94A3B8;
    --border: #1F2937;
    --border-strong: #334155;
    --accent: #60A5FA;
    --accent-soft: rgba(96, 165, 250, 0.16);
    --ok: #34D399;
    --ok-soft: rgba(52, 211, 153, 0.15);
    --warn: #FBBF24;
    --warn-soft: rgba(251, 191, 36, 0.16);
    --danger: #F87171;
    --danger-soft: rgba(248, 113, 113, 0.18);
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.3);
    --shadow-md: 0 8px 24px -6px rgba(0, 0, 0, 0.45);
    --shadow-pop: 0 18px 40px -6px rgba(0, 0, 0, 0.65);
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "PingFang SC", "Noto Sans SC", "Microsoft YaHei", sans-serif;
    font-size: 15px;
    line-height: 1.78;
    -webkit-font-smoothing: antialiased;
  }}

  /* Sticky Top Glassmorphic Nav & Progress Bar */
  .progress-track {{ position: fixed; top: 0; left: 0; right: 0; height: 3px; z-index: 120; background: transparent; }}
  .progress-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, #2563EB, #10B981); transition: width 0.12s ease-out; }}
  .topbar {{
    position: sticky; top: 0; z-index: 100;
    background: var(--surface-glass);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--border);
  }}
  .topbar-inner {{
    max-width: 1320px; margin: 0 auto; padding: 10px 28px;
    display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  }}
  .brand-group {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
  .brand-dot {{
    width: 10px; height: 10px; border-radius: 50%;
    background: linear-gradient(135deg, #2563EB, #10B981); flex-shrink: 0;
  }}
  .brand-name {{ font-weight: 800; font-size: 13px; letter-spacing: 0.05em; text-transform: uppercase; color: var(--text); white-space: nowrap; }}
  .nav-tabs {{
    display: flex; gap: 4px; background: var(--surface-2); padding: 4px; border-radius: 10px;
  }}
  .tab-btn {{
    border: none; background: transparent; color: var(--muted);
    padding: 6px 13px; border-radius: 7px; font-size: 13px; font-weight: 600; cursor: pointer;
    transition: all 0.15s ease;
  }}
  .tab-btn:hover {{ color: var(--text); }}
  .tab-btn.active {{ background: var(--surface); color: var(--text); box-shadow: var(--shadow-sm); }}
  .top-actions {{ display: flex; gap: 8px; }}
  .act-btn {{
    border: 1px solid var(--border); background: var(--surface); color: var(--text-2);
    padding: 6px 12px; border-radius: 8px; font-size: 12.5px; font-weight: 600; cursor: pointer;
    transition: border-color 0.15s, color 0.15s;
  }}
  .act-btn:hover {{ border-color: var(--accent); color: var(--accent); }}

  /* Main Container */
  .container {{ max-width: 1320px; margin: 0 auto; padding: 28px 28px 72px; }}

  /* Hero Editorial Masthead */
  .hero {{
    position: relative; overflow: hidden;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 18px;
    padding: 32px 36px 28px;
    box-shadow: var(--shadow-md);
    margin-bottom: 22px;
  }}
  .hero::before {{
    content: ""; position: absolute; inset: 0; pointer-events: none;
    background: radial-gradient(640px 220px at 92% 0%, rgba(37,99,235,0.09), transparent 70%),
                radial-gradient(500px 200px at 10% 100%, rgba(16,185,129,0.07), transparent 70%);
  }}
  .hero-badges {{ position: relative; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }}
  .status-pill {{
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 650;
    background: var(--surface-2); color: var(--text-2);
  }}
  .status-mode {{ background: var(--accent-soft); color: var(--accent); text-transform: uppercase; letter-spacing: 0.04em; }}
  .status-ok {{ background: var(--ok-soft); color: var(--ok); }}
  .status-warn {{ background: var(--warn-soft); color: var(--warn); }}
  .hero h1 {{
    position: relative; margin: 0 0 12px;
    font-size: clamp(24px, 3vw, 32px); font-weight: 850; line-height: 1.28; letter-spacing: -0.02em;
  }}
  .hero-meta {{ position: relative; display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; color: var(--muted); }}
  .hero-meta strong {{ color: var(--text-2); }}

  /* Executive KPI Ribbon */
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 14px; margin-bottom: 26px;
  }}
  .kpi {{
    background: var(--surface); border: 1px solid var(--border); border-top: 3px solid var(--accent);
    border-radius: 12px; padding: 16px 18px; box-shadow: var(--shadow-sm);
  }}
  .kpi.k-ok {{ border-top-color: #10B981; }}
  .kpi.k-purple {{ border-top-color: #7C3AED; }}
  .kpi.k-sky {{ border-top-color: #0EA5E9; }}
  .kpi.k-warn {{ border-top-color: #F59E0B; }}
  .kpi-lbl {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
  .kpi-num {{ font-size: 26px; font-weight: 850; line-height: 1.2; margin: 4px 0 2px; font-variant-numeric: tabular-nums; }}
  .kpi-sub {{ font-size: 11.5px; color: var(--muted); }}

  /* View Switching */
  .view-section {{ display: none; animation: fadeIn 0.18s ease; }}
  .view-section.active {{ display: block; }}
  body.show-all .view-section {{ display: block; margin-bottom: 28px; }}
  @keyframes fadeIn {{ from {{ opacity: 0; transform: translateY(4px); }} to {{ opacity: 1; transform: translateY(0); }} }}

  /* Report Tab: Editorial 2-Column Reading Layout */
  .report-grid {{ display: grid; grid-template-columns: 236px minmax(0, 1fr); gap: 28px; align-items: start; }}
  .toc-rail {{
    position: sticky; top: 76px; max-height: calc(100vh - 96px); overflow-y: auto;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 18px 14px; box-shadow: var(--shadow-sm);
  }}
  .toc-title {{ font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); padding: 0 8px 10px; }}
  .toc-link, .toc-sub {{
    display: block; text-decoration: none; color: var(--muted); font-size: 13px;
    padding: 6px 10px; border-radius: 7px; border-left: 2px solid transparent; margin-bottom: 2px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; transition: all 0.14s;
  }}
  .toc-sub {{ padding-left: 22px; font-size: 12.2px; }}
  .toc-link:hover, .toc-sub:hover {{ color: var(--text); background: var(--surface-2); }}
  .toc-link.is-active, .toc-sub.is-active {{ color: var(--accent); background: var(--accent-soft); border-left-color: var(--accent); font-weight: 650; }}

  .prose-card {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    padding: 36px 46px 44px; box-shadow: var(--shadow-md);
  }}
  .prose-inner {{ max-width: 780px; margin: 0 auto; }}
  .prose-inner h2 {{
    font-size: 21px; font-weight: 800; letter-spacing: -0.015em;
    margin: 34px 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--border);
    scroll-margin-top: 84px;
  }}
  .prose-inner h2:first-child {{ margin-top: 0; }}
  .prose-inner h3 {{
    font-size: 16.5px; font-weight: 750; margin: 24px 0 10px; color: var(--text);
    padding-left: 11px; border-left: 3px solid var(--accent); scroll-margin-top: 84px;
  }}
  .prose-inner p {{ margin: 0 0 14px; color: var(--text-2); }}
  .prose-inner ul, .prose-inner ol {{ margin: 0 0 16px; padding-left: 22px; color: var(--text-2); }}
  .prose-inner li {{ margin-bottom: 8px; }}
  .prose-inner strong {{ color: var(--text); }}
  .prose-inner a {{ color: var(--accent); text-decoration: none; }}
  .prose-inner a:hover {{ text-decoration: underline; }}
  .prose-inner code {{
    background: var(--surface-2); padding: 1px 6px; border-radius: 5px; font-size: 13px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  .prose-inner pre {{ background: var(--surface-2); padding: 16px; border-radius: 10px; overflow-x: auto; font-size: 13px; }}
  .prose-inner blockquote {{
    margin: 16px 0; padding: 12px 18px; border-left: 3px solid var(--accent);
    background: var(--surface-2); border-radius: 0 10px 10px 0; color: var(--text-2);
  }}
  .prose-inner hr {{ border: none; border-top: 1px solid var(--border); margin: 28px 0; }}
  .tldr-box {{
    background: linear-gradient(135deg, var(--accent-soft), var(--ok-soft));
    border: 1px solid var(--border); border-left: 4px solid var(--accent);
    border-radius: 14px; padding: 20px 24px 12px; margin-bottom: 26px;
  }}
  .tldr-box h2 {{ border-bottom: none; margin: 0 0 12px; padding-bottom: 0; font-size: 18px; color: var(--accent); }}

  /* Interactive Citation Pills & Badges */
  .cite-pill {{
    display: inline-block; font-size: 11px; font-weight: 750; padding: 1px 6px; border-radius: 5px;
    margin: 0 1.5px; text-decoration: none !important; cursor: pointer;
    background: var(--accent-soft); color: var(--accent); transition: transform 0.12s, background 0.12s;
  }}
  .cite-pill:hover {{ transform: translateY(-1px); background: var(--accent); color: #FFF; }}
  .cite-s {{ background: var(--ok-soft); color: var(--ok); }}
  .cite-s:hover {{ background: var(--ok); color: #FFF; }}
  .cite-missing {{ background: var(--danger-soft); color: var(--danger); }}
  .tag-warn {{ background: var(--warn-soft); color: var(--warn); padding: 1px 6px; border-radius: 5px; font-size: 11px; font-weight: 750; }}
  .tag-infer {{ background: rgba(124,58,237,0.14); color: #7C3AED; padding: 1px 6px; border-radius: 5px; font-size: 11px; font-weight: 750; }}
  .tag-danger {{ background: var(--danger-soft); color: var(--danger); padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 750; }}

  /* Floating Citation Popover */
  .cite-popover {{
    position: fixed; z-index: 300; width: 340px; max-width: calc(100vw - 24px);
    background: var(--surface); border: 1px solid var(--border-strong); border-radius: 12px;
    padding: 14px 16px; box-shadow: var(--shadow-pop); pointer-events: none;
    opacity: 0; transform: translateY(6px); transition: opacity 0.14s ease, transform 0.14s ease;
  }}
  .cite-popover.visible {{ opacity: 1; transform: translateY(0); }}
  .pop-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; font-size: 12px; }}
  .pop-title {{ font-weight: 700; font-size: 13.5px; line-height: 1.4; margin-bottom: 6px; color: var(--text); }}
  .pop-meta {{ font-size: 11.5px; color: var(--muted); margin-bottom: 6px; }}
  .pop-fact {{ font-size: 12px; color: var(--text-2); line-height: 1.5; border-top: 1px solid var(--border); padding-top: 6px; }}

  /* Panels, Tables & Charts */
  .panel {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    padding: 26px 30px; box-shadow: var(--shadow-md); margin-bottom: 22px;
  }}
  .panel-head {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 10px; margin-bottom: 18px; }}
  .panel h2 {{ margin: 0; font-size: 19px; font-weight: 800; }}
  .panel-sub {{ font-size: 13px; color: var(--muted); }}
  .charts-2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin-bottom: 18px; }}
  .chart-card {{
    background: var(--bg); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px;
  }}
  .chart-card h3 {{ margin: 0 0 12px; font-size: 13px; font-weight: 750; color: var(--muted); letter-spacing: 0.02em; }}
  .chart-svg {{ width: 100%; height: auto; display: block; }}
  .svg-label {{ fill: var(--text-2); font-size: 11.5px; font-weight: 550; }}
  .svg-axis {{ fill: var(--muted); font-size: 10.5px; }}
  .svg-accent {{ fill: var(--accent); font-weight: 750; }}
  .svg-bar-val {{ fill: #FFFFFF; font-size: 13px; font-weight: 800; }}
  .svg-pct {{ fill: var(--muted); font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums; }}
  .svg-score {{ fill: var(--text); font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums; }}
  .svg-donut-num {{ fill: var(--text); font-size: 22px; font-weight: 850; font-variant-numeric: tabular-nums; }}

  .table-wrap {{ overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; margin: 14px 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ background: var(--surface-2); font-weight: 750; color: var(--text); font-size: 12px; }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr:nth-child(even) {{ background: rgba(148, 163, 184, 0.05); }}
  tbody tr:hover {{ background: var(--accent-soft); }}
  td.num {{ font-variant-numeric: tabular-nums; font-weight: 700; }}

  /* Evidence Explorer */
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 18px; }}
  .chip-group {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .chip {{
    border: 1px solid var(--border); background: var(--bg); color: var(--text-2);
    padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 650; cursor: pointer;
  }}
  .chip.active {{ background: var(--accent); color: #FFF; border-color: var(--accent); }}
  .ctrl-select, .ctrl-search {{
    padding: 6px 11px; border-radius: 8px; border: 1px solid var(--border);
    background: var(--bg); color: var(--text); font-size: 12.5px;
  }}
  .ctrl-search {{ margin-left: auto; min-width: 220px; }}
  .ev-card {{
    background: var(--bg); border: 1px solid var(--border); border-radius: 12px;
    padding: 18px 20px; margin-bottom: 12px; transition: border-color 0.2s, box-shadow 0.2s;
  }}
  .ev-card.spotlight {{ border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }}
  .ev-top {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .ev-left {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .grade-pill {{
    display: inline-flex; align-items: center; justify-content: center;
    min-width: 26px; height: 22px; padding: 0 7px; border-radius: 6px;
    font-size: 11.5px; font-weight: 800; color: #FFF;
  }}
  .grade-s {{ background: #10B981; }}
  .grade-a {{ background: #2563EB; }}
  .grade-b {{ background: #6366F1; }}
  .grade-drop {{ background: #94A3B8; }}
  .ev-id {{ font-weight: 800; font-size: 13px; }}
  .ev-meta {{ font-size: 12px; color: var(--muted); }}
  .ev-score-num {{ font-size: 20px; font-weight: 850; color: var(--accent); font-variant-numeric: tabular-nums; }}
  .ev-score-den {{ font-size: 12px; color: var(--muted); }}
  .ev-title {{ margin: 8px 0 4px; font-size: 15.5px; font-weight: 750; line-height: 1.4; }}
  .ev-title a {{ color: var(--text); text-decoration: none; }}
  .ev-title a:hover {{ color: var(--accent); text-decoration: underline; }}
  .ev-subrow {{ display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; font-size: 12px; color: var(--muted); margin-bottom: 8px; }}
  .mini-bar {{ height: 6px; border-radius: 999px; background: var(--surface-2); overflow: hidden; display: flex; margin-bottom: 10px; }}
  .mini-rule {{ background: linear-gradient(90deg, #3B82F6, #6366F1); height: 100%; }}
  .mini-sem {{ background: linear-gradient(90deg, #10B981, #059669); height: 100%; }}
  .ev-facts {{ margin: 0; padding-left: 18px; font-size: 13.5px; color: var(--text-2); }}
  .ev-facts li {{ margin-bottom: 4px; }}
  .ev-drawer {{ margin-top: 10px; font-size: 12.5px; color: var(--muted); }}
  .ev-drawer summary {{ cursor: pointer; font-weight: 600; color: var(--accent); user-select: none; }}
  .ev-quote {{ margin: 8px 0; padding: 8px 12px; border-left: 2px solid var(--accent); background: var(--surface); border-radius: 0 6px 6px 0; color: var(--text-2); }}
  .ev-lim {{ margin-top: 6px; }}
  .muted {{ color: var(--muted); }}
  footer {{ text-align: center; font-size: 12px; color: var(--muted); padding: 28px 0 8px; }}

  @media (max-width: 1080px) {{
    .kpi-grid {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
    .report-grid {{ grid-template-columns: 1fr; }}
    .toc-rail {{ position: static; max-height: none; }}
    .charts-2 {{ grid-template-columns: 1fr; }}
  }}
  @media (max-width: 640px) {{
    .container {{ padding: 16px; }}
    .prose-card {{ padding: 22px 18px; }}
    .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .hero {{ padding: 22px 20px; }}
  }}
  @media print {{
    .topbar, .progress-track, .toc-rail, .toolbar, .cite-popover {{ display: none !important; }}
    .view-section {{ display: block !important; margin-bottom: 20px; }}
    .report-grid {{ display: block; }}
    .prose-card {{ border: none; box-shadow: none; padding: 0; }}
    .prose-inner {{ max-width: none; }}
    .panel, .hero, .kpi, .ev-card {{ box-shadow: none; break-inside: avoid; }}
    .ev-drawer {{ display: block; }}
  }}
</style>
</head>
<body>
<div class="progress-track"><div id="read-progress" class="progress-fill"></div></div>
<div id="cite-popover" class="cite-popover" role="tooltip"></div>

<nav class="topbar">
  <div class="topbar-inner">
    <div class="brand-group">
      <span class="brand-dot"></span>
      <span class="brand-name">Deep Intel Curator</span>
    </div>
    <div class="nav-tabs" role="tablist">
      <button class="tab-btn active" data-tab="report" onclick="switchTab('report', this)">深度报告</button>
      <button class="tab-btn" data-tab="analytics" onclick="switchTab('analytics', this)">数据透视</button>
      <button class="tab-btn" data-tab="ledger" onclick="switchTab('ledger', this)">信源台账 ({len(cards)})</button>
      <button class="tab-btn" data-tab="audit" onclick="switchTab('audit', this)">降噪溯源</button>
      <button class="tab-btn" data-tab="all" onclick="switchTab('all', this)">全部展开</button>
    </div>
    <div class="top-actions">
      <button class="act-btn" onclick="toggleTheme()">切换明暗</button>
      <button class="act-btn" onclick="window.print()">导出 PDF</button>
    </div>
  </div>
</nav>

<div class="container">
  <header class="hero">
    <div class="hero-badges">
      <span class="status-pill status-mode">{_esc(mode)}</span>
      {gate_badge}
      <span class="status-pill">时间锚点 {_esc(anchor_date or 'N/A')}</span>
      <span class="status-pill">四类信源覆盖 {sum(1 for v in arch_counts.values() if v > 0)}/4</span>
    </div>
    <h1>{_esc(topic)}</h1>
    <div class="hero-meta">
      <span>Run ID: <code>{_esc(manifest.get('run_id', run_dir.name))}</code></span>
      <span>检索语言: <strong>{_esc(', '.join(manifest.get('languages') or ['zh', 'en']))}</strong></span>
      <span>检索跳数: <strong>{len(hops)} Hops</strong></span>
      <span>漏斗筛选: <strong>{len(raw_items)} → {len(valid_cards)} 篇精选</strong></span>
    </div>
  </header>

  <section class="kpi-grid">
    <div class="kpi">
      <div class="kpi-lbl">独立信源家族</div>
      <div class="kpi-num">{len(families)}</div>
      <div class="kpi-sub">原始搜罗 {len(raw_items)} 条</div>
    </div>
    <div class="kpi k-ok">
      <div class="kpi-lbl">S / A 核心高分</div>
      <div class="kpi-num">{len(sa_cards)}</div>
      <div class="kpi-sub">S:{grade_counts['S']} · A:{grade_counts['A']} · B:{grade_counts['B']}</div>
    </div>
    <div class="kpi k-purple">
      <div class="kpi-lbl">一手源占比</div>
      <div class="kpi-num">{primary_pct:.0f}%</div>
      <div class="kpi-sub">{primary_cnt} / {len(valid_cards)} 有效证据</div>
    </div>
    <div class="kpi k-sky">
      <div class="kpi-lbl">S/A 全文精读率</div>
      <div class="kpi-num">{ft_pct:.0f}%</div>
      <div class="kpi-sub">{ft_cnt} / {len(sa_cards)} 已落盘核验</div>
    </div>
    <div class="kpi k-warn">
      <div class="kpi-lbl">反面质疑证据</div>
      <div class="kpi-num">{counter_cnt}</div>
      <div class="kpi-sub">防确认偏误覆盖</div>
    </div>
    <div class="kpi k-ok">
      <div class="kpi-lbl">高分信源均分</div>
      <div class="kpi-num">{avg_sa:.1f}</div>
      <div class="kpi-sub">双段百分制 / 100</div>
    </div>
  </section>

  <!-- TAB 1: Synthesis Report -->
  <section id="view-report" class="view-section active">
    <div class="report-grid">
      <aside class="toc-rail">
        <div class="toc-title">目录导航 / Contents</div>
        <nav id="toc-nav">{"".join(toc_links) or '<span class="muted">暂无目录</span>'}</nav>
      </aside>
      <article class="prose-card">
        <div class="prose-inner">
          {report_html}
        </div>
      </article>
    </div>
  </section>

  <!-- TAB 2: Visual Analytics -->
  <section id="view-analytics" class="view-section">
    <div class="panel">
      <div class="panel-head">
        <h2>广度与质量数据透视 / Visual Analytics</h2>
        <span class="panel-sub">全部图表基于确定性台账 JSONL 实时渲染 · 零外部依赖</span>
      </div>
      <div class="charts-2">
        <div class="chart-card">
          <h3>信息筛选降噪漏斗 / Screening Funnel</h3>
          {funnel_svg}
        </div>
        <div class="chart-card">
          <h3>五维正交视角覆盖 / 5-Perspective Radar</h3>
          {radar_svg}
        </div>
      </div>
      <div class="chart-card" style="margin-bottom: 18px;">
        <h3>四类信源生态广度分布 / Source Archetype Breadth</h3>
        {arch_svg}
      </div>
      <div class="chart-card" style="margin-bottom: 18px;">
        <h3>Top 12 高分信源双段分拆解 / Rule (0–50) + Semantic (0–50)</h3>
        {bars_svg}
      </div>
      <div class="charts-2" style="margin-bottom: 0;">
        <div class="chart-card">
          <h3>信源角色分布 / Role Distribution</h3>
          {role_svg}
        </div>
        <div class="chart-card">
          <h3>综合评级分布 / Grade Distribution</h3>
          {grade_svg}
        </div>
      </div>
    </div>
  </section>

  <!-- TAB 3: Interactive Evidence Explorer -->
  <section id="view-ledger" class="view-section">
    <div class="panel">
      <div class="panel-head">
        <h2>可筛选信源证据台账 / Interactive Evidence Ledger</h2>
        <span class="panel-sub" id="ev-counter">共 {len(cards)} 条记录</span>
      </div>
      <div class="toolbar">
        <div class="chip-group">
          <button class="chip active" onclick="setGrade('ALL', this)">全部 ({len(cards)})</button>
          <button class="chip" onclick="setGrade('S', this)">S ({grade_counts['S']})</button>
          <button class="chip" onclick="setGrade('A', this)">A ({grade_counts['A']})</button>
          <button class="chip" onclick="setGrade('B', this)">B ({grade_counts['B']})</button>
          <button class="chip" onclick="setGrade('DROP', this)">淘汰 ({grade_counts['DROP']})</button>
        </div>
        <select id="arch-filter" class="ctrl-select" onchange="applyFilters()">
          <option value="ALL">全部信源类型</option>
          <option value="official_academic">官方 / 学术论文</option>
          <option value="code_ecosystem">开源项目 / 代码</option>
          <option value="deep_editorial">深度媒体 / 博客</option>
          <option value="high_discussion_community">高讨论量社区</option>
        </select>
        <select id="sort-by" class="ctrl-select" onchange="sortCards()">
          <option value="total">按综合总分排序</option>
          <option value="sem">按 LLM 深度分排序</option>
          <option value="rule">按规则初筛分排序</option>
          <option value="date">按发布日期排序</option>
        </select>
        <input type="search" id="ev-search" class="ctrl-search" placeholder="搜索标题、域名、核心事实..." oninput="applyFilters()"/>
      </div>
      <div id="ev-list">
        {"".join(ev_cards_html) or '<p class="muted">暂无证据卡。</p>'}
      </div>
    </div>
  </section>

  <!-- TAB 4: Audit & Provenance -->
  <section id="view-audit" class="view-section">
    <div class="panel">
      <div class="panel-head">
        <h2>淘汰与降噪透明审计 / Noise &amp; Drop Audit</h2>
        <span class="panel-sub">规则拦截 + 精读低分淘汰共 {len(dropped) + len(dropped_llm)} 条</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>拦截阶段</th><th>域名</th><th>标题</th><th>淘汰原因</th></tr></thead>
          <tbody>{drop_table_body}</tbody>
        </table>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">
        <h2>检索跳数溯源轨迹 / Retrieval Hop Timeline</h2>
        <span class="panel-sub">共记录 {len(hops)} 轮检索与核验跳数</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Hop</th><th>类型</th><th>视角</th><th>通道</th><th>查询词</th><th>命中数</th></tr></thead>
          <tbody>{hop_table_body}</tbody>
        </table>
      </div>
    </div>
  </section>

  <footer>Generated locally by <strong>deep-intel-curator</strong> · Standalone Zero-CDN Visual Intelligence Report</footer>
</div>

<script>
  const CITE_DATA = {_safe_json_for_script(cite_preview_data)};
  let activeGrade = 'ALL';

  function toggleTheme() {{
    const el = document.documentElement;
    const next = el.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    el.setAttribute('data-theme', next);
    try {{ localStorage.setItem('dic_theme', next); }} catch (e) {{}}
  }}
  (function initTheme() {{
    try {{
      const saved = localStorage.getItem('dic_theme');
      if (saved === 'dark' || saved === 'light') document.documentElement.setAttribute('data-theme', saved);
    }} catch (e) {{}}
  }})();

  function switchTab(tab, btn) {{
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    else {{
      const targetBtn = document.querySelector('.tab-btn[data-tab="' + tab + '"]');
      if (targetBtn) targetBtn.classList.add('active');
    }}
    if (tab === 'all') {{
      document.body.classList.add('show-all');
      document.querySelectorAll('.view-section').forEach(s => s.classList.add('active'));
    }} else {{
      document.body.classList.remove('show-all');
      document.querySelectorAll('.view-section').forEach(s => s.classList.remove('active'));
      const target = document.getElementById('view-' + tab);
      if (target) target.classList.add('active');
    }}
  }}

  function jumpToCard(eid) {{
    if (!document.body.classList.contains('show-all')) {{
      switchTab('ledger', null);
    }}
    // Reset grade/arch filters if card is currently hidden
    const card = document.getElementById('card-' + eid);
    if (!card) return;
    if (card.style.display === 'none') {{
      activeGrade = 'ALL';
      document.getElementById('arch-filter').value = 'ALL';
      document.getElementById('ev-search').value = '';
      applyFilters();
    }}
    card.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
    card.classList.add('spotlight');
    setTimeout(() => card.classList.remove('spotlight'), 1800);
  }}

  function setGrade(grade, btn) {{
    activeGrade = grade;
    document.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
    if (btn) btn.classList.add('active');
    applyFilters();
  }}

  function applyFilters() {{
    const arch = document.getElementById('arch-filter').value;
    const q = (document.getElementById('ev-search').value || '').trim().toLowerCase();
    let shown = 0;
    document.querySelectorAll('.ev-card').forEach(card => {{
      const okG = (activeGrade === 'ALL') || (card.dataset.grade === activeGrade);
      const okA = (arch === 'ALL') || (card.dataset.arch === arch);
      const okQ = !q || (card.dataset.search || '').includes(q);
      const visible = okG && okA && okQ;
      card.style.display = visible ? '' : 'none';
      if (visible) shown++;
    }});
    const counter = document.getElementById('ev-counter');
    if (counter) counter.textContent = '显示 ' + shown + ' 条证据记录';
  }}

  function sortCards() {{
    const key = document.getElementById('sort-by').value;
    const list = document.getElementById('ev-list');
    const cards = Array.from(list.querySelectorAll('.ev-card'));
    cards.sort((a, b) => {{
      if (key === 'date') return (b.dataset.date || '').localeCompare(a.dataset.date || '');
      return parseFloat(b.dataset[key] || '0') - parseFloat(a.dataset[key] || '0');
    }});
    cards.forEach(c => list.appendChild(c));
  }}

  // Reading progress indicator
  window.addEventListener('scroll', () => {{
    const h = document.documentElement;
    const max = h.scrollHeight - h.clientHeight;
    const pct = max > 0 ? Math.min(100, Math.max(0, (h.scrollTop / max) * 100)) : 0;
    document.getElementById('read-progress').style.width = pct + '%';
  }}, {{ passive: true }});

  // Scroll-spied TOC active highlight
  (function initTocSpy() {{
    const links = Array.from(document.querySelectorAll('#toc-nav a[data-toc]'));
    if (!links.length || !('IntersectionObserver' in window)) return;
    const obs = new IntersectionObserver(entries => {{
      entries.forEach(entry => {{
        if (entry.isIntersecting) {{
          links.forEach(l => l.classList.toggle('is-active', l.dataset.toc === entry.target.id));
        }}
      }});
    }}, {{ rootMargin: '-84px 0px -70% 0px', threshold: 0.01 }});
    links.forEach(l => {{
      const el = document.getElementById(l.dataset.toc);
      if (el) obs.observe(el);
    }});
  }})();

  // Floating Citation Popover
  (function initCitePopover() {{
    const pop = document.getElementById('cite-popover');
    if (!pop) return;
    function showPop(el, ev) {{
      const d = CITE_DATA[el.dataset.cite];
      if (!d) return;
      pop.replaceChildren();
      const head = document.createElement('div');
      head.className = 'pop-head';
      const left = document.createElement('strong');
      left.textContent = '[' + d.id + '] ' + d.grade + '级 · ' + d.total + '分';
      const right = document.createElement('span');
      right.textContent = '规则 ' + d.rule + ' + 深度 ' + d.sem;
      right.style.color = 'var(--muted)';
      head.append(left, right);

      const title = document.createElement('div');
      title.className = 'pop-title';
      title.textContent = d.title;

      const meta = document.createElement('div');
      meta.className = 'pop-meta';
      meta.textContent = d.arch + ' · ' + d.domain + ' · ' + d.date + (d.inj ? ' · 含疑似注入提示已隔离' : '');

      pop.append(head, title, meta);
      if (d.fact) {{
        const fact = document.createElement('div');
        fact.className = 'pop-fact';
        fact.textContent = d.fact;
        pop.append(fact);
      }}

      const rect = el.getBoundingClientRect();
      const top = Math.max(12, rect.top - 140);
      const leftPos = Math.min(window.innerWidth - 356, Math.max(12, rect.left - 40));
      pop.style.top = (rect.top > 180 ? rect.top - pop.offsetHeight - 10 : rect.bottom + 10) + 'px';
      pop.style.left = leftPos + 'px';
      pop.classList.add('visible');
    }}
    document.querySelectorAll('.cite-pill[data-cite]').forEach(el => {{
      el.addEventListener('mouseenter', ev => showPop(el, ev));
      el.addEventListener('mouseleave', () => pop.classList.remove('visible'));
    }});
  }})();
</script>
</body>
</html>
"""

    target_out = out_path or (run_dir / "report_visual.html")
    target_out.parent.mkdir(parents=True, exist_ok=True)
    target_out.write_text(page_html, encoding="utf-8")

    return {
        "status": "ok",
        "output_html": str(target_out.resolve()),
        "bytes": len(page_html.encode("utf-8")),
        "evidence_cards_rendered": len(cards),
        "dropped_audit_rows": len(dropped) + len(dropped_llm),
        "hops_rendered": len(hops),
        "selected_for_fetch": selected_cnt,
        "archetypes_rendered": arch_counts,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="visualizer.py",
        description="Render a standalone, publication-grade interactive visual HTML report from a research run",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("render", help="Generate standalone report_visual.html for a run directory")
    pr.add_argument("--run-dir", required=True, help="Research run directory")
    pr.add_argument("--report", help="Optional custom report.md path (defaults to <run-dir>/report.md)")
    pr.add_argument("--out", help="Optional output HTML path (defaults to <run-dir>/report_visual.html)")
    pr.add_argument("--title", help="Optional override title")
    pr.add_argument("--theme", choices=["light", "dark"], default="light")
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    res = render_visual_report(
        Path(args.run_dir).expanduser().resolve(),
        report_path=Path(args.report).expanduser().resolve() if args.report else None,
        out_path=Path(args.out).expanduser().resolve() if args.out else None,
        title_override=args.title,
        default_theme=args.theme,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
