#!/usr/bin/env python3
"""Minimalist Editorial Standalone Visual HTML Report Generator.

Transforms a verified deep-intel-curator run directory into a clean, zero-CDN,
100% offline editorial web report (`report_visual.html`):

- Viewport-adaptive fluid typography with 1-click Page Size switcher (标准 / 宽屏 / 铺满)
- Content-first Report view with Left/Right switchable & 1-click collapsible outline TOC
- Dedicated Visual Analytics tab (`图表`): Rule-vs-Semantic Quadrant Scatter, 5-Axis Perspective Radar,
  Archetype Proportional Ring, 5x4 Perspective x Archetype Heatmap, Publication Timeline Histogram,
  Screening Funnel, Top-12 Stacked Score Breakdown, and Source Family Leaderboard Table
- Embedded custom Deep Intel Curator geometric SVG brand icon & offline browser tab favicon
- 5 curated editorial themes: paper | swiss | nordic | sepia | mono (WCAG AA across Light & Dark)
- Icon-only 3-way appearance control (Sun / Moon / System) with prefers-color-scheme sync
- Floating [E#] citation previews, 1-click Markdown copy, `/` search shortcut, and offline CSV export
- Strict XSS escaping, safe JSON embedding, and http/https URL allowlist
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import quote

from _common import (
    ARCHETYPES,
    PERSPECTIVES,
    SKILL_ROOT,
    detect_domain_pack,
    ensure_utf8_stdio,
    load_effective_source_matrix,
    read_json,
    read_jsonl,
)
from scorer import infer_source_archetype

ensure_utf8_stdio()

STYLE_PRESETS = ("paper", "swiss", "nordic", "sepia", "mono")

DEFAULT_BRAND_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" '
    'role="img" aria-label="Deep Intel Curator">'
    '<rect x="2" y="2" width="60" height="60" rx="15" fill="#15181F" stroke="#2D3340" stroke-width="1.5"/>'
    '<path d="M15 25 A19 19 0 0 1 49 25" fill="none" stroke="#F6F4EF" stroke-width="4.6" stroke-linecap="round"/>'
    '<path d="M19.5 31.5 L32 50 L44.5 31.5" fill="none" stroke="#F6F4EF" stroke-width="4.6" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle cx="32" cy="29.5" r="6.2" fill="#E05536"/>'
    "</svg>"
)

# Headings that represent bibliography / scoring transparency appendices rather than core report prose
APPENDIX_HEADING_RE = re.compile(
    r"^(?:"
    r"信息源评分排行榜与筛选透明表"
    r"|信源评分(?:排行榜)?与筛选透明表"
    r"|信息源透明表"
    r"|参考信源索引"
    r"|完整引用索引"
    r"|参考资料与引用索引"
    r"|淘汰与降噪统计"
    r"|被淘汰低分信源汇总"
    r"|source\s+scoring(?:\s*[&and]+\s*transparency)?"
    r"|bibliography"
    r"|references(?:\s+index)?"
    r"|dropped\s+sources?"
    r")(?:\s*[（(].*[）)])?$",
    re.I,
)

PERSPECTIVE_LABELS = {
    "primary_official": "一手官方",
    "domain_analysis": "垂直深度",
    "community_feedback": "社区体感",
    "data_benchmarks": "量化数据",
    "counterevidence": "反面质疑",
}

ARCHETYPE_LABELS = {
    "primary_authoritative": "一手权威",
    "structured_data_artifacts": "数据 / 制品",
    "deep_editorial": "深度专栏",
    "community_practitioner": "讨论社区",
}

ROLE_LABELS = {
    "primary": "一手",
    "secondary": "分析",
    "community": "社区",
    "counterevidence": "反证",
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


def _load_brand_icon_svg() -> str:
    icon_path = SKILL_ROOT / "assets" / "icon.svg"
    if icon_path.exists():
        try:
            raw = icon_path.read_text(encoding="utf-8").strip()
            if raw.startswith("<svg") and raw.endswith("</svg>"):
                return raw
        except OSError:
            pass
    return DEFAULT_BRAND_ICON_SVG


def _favicon_data_uri(svg_markup: str) -> str:
    compact = re.sub(r"\s+", " ", svg_markup).strip()
    return "data:image/svg+xml," + quote(compact, safe=":/;=?@!$&'()*+,")


def _estimate_reading_minutes(md_text: str) -> int:
    clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md_text)
    clean = re.sub(r"[#*`>|_\-\[\]]", " ", clean)
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", clean))
    en_words = len(re.findall(r"[A-Za-z0-9]+", clean))
    mins = (cjk_chars / 420.0) + (en_words / 230.0)
    return max(1, int(math.ceil(mins)))


def split_report_and_appendix(md_text: str) -> tuple[str, str]:
    """Split substantive report prose from trailing/embedded bibliography & scoring appendices.

    Operates per-H2 section so substantive sections appearing after a scoring table
    (e.g. '信息盲区与后续追踪建议') remain in the main report view.
    """
    lines = md_text.splitlines()
    main_lines: list[str] = []
    app_lines: list[str] = []
    in_code = False
    in_appendix = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            (app_lines if in_appendix else main_lines).append(line)
            continue
        if not in_code:
            hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
            if hm and len(hm.group(1)) == 2:
                heading_clean = re.sub(r"[`*_]", "", hm.group(2)).strip()
                in_appendix = bool(APPENDIX_HEADING_RE.match(heading_clean))
        (app_lines if in_appendix else main_lines).append(line)

    while main_lines and (not main_lines[-1].strip() or re.fullmatch(r"-{3,}|\*{3,}", main_lines[-1].strip())):
        main_lines.pop()

    return "\n".join(main_lines), "\n".join(app_lines).strip()


# ---------------------------------------------------------------------------
# Minimalist Tufte-Style Pure Inline SVG Visualizations (Zero CDN / Zero Gradients)
# ---------------------------------------------------------------------------

def _svg_screening_flow(stages: list[tuple[str, int]]) -> str:
    max_v = max((v for _, v in stages), default=1) or 1
    w, h = 760, 128
    bar_x = 92
    bar_w = 560
    row_h = 28

    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Screening Flow">']
    for idx, (label, val) in enumerate(stages):
        y = 10 + idx * row_h
        bw = max(4.0, bar_w * (val / max_v)) if val > 0 else 0.0
        pct = round((val / max_v) * 100) if max_v else 0
        fill = "var(--accent)" if idx == len(stages) - 1 else "var(--ink)"
        opacity = "0.92" if idx == len(stages) - 1 else f"{0.22 + idx * 0.16:.2f}"
        parts.append(
            f'<text x="{bar_x - 14}" y="{y + 12}" text-anchor="end" class="svg-label">{_esc(label)}</text>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bar_w}" height="7" rx="2" fill="var(--surface)"/>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bw:.1f}" height="7" rx="2" fill="{fill}" opacity="{opacity}"/>'
            f'<text x="{bar_x + bar_w + 14}" y="{y + 12}" class="svg-num">{val}</text>'
            f'<text x="{w - 6}" y="{y + 12}" text-anchor="end" class="svg-muted">{pct}%</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_archetype_donut(rows: list[tuple[str, int]]) -> str:
    """Proportional donut ring + clean inline legend for the 4 universal source archetypes."""
    total = sum(v for _, v in rows)
    w, h = 420, 176
    cx, cy, r = 84, 88, 56
    circ = 2.0 * math.pi * r
    palette = [
        ("var(--accent)", "0.95"),
        ("var(--ink)", "0.78"),
        ("var(--ink)", "0.46"),
        ("var(--ink)", "0.24"),
    ]

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Source Archetype Breadth">',
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--surface)" stroke-width="18"/>',
    ]
    if total > 0:
        offset = 0.0
        for idx, (_, val) in enumerate(rows):
            if val <= 0:
                continue
            seg = circ * (val / total)
            stroke_c, op = palette[idx % len(palette)]
            dash_seg = max(2.0, seg - 1.5)
            parts.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{stroke_c}" '
                f'stroke-opacity="{op}" stroke-width="18" '
                f'stroke-dasharray="{dash_seg:.2f} {circ - dash_seg:.2f}" '
                f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})"/>'
            )
            offset += seg

    parts.append(
        f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" class="svg-donut-num">{total}</text>'
        f'<text x="{cx}" y="{cy + 16}" text-anchor="middle" class="svg-muted">有效信源</text>'
    )

    lx = 176
    for idx, (label, val) in enumerate(rows):
        y = 38 + idx * 33
        pct = round(val / total * 100) if total else 0
        stroke_c, op = palette[idx % len(palette)]
        parts.append(
            f'<rect x="{lx}" y="{y - 9}" width="10" height="10" rx="2" fill="{stroke_c}" opacity="{op}"/>'
            f'<text x="{lx + 18}" y="{y}" class="svg-label">{_esc(label)}</text>'
            f'<text x="{w - 50}" y="{y}" text-anchor="end" class="svg-num">{val}</text>'
            f'<text x="{w - 8}" y="{y}" text-anchor="end" class="svg-muted">{pct}%</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_perspective_radar(rows: list[tuple[str, int]]) -> str:
    """Clean 5-axis editorial pentagon radar chart for orthogonal perspective coverage."""
    n = len(rows) or 5
    max_v = max([v for _, v in rows] + [1])
    w, h = 420, 224
    cx, cy, max_r = 210, 118, 76

    def _pt(idx: int, frac: float) -> tuple[float, float]:
        ang = -math.pi / 2.0 + idx * (2.0 * math.pi / n)
        return cx + math.cos(ang) * max_r * frac, cy + math.sin(ang) * max_r * frac

    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Perspective Coverage">']
    # Concentric grid polygons
    for frac in (0.33, 0.66, 1.0):
        pts = " ".join(f"{_pt(i, frac)[0]:.1f},{_pt(i, frac)[1]:.1f}" for i in range(n))
        parts.append(f'<polygon points="{pts}" fill="none" stroke="var(--line)" stroke-width="1"/>')
    # Axis spokes
    for i in range(n):
        x2, y2 = _pt(i, 1.0)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="var(--line)" stroke-width="1"/>')

    # Data polygon
    if sum(v for _, v in rows) > 0:
        dpts = []
        for i, (_, val) in enumerate(rows):
            frac = max(0.08, val / max_v) if val > 0 else 0.04
            dpts.append(_pt(i, frac))
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in dpts)
        parts.append(
            f'<polygon points="{poly}" fill="var(--accent)" fill-opacity="0.16" '
            f'stroke="var(--accent)" stroke-width="2"/>'
        )
        for x, y in dpts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="var(--accent)"/>')

    # Axis labels + counts
    for i, (label, val) in enumerate(rows):
        ang = -math.pi / 2.0 + i * (2.0 * math.pi / n)
        lx = cx + math.cos(ang) * (max_r + 22)
        ly = cy + math.sin(ang) * (max_r + 20)
        anchor = "middle"
        if math.cos(ang) > 0.25:
            anchor = "start"
        elif math.cos(ang) < -0.25:
            anchor = "end"
        parts.append(
            f'<text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="{anchor}" class="svg-label">'
            f'{_esc(label)} <tspan class="svg-num">({val})</tspan></text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_score_quadrant(cards: list[dict[str, Any]]) -> str:
    """Interactive Rule (0-50) vs Semantic (0-50) scatter plot with 70/85 grade diagonal lines."""
    if not cards:
        return '<p class="muted">暂无评分分布数据。</p>'

    w, h = 680, 320
    pl, pr, pt, pb = 54, 28, 22, 42
    pw = w - pl - pr
    ph = h - pt - pb

    def _sx(rule_v: float) -> float:
        return pl + (max(0.0, min(50.0, rule_v)) / 50.0) * pw

    def _sy(sem_v: float) -> float:
        return pt + ph - (max(0.0, min(50.0, sem_v)) / 50.0) * ph

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Rule vs Semantic Score Quadrant">',
        f'<rect x="{pl}" y="{pt}" width="{pw}" height="{ph}" fill="var(--surface)" fill-opacity="0.45" rx="3"/>',
    ]

    # Grid lines at 10, 20, 30, 40, 50
    for tick in range(0, 51, 10):
        tx = _sx(tick)
        ty = _sy(tick)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{pt}" x2="{tx:.1f}" y2="{pt + ph}" stroke="var(--line)" stroke-width="1"/>'
            f'<text x="{tx:.1f}" y="{pt + ph + 16}" text-anchor="middle" class="svg-muted">{tick}</text>'
            f'<line x1="{pl}" y1="{ty:.1f}" x2="{pl + pw}" y2="{ty:.1f}" stroke="var(--line)" stroke-width="1"/>'
            f'<text x="{pl - 10}" y="{ty + 4:.1f}" text-anchor="end" class="svg-muted">{tick}</text>'
        )

    # Diagonal iso-score lines: rule + sem = 70 (A line) and 85 (S line)
    for thresh, lbl, color in ((70.0, "A (70)", "var(--muted)"), (85.0, "S (85)", "var(--accent)")):
        x1 = max(0.0, thresh - 50.0)
        y1 = thresh - x1
        x2 = min(50.0, thresh)
        y2 = thresh - x2
        parts.append(
            f'<line x1="{_sx(x1):.1f}" y1="{_sy(y1):.1f}" x2="{_sx(x2):.1f}" y2="{_sy(y2):.1f}" '
            f'stroke="{color}" stroke-dasharray="4 3" stroke-width="1.2" opacity="0.75"/>'
            f'<text x="{_sx(x1) + 6:.1f}" y="{_sy(y1) + 12:.1f}" class="svg-muted" fill="{color}">{lbl}</text>'
        )

    # Axis titles
    parts.append(
        f'<text x="{pl + pw / 2:.1f}" y="{h - 6}" text-anchor="middle" class="svg-label">Python 规则初筛分 (0–50)</text>'
        f'<text x="16" y="{pt + ph / 2:.1f}" text-anchor="middle" class="svg-label" '
        f'transform="rotate(-90 16 {pt + ph / 2:.1f})">LLM 原文精读分 (0–50)</text>'
    )

    # Points with deterministic label de-collision so clustered scores stay legible
    placed_labels: list[tuple[float, float]] = []
    offsets = [(8.0, 3.5), (8.0, -7.5), (-26.0, 3.5), (-26.0, -7.5), (8.0, 12.5), (-26.0, 12.5), (14.0, -14.0)]
    for c in sorted(cards, key=lambda item: (-float(item.get("total_score", 0)), str(item.get("evidence_id", "")))):
        eid = str(c.get("evidence_id", ""))
        grade = str(c.get("grade", "B"))
        rsc = float(c.get("rule_score", 0))
        ssc = float(c.get("semantic_score", 0))
        cx = _sx(rsc)
        cy = _sy(ssc)
        if grade == "S":
            fill, rad, op = "var(--accent)", 6.2, "0.95"
        elif grade == "A":
            fill, rad, op = "var(--ink)", 5.0, "0.82"
        elif grade == "B":
            fill, rad, op = "var(--muted)", 4.4, "0.70"
        else:
            fill, rad, op = "var(--muted)", 3.8, "0.35"

        lx, ly = cx + 8.0, cy + 3.5
        for dx, dy in offsets:
            cand_x = min(pl + pw - 24.0, max(pl + 4.0, cx + dx))
            cand_y = min(pt + ph - 4.0, max(pt + 11.0, cy + dy))
            if all(abs(cand_x - px) > 24.0 or abs(cand_y - py) > 10.5 for px, py in placed_labels):
                lx, ly = cand_x, cand_y
                break
        placed_labels.append((lx, ly))

        parts.append(
            f'<g class="svg-dot cite-ref" data-cite="{_esc(eid)}" onclick="jumpToCard(\'{_esc(eid)}\')">'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{rad}" fill="{fill}" fill-opacity="{op}" stroke="var(--bg)" stroke-width="1.3"/>'
            f'<text x="{lx:.1f}" y="{ly:.1f}" class="svg-dot-lbl">{_esc(eid)}</text>'
            f'</g>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_timeline_bars(cards: list[dict[str, Any]]) -> str:
    """Publication timeline histogram across valid cards (grouped by YYYY-MM or YYYY-MM-DD)."""
    valid = [c for c in cards if c.get("grade") != "DROP"]
    dates = [str(c.get("published_at") or "").strip() for c in valid]
    iso_dates = [d[:10] for d in dates if re.match(r"^\d{4}-\d{2}-\d{2}", d)]
    if not iso_dates:
        return '<p class="muted">暂无可解析的发布日期记录。</p>'

    months = {d[:7] for d in iso_dates}
    if len(months) <= 2:
        counts = Counter(iso_dates)
        granularity = "按日分布"
    else:
        counts = Counter(d[:7] for d in iso_dates)
        granularity = "按月分布"

    buckets = sorted(counts.items())[-14:]
    max_v = max(v for _, v in buckets) or 1
    w, h = 680, 190
    pl, pr, pt, pb = 34, 18, 26, 46
    pw = w - pl - pr
    ph = h - pt - pb
    slot = pw / max(1, len(buckets))
    bw = min(34.0, max(10.0, slot * 0.6))

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Publication Timeline">',
        f'<text x="{pl}" y="14" class="svg-muted">{granularity}（有效信源 {len(iso_dates)}/{len(valid)} 含日期）</text>',
        f'<line x1="{pl}" y1="{pt + ph}" x2="{pl + pw}" y2="{pt + ph}" stroke="var(--line-strong)" stroke-width="1"/>',
    ]
    for idx, (label, val) in enumerate(buckets):
        bx = pl + idx * slot + (slot - bw) / 2.0
        bh = max(4.0, ph * (val / max_v))
        by = pt + ph - bh
        is_latest = idx == len(buckets) - 1
        fill = "var(--accent)" if is_latest else "var(--ink)"
        op = "0.90" if is_latest else "0.52"
        short_lbl = label[5:] if len(label) == 10 else label
        parts.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{fill}" opacity="{op}"/>'
            f'<text x="{bx + bw / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" class="svg-num">{val}</text>'
            f'<text x="{bx + bw / 2:.1f}" y="{pt + ph + 16}" text-anchor="middle" class="svg-muted">{_esc(short_lbl)}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _html_heatmap_matrix(
    valid_cards: list[dict[str, Any]],
    card_arch: dict[str, str],
) -> str:
    """5 Perspectives x 4 Archetypes interactive coverage heatmap matrix."""
    grid: dict[tuple[str, str], int] = Counter()
    for c in valid_cards:
        p = str(c.get("perspective", "domain_analysis"))
        a = card_arch.get(str(c.get("evidence_id", "")), "deep_editorial")
        grid[(p, a)] += 1

    max_cell = max(grid.values(), default=1) or 1
    head_cells = "".join(f'<th class="num">{_esc(ARCHETYPE_LABELS[a])}</th>' for a in ARCHETYPES)
    rows_html: list[str] = []
    for p in PERSPECTIVES:
        row_total = sum(grid[(p, a)] for a in ARCHETYPES)
        cells = []
        for a in ARCHETYPES:
            v = grid[(p, a)]
            if v == 0:
                cells.append('<td class="hm-cell hm-zero mono">—</td>')
            else:
                alpha = round(0.10 + 0.34 * (v / max_cell), 2)
                cells.append(
                    f'<td class="hm-cell hm-hit mono" '
                    f'style="background:color-mix(in srgb, var(--accent) {int(alpha * 100)}%, transparent)" '
                    f'onclick="filterByMatrix(\'{_esc(a)}\', \'{_esc(p)}\')" title="点击在信源台账中筛选">{v}</td>'
                )
        rows_html.append(
            f'<tr><td><strong>{_esc(PERSPECTIVE_LABELS[p])}</strong></td>'
            f'{"".join(cells)}<td class="num mono"><strong>{row_total}</strong></td></tr>'
        )
    return (
        '<div class="table-wrap"><table class="hm-table" aria-label="Perspective by Archetype Matrix">'
        f'<thead><tr><th>视角 \\ 生态</th>{head_cells}<th class="num">合计</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table></div>'
    )


def _html_family_leaderboard(
    valid_cards: list[dict[str, Any]],
    card_arch: dict[str, str],
) -> str:
    """Aggregate summary table by independent source_family."""
    if not valid_cards:
        return '<p class="muted">暂无独立信源家族统计。</p>'
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in valid_cards:
        fam = str(c.get("source_family") or c.get("domain") or "unknown")
        grouped[fam].append(c)

    rows = []
    for fam, items in grouped.items():
        avg_r = sum(float(i.get("rule_score", 0)) for i in items) / len(items)
        avg_s = sum(float(i.get("semantic_score", 0)) for i in items) / len(items)
        max_t = max(float(i.get("total_score", 0)) for i in items)
        ft_r = sum(1 for i in items if i.get("fulltext_read"))
        arch = card_arch.get(str(items[0].get("evidence_id", "")), "deep_editorial")
        roles = sorted({ROLE_LABELS.get(str(i.get("source_role", "")), "") for i in items if i.get("source_role")})
        rows.append((len(items), max_t, avg_r, avg_s, fam, ARCHETYPE_LABELS.get(arch, arch), " / ".join(roles), f"{ft_r}/{len(items)}"))

    rows.sort(key=lambda r: (-r[1], -r[0], r[4]))
    body = []
    for cnt, max_t, avg_r, avg_s, fam, arch_lbl, role_str, ft_str in rows[:15]:
        body.append(
            f"<tr><td class='mono'><strong>{_esc(fam)}</strong></td>"
            f"<td>{_esc(arch_lbl)}</td>"
            f"<td class='muted'>{_esc(role_str)}</td>"
            f"<td class='num mono'>{cnt}</td>"
            f"<td class='num mono'>{avg_r:.1f}</td>"
            f"<td class='num mono'>{avg_s:.1f}</td>"
            f"<td class='num mono'><strong>{max_t:.1f}</strong></td>"
            f"<td class='num mono'>{ft_str}</td></tr>"
        )
    return (
        '<div class="table-wrap"><table aria-label="Source Family Leaderboard">'
        '<thead><tr><th>独立信源家族</th><th>生态</th><th>角色</th><th class="num">入选</th>'
        '<th class="num">均规则</th><th class="num">均精读</th><th class="num">最高分</th><th class="num">全文</th></tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def _svg_top_scores(cards: list[dict[str, Any]]) -> str:
    top = sorted(
        [c for c in cards if c.get("grade") != "DROP"],
        key=lambda x: (-float(x.get("total_score", 0)), x.get("evidence_id", "")),
    )[:12]
    if not top:
        return '<p class="muted">暂无有效评分记录。</p>'

    row_h = 27
    width = 760
    height = 38 + len(top) * row_h + 16
    bar_x = 205
    bar_max_w = 468
    x70 = bar_x + bar_max_w * 0.70
    x85 = bar_x + bar_max_w * 0.85

    parts = [
        f'<svg viewBox="0 0 {width} {height}" class="chart-svg chart-wide" role="img" aria-label="Top Evidence Scores">',
        f'<rect x="{bar_x}" y="6" width="10" height="5" rx="1.5" fill="var(--ink)" opacity="0.34"/>',
        f'<text x="{bar_x + 15}" y="12" class="svg-muted">规则 (0-50)</text>',
        f'<rect x="{bar_x + 96}" y="6" width="10" height="5" rx="1.5" fill="var(--accent)"/>',
        f'<text x="{bar_x + 111}" y="12" class="svg-muted">精读 (0-50)</text>',
        f'<line x1="{x70:.1f}" y1="22" x2="{x70:.1f}" y2="{height - 14}" stroke="var(--line)" stroke-dasharray="2 3" stroke-width="1"/>',
        f'<text x="{x70:.1f}" y="{height - 3}" text-anchor="middle" class="svg-muted">70</text>',
        f'<line x1="{x85:.1f}" y1="22" x2="{x85:.1f}" y2="{height - 14}" stroke="var(--accent)" stroke-dasharray="2 3" stroke-width="1" opacity="0.55"/>',
        f'<text x="{x85:.1f}" y="{height - 3}" text-anchor="middle" class="svg-muted">85</text>',
    ]
    for idx, c in enumerate(top):
        y = 26 + idx * row_h
        eid = str(c.get("evidence_id", ""))
        dom = str(c.get("domain", ""))[:22]
        rule_sc = max(0.0, min(50.0, float(c.get("rule_score", 0))))
        sem_sc = max(0.0, min(50.0, float(c.get("semantic_score", 0))))
        tot = float(c.get("total_score", rule_sc + sem_sc))
        grade = str(c.get("grade", "B"))

        rw = bar_max_w * (rule_sc / 100.0)
        sw = bar_max_w * (sem_sc / 100.0)
        parts.append(
            f'<g class="svg-row" onclick="jumpToCard(\'{_esc(eid)}\')">'
            f'<text x="{bar_x - 12}" y="{y + 12}" text-anchor="end" class="svg-label">[{_esc(eid)}] {_esc(dom)}</text>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bar_max_w}" height="6" rx="2" fill="var(--surface)"/>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{rw:.1f}" height="6" rx="1.5" fill="var(--ink)" opacity="0.34"/>'
            f'<rect x="{bar_x + rw:.1f}" y="{y + 5}" width="{sw:.1f}" height="6" rx="1.5" fill="var(--accent)"/>'
            f'<text x="{bar_x + bar_max_w + 12}" y="{y + 12}" class="svg-num">{tot:.1f}</text>'
            f'<text x="{width - 6}" y="{y + 12}" text-anchor="end" class="svg-muted">{_esc(grade)}</text>'
            f'</g>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Minimalist Editorial Markdown -> HTML Renderer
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

    escaped = re.sub(r"\[([^\]]+)\]\(((?:[^()\s]+|\([^()\s]*\))+)\)", _link_sub, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)

    escaped = escaped.replace("[单源待核]", '<span class="mark-warn">单源待核</span>')
    escaped = escaped.replace("【推论】", '<span class="mark-note">推论</span>')

    def _single_cite_html(eid: str) -> str:
        card = cards_by_id.get(eid)
        if not card:
            return f'<span class="cite-ref cite-missing">[{_esc(eid)}]</span>'
        return (
            f'<a href="#card-{_esc(eid)}" class="cite-ref" '
            f'data-cite="{_esc(eid)}" onclick="jumpToCard(\'{_esc(eid)}\'); return false;">[{_esc(eid)}]</a>'
        )

    def _cite_sub(m: re.Match[str]) -> str:
        eids = re.findall(r"E\d+", m.group(1))
        return "".join(_single_cite_html(eid) for eid in eids)

    escaped = re.sub(r"\[(E\d+(?:\s*,\s*E\d+)*)\]", _cite_sub, escaped)

    for idx, snippet in enumerate(code_slots):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", snippet)
    return escaped


def markdown_to_html(
    md_text: str,
    cards_by_id: dict[str, dict[str, Any]],
    *,
    anchor_prefix: str = "sec",
) -> tuple[str, list[tuple[int, str, str]]]:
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

    def _split_md_row(line_str: str) -> list[str]:
        inner = line_str.strip()
        if inner.startswith("|"):
            inner = inner[1:]
        if inner.endswith("|") and not inner.endswith(r"\|"):
            inner = inner[:-1]
        cells = re.split(r"(?<!\\)\|", inner)
        return [c.replace(r"\|", "|").strip() for c in cells]

    def _flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = [_split_md_row(ln) for ln in table_buf]
        if len(rows) >= 2 and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in rows[1]):
            out.append('<div class="table-wrap"><table class="prose-table"><thead><tr>')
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
                continue
            if lvl == 2:
                _close_tldr()
            sec_counter += 1
            anchor = f"{anchor_prefix}-{sec_counter}"
            if lvl in (2, 3):
                toc.append((lvl, anchor, raw_heading))
            if lvl == 2 and re.search(r"(?:TL;DR|核心结论|速览|Executive Summary)", raw_heading, re.I):
                out.append(f'<div class="summary-block"><h2 id="{anchor}">{_render_inline_md(raw_heading, cards_by_id)}</h2>')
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
# Full Standalone Minimalist Multi-Theme HTML Assembly
# ---------------------------------------------------------------------------

def render_visual_report(
    run_dir: Path,
    *,
    report_path: Path | None = None,
    out_path: Path | None = None,
    title_override: str | None = None,
    default_theme: str = "system",
    default_style: str = "paper",
) -> dict[str, Any]:
    manifest = read_json(run_dir / "run_manifest.json", {}) or {}
    hops = read_jsonl(run_dir / "hops.jsonl")
    raw_items = read_jsonl(run_dir / "raw_items.jsonl")
    scored = read_jsonl(run_dir / "scored_candidates.jsonl")
    dropped = read_jsonl(run_dir / "dropped_items.jsonl")
    cards = read_jsonl(run_dir / "evidence_cards.jsonl")

    pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")
    effective = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    platforms = effective["platforms"]
    discovered_platforms = effective.get("discovered_platforms") or {}

    md_path = report_path or (run_dir / "report.md")
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

    md_h1 = ""
    for raw_ln in md_text.splitlines():
        hm = re.match(r"^#\s+(.*)$", raw_ln.strip())
        if hm:
            md_h1 = hm.group(1).strip()
            break
    topic = title_override or md_h1 or manifest.get("topic") or run_dir.name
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

    selected_cnt = sum(1 for s in scored if s.get("selected_for_fetch")) or len(cards)
    ft_dir = run_dir / "fulltexts"
    ft_downloaded = len(list(ft_dir.glob("*.md"))) if ft_dir.exists() else ft_cnt

    # 8 Rich Zero-CDN Visualizations & Analytical Matrices
    flow_svg = _svg_screening_flow([
        ("原始采集", max(len(raw_items), len(cards))),
        ("去重清洗", max(len(scored), len(cards))),
        ("全文抽取", max(ft_downloaded, ft_cnt)),
        ("有效入选", len(valid_cards)),
    ])
    arch_svg = _svg_archetype_donut([(ARCHETYPE_LABELS[a], arch_counts.get(a, 0)) for a in ARCHETYPES])
    persp_svg = _svg_perspective_radar([(PERSPECTIVE_LABELS[p], persp_counts.get(p, 0)) for p in PERSPECTIVES])
    quadrant_svg = _svg_score_quadrant(cards)
    timeline_svg = _svg_timeline_bars(cards)
    heatmap_html = _html_heatmap_matrix(valid_cards, card_arch)
    bars_svg = _svg_top_scores(cards)
    family_table_html = _html_family_leaderboard(valid_cards, card_arch)

    cards_by_id = {c["evidence_id"]: c for c in cards if c.get("evidence_id")}
    main_md, appendix_md = split_report_and_appendix(md_text)
    report_html, toc_items = markdown_to_html(main_md, cards_by_id, anchor_prefix="sec")
    appendix_html, _ = markdown_to_html(appendix_md, cards_by_id, anchor_prefix="app") if appendix_md else ("", [])
    if not report_html.strip():
        report_html = '<p class="muted">暂无正文内容，请先完成 report.md 撰写。</p>'

    read_mins = _estimate_reading_minutes(main_md) if main_md.strip() else 1
    byline_parts = [p for p in (anchor_date, f"约 {read_mins} 分钟阅读") if p]
    byline_text = " · ".join(byline_parts)

    cite_preview_data: dict[str, Any] = {}
    for eid, c in cards_by_id.items():
        facts = c.get("key_facts") or []
        cite_preview_data[eid] = {
            "id": eid,
            "grade": c.get("grade", "B"),
            "total": round(float(c.get("total_score", 0)), 1),
            "rule": round(float(c.get("rule_score", 0)), 1),
            "sem": round(float(c.get("semantic_score", 0)), 1),
            "arch": ARCHETYPE_LABELS.get(card_arch.get(eid, ""), ""),
            "domain": c.get("domain", ""),
            "date": c.get("published_at") or "n.d.",
            "title": str(c.get("title", ""))[:105],
            "fact": str(facts[0])[:165] if facts else "",
            "inj": bool(c.get("injection_warning")),
        }

    toc_links: list[str] = []
    for lvl, anchor, heading in toc_items:
        cls = "toc-sub" if lvl == 3 else "toc-link"
        toc_links.append(f'<a href="#{anchor}" class="{cls}" data-toc="{anchor}" title="{_esc(heading)}">{_esc(heading)}</a>')

    toc_aside_html = ""
    reading_cls = "reading-layout"
    if toc_links:
        toc_aside_html = (
            '<aside id="toc-rail" class="toc-rail">'
            '<div class="toc-head-bar">'
            '<span class="toc-head">目录</span>'
            '<div class="toc-actions">'
            '<button type="button" class="toc-act-btn" id="toc-side-btn" title="切换目录到左侧 / 右侧" aria-label="切换目录位置" onclick="toggleTocSide()">'
            '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M8 7l-5 5 5 5"/><path d="M16 7l5 5-5 5"/><line x1="3" y1="12" x2="21" y2="12"/></svg>'
            '</button>'
            '<button type="button" class="toc-act-btn" id="toc-collapse-btn" title="收起目录" aria-label="收起目录" onclick="toggleTocCollapse()">'
            '<svg class="icon-svg" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="15" y1="3" x2="15" y2="21"/><path d="M10 9l3 3-3 3"/></svg>'
            '</button>'
            '</div>'
            '</div>'
            f'<nav id="toc-nav">{"".join(toc_links)}</nav>'
            '</aside>'
        )
    else:
        reading_cls = "reading-layout reading-single"

    ev_rows_html: list[str] = []
    export_rows_data: list[dict[str, Any]] = []
    sorted_cards = sorted(cards, key=lambda c: (-float(c.get("total_score", 0)), c.get("evidence_id", "")))
    for c in sorted_cards:
        eid_raw = str(c.get("evidence_id", ""))
        eid = _esc(eid_raw)
        grade_raw = str(c.get("grade", "DROP"))
        grade = _esc(grade_raw)
        role_raw = str(c.get("source_role", "secondary"))
        role_lbl = _esc(ROLE_LABELS.get(role_raw, role_raw))
        arch = card_arch.get(eid_raw, "deep_editorial")
        arch_lbl = _esc(ARCHETYPE_LABELS.get(arch, arch))
        persp_raw = str(c.get("perspective", "domain_analysis"))
        persp_lbl = _esc(PERSPECTIVE_LABELS.get(persp_raw, persp_raw))
        dom_raw = str(c.get("domain", ""))
        dom = _esc(dom_raw)
        title_raw = str(c.get("title", "Untitled"))
        title = _esc(title_raw)
        raw_url_val = str(c.get("raw_url", ""))
        url = _safe_url(raw_url_val)
        tot = float(c.get("total_score", 0))
        rsc = float(c.get("rule_score", 0))
        ssc = float(c.get("semantic_score", 0))
        pub_raw = str(c.get("published_at") or "n.d.")
        pub = _esc(pub_raw)
        ft_txt = "全文" if c.get("fulltext_read") else "摘要"
        inj_badge = '<span class="mark-danger">Prompt-Injection Flagged</span>' if c.get("injection_warning") else ""
        facts_li = "".join(f"<li>{_esc(f)}</li>" for f in (c.get("key_facts") or []))
        quotes_html = "".join(f'<blockquote class="ev-quote">{_esc(q)}</blockquote>' for q in (c.get("quotes") or []))
        lim = _esc(c.get("limitations") or "")
        drawer_content = ""
        if quotes_html or lim:
            lim_html = f'<div class="ev-lim">局限：{lim}</div>' if lim else ""
            drawer_content = f'<details class="ev-drawer"><summary>引文与局限</summary>{quotes_html}{lim_html}</details>'
        facts_block = f'<ul class="ev-facts">{facts_li}</ul>' if facts_li else ""

        export_rows_data.append({
            "id": eid_raw,
            "grade": grade_raw,
            "total": round(tot, 1),
            "rule": round(rsc, 1),
            "sem": round(ssc, 1),
            "archetype": arch,
            "perspective": persp_raw,
            "role": role_raw,
            "fulltext": bool(c.get("fulltext_read")),
            "date": pub_raw,
            "domain": dom_raw,
            "title": title_raw,
            "url": raw_url_val if raw_url_val.lower().startswith(("http://", "https://")) else "",
        })

        ev_rows_html.append(f"""
        <article id="card-{eid}" class="ev-row" data-eid="{eid}" data-grade="{grade}" data-arch="{_esc(arch)}" data-persp="{_esc(persp_raw)}" data-total="{tot:.2f}" data-rule="{rsc:.2f}" data-sem="{ssc:.2f}" data-date="{pub}" data-search="{_esc((title_raw + ' ' + dom_raw + ' ' + ' '.join(c.get('key_facts') or [])).lower())}">
          <div class="ev-head">
            <div class="ev-meta-left">
              <span class="g-tag g-{grade.lower()}">{grade}</span>
              <span class="mono ev-id">[{eid}]</span>
              <span class="ev-meta">{dom} · {pub} · {arch_lbl} · {persp_lbl} · {role_lbl} · {ft_txt}</span>
              {inj_badge}
            </div>
            <div class="ev-score-group">
              <button class="copy-btn" title="复制 Markdown 引用" aria-label="复制引用" onclick="copyCite('{eid}', this)">
                <svg class="icon-svg" viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
              </button>
              <span class="ev-score-sub mono">{rsc:.1f} + {ssc:.1f}</span>
              <span class="ev-score-main mono">{tot:.1f}</span>
            </div>
          </div>
          <h3 class="ev-title"><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></h3>
          <div class="hair-bar" aria-hidden="true">
            <span class="hb-rule" style="width:{min(50.0, rsc):.1f}%"></span>
            <span class="hb-sem" style="width:{min(50.0, ssc):.1f}%"></span>
          </div>
          {facts_block}
          {drawer_content}
        </article>""")

    disc_block_html = ""
    if discovered_platforms:
        disc_tags = "".join(
            f'<span class="disc-item mono">{_esc(d)} <em>{_esc(ARCHETYPE_LABELS.get(str(p.get("archetype", "")), ""))}</em></span>'
            for d, p in sorted(discovered_platforms.items())
        )
        disc_block_html = f'<div class="block disc-block"><h2 class="block-title">动态寻源 ({len(discovered_platforms)})</h2><div class="disc-list">{disc_tags}</div></div>'

    appendix_block_html = ""
    if appendix_html.strip():
        appendix_block_html = (
            '<div class="block">'
            '<details class="appendix-drawer">'
            '<summary class="block-title">原始 Markdown 信源透明表与引用附录</summary>'
            f'<div class="appendix-body">{appendix_html}</div>'
            '</details>'
            '</div>'
        )

    drop_rows_html: list[str] = []
    for d in dropped:
        drop_rows_html.append(
            f"<tr><td class='mono'>{_esc(d.get('drop_stage', ''))}</td>"
            f"<td class='mono'>{_esc(d.get('domain', ''))}</td>"
            f"<td>{_esc(d.get('title', '')[:80])}</td>"
            f"<td class='muted'>{_esc(d.get('drop_reason', ''))}</td></tr>"
        )
    for d in dropped_llm:
        drop_rows_html.append(
            f"<tr><td class='mono'>low_score</td>"
            f"<td class='mono'>{_esc(d.get('domain', ''))}</td>"
            f"<td>{_esc(d.get('title', '')[:80])}</td>"
            f"<td class='muted'>{float(d.get('total_score', 0)):.1f} — {_esc(d.get('drop_reason', 'score < 55'))}</td></tr>"
        )
    drop_table_body = "\n".join(drop_rows_html) if drop_rows_html else '<tr><td colspan="4" class="muted">无淘汰记录</td></tr>'

    hop_rows_html: list[str] = []
    for h in hops:
        hop_rows_html.append(
            f"<tr><td class='mono'>H{int(h.get('hop', 0)):02d}</td>"
            f"<td class='mono'>{_esc(h.get('hop_type', 'seed'))}</td>"
            f"<td class='mono'>{_esc(h.get('perspective', ''))}</td>"
            f"<td class='mono'>{_esc(h.get('channel', ''))}</td>"
            f"<td>{_esc(h.get('query', ''))}</td>"
            f"<td class='num mono'>{int(h.get('hits_count', 0))}</td></tr>"
        )
    hop_table_body = "\n".join(hop_rows_html) if hop_rows_html else '<tr><td colspan="6" class="muted">无检索记录</td></tr>'

    gate_word = "OVERRIDE" if override_used else ("VERIFIED" if ("verified" in stage or "passed" in stage) else stage.upper() or "DRAFT")
    style_val = default_style if default_style in STYLE_PRESETS else "paper"
    mode_val = default_theme if default_theme in ("system", "light", "dark") else "system"
    init_scheme = mode_val if mode_val in ("light", "dark") else "light"

    brand_icon_svg = _load_brand_icon_svg()
    favicon_href = _favicon_data_uri(brand_icon_svg)
    brand_mark_inline = (
        '<svg class="brand-mark" viewBox="0 0 64 64" aria-hidden="true">'
        '<rect x="2" y="2" width="60" height="60" rx="15" fill="var(--ink)"/>'
        '<path d="M15 25 A19 19 0 0 1 49 25" fill="none" stroke="var(--bg)" stroke-width="5" stroke-linecap="round"/>'
        '<path d="M19.5 31.5 L32 50 L44.5 31.5" fill="none" stroke="var(--bg)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="32" cy="29.5" r="6.5" fill="var(--accent)"/>'
        "</svg>"
    )

    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN" data-style="{_esc(style_val)}" data-mode="{_esc(mode_val)}" data-scheme="{_esc(init_scheme)}" data-width="wide" data-toc-side="right" data-toc-collapsed="false">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{_esc(topic)}</title>
<link rel="icon" type="image/svg+xml" href="{favicon_href}"/>
<link rel="shortcut icon" type="image/svg+xml" href="{favicon_href}"/>
<style>
  /* 5 Curated Editorial Themes x Light / Dark Schemes (WCAG AA Verified) */
  :root,
  [data-style="paper"] {{
    --bg: #FAF9F5;
    --surface: #F2EFE7;
    --ink: #1C1B19;
    --ink-2: #3F3D38;
    --muted: #767168;
    --line: #E5E0D5;
    --line-strong: #CEC7B8;
    --accent: #B44329;
    --accent-soft: rgba(180, 67, 41, 0.08);
    --warn: #A16207;
    --danger: #B91C1C;
    --radius: 4px;
    --font-display: "Songti SC", "Noto Serif SC", "Source Han Serif SC", Georgia, "Times New Roman", serif;
    --font-body: -apple-system, BlinkMacSystemFont, "Inter", "PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  [data-style="paper"][data-scheme="dark"] {{
    --bg: #151413;
    --surface: #1F1D1B;
    --ink: #ECE8E1;
    --ink-2: #C5BFB5;
    --muted: #8C857B;
    --line: #2C2925;
    --line-strong: #403B35;
    --accent: #DC785E;
    --accent-soft: rgba(220, 120, 94, 0.13);
    --warn: #EAB308;
    --danger: #F87171;
  }}

  [data-style="swiss"] {{
    --bg: #FFFFFF;
    --surface: #F4F4F5;
    --ink: #09090B;
    --ink-2: #27272A;
    --muted: #71717A;
    --line: #E4E4E7;
    --line-strong: #C4C4CC;
    --accent: #0052CC;
    --accent-soft: rgba(0, 82, 204, 0.07);
    --warn: #B45309;
    --danger: #DC2626;
    --radius: 2px;
    --font-display: "Helvetica Neue", Inter, -apple-system, "PingFang SC", "Noto Sans SC", sans-serif;
  }}
  [data-style="swiss"][data-scheme="dark"] {{
    --bg: #0A0A0C;
    --surface: #151518;
    --ink: #F4F4F5;
    --ink-2: #D4D4D8;
    --muted: #8C8C96;
    --line: #252529;
    --line-strong: #3A3A42;
    --accent: #5C9DFF;
    --accent-soft: rgba(92, 157, 255, 0.13);
    --warn: #FBBF24;
    --danger: #F87171;
  }}

  [data-style="nordic"] {{
    --bg: #F5F7F8;
    --surface: #E9EFF1;
    --ink: #16222B;
    --ink-2: #334552;
    --muted: #556775;
    --line: #DAE2E7;
    --line-strong: #BCC9D1;
    --accent: #2A6B66;
    --accent-soft: rgba(42, 107, 102, 0.09);
    --warn: #A66E1B;
    --danger: #B83A3A;
    --radius: 6px;
    --font-display: -apple-system, BlinkMacSystemFont, "Inter", "PingFang SC", "Noto Sans SC", sans-serif;
  }}
  [data-style="nordic"][data-scheme="dark"] {{
    --bg: #0E1419;
    --surface: #162028;
    --ink: #E6EEF2;
    --ink-2: #BAC9D2;
    --muted: #7F93A1;
    --line: #23313C;
    --line-strong: #344756;
    --accent: #63B0A8;
    --accent-soft: rgba(99, 176, 168, 0.13);
    --warn: #E2B355;
    --danger: #E87D7D;
  }}

  [data-style="sepia"] {{
    --bg: #F4EEE1;
    --surface: #EAE0CC;
    --ink: #2D231A;
    --ink-2: #4B3C2E;
    --muted: #6B5B4A;
    --line: #DDD0B8;
    --line-strong: #C4B294;
    --accent: #8B572A;
    --accent-soft: rgba(139, 87, 42, 0.10);
    --warn: #9A5B13;
    --danger: #A62C2B;
    --radius: 4px;
    --font-display: "Songti SC", "Noto Serif SC", Georgia, serif;
  }}
  [data-style="sepia"][data-scheme="dark"] {{
    --bg: #181410;
    --surface: #221C16;
    --ink: #E8DFCE;
    --ink-2: #C2B59F;
    --muted: #8F816E;
    --line: #312820;
    --line-strong: #473A2E;
    --accent: #CC9357;
    --accent-soft: rgba(204, 147, 87, 0.13);
    --warn: #DFA652;
    --danger: #E0706E;
  }}

  [data-style="mono"] {{
    --bg: #FAFAFA;
    --surface: #EFEFEF;
    --ink: #111111;
    --ink-2: #333333;
    --muted: #707070;
    --line: #E0E0E0;
    --line-strong: #BDBDBD;
    --accent: #111111;
    --accent-soft: rgba(17, 17, 17, 0.07);
    --warn: #444444;
    --danger: #111111;
    --radius: 2px;
    --font-display: -apple-system, BlinkMacSystemFont, "Inter", "PingFang SC", "Noto Sans SC", sans-serif;
  }}
  [data-style="mono"][data-scheme="dark"] {{
    --bg: #0B0B0B;
    --surface: #171717;
    --ink: #F2F2F2;
    --ink-2: #CCCCCC;
    --muted: #888888;
    --line: #262626;
    --line-strong: #404040;
    --accent: #F2F2F2;
    --accent-soft: rgba(242, 242, 242, 0.11);
    --warn: #BBBBBB;
    --danger: #F2F2F2;
  }}

  * {{ box-sizing: border-box; }}
  :focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; border-radius: var(--radius); }}

  /* Viewport-Adaptive Fluid Scale + 3 Adjustable Page Sizes (narrow / wide / full) */
  html {{
    --base-fs: clamp(15.5px, 0.52vw + 9.2px, 24px);
    --page-max: min(90vw, 1920px);
    --prose-max: 68rem;
    font-size: var(--base-fs);
    scroll-behavior: smooth;
  }}
  html[data-width="narrow"] {{
    --page-max: min(92vw, 1340px);
    --prose-max: 50rem;
    font-size: calc(var(--base-fs) * 0.93);
  }}
  html[data-width="wide"] {{
    --page-max: min(90vw, 1920px);
    --prose-max: 68rem;
    font-size: var(--base-fs);
  }}
  html[data-width="full"] {{
    --page-max: 96vw;
    --prose-max: 96rem;
    font-size: calc(var(--base-fs) * 1.08);
  }}

  body {{
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: var(--font-body);
    font-size: 1rem;
    line-height: 1.84;
    -webkit-font-smoothing: antialiased;
    transition: background-color 0.16s ease, color 0.16s ease;
  }}
  .mono {{ font-family: var(--font-mono); font-variant-numeric: tabular-nums; }}
  .muted {{ color: var(--muted); }}

  /* Subtle 2px flat reading progress line */
  .progress-line {{
    position: fixed; top: 0; left: 0; height: 2px; width: 0%; z-index: 150;
    background: var(--accent); transition: width 0.1s linear;
  }}

  /* Razor-thin Adaptive Top Bar */
  .topbar {{
    position: sticky; top: 0; z-index: 100;
    background: var(--bg);
    border-bottom: 1px solid var(--line);
  }}
  .topbar-inner {{
    max-width: var(--page-max);
    margin: 0 auto;
    padding: 0 clamp(16px, 2.5vw, 48px);
    height: clamp(50px, 3.1rem, 68px);
    display: flex; align-items: center; justify-content: space-between; gap: 1rem;
    transition: max-width 0.18s ease;
  }}
  .brand {{
    border: none; background: transparent; padding: 0; cursor: pointer;
    display: inline-flex; align-items: center; gap: 0.52rem;
    font-size: 0.85rem; font-weight: 600; letter-spacing: -0.01em; color: var(--ink);
    white-space: nowrap;
  }}
  .brand-mark {{ width: 1.35rem; height: 1.35rem; flex: 0 0 auto; display: block; }}
  .nav-tabs {{ display: flex; align-items: center; gap: clamp(16px, 1.9vw, 30px); height: 100%; }}
  .tab-btn {{
    border: none; background: transparent; color: var(--muted);
    height: 100%; padding: 0 0.15rem; font-size: 0.88rem; font-weight: 500; cursor: pointer;
    border-bottom: 2px solid transparent; transition: color 0.14s, border-color 0.14s;
    white-space: nowrap;
  }}
  .tab-btn:hover {{ color: var(--ink); }}
  .tab-btn.active {{ color: var(--ink); border-bottom-color: var(--ink); font-weight: 600; }}

  /* Minimal Icon & Swatch Controls (Zero Clutter) */
  .controls {{ display: flex; align-items: center; gap: 0.55rem; }}
  .swatch-group {{ display: flex; align-items: center; gap: 0.4rem; padding-right: 0.55rem; border-right: 1px solid var(--line); }}
  .swatch {{
    width: 0.78rem; height: 0.78rem; min-width: 12px; min-height: 12px;
    border-radius: 50%; padding: 0; cursor: pointer;
    border: 1px solid var(--line-strong); transition: transform 0.12s, box-shadow 0.12s;
  }}
  .swatch:hover {{ transform: scale(1.16); }}
  .swatch.active {{ box-shadow: 0 0 0 2px var(--bg), 0 0 0 3.5px var(--ink); }}
  .sw-paper {{ background: #B44329; }}
  .sw-swiss {{ background: #0052CC; }}
  .sw-nordic {{ background: #2A6B66; }}
  .sw-sepia {{ background: #A67843; }}
  .sw-mono {{ background: conic-gradient(#181818 0 180deg, #E5E5E5 180deg 360deg); }}

  .scheme-switch {{
    display: inline-flex; align-items: center; padding: 2px;
    border: 1px solid var(--line); border-radius: 999px; background: var(--surface);
  }}
  .icon-btn {{
    width: 1.7rem; height: 1.55rem; min-width: 26px; min-height: 24px;
    border: none; background: transparent; color: var(--muted);
    border-radius: 999px; display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; padding: 0; transition: color 0.14s, background-color 0.14s;
  }}
  .icon-btn:hover {{ color: var(--ink); }}
  .icon-btn.active {{ background: var(--bg); color: var(--ink); box-shadow: 0 1px 2px rgba(0,0,0,0.08); }}
  .icon-solo {{
    width: 1.85rem; height: 1.85rem; min-width: 28px; min-height: 28px;
    border: 1px solid var(--line); background: transparent;
    color: var(--muted); border-radius: var(--radius); display: inline-flex;
    align-items: center; justify-content: center; cursor: pointer; padding: 0;
    transition: color 0.14s, border-color 0.14s, background-color 0.14s;
  }}
  .icon-solo:hover {{ color: var(--ink); border-color: var(--line-strong); }}
  .icon-solo.is-active {{ color: var(--ink); border-color: var(--line-strong); background: var(--surface); }}
  .icon-svg {{ width: 0.9rem; height: 0.9rem; min-width: 14px; min-height: 14px; stroke: currentColor; fill: none; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }}

  /* Subtle ephemeral feedback toast */
  .ui-toast {{
    position: fixed; left: 50%; bottom: 1.8rem; transform: translateX(-50%) translateY(8px);
    z-index: 260; background: var(--ink); color: var(--bg);
    font-size: 0.78rem; padding: 0.36rem 0.82rem; border-radius: 999px;
    opacity: 0; pointer-events: none; transition: opacity 0.16s, transform 0.16s;
  }}
  .ui-toast.visible {{ opacity: 0.92; transform: translateX(-50%) translateY(0); }}

  /* Adaptive Main Page Frame */
  .page {{
    max-width: var(--page-max);
    margin: 0 auto;
    padding: clamp(26px, 2.6vw, 56px) clamp(16px, 2.5vw, 48px) 5.5rem;
    transition: max-width 0.18s ease;
  }}

  /* Views */
  .view {{ display: none; }}
  .view.active {{ display: block; }}

  /* Focused Editorial Report View + Left/Right & Collapsible TOC */
  .reading-layout {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) clamp(220px, 18vw, 360px);
    gap: clamp(32px, 4.2vw, 84px);
    align-items: start;
  }}
  html[data-toc-side="left"] .reading-layout:not(.reading-single) {{
    grid-template-columns: clamp(220px, 18vw, 360px) minmax(0, 1fr);
  }}
  html[data-toc-side="left"] .toc-rail {{ order: -1; }}
  html[data-toc-collapsed="true"] .reading-layout {{
    grid-template-columns: minmax(0, var(--prose-max));
    justify-content: center;
  }}
  html[data-toc-collapsed="true"] .toc-rail {{ display: none; }}
  .reading-layout.reading-single {{
    grid-template-columns: minmax(0, var(--prose-max));
    justify-content: center;
  }}

  .prose {{ min-width: 0; max-width: var(--prose-max); }}
  .article-header {{
    padding-bottom: 1.35rem;
    margin-bottom: 2rem;
    border-bottom: 1px solid var(--line);
  }}
  .article-header h1 {{
    margin: 0 0 0.7rem;
    font-family: var(--font-display);
    font-size: clamp(1.65rem, 1.25rem + 1.25vw, 2.45rem);
    font-weight: 700;
    line-height: 1.26;
    letter-spacing: -0.02em;
    color: var(--ink);
  }}
  .article-byline {{ font-size: 0.82rem; color: var(--muted); letter-spacing: 0.01em; }}

  .prose h2 {{
    font-family: var(--font-display); font-size: 1.36rem; font-weight: 700;
    margin: 2.5rem 0 0.9rem; padding-bottom: 0.42rem; border-bottom: 1px solid var(--line);
    color: var(--ink); scroll-margin-top: 4.8rem;
  }}
  .prose h2:first-child {{ margin-top: 0; }}
  .prose h3 {{
    font-size: 1.12rem; font-weight: 650; margin: 1.85rem 0 0.65rem; color: var(--ink);
    scroll-margin-top: 4.8rem;
  }}
  .prose h4 {{ font-size: 1rem; font-weight: 600; margin: 1.35rem 0 0.5rem; color: var(--ink); }}
  .prose p {{ margin: 0 0 1rem; color: var(--ink-2); }}
  .prose ul, .prose ol {{ margin: 0 0 1.15rem; padding-left: 1.35rem; color: var(--ink-2); }}
  .prose li {{ margin-bottom: 0.5rem; }}
  .prose strong {{ color: var(--ink); font-weight: 600; }}
  .prose a {{ color: var(--accent); text-decoration: none; border-bottom: 1px solid transparent; }}
  .prose a:hover {{ border-bottom-color: var(--accent); }}
  .prose code {{
    background: var(--surface); padding: 0.08rem 0.34rem; border-radius: var(--radius);
    font-family: var(--font-mono); font-size: 0.86rem; color: var(--ink);
  }}
  .prose pre {{ background: var(--surface); padding: 0.95rem 1.1rem; border-radius: var(--radius); overflow-x: auto; font-size: 0.85rem; line-height: 1.6; }}
  .prose blockquote {{
    margin: 1.2rem 0; padding: 0.3rem 0.95rem; border-left: 2.5px solid var(--accent);
    background: var(--surface); border-radius: 0 var(--radius) var(--radius) 0;
    color: var(--ink-2);
  }}
  .prose hr {{ border: none; border-top: 1px solid var(--line); margin: 2.1rem 0; }}
  .summary-block {{
    background: var(--surface); border-left: 3px solid var(--accent);
    padding: 1.25rem 1.5rem 0.7rem; margin-bottom: 2rem; border-radius: 0 var(--radius) var(--radius) 0;
  }}
  .summary-block h2 {{ border-bottom: none; margin: 0 0 0.7rem; padding: 0; font-size: 1.15rem; }}

  .report-foot {{
    margin-top: 3rem; padding-top: 1.15rem; border-top: 1px solid var(--line);
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.75rem;
    font-size: 0.84rem; color: var(--muted);
  }}
  .report-foot-links {{ display: flex; flex-wrap: wrap; gap: 1.2rem; }}
  .link-btn {{
    border: none; background: transparent; padding: 0; color: var(--accent);
    font-size: 0.84rem; font-weight: 500; cursor: pointer;
  }}
  .link-btn:hover {{ text-decoration: underline; }}

  /* Quiet Outline TOC with Side-Swap & Collapse Controls */
  .toc-rail {{ position: sticky; top: 4.8rem; max-height: calc(100vh - 6.2rem); overflow-y: auto; }}
  .toc-head-bar {{
    display: flex; align-items: center; justify-content: space-between; gap: 0.5rem;
    margin-bottom: 0.6rem; padding-bottom: 0.42rem; border-bottom: 1px solid var(--line);
  }}
  .toc-head {{ font-size: 0.74rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--muted); }}
  .toc-actions {{ display: inline-flex; align-items: center; gap: 0.25rem; }}
  .toc-act-btn {{
    width: 1.55rem; height: 1.55rem; min-width: 24px; min-height: 24px;
    border: 1px solid transparent; background: transparent; color: var(--muted);
    border-radius: var(--radius); display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; padding: 0; transition: color 0.14s, background-color 0.14s, border-color 0.14s;
  }}
  .toc-act-btn:hover {{ color: var(--ink); background: var(--surface); border-color: var(--line); }}
  .toc-link, .toc-sub {{
    display: block; text-decoration: none; color: var(--muted); font-size: 0.84rem; line-height: 1.55;
    padding: 0.28rem 0 0.28rem 0.72rem; border-left: 1.5px solid var(--line);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    transition: color 0.14s, border-color 0.14s;
  }}
  .toc-sub {{ padding-left: 1.35rem; font-size: 0.8rem; }}
  .toc-link:hover, .toc-sub:hover {{ color: var(--ink); }}
  .toc-link.is-active, .toc-sub.is-active {{ color: var(--ink); border-left-color: var(--accent); font-weight: 600; }}

  /* Understated Citation Refs & Marks */
  .cite-ref {{
    font-family: var(--font-mono); font-size: 0.78rem; color: var(--accent) !important;
    padding: 0 0.15rem; border-bottom: none !important; cursor: pointer;
  }}
  .cite-ref:hover {{ background: var(--accent-soft); border-radius: 2px; }}
  .cite-missing {{ color: var(--danger) !important; }}
  .mark-warn {{ font-size: 0.74rem; color: var(--warn); border: 1px solid var(--line-strong); padding: 0 0.32rem; border-radius: var(--radius); }}
  .mark-note {{ font-size: 0.74rem; color: var(--muted); border: 1px solid var(--line); padding: 0 0.32rem; border-radius: var(--radius); }}
  .mark-danger {{ font-size: 0.74rem; color: var(--danger); border: 1px solid var(--danger); padding: 0 0.38rem; border-radius: var(--radius); }}

  /* Floating Citation Popover */
  .cite-popover {{
    position: fixed; z-index: 300; width: min(24rem, calc(100vw - 24px));
    background: var(--bg); border: 1px solid var(--line-strong); border-radius: var(--radius);
    padding: 0.8rem 0.95rem; box-shadow: 0 12px 32px rgba(0, 0, 0, 0.15); pointer-events: none;
    opacity: 0; transform: translateY(4px); transition: opacity 0.12s ease, transform 0.12s ease;
  }}
  .cite-popover.visible {{ opacity: 1; transform: translateY(0); }}
  .pop-head {{ display: flex; justify-content: space-between; font-size: 0.76rem; color: var(--muted); margin-bottom: 0.35rem; }}
  .pop-head strong {{ color: var(--ink); }}
  .pop-title {{ font-size: 0.88rem; font-weight: 600; line-height: 1.42; color: var(--ink); margin-bottom: 0.25rem; }}
  .pop-meta {{ font-size: 0.76rem; color: var(--muted); }}
  .pop-fact {{ font-size: 0.8rem; color: var(--ink-2); line-height: 1.55; margin-top: 0.5rem; padding-top: 0.5rem; border-top: 1px solid var(--line); }}

  /* Visual Analytics Tab (`图表`) */
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(9.5rem, 1fr));
    gap: 0.85rem;
    margin-bottom: 2rem;
  }}
  .kpi-card {{
    padding: 0.95rem 1.05rem;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--surface);
  }}
  .kpi-lbl {{ font-size: 0.76rem; color: var(--muted); margin-bottom: 0.25rem; }}
  .kpi-val {{ font-size: 1.45rem; font-weight: 700; color: var(--ink); line-height: 1.2; }}
  .kpi-sub {{ font-size: 0.72rem; color: var(--muted); margin-top: 0.2rem; }}

  .audit-summary {{ padding-bottom: 1.4rem; margin-bottom: 1.8rem; border-bottom: 1px solid var(--line); }}
  .kicker {{
    font-size: 0.76rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--muted);
    margin-bottom: 0.75rem;
  }}
  .metric-strip {{
    display: flex; flex-wrap: wrap; gap: 0.55rem 1.8rem;
    font-size: 0.86rem; color: var(--muted);
  }}
  .metric-strip strong {{ color: var(--ink); font-weight: 650; margin-left: 0.35rem; font-variant-numeric: tabular-nums; }}

  .block {{ padding: 0 0 2rem; margin-bottom: 2rem; border-bottom: 1px solid var(--line); }}
  .block:last-child {{ border-bottom: none; margin-bottom: 0; }}
  .block-head {{ display: flex; align-items: baseline; justify-content: space-between; gap: 1rem; flex-wrap: wrap; margin-bottom: 0.9rem; }}
  .block-title {{ font-size: 0.84rem; font-weight: 650; letter-spacing: 0.04em; color: var(--ink); margin: 0 0 0.9rem; }}
  .block-head .block-title {{ margin-bottom: 0; }}
  .block-hint {{ font-size: 0.76rem; color: var(--muted); }}
  .cols-2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: clamp(24px, 3vw, 52px); }}
  .grade-line {{ margin-top: 0.9rem; font-size: 0.84rem; color: var(--muted); display: flex; gap: 1.25rem; flex-wrap: wrap; }}
  .grade-line strong {{ color: var(--ink); margin-left: 0.3rem; }}
  .chart-svg {{ width: 100%; height: auto; display: block; }}
  .chart-wide {{ max-width: 58rem; }}
  .svg-label {{ fill: var(--ink-2); font-size: 11.5px; }}
  .svg-num {{ fill: var(--ink); font-size: 11.5px; font-weight: 600; font-family: var(--font-mono); }}
  .svg-donut-num {{ fill: var(--ink); font-size: 24px; font-weight: 700; font-family: var(--font-mono); }}
  .svg-muted {{ fill: var(--muted); font-size: 11px; font-family: var(--font-mono); }}
  .svg-row {{ cursor: pointer; }}
  .svg-row:hover .svg-label {{ fill: var(--accent); }}
  .svg-dot {{ cursor: pointer; }}
  .svg-dot-lbl {{ fill: var(--muted); font-size: 9.5px; font-family: var(--font-mono); }}
  .svg-dot:hover circle {{ stroke: var(--ink); stroke-width: 2; }}
  .svg-dot:hover .svg-dot-lbl {{ fill: var(--accent); font-weight: 600; }}

  /* Heatmap Table */
  .hm-table td.hm-cell {{ text-align: right; font-weight: 600; border-radius: 2px; }}
  .hm-table td.hm-zero {{ color: var(--muted); opacity: 0.45; }}
  .hm-table td.hm-hit {{ cursor: pointer; color: var(--ink); transition: outline 0.12s; }}
  .hm-table td.hm-hit:hover {{ outline: 1.5px solid var(--accent); }}

  .appendix-drawer summary {{ cursor: pointer; user-select: none; list-style-position: inside; }}
  .appendix-drawer summary:hover {{ color: var(--ink); }}
  .appendix-body {{ margin-top: 1rem; }}
  .appendix-body h2 {{ font-size: 1.05rem; margin: 1.4rem 0 0.6rem; color: var(--ink); }}
  .appendix-body h3 {{ font-size: 0.94rem; margin: 1.1rem 0 0.45rem; color: var(--ink-2); }}

  /* Crisp Publication Tables (Prose + Visuals + Audit) */
  .table-wrap {{
    overflow-x: auto; margin: 1.15rem 0;
    border: 1px solid var(--line); border-radius: var(--radius);
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; line-height: 1.65; }}
  th, td {{ padding: 0.66rem 0.82rem; text-align: left; border-bottom: 1px solid var(--line); vertical-align: top; }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr:hover td {{ background: var(--surface); }}
  th {{
    font-size: 0.78rem; font-weight: 650; color: var(--ink);
    background: var(--surface); border-bottom: 1px solid var(--line-strong);
    white-space: nowrap;
  }}
  td.num, th.num {{ text-align: right; }}

  /* Minimal Evidence Ledger */
  .toolbar {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 0.75rem;
    padding-bottom: 0.95rem; margin-bottom: 0.4rem; border-bottom: 1px solid var(--line);
  }}
  .filter-tabs {{ display: flex; gap: 0.95rem; flex-wrap: wrap; }}
  .f-btn {{
    border: none; background: transparent; color: var(--muted); padding: 0.15rem 0;
    font-size: 0.86rem; cursor: pointer; border-bottom: 2px solid transparent;
  }}
  .f-btn:hover {{ color: var(--ink); }}
  .f-btn.active {{ color: var(--ink); border-bottom-color: var(--ink); font-weight: 600; }}
  .ctrl {{
    border: 1px solid var(--line); background: var(--bg); color: var(--ink);
    padding: 0.34rem 0.6rem; border-radius: var(--radius); font-size: 0.84rem;
  }}
  .ctrl-search {{ margin-left: auto; min-width: 12rem; }}
  .ev-row {{ padding: 1.15rem 0; border-bottom: 1px solid var(--line); transition: background-color 0.25s; }}
  .ev-row.spotlight {{ background: var(--accent-soft); padding-left: 0.85rem; padding-right: 0.85rem; margin-left: -0.85rem; margin-right: -0.85rem; border-radius: var(--radius); }}
  .ev-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: 0.75rem; flex-wrap: wrap; }}
  .ev-meta-left {{ display: flex; align-items: center; gap: 0.52rem; flex-wrap: wrap; }}
  .g-tag {{
    font-family: var(--font-mono); font-size: 0.74rem; font-weight: 600;
    padding: 0 0.34rem; border-radius: var(--radius); border: 1px solid var(--line-strong); color: var(--ink);
  }}
  .g-s {{ border-color: var(--accent); color: var(--accent); }}
  .g-drop {{ color: var(--muted); border-color: var(--line); }}
  .ev-id {{ font-size: 0.82rem; font-weight: 600; color: var(--ink); }}
  .ev-meta {{ font-size: 0.8rem; color: var(--muted); }}
  .ev-score-group {{ display: flex; align-items: center; gap: 0.55rem; }}
  .copy-btn {{
    width: 1.6rem; height: 1.6rem; border: none; background: transparent; color: var(--muted);
    border-radius: var(--radius); display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; padding: 0; opacity: 0.45; transition: opacity 0.14s, color 0.14s;
  }}
  .ev-row:hover .copy-btn, .copy-btn:focus-visible {{ opacity: 1; }}
  .copy-btn:hover, .copy-btn.copied {{ color: var(--accent); opacity: 1; }}
  .ev-score-sub {{ font-size: 0.78rem; color: var(--muted); }}
  .ev-score-main {{ font-size: 0.98rem; font-weight: 650; color: var(--ink); }}
  .ev-title {{ margin: 0.4rem 0 0.52rem; font-size: 1.02rem; font-weight: 600; line-height: 1.45; }}
  .ev-title a {{ color: var(--ink); text-decoration: none; }}
  .ev-title a:hover {{ color: var(--accent); text-decoration: underline; }}
  .hair-bar {{ height: 2px; background: var(--surface); display: flex; margin-bottom: 0.65rem; }}
  .hb-rule {{ background: var(--ink); opacity: 0.30; height: 100%; }}
  .hb-sem {{ background: var(--accent); height: 100%; }}
  .ev-facts {{ margin: 0; padding-left: 1.2rem; font-size: 0.9rem; color: var(--ink-2); }}
  .ev-facts li {{ margin-bottom: 0.28rem; }}
  .ev-drawer {{ margin-top: 0.55rem; font-size: 0.82rem; color: var(--muted); }}
  .ev-drawer summary {{ cursor: pointer; user-select: none; color: var(--muted); }}
  .ev-drawer summary:hover {{ color: var(--ink); }}
  .ev-quote {{ margin: 0.5rem 0; padding: 0.12rem 0 0.12rem 0.78rem; border-left: 2px solid var(--line-strong); color: var(--ink-2); }}
  .ev-lim {{ margin-top: 0.4rem; }}
  .disc-block {{ margin-top: 2rem; padding-top: 1.4rem; border-top: 1px solid var(--line); border-bottom: none; }}
  .disc-list {{ display: flex; flex-wrap: wrap; gap: 0.5rem; }}
  .disc-item {{ font-size: 0.8rem; padding: 0.2rem 0.55rem; border: 1px solid var(--line); border-radius: var(--radius); color: var(--ink); }}
  .disc-item em {{ font-style: normal; color: var(--muted); margin-left: 0.28rem; font-family: var(--font-body); }}
  .ev-count {{ font-size: 0.8rem; color: var(--muted); white-space: nowrap; }}
  .back-top {{
    position: fixed; right: clamp(16px, 2vw, 32px); bottom: clamp(18px, 2vw, 32px); z-index: 90;
    width: 2.2rem; height: 2.2rem; min-width: 34px; min-height: 34px;
    border: 1px solid var(--line-strong); border-radius: 50%;
    background: var(--bg); color: var(--muted); cursor: pointer;
    display: inline-flex; align-items: center; justify-content: center;
    opacity: 0; pointer-events: none; transition: opacity 0.16s, color 0.14s, border-color 0.14s;
  }}
  .back-top.visible {{ opacity: 1; pointer-events: auto; }}
  .back-top:hover {{ color: var(--ink); border-color: var(--ink); }}

  @media (max-width: 1024px) {{
    .reading-layout, html[data-toc-side="left"] .reading-layout:not(.reading-single) {{ grid-template-columns: 1fr; }}
    .toc-rail {{ display: none; }}
    .prose {{ max-width: none; }}
    .cols-2 {{ grid-template-columns: 1fr; gap: 1.6rem; }}
  }}
  @media (max-width: 640px) {{
    .topbar-inner {{ padding: 0 12px; gap: 6px; }}
    .brand-name {{ display: none; }}
    .nav-tabs {{ gap: 12px; }}
    .swatch-group {{ gap: 4px; padding-right: 5px; }}
    .page {{ padding: 20px 14px 56px; }}
    .ctrl-search {{ margin-left: 0; width: 100%; }}
  }}
  @media print {{
    html {{ font-size: 13.5px; }}
    .topbar, .progress-line, .toc-rail, .toolbar, .cite-popover, .back-top, .copy-btn, .report-foot, .ui-toast {{ display: none !important; }}
    .view {{ display: none !important; }}
    .view.active {{ display: block !important; }}
    .reading-layout {{ display: block; }}
    .prose {{ max-width: none; }}
    .page {{ max-width: none; padding: 0; }}
    .ev-row {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div id="read-progress" class="progress-line"></div>
<div id="cite-popover" class="cite-popover" role="tooltip"></div>
<div id="ui-toast" class="ui-toast" role="status" aria-live="polite"></div>

<nav class="topbar">
  <div class="topbar-inner">
    <button class="brand" type="button" onclick="switchTab('report', null)" title="返回正文顶部">
      {brand_mark_inline}
      <span class="brand-name">Deep Intel</span>
    </button>
    <div class="nav-tabs" role="tablist">
      <button class="tab-btn active" data-tab="report" onclick="switchTab('report', this)">正文</button>
      <button class="tab-btn" data-tab="visuals" onclick="switchTab('visuals', this)">图表</button>
      <button class="tab-btn" data-tab="ledger" onclick="switchTab('ledger', this)">信源</button>
      <button class="tab-btn" data-tab="audit" onclick="switchTab('audit', this)">审计</button>
    </div>
    <div class="controls">
      <div class="swatch-group" role="group" aria-label="Theme style">
        <button class="swatch sw-paper" data-style-opt="paper" title="报刊" aria-label="报刊" onclick="setStyle('paper')"></button>
        <button class="swatch sw-swiss" data-style-opt="swiss" title="瑞士" aria-label="瑞士" onclick="setStyle('swiss')"></button>
        <button class="swatch sw-nordic" data-style-opt="nordic" title="北欧" aria-label="北欧" onclick="setStyle('nordic')"></button>
        <button class="swatch sw-sepia" data-style-opt="sepia" title="宣纸" aria-label="宣纸" onclick="setStyle('sepia')"></button>
        <button class="swatch sw-mono" data-style-opt="mono" title="黑白" aria-label="黑白" onclick="setStyle('mono')"></button>
      </div>
      <div class="scheme-switch" role="group" aria-label="Color mode">
        <button class="icon-btn" data-mode-opt="light" title="浅色" aria-label="浅色" onclick="setColorMode('light')">
          <svg class="icon-svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>
        </button>
        <button class="icon-btn" data-mode-opt="dark" title="深色" aria-label="深色" onclick="setColorMode('dark')">
          <svg class="icon-svg" viewBox="0 0 24 24"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
        </button>
        <button class="icon-btn" data-mode-opt="system" title="跟随系统" aria-label="跟随系统" onclick="setColorMode('system')">
          <svg class="icon-svg" viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/></svg>
        </button>
      </div>
      <button id="page-size-btn" class="icon-solo" title="调节页面大小（标准 / 宽屏 / 铺满）" aria-label="调节页面大小" onclick="cyclePageWidth()">
        <svg class="icon-svg" viewBox="0 0 24 24"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>
      </button>
      <button id="toc-toggle-top" class="icon-solo" title="展开 / 收起目录" aria-label="展开或收起目录" onclick="toggleTocCollapse()">
        <svg class="icon-svg" viewBox="0 0 24 24"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="15" y2="12"/><line x1="3" y1="18" x2="18" y2="18"/></svg>
      </button>
      <button class="icon-solo" title="打印 / PDF" aria-label="打印或导出 PDF" onclick="window.print()">
        <svg class="icon-svg" viewBox="0 0 24 24"><path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>
      </button>
    </div>
  </div>
</nav>

<main class="page">
  <section id="view-report" class="view active">
    <div class="{reading_cls}">
      <article class="prose">
        <header class="article-header">
          <h1>{_esc(topic)}</h1>
          <div class="article-byline mono">{_esc(byline_text)}</div>
        </header>
        {report_html}
        <footer class="report-foot">
          <span>本文基于 {len(valid_cards)} 条已核验信源（{len(families)} 个独立信源家族）综合而成</span>
          <div class="report-foot-links">
            <button type="button" class="link-btn" onclick="switchTab('visuals', null)">查看可视化图表 →</button>
            <button type="button" class="link-btn" onclick="switchTab('ledger', null)">查看信源台账 →</button>
            <button type="button" class="link-btn" onclick="switchTab('audit', null)">查看审计记录 →</button>
          </div>
        </footer>
      </article>
      {toc_aside_html}
    </div>
  </section>

  <section id="view-visuals" class="view">
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-lbl">独立信源家族</div>
        <div class="kpi-val mono">{len(families)}</div>
        <div class="kpi-sub">原始采集 {max(len(raw_items), len(cards))} 条</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-lbl">S / A 级精选</div>
        <div class="kpi-val mono">{len(sa_cards)}</div>
        <div class="kpi-sub">S: {grade_counts['S']} · A: {grade_counts['A']} · B: {grade_counts['B']}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-lbl">一手信源占比</div>
        <div class="kpi-val mono">{primary_pct:.0f}%</div>
        <div class="kpi-sub">共 {primary_cnt} 篇一手源</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-lbl">S/A 全文精读率</div>
        <div class="kpi-val mono">{ft_pct:.0f}%</div>
        <div class="kpi-sub">反面证据 {counter_cnt} 篇</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-lbl">S/A 综合均分</div>
        <div class="kpi-val mono">{avg_sa:.1f}</div>
        <div class="kpi-sub">{_esc(mode)} · {_esc(gate_word)}</div>
      </div>
    </div>

    <div class="block">
      <div class="block-head">
        <h2 class="block-title">规则初筛分 vs 全文精读分象限分布</h2>
        <span class="block-hint">悬浮查看信源摘要，点击散点跳转信源台账</span>
      </div>
      {quadrant_svg}
    </div>

    <div class="block">
      <div class="cols-2">
        <div>
          <h2 class="block-title">信源生态构成 ({sum(1 for v in arch_counts.values() if v > 0)}/4)</h2>
          {arch_svg}
        </div>
        <div>
          <h2 class="block-title">五维视角覆盖雷达 ({sum(1 for v in persp_counts.values() if v > 0)}/5)</h2>
          {persp_svg}
        </div>
      </div>
    </div>

    <div class="block">
      <div class="block-head">
        <h2 class="block-title">视角 × 生态 交叉覆盖矩阵</h2>
        <span class="block-hint">点击任意有值单元格直接筛查对应信源</span>
      </div>
      {heatmap_html}
    </div>

    <div class="block">
      <h2 class="block-title">信源时效分布时间线</h2>
      {timeline_svg}
    </div>

    <div class="block">
      <h2 class="block-title">筛选漏斗</h2>
      {flow_svg}
    </div>

    <div class="block">
      <h2 class="block-title">高分信源结构拆解 (Top 12)</h2>
      {bars_svg}
    </div>

    <div class="block">
      <h2 class="block-title">独立信源家族产出与评分排行</h2>
      {family_table_html}
    </div>
  </section>

  <section id="view-ledger" class="view">
    <div class="toolbar">
      <div class="filter-tabs">
        <button class="f-btn active" onclick="setGrade('ALL', this)">全部 ({len(cards)})</button>
        <button class="f-btn" onclick="setGrade('S', this)">S ({grade_counts['S']})</button>
        <button class="f-btn" onclick="setGrade('A', this)">A ({grade_counts['A']})</button>
        <button class="f-btn" onclick="setGrade('B', this)">B ({grade_counts['B']})</button>
        <button class="f-btn" onclick="setGrade('DROP', this)">淘汰 ({grade_counts['DROP']})</button>
      </div>
      <select id="arch-filter" class="ctrl" onchange="applyFilters()" aria-label="信源类型">
        <option value="ALL">全部生态</option>
        <option value="primary_authoritative">一手权威</option>
        <option value="structured_data_artifacts">数据 / 制品</option>
        <option value="deep_editorial">深度专栏</option>
        <option value="community_practitioner">讨论社区</option>
      </select>
      <select id="persp-filter" class="ctrl" onchange="applyFilters()" aria-label="视角筛选">
        <option value="ALL">全部视角</option>
        <option value="primary_official">一手官方</option>
        <option value="domain_analysis">垂直深度</option>
        <option value="community_feedback">社区体感</option>
        <option value="data_benchmarks">量化数据</option>
        <option value="counterevidence">反面质疑</option>
      </select>
      <select id="sort-by" class="ctrl" onchange="sortCards()" aria-label="排序方式">
        <option value="total">按总分</option>
        <option value="sem">按精读分</option>
        <option value="rule">按规则分</option>
        <option value="date">按日期</option>
      </select>
      <input type="search" id="ev-search" class="ctrl ctrl-search" placeholder="筛选 (按 / 聚焦)..." oninput="applyFilters()"/>
      <span id="ev-count" class="ev-count mono">{len(cards)}/{len(cards)}</span>
      <button class="icon-solo" title="导出 CSV" aria-label="导出当前信源 CSV" onclick="exportCsv()">
        <svg class="icon-svg" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
      </button>
    </div>
    <div id="ev-list">
      {"".join(ev_rows_html) or '<p class="muted">暂无证据记录。</p>'}
    </div>
    {disc_block_html}
  </section>

  <section id="view-audit" class="view">
    <div class="audit-summary">
      <div class="kicker mono">{_esc(mode)} · {_esc(anchor_date or 'N/A')} · {_esc(gate_word)} · {len(hops)} HOPS</div>
      <div class="metric-strip">
        <span>信源家族<strong>{len(families)}</strong></span>
        <span>S/A 精选<strong>{len(sa_cards)}</strong></span>
        <span>一手占比<strong>{primary_pct:.0f}%</strong></span>
        <span>精读率<strong>{ft_pct:.0f}%</strong></span>
        <span>反证<strong>{counter_cnt}</strong></span>
        <span>均分<strong>{avg_sa:.1f}</strong></span>
      </div>
    </div>
    <div class="block">
      <h2 class="block-title">淘汰记录 ({len(dropped) + len(dropped_llm)})</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>阶段</th><th>域名</th><th>标题</th><th>原因</th></tr></thead>
          <tbody>{drop_table_body}</tbody>
        </table>
      </div>
    </div>
    <div class="block">
      <h2 class="block-title">检索轨迹 ({len(hops)})</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Hop</th><th>类型</th><th>视角</th><th>通道</th><th>查询词</th><th class="num">命中</th></tr></thead>
          <tbody>{hop_table_body}</tbody>
        </table>
      </div>
    </div>
    {appendix_block_html}
  </section>
</main>

<button id="back-top" class="back-top" title="回到顶部" aria-label="回到顶部" onclick="window.scrollTo({{top:0,behavior:'smooth'}})">
  <svg class="icon-svg" viewBox="0 0 24 24"><polyline points="18 15 12 9 6 15"/></svg>
</button>

<script>
  const CITE_DATA = {_safe_json_for_script(cite_preview_data)};
  const EXPORT_DATA = {_safe_json_for_script(export_rows_data)};
  const MEDIA_DARK = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  const WIDTH_ORDER = ['narrow', 'wide', 'full'];
  const WIDTH_LABELS = {{ narrow: '标准', wide: '宽屏', full: '铺满' }};
  let activeGrade = 'ALL';
  let toastTimer = null;

  function showToast(msg) {{
    const el = document.getElementById('ui-toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('visible');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('visible'), 1500);
  }}

  function applyResolvedScheme(mode) {{
    const el = document.documentElement;
    el.setAttribute('data-mode', mode);
    const resolved = mode === 'system'
      ? (MEDIA_DARK && MEDIA_DARK.matches ? 'dark' : 'light')
      : mode;
    el.setAttribute('data-scheme', resolved);
    document.querySelectorAll('[data-mode-opt]').forEach(btn => {{
      btn.classList.toggle('active', btn.dataset.modeOpt === mode);
    }});
  }}

  function setColorMode(mode) {{
    applyResolvedScheme(mode);
    try {{ localStorage.setItem('dic_mode', mode); }} catch (e) {{}}
  }}

  function setStyle(style) {{
    document.documentElement.setAttribute('data-style', style);
    document.querySelectorAll('[data-style-opt]').forEach(btn => {{
      btn.classList.toggle('active', btn.dataset.styleOpt === style);
    }});
    try {{ localStorage.setItem('dic_style', style); }} catch (e) {{}}
  }}

  function applyPageWidth(w, notify) {{
    const val = WIDTH_ORDER.includes(w) ? w : 'wide';
    document.documentElement.setAttribute('data-width', val);
    const btn = document.getElementById('page-size-btn');
    if (btn) {{
      btn.title = '页面大小：' + WIDTH_LABELS[val] + '（点击切换）';
      btn.classList.toggle('is-active', val === 'full');
    }}
    try {{ localStorage.setItem('dic_width', val); }} catch (e) {{}}
    if (notify) showToast('页面大小：' + WIDTH_LABELS[val]);
  }}

  function cyclePageWidth() {{
    const cur = document.documentElement.getAttribute('data-width') || 'wide';
    const next = WIDTH_ORDER[(WIDTH_ORDER.indexOf(cur) + 1) % WIDTH_ORDER.length];
    applyPageWidth(next, true);
  }}

  function applyTocState(side, collapsed, notify) {{
    const s = (side === 'left' || side === 'right') ? side : 'right';
    const c = Boolean(collapsed);
    document.documentElement.setAttribute('data-toc-side', s);
    document.documentElement.setAttribute('data-toc-collapsed', c ? 'true' : 'false');
    const topBtn = document.getElementById('toc-toggle-top');
    if (topBtn) {{
      topBtn.classList.toggle('is-active', !c);
      topBtn.title = c ? '展开目录' : '收起目录';
    }}
    const sideBtn = document.getElementById('toc-side-btn');
    if (sideBtn) {{
      sideBtn.title = s === 'right' ? '移到左侧' : '移到右侧';
    }}
    try {{
      localStorage.setItem('dic_toc_side', s);
      localStorage.setItem('dic_toc_collapsed', c ? '1' : '0');
    }} catch (e) {{}}
    if (notify) showToast(notify);
  }}

  function toggleTocSide() {{
    const cur = document.documentElement.getAttribute('data-toc-side') || 'right';
    const next = cur === 'right' ? 'left' : 'right';
    const col = document.documentElement.getAttribute('data-toc-collapsed') === 'true';
    applyTocState(next, col, next === 'left' ? '目录已切至左侧' : '目录已切至右侧');
  }}

  function toggleTocCollapse() {{
    const cur = document.documentElement.getAttribute('data-toc-collapsed') === 'true';
    const side = document.documentElement.getAttribute('data-toc-side') || 'right';
    applyTocState(side, !cur, !cur ? '目录已收起' : '目录已展开');
  }}

  (function initAppearance() {{
    const el = document.documentElement;
    let savedMode = el.getAttribute('data-mode') || 'system';
    let savedStyle = el.getAttribute('data-style') || 'paper';
    let savedWidth = 'wide';
    let savedTocSide = 'right';
    let savedTocCollapsed = false;
    try {{
      const m = localStorage.getItem('dic_mode');
      const s = localStorage.getItem('dic_style');
      const w = localStorage.getItem('dic_width');
      const ts = localStorage.getItem('dic_toc_side');
      const tc = localStorage.getItem('dic_toc_collapsed');
      if (m === 'light' || m === 'dark' || m === 'system') savedMode = m;
      if (s && ['paper', 'swiss', 'nordic', 'sepia', 'mono'].includes(s)) savedStyle = s;
      if (w && WIDTH_ORDER.includes(w)) savedWidth = w;
      if (ts === 'left' || ts === 'right') savedTocSide = ts;
      if (tc === '1') savedTocCollapsed = true;
    }} catch (e) {{}}
    setStyle(savedStyle);
    applyResolvedScheme(savedMode);
    applyPageWidth(savedWidth, false);
    applyTocState(savedTocSide, savedTocCollapsed, null);
    if (!document.getElementById('toc-rail')) {{
      const topBtn = document.getElementById('toc-toggle-top');
      if (topBtn) topBtn.style.display = 'none';
    }}
    if (MEDIA_DARK && MEDIA_DARK.addEventListener) {{
      MEDIA_DARK.addEventListener('change', () => {{
        if (document.documentElement.getAttribute('data-mode') === 'system') {{
          applyResolvedScheme('system');
        }}
      }});
    }}
  }})();

  function switchTab(tab, btn) {{
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    const targetBtn = btn || document.querySelector('.tab-btn[data-tab="' + tab + '"]');
    if (targetBtn) targetBtn.classList.add('active');
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    const panel = document.getElementById('view-' + tab);
    if (panel) panel.classList.add('active');
    const tocBtn = document.getElementById('toc-toggle-top');
    if (tocBtn && document.getElementById('toc-rail')) {{
      tocBtn.style.display = tab === 'report' ? '' : 'none';
    }}
    window.scrollTo({{ top: 0, behavior: 'instant' }});
  }}

  function filterByMatrix(arch, persp) {{
    switchTab('ledger', null);
    activeGrade = 'ALL';
    document.querySelectorAll('.f-btn').forEach((b, i) => b.classList.toggle('active', i === 0));
    document.getElementById('arch-filter').value = arch || 'ALL';
    document.getElementById('persp-filter').value = persp || 'ALL';
    document.getElementById('ev-search').value = '';
    applyFilters();
  }}

  function jumpToCard(eid) {{
    switchTab('ledger', null);
    const card = document.getElementById('card-' + eid);
    if (!card) return;
    if (card.style.display === 'none') {{
      activeGrade = 'ALL';
      document.querySelectorAll('.f-btn').forEach((b, i) => b.classList.toggle('active', i === 0));
      document.getElementById('arch-filter').value = 'ALL';
      document.getElementById('persp-filter').value = 'ALL';
      document.getElementById('ev-search').value = '';
      applyFilters();
    }}
    setTimeout(() => {{
      card.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      card.classList.add('spotlight');
      setTimeout(() => card.classList.remove('spotlight'), 1600);
    }}, 30);
  }}

  function setGrade(grade, btn) {{
    activeGrade = grade;
    document.querySelectorAll('.f-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    applyFilters();
  }}

  function applyFilters() {{
    const arch = document.getElementById('arch-filter').value;
    const persp = document.getElementById('persp-filter').value;
    const q = (document.getElementById('ev-search').value || '').trim().toLowerCase();
    const rows = document.querySelectorAll('.ev-row');
    let shown = 0;
    rows.forEach(card => {{
      const okG = (activeGrade === 'ALL') || (card.dataset.grade === activeGrade);
      const okA = (arch === 'ALL') || (card.dataset.arch === arch);
      const okP = (persp === 'ALL') || (card.dataset.persp === persp);
      const okQ = !q || (card.dataset.search || '').includes(q);
      const vis = okG && okA && okP && okQ;
      card.style.display = vis ? '' : 'none';
      if (vis) shown++;
    }});
    const cntEl = document.getElementById('ev-count');
    if (cntEl) cntEl.textContent = shown + '/' + rows.length;
  }}

  function copyCite(eid, btn) {{
    const row = EXPORT_DATA.find(r => r.id === eid);
    if (!row) return;
    const text = '- [' + row.id + '] ' + row.title + ' (' + row.domain + ', ' + row.date + ') — ' + row.url;
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(text).catch(() => {{}});
    }}
    if (btn) {{
      btn.classList.add('copied');
      setTimeout(() => btn.classList.remove('copied'), 1200);
    }}
    showToast('已复制 [' + eid + '] 引用');
  }}

  function exportCsv() {{
    const visibleIds = new Set(
      Array.from(document.querySelectorAll('.ev-row'))
        .filter(el => el.style.display !== 'none')
        .map(el => el.dataset.eid)
    );
    const cols = ['id', 'grade', 'total', 'rule', 'sem', 'archetype', 'perspective', 'role', 'fulltext', 'date', 'domain', 'title', 'url'];
    const escCsv = v => '"' + String(v ?? '').replace(/"/g, '""') + '"';
    const lines = [cols.join(',')];
    EXPORT_DATA.filter(r => visibleIds.has(r.id)).forEach(r => {{
      lines.push(cols.map(k => escCsv(r[k])).join(','));
    }});
    const blob = new Blob(['\\uFEFF' + lines.join('\\r\\n')], {{ type: 'text/csv;charset=utf-8;' }});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'evidence_ledger.csv';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }}

  function sortCards() {{
    const key = document.getElementById('sort-by').value;
    const list = document.getElementById('ev-list');
    const cards = Array.from(list.querySelectorAll('.ev-row'));
    cards.sort((a, b) => {{
      if (key === 'date') return (b.dataset.date || '').localeCompare(a.dataset.date || '');
      return parseFloat(b.dataset[key] || '0') - parseFloat(a.dataset[key] || '0');
    }});
    cards.forEach(c => list.appendChild(c));
  }}

  window.addEventListener('scroll', () => {{
    const h = document.documentElement;
    const max = h.scrollHeight - h.clientHeight;
    const pct = max > 0 ? Math.min(100, Math.max(0, (h.scrollTop / max) * 100)) : 0;
    document.getElementById('read-progress').style.width = pct + '%';
    const bt = document.getElementById('back-top');
    if (bt) bt.classList.toggle('visible', window.scrollY > 420);
  }}, {{ passive: true }});

  (function initTocSpy() {{
    const links = Array.from(document.querySelectorAll('#toc-nav a[data-toc]'));
    if (!links.length || !('IntersectionObserver' in window)) return;
    const obs = new IntersectionObserver(entries => {{
      entries.forEach(entry => {{
        if (entry.isIntersecting) {{
          links.forEach(l => l.classList.toggle('is-active', l.dataset.toc === entry.target.id));
        }}
      }});
    }}, {{ rootMargin: '-72px 0px -72% 0px', threshold: 0.01 }});
    links.forEach(l => {{
      const el = document.getElementById(l.dataset.toc);
      if (el) obs.observe(el);
    }});
  }})();

  (function initCitePopover() {{
    const pop = document.getElementById('cite-popover');
    if (!pop) return;
    function showPop(el) {{
      const d = CITE_DATA[el.dataset.cite];
      if (!d) return;
      pop.replaceChildren();
      const head = document.createElement('div');
      head.className = 'pop-head mono';
      const left = document.createElement('strong');
      left.textContent = '[' + d.id + '] ' + d.grade + ' · ' + d.total;
      const right = document.createElement('span');
      right.textContent = d.rule + ' + ' + d.sem;
      head.append(left, right);

      const title = document.createElement('div');
      title.className = 'pop-title';
      title.textContent = d.title;

      const meta = document.createElement('div');
      meta.className = 'pop-meta';
      meta.textContent = d.domain + ' · ' + d.date + (d.arch ? ' · ' + d.arch : '') + (d.inj ? ' · 已隔离注入提示' : '');

      pop.append(head, title, meta);
      if (d.fact) {{
        const fact = document.createElement('div');
        fact.className = 'pop-fact';
        fact.textContent = d.fact;
        pop.append(fact);
      }}

      const rect = el.getBoundingClientRect();
      const popW = pop.offsetWidth || 340;
      const popH = pop.offsetHeight || 128;
      const topPos = rect.top > popH + 20
        ? Math.max(12, rect.top - popH - 8)
        : Math.min(window.innerHeight - popH - 12, rect.bottom + 8);
      const leftPos = Math.min(window.innerWidth - popW - 16, Math.max(12, rect.left - 32));
      pop.style.top = Math.max(12, topPos) + 'px';
      pop.style.left = leftPos + 'px';
      pop.classList.add('visible');
    }}
    document.querySelectorAll('.cite-ref[data-cite]').forEach(el => {{
      el.addEventListener('mouseenter', () => showPop(el));
      el.addEventListener('focus', () => showPop(el));
      el.addEventListener('mouseleave', () => pop.classList.remove('visible'));
      el.addEventListener('blur', () => pop.classList.remove('visible'));
    }});
    document.addEventListener('keydown', ev => {{
      if (ev.key === 'Escape') pop.classList.remove('visible');
      if (ev.key === '/' && document.activeElement && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) {{
        const ledger = document.getElementById('view-ledger');
        if (ledger && ledger.classList.contains('active')) {{
          ev.preventDefault();
          const inp = document.getElementById('ev-search');
          if (inp) inp.focus();
        }}
      }}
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
        "style": style_val,
        "color_mode": mode_val,
        "evidence_cards_rendered": len(cards),
        "dropped_audit_rows": len(dropped) + len(dropped_llm),
        "hops_rendered": len(hops),
        "selected_for_fetch": selected_cnt,
        "archetypes_rendered": arch_counts,
        "appendix_relocated": bool(appendix_md),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="visualizer.py",
        description="Render a minimalist, viewport-adaptive, multi-theme standalone HTML report from a research run",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("render", help="Generate standalone report_visual.html for a run directory")
    pr.add_argument("--run-dir", required=True, help="Research run directory")
    pr.add_argument("--report", help="Optional custom report.md path (defaults to <run-dir>/report.md)")
    pr.add_argument("--out", help="Optional output HTML path (defaults to <run-dir>/report_visual.html)")
    pr.add_argument("--title", help="Optional override title")
    pr.add_argument("--theme", choices=["system", "light", "dark"], default="system")
    pr.add_argument("--style", choices=list(STYLE_PRESETS), default="paper")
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
        default_style=args.style,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
