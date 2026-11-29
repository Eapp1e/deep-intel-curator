#!/usr/bin/env python3
"""Optional Publication-Grade Standalone Visual HTML Report Generator.

Transforms a verified deep-intel-curator run directory (run_manifest.json,
hops.jsonl, raw_items.jsonl, scored_candidates.jsonl, dropped_items.jsonl,
evidence_cards.jsonl, report.md) into a self-contained, zero-CDN, offline-ready
interactive visual HTML dashboard (`report_visual.html`).

Features:
- Executive KPI Strip (harvested -> filtered -> verified evidence metrics)
- Pure Inline SVG Charts (Screening Funnel, 5-Perspective Radar, Top-12 Two-Stage
  Stacked Score Bars, Source Role & Grade Donuts)
- Structured Markdown Report Viewer with Sidebar TOC & Interactive [E#] Citation Pills
- Searchable & Filterable Evidence Ledger + Noise/Drop Audit Panel
- Chronological Retrieval Hop Traceability Timeline
- Light / Dark Theme Toggle & Print-to-PDF Stylesheet
- Strict XSS Escaping & Safe URL Allowlisting (http/https only) for Untrusted Sources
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
    ensure_utf8_stdio,
    read_json,
    read_jsonl,
)

ensure_utf8_stdio()

PERSPECTIVE_LABELS = {
    "primary_official": "Primary / 一手官方",
    "domain_analysis": "Analysis / 垂直深度",
    "community_feedback": "Community / 社区体感",
    "data_benchmarks": "Benchmarks / 量化数据",
    "counterevidence": "Counter / 反面质疑",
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


# ---------------------------------------------------------------------------
# Pure Inline SVG Chart Generators (Zero CDN, 100% Offline, Crisp Print/PDF)
# ---------------------------------------------------------------------------

def _svg_funnel(stages: list[tuple[str, int, str]]) -> str:
    width, height = 520, 210
    max_val = max((v for _, v, _ in stages), default=1) or 1
    row_h = 42
    parts = [
        f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" aria-label="Information Screening Funnel">'
    ]
    for idx, (label, val, color) in enumerate(stages):
        y = 14 + idx * row_h
        ratio = max(0.08, val / max_val) if val > 0 else 0.04
        bar_w = int(280 * ratio)
        bar_x = 170 + (280 - bar_w) // 2
        parts.append(
            f'<text x="160" y="{y + 20}" text-anchor="end" class="svg-label">{_esc(label)}</text>'
            f'<rect x="{bar_x}" y="{y + 4}" width="{bar_w}" height="26" rx="6" fill="{color}" opacity="0.9"/>'
            f'<text x="{bar_x + bar_w / 2:.1f}" y="{y + 22}" text-anchor="middle" class="svg-bar-val">{val}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_radar(perspective_counts: dict[str, int]) -> str:
    size = 300
    cx, cy, r = 150, 150, 92
    n = len(PERSPECTIVES)
    max_v = max(list(perspective_counts.values()) + [3])
    parts = [
        f'<svg viewBox="0 0 {size} {size}" class="chart-svg" role="img" aria-label="5-Perspective Coverage Radar">'
    ]

    # Concentric grid rings
    for ring in (0.33, 0.66, 1.0):
        pts = []
        for i in range(n):
            angle = -math.pi / 2 + (2 * math.pi * i / n)
            px = cx + r * ring * math.cos(angle)
            py = cy + r * ring * math.sin(angle)
            pts.append(f"{px:.1f},{py:.1f}")
        parts.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="var(--border)" stroke-width="1"/>')

    # Spokes & axis labels
    short_labels = ["Primary", "Analysis", "Community", "Benchmarks", "Counter"]
    data_pts = []
    for i, persp in enumerate(PERSPECTIVES):
        angle = -math.pi / 2 + (2 * math.pi * i / n)
        ax = cx + r * math.cos(angle)
        ay = cy + r * math.sin(angle)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{ax:.1f}" y2="{ay:.1f}" stroke="var(--border)" stroke-width="1"/>')

        lx = cx + (r + 28) * math.cos(angle)
        ly = cy + (r + 22) * math.sin(angle)
        cnt = perspective_counts.get(persp, 0)
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" dominant-baseline="middle" class="svg-axis">'
            f'{_esc(short_labels[i])} ({cnt})</text>'
        )

        val_r = r * min(1.0, cnt / max_v)
        dx = cx + val_r * math.cos(angle)
        dy = cy + val_r * math.sin(angle)
        data_pts.append((dx, dy))

    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in data_pts)
    parts.append(
        f'<polygon points="{poly}" fill="rgba(37,99,235,0.22)" stroke="#2563EB" stroke-width="2.2"/>'
    )
    for x, y in data_pts:
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#2563EB"/>')

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_stacked_scores(cards: list[dict[str, Any]]) -> str:
    top = sorted(
        [c for c in cards if c.get("grade") != "DROP"],
        key=lambda x: (-float(x.get("total_score", 0)), x.get("evidence_id", "")),
    )[:12]
    if not top:
        return '<div class="empty-chart">No graded S/A/B evidence cards yet.</div>'

    row_h = 30
    width = 640
    height = 36 + len(top) * row_h + 20
    bar_x = 185
    bar_max_w = 380

    parts = [
        f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" aria-label="Top Evidence Two-Stage Scores">',
        # Legend
        '<rect x="185" y="6" width="12" height="12" rx="3" fill="#3B82F6"/>',
        '<text x="202" y="16" class="svg-axis">Rule Score (0–50)</text>',
        '<rect x="330" y="6" width="12" height="12" rx="3" fill="#10B981"/>',
        '<text x="347" y="16" class="svg-axis">LLM Semantic Score (0–50)</text>',
    ]
    for idx, c in enumerate(top):
        y = 32 + idx * row_h
        eid = c.get("evidence_id", "")
        dom = c.get("domain", "")[:22]
        rule_sc = max(0.0, min(50.0, float(c.get("rule_score", 0))))
        sem_sc = max(0.0, min(50.0, float(c.get("semantic_score", 0))))
        tot = float(c.get("total_score", rule_sc + sem_sc))
        grade = c.get("grade", "B")

        rw = bar_max_w * (rule_sc / 100.0)
        sw = bar_max_w * (sem_sc / 100.0)

        parts.append(
            f'<text x="{bar_x - 10}" y="{y + 15}" text-anchor="end" class="svg-label">[{_esc(eid)}] {_esc(dom)}</text>'
            f'<rect x="{bar_x}" y="{y + 3}" width="{bar_max_w}" height="18" rx="4" fill="var(--surface-2)"/>'
            f'<rect x="{bar_x}" y="{y + 3}" width="{rw:.1f}" height="18" rx="4" fill="#3B82F6"/>'
            f'<rect x="{bar_x + rw:.1f}" y="{y + 3}" width="{sw:.1f}" height="18" rx="4" fill="#10B981"/>'
            f'<text x="{bar_x + bar_max_w + 8}" y="{y + 16}" class="svg-score">{tot:.1f} ({_esc(grade)})</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_donut(counts: dict[str, int], colors: dict[str, str], center_label: str) -> str:
    total = sum(counts.values())
    size = 210
    cx, cy, r = 90, 105, 58
    circ = 2 * math.pi * r
    parts = [f'<svg viewBox="0 0 320 {size}" class="chart-svg" role="img" aria-label="{_esc(center_label)}">']
    if total == 0:
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--border)" stroke-width="20"/>'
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
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="22" '
                f'stroke-dasharray="{seg:.2f} {circ:.2f}" stroke-dashoffset="{-offset:.2f}" '
                f'transform="rotate(-90 {cx} {cy})"/>'
            )
            offset += seg
        parts.append(
            f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" class="svg-donut-num">{total}</text>'
            f'<text x="{cx}" y="{cy + 16}" text-anchor="middle" class="svg-axis">{_esc(center_label)}</text>'
        )

    # Legend on the right
    ly = 45
    for key, val in counts.items():
        col = colors.get(key, "#64748B")
        pct = (val / total * 100.0) if total else 0.0
        parts.append(
            f'<rect x="178" y="{ly - 10}" width="12" height="12" rx="3" fill="{col}"/>'
            f'<text x="196" y="{ly}" class="svg-label">{_esc(key)}: {val} ({pct:.0f}%)</text>'
        )
        ly += 28
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Lightweight Safe Markdown -> HTML Renderer with Interactive [E#] Citations
# ---------------------------------------------------------------------------

def _render_inline_md(text: str, cards_by_id: dict[str, dict[str, Any]]) -> str:
    escaped = _esc(text)

    # Inline code first (protect content inside backticks)
    code_slots: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        code_slots.append(f"<code>{m.group(1)}</code>")
        return f"\x00CODE{len(code_slots) - 1}\x00"

    escaped = re.sub(r"`([^`]+)`", _stash_code, escaped)

    # Markdown links [label](url)
    def _link_sub(m: re.Match[str]) -> str:
        lbl = m.group(1)
        raw_href = html.unescape(m.group(2))
        safe = _safe_url(raw_href)
        return f'<a href="{safe}" target="_blank" rel="noopener noreferrer">{lbl}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link_sub, escaped)

    # Bold & Italic
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)

    # Highlight [单源待核] and 【推论】 badges
    escaped = escaped.replace("[单源待核]", '<span class="badge-warn">单源待核</span>')
    escaped = escaped.replace("【推论】", '<span class="badge-infer">推论</span>')

    # Interactive [E#] citation pills
    def _cite_sub(m: re.Match[str]) -> str:
        eid = m.group(1)
        card = cards_by_id.get(eid)
        if not card:
            return f'<span class="cite-pill cite-missing">[{eid}]</span>'
        tip = f"{card.get('title', '')} | {card.get('grade', '')} ({card.get('total_score', 0):.1f}) | {card.get('domain', '')}"
        grade = str(card.get("grade", "B")).lower()
        return (
            f'<a href="#card-{_esc(eid)}" class="cite-pill cite-{_esc(grade)}" '
            f'title="{_esc(tip)}">[{_esc(eid)}]</a>'
        )

    escaped = re.sub(r"\[(E\d+)\]", _cite_sub, escaped)

    for idx, snippet in enumerate(code_slots):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", snippet)
    return escaped


def markdown_to_html(md_text: str, cards_by_id: dict[str, dict[str, Any]]) -> tuple[str, list[tuple[int, str, str]]]:
    """Convert Markdown report into safe semantic HTML and extract TOC headings."""
    lines = md_text.splitlines()
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    in_code = False
    code_buf: list[str] = []
    in_ul = False
    in_ol = False
    table_buf: list[str] = []
    sec_counter = 0

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = []
        for raw_ln in table_buf:
            cells = [c.strip() for c in raw_ln.strip().strip("|").split("|")]
            rows.append(cells)
        if len(rows) >= 2 and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in rows[1]):
            header = rows[0]
            body = rows[2:]
            out.append('<div class="table-wrap"><table><thead><tr>')
            for h in header:
                out.append(f"<th>{_render_inline_md(h, cards_by_id)}</th>")
            out.append("</tr></thead><tbody>")
            for b in body:
                out.append("<tr>")
                for cell in b:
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
            out.append("<hr/>")
            continue

        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            _close_lists()
            lvl = len(hm.group(1))
            raw_heading = hm.group(2).strip()
            sec_counter += 1
            anchor = f"sec-{sec_counter}"
            if lvl in (2, 3):
                toc.append((lvl, anchor, raw_heading))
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
        out.append(f"<p>{_render_inline_md(stripped, cards_by_id)}</p>")

    _close_lists()
    _flush_table()
    if in_code:
        out.append(f"<pre><code>{_esc(chr(10).join(code_buf))}</code></pre>")
    return "\n".join(out), toc


# ---------------------------------------------------------------------------
# Full Standalone HTML Assembly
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

    # Perspective & Role & Grade distributions
    persp_counts = {p: 0 for p in PERSPECTIVES}
    role_counts = {"primary": 0, "secondary": 0, "community": 0, "counterevidence": 0}
    grade_counts = {"S": 0, "A": 0, "B": 0, "DROP": 0}
    for c in cards:
        g = c.get("grade", "DROP")
        grade_counts[g] = grade_counts.get(g, 0) + 1
        if g != "DROP":
            p = c.get("perspective", "domain_analysis")
            if p in persp_counts:
                persp_counts[p] += 1
            r = c.get("source_role", "secondary")
            role_counts[r] = role_counts.get(r, 0) + 1

    selected_cnt = sum(1 for s in scored if s.get("selected_for_fetch")) or len(cards)
    ft_dir = run_dir / "fulltexts"
    ft_downloaded = len(list(ft_dir.glob("*.md"))) if ft_dir.exists() else ft_cnt

    funnel_svg = _svg_funnel([
        ("Raw Harvested / 原始搜罗", max(len(raw_items), len(cards)), "#64748B"),
        ("Unique & Filtered / 去重清洗", max(len(scored), len(cards)), "#3B82F6"),
        ("Fulltext Fetched / 原文抽取", max(ft_downloaded, ft_cnt), "#0EA5E9"),
        ("S/A/B Verified / 精选入库", len(valid_cards), "#10B981"),
    ])
    radar_svg = _svg_radar(persp_counts)
    bars_svg = _svg_stacked_scores(cards)
    role_svg = _svg_donut(role_counts, ROLE_COLORS, "Roles")
    grade_svg = _svg_donut(grade_counts, GRADE_COLORS, "Grades")

    cards_by_id = {c["evidence_id"]: c for c in cards if c.get("evidence_id")}
    report_html, toc_items = markdown_to_html(md_text, cards_by_id)
    if not report_html.strip():
        report_html = '<p class="muted">No report.md found yet. Complete Stage 5 synthesis and re-run visualizer.py.</p>'

    # Sidebar TOC links
    toc_links = [
        '<a href="#dashboard" class="toc-link">0. Visual Analytics / 可视化总览</a>',
        '<a href="#report-body" class="toc-link">1. Synthesis Report / 深度正文</a>',
    ]
    for lvl, anchor, heading in toc_items:
        cls = "toc-sub" if lvl == 3 else "toc-link"
        toc_links.append(f'<a href="#{anchor}" class="{cls}">{_esc(heading[:42])}</a>')
    toc_links.extend([
        '<a href="#evidence-explorer" class="toc-link">Evidence Explorer / 信源台账</a>',
        '<a href="#drop-audit" class="toc-link">Noise Filter Audit / 淘汰降噪</a>',
        '<a href="#hop-timeline" class="toc-link">Retrieval Hops / 检索轨迹</a>',
    ])

    # Evidence cards HTML
    ev_cards_html: list[str] = []
    sorted_cards = sorted(cards, key=lambda c: (-float(c.get("total_score", 0)), c.get("evidence_id", "")))
    for c in sorted_cards:
        eid = _esc(c.get("evidence_id", ""))
        grade = _esc(c.get("grade", "DROP"))
        role = _esc(c.get("source_role", "secondary"))
        persp = _esc(c.get("perspective", "domain_analysis"))
        dom = _esc(c.get("domain", ""))
        title = _esc(c.get("title", "Untitled"))
        url = _safe_url(c.get("raw_url", ""))
        tot = float(c.get("total_score", 0))
        rsc = float(c.get("rule_score", 0))
        ssc = float(c.get("semantic_score", 0))
        pub = _esc(c.get("published_at") or "n.d.")
        ft_badge = '<span class="pill pill-ok">Fulltext Read</span>' if c.get("fulltext_read") else '<span class="pill pill-muted">Snippet Only</span>'
        inj_badge = '<span class="pill pill-danger">Prompt-Injection Flagged</span>' if c.get("injection_warning") else ""
        facts_li = "".join(f"<li>{_esc(f)}</li>" for f in (c.get("key_facts") or []))
        quotes_li = "".join(f'<blockquote>"{_esc(q)}"</blockquote>' for q in (c.get("quotes") or []))
        lim = _esc(c.get("limitations") or "")
        sem_bd = c.get("semantic_breakdown") or {}
        bd_str = (
            f"Rule {rsc:.1f}/50 + Semantic {ssc:.1f}/50 "
            f"(Gain {sem_bd.get('information_gain', 0)}/20 · Rigor {sem_bd.get('evidence_rigor', 0)}/15 · Depth {sem_bd.get('depth_actionability', 0)}/15)"
        )
        ev_cards_html.append(f"""
        <article id="card-{eid}" class="ev-card" data-grade="{grade}" data-role="{role}" data-search="{_esc((c.get('title','') + ' ' + c.get('domain','') + ' ' + ' '.join(c.get('key_facts') or [])).lower())}">
          <div class="ev-head">
            <div class="ev-badges">
              <span class="grade-badge grade-{grade.lower()}">{grade}</span>
              <span class="ev-id">[{eid}]</span>
              <span class="ev-score">{tot:.1f} / 100</span>
              <span class="pill">{role}</span>
              <span class="pill">{_esc(PERSPECTIVE_LABELS.get(c.get('perspective', ''), persp))}</span>
              {ft_badge}
              {inj_badge}
            </div>
            <span class="ev-date">{pub} · {dom}</span>
          </div>
          <h4 class="ev-title"><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></h4>
          <div class="ev-breakdown">{_esc(bd_str)}</div>
          {f'<ul class="ev-facts">{facts_li}</ul>' if facts_li else ''}
          {quotes_li}
          {f'<div class="ev-lim"><strong>Limitations / 局限:</strong> {lim}</div>' if lim else ''}
        </article>""")

    # Drop audit rows
    drop_rows_html: list[str] = []
    for d in dropped:
        drop_rows_html.append(
            f"<tr><td><code>{_esc(d.get('drop_stage', ''))}</code></td>"
            f"<td><code>{_esc(d.get('domain', ''))}</code></td>"
            f"<td>{_esc(d.get('title', '')[:80])}</td>"
            f"<td>{_esc(d.get('drop_reason', ''))}</td></tr>"
        )
    for d in dropped_llm:
        drop_rows_html.append(
            f"<tr><td><code>llm_low_score</code></td>"
            f"<td><code>{_esc(d.get('domain', ''))}</code></td>"
            f"<td>{_esc(d.get('title', '')[:80])}</td>"
            f"<td>Score {float(d.get('total_score', 0)):.1f} — {_esc(d.get('drop_reason', 'score < 55'))}</td></tr>"
        )
    drop_table_body = "\n".join(drop_rows_html) if drop_rows_html else '<tr><td colspan="4" class="muted">No dropped items recorded.</td></tr>'

    # Retrieval hop timeline
    hop_rows_html: list[str] = []
    for h in hops:
        hop_rows_html.append(
            f"<tr><td><strong>H{int(h.get('hop', 0)):02d}</strong></td>"
            f"<td><code>{_esc(h.get('hop_type', 'seed'))}</code></td>"
            f"<td><code>{_esc(h.get('perspective', ''))}</code></td>"
            f"<td><code>{_esc(h.get('channel', ''))}</code></td>"
            f"<td>{_esc(h.get('query', ''))}</td>"
            f"<td>{int(h.get('hits_count', 0))}</td></tr>"
        )
    hop_table_body = "\n".join(hop_rows_html) if hop_rows_html else '<tr><td colspan="6" class="muted">No retrieval hops recorded.</td></tr>'

    gate_status_badge = (
        '<span class="pill pill-warn">Coverage Override (Gaps Disclosed)</span>'
        if override_used
        else ('<span class="pill pill-ok">Gate Verified</span>' if "verified" in stage or "passed" in stage else f'<span class="pill">{_esc(stage or "in-progress")}</span>')
    )

    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="{_esc(default_theme)}">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{_esc(topic)} — Deep Intel Curator Visual Report</title>
<style>
  :root {{
    --bg: #F8FAFC;
    --surface: #FFFFFF;
    --surface-2: #F1F5F9;
    --text: #0F172A;
    --muted: #475569;
    --border: #E2E8F0;
    --accent: #2563EB;
    --accent-soft: #EFF6FF;
    --ok: #10B981;
    --warn: #F59E0B;
    --danger: #EF4444;
    --shadow: 0 1px 3px rgba(15,23,42,0.06), 0 4px 14px rgba(15,23,42,0.04);
  }}
  [data-theme="dark"] {{
    --bg: #0B1120;
    --surface: #111827;
    --surface-2: #1E293B;
    --text: #F1F5F9;
    --muted: #94A3B8;
    --border: #263348;
    --accent: #60A5FA;
    --accent-soft: rgba(59,130,246,0.16);
    --shadow: 0 2px 12px rgba(0,0,0,0.35);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    line-height: 1.72;
  }}
  .layout {{
    display: grid;
    grid-template-columns: 260px minmax(0, 1fr);
    max-width: 1440px;
    margin: 0 auto;
    min-height: 100vh;
  }}
  .sidebar {{
    position: sticky;
    top: 0;
    height: 100vh;
    overflow-y: auto;
    padding: 24px 18px;
    border-right: 1px solid var(--border);
    background: var(--surface);
  }}
  .brand {{
    font-weight: 800;
    font-size: 14px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--accent);
    margin-bottom: 16px;
  }}
  .toc-link, .toc-sub {{
    display: block;
    color: var(--muted);
    text-decoration: none;
    font-size: 13px;
    padding: 5px 8px;
    border-radius: 6px;
    margin-bottom: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .toc-sub {{ padding-left: 20px; font-size: 12px; }}
  .toc-link:hover, .toc-sub:hover {{ background: var(--surface-2); color: var(--text); }}
  .main {{ padding: 28px 40px 64px; max-width: 1120px; }}
  .masthead {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 28px 32px;
    box-shadow: var(--shadow);
    margin-bottom: 24px;
  }}
  .masthead-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 12px;
  }}
  .masthead h1 {{ margin: 0 0 10px; font-size: 28px; line-height: 1.3; }}
  .meta-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 13px; color: var(--muted); }}
  .controls {{ display: flex; gap: 8px; }}
  .btn {{
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    padding: 6px 12px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}
  .btn:hover {{ border-color: var(--accent); }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 14px;
    margin-bottom: 24px;
  }}
  .kpi-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    box-shadow: var(--shadow);
  }}
  .kpi-label {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
  .kpi-val {{ font-size: 26px; font-weight: 800; margin-top: 4px; color: var(--text); }}
  .kpi-sub {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
  .panel {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 24px 28px;
    margin-bottom: 24px;
    box-shadow: var(--shadow);
  }}
  .panel h2 {{ margin-top: 0; font-size: 20px; border-bottom: 1px solid var(--border); padding-bottom: 10px; }}
  .charts-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 18px;
    margin-bottom: 18px;
  }}
  .chart-box {{
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
    background: var(--bg);
  }}
  .chart-box h3 {{ margin: 0 0 10px; font-size: 14px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; }}
  .chart-svg {{ width: 100%; height: auto; display: block; }}
  .svg-label {{ fill: var(--text); font-size: 11px; font-weight: 500; }}
  .svg-axis {{ fill: var(--muted); font-size: 10.5px; }}
  .svg-bar-val {{ fill: #FFFFFF; font-size: 12px; font-weight: 700; }}
  .svg-score {{ fill: var(--text); font-size: 11px; font-weight: 700; }}
  .svg-donut-num {{ fill: var(--text); font-size: 22px; font-weight: 800; }}
  .pill {{
    display: inline-block;
    padding: 2px 9px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    background: var(--surface-2);
    color: var(--muted);
    border: 1px solid var(--border);
  }}
  .pill-mode {{ background: var(--accent-soft); color: var(--accent); border-color: transparent; text-transform: uppercase; }}
  .pill-ok {{ background: rgba(16,185,129,0.14); color: #059669; border-color: transparent; }}
  .pill-warn {{ background: rgba(245,158,11,0.16); color: #D97706; border-color: transparent; }}
  .pill-danger {{ background: rgba(239,68,68,0.16); color: #DC2626; border-color: transparent; }}
  .pill-muted {{ opacity: 0.75; }}
  .cite-pill {{
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    padding: 0 5px;
    border-radius: 5px;
    text-decoration: none;
    margin: 0 1px;
    background: var(--accent-soft);
    color: var(--accent);
  }}
  .cite-s {{ background: rgba(16,185,129,0.16); color: #059669; }}
  .cite-missing {{ background: rgba(239,68,68,0.15); color: #DC2626; }}
  .badge-warn {{ background: rgba(245,158,11,0.2); color: #B45309; padding: 1px 6px; border-radius: 4px; font-size: 11px; font-weight: 700; }}
  .badge-infer {{ background: rgba(99,102,241,0.18); color: #4F46E5; padding: 1px 6px; border-radius: 4px; font-size: 11px; font-weight: 700; }}
  .report-prose h1 {{ font-size: 24px; }}
  .report-prose h2 {{ font-size: 19px; margin-top: 28px; }}
  .report-prose h3 {{ font-size: 16px; margin-top: 20px; }}
  .report-prose a {{ color: var(--accent); }}
  .report-prose blockquote {{
    margin: 12px 0;
    padding: 10px 16px;
    border-left: 3px solid var(--accent);
    background: var(--surface-2);
    border-radius: 0 8px 8px 0;
  }}
  .report-prose pre {{
    background: var(--surface-2);
    padding: 14px;
    border-radius: 8px;
    overflow-x: auto;
    font-size: 12.5px;
  }}
  .table-wrap {{ overflow-x: auto; margin: 14px 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ border: 1px solid var(--border); padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: var(--surface-2); font-weight: 700; }}
  .filter-bar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 16px; }}
  .filter-btn {{
    padding: 5px 12px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}
  .filter-btn.active {{ background: var(--accent); color: #FFF; border-color: var(--accent); }}
  .search-input {{
    margin-left: auto;
    padding: 6px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--bg);
    color: var(--text);
    font-size: 13px;
    min-width: 220px;
  }}
  .ev-card {{
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    margin-bottom: 12px;
    background: var(--bg);
  }}
  .ev-head {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }}
  .ev-badges {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .grade-badge {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 26px;
    height: 24px;
    padding: 0 7px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 800;
    color: #FFF;
  }}
  .grade-s {{ background: #10B981; }}
  .grade-a {{ background: #2563EB; }}
  .grade-b {{ background: #6366F1; }}
  .grade-drop {{ background: #94A3B8; }}
  .ev-id {{ font-weight: 800; font-size: 13px; }}
  .ev-score {{ font-weight: 700; font-size: 13px; color: var(--accent); }}
  .ev-date {{ font-size: 12px; color: var(--muted); }}
  .ev-title {{ margin: 8px 0 4px; font-size: 15px; }}
  .ev-title a {{ color: var(--text); text-decoration: none; }}
  .ev-title a:hover {{ color: var(--accent); text-decoration: underline; }}
  .ev-breakdown {{ font-size: 12px; color: var(--muted); margin-bottom: 8px; }}
  .ev-facts {{ margin: 6px 0; padding-left: 20px; font-size: 13.5px; }}
  .ev-lim {{ font-size: 12.5px; color: var(--muted); margin-top: 6px; }}
  .muted {{ color: var(--muted); }}
  footer {{ text-align: center; font-size: 12px; color: var(--muted); padding: 20px 0; }}
  @media (max-width: 960px) {{
    .layout {{ grid-template-columns: 1fr; }}
    .sidebar {{ position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border); }}
    .main {{ padding: 18px; }}
  }}
  @media print {{
    .sidebar, .controls, .filter-bar {{ display: none !important; }}
    .layout {{ display: block; }}
    .main {{ padding: 0; max-width: none; }}
    .panel, .masthead, .kpi-card, .ev-card {{ box-shadow: none; break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="layout">
  <aside class="sidebar">
    <div class="brand">Deep Intel Curator</div>
    <nav>{"".join(toc_links)}</nav>
  </aside>
  <main class="main">
    <header class="masthead">
      <div class="masthead-top">
        <div class="meta-row">
          <span class="pill pill-mode">{_esc(mode)}</span>
          {gate_status_badge}
          <span>Temporal Anchor: <strong>{_esc(anchor_date or 'N/A')}</strong></span>
        </div>
        <div class="controls">
          <button class="btn" onclick="toggleTheme()">Theme / 切换明暗</button>
          <button class="btn" onclick="window.print()">Print / 导出 PDF</button>
        </div>
      </div>
      <h1>{_esc(topic)}</h1>
      <div class="meta-row">
        <span>Run ID: <code>{_esc(manifest.get('run_id', run_dir.name))}</code></span>
        <span>·</span>
        <span>Languages: <code>{_esc(', '.join(manifest.get('languages') or ['zh', 'en']))}</code></span>
        <span>·</span>
        <span>Retrieval Hops: <strong>{len(hops)}</strong></span>
      </div>
    </header>

    <section id="dashboard" class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Independent Families / 独立信源</div>
        <div class="kpi-val">{len(families)}</div>
        <div class="kpi-sub">from {len(raw_items)} raw items</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">S / A Tier Evidence / 核心高分</div>
        <div class="kpi-val">{len(sa_cards)}</div>
        <div class="kpi-sub">S: {grade_counts['S']} · A: {grade_counts['A']} · B: {grade_counts['B']}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Primary Ratio / 一手源占比</div>
        <div class="kpi-val">{primary_pct:.0f}%</div>
        <div class="kpi-sub">{primary_cnt} / {len(valid_cards)} valid cards</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Fulltext Verified / 全文精读率</div>
        <div class="kpi-val">{ft_pct:.0f}%</div>
        <div class="kpi-sub">{ft_cnt} / {len(sa_cards)} S/A cards</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Counterevidence / 反面质疑</div>
        <div class="kpi-val">{counter_cnt}</div>
        <div class="kpi-sub">anti-bias coverage</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Avg S/A Score / 高分均分</div>
        <div class="kpi-val">{avg_sa:.1f}</div>
        <div class="kpi-sub">out of 100 pts</div>
      </div>
    </section>

    <section class="panel">
      <h2>Visual Analytics Dashboard / 信息搜罗与质量可视化</h2>
      <div class="charts-grid">
        <div class="chart-box">
          <h3>Screening &amp; Denoising Funnel / 筛选降噪漏斗</h3>
          {funnel_svg}
        </div>
        <div class="chart-box">
          <h3>5-Perspective Coverage Radar / 五维正交覆盖</h3>
          {radar_svg}
        </div>
      </div>
      <div class="chart-box" style="margin-bottom: 18px;">
        <h3>Top Evidence Two-Stage Score Breakdown / 高分信源双段分拆解 (Rule + Semantic)</h3>
        {bars_svg}
      </div>
      <div class="charts-grid">
        <div class="chart-box">
          <h3>Source Role Distribution / 信源角色分布</h3>
          {role_svg}
        </div>
        <div class="chart-box">
          <h3>Evidence Grade Distribution / 评级分布</h3>
          {grade_svg}
        </div>
      </div>
    </section>

    <section id="report-body" class="panel report-prose">
      <h2>Synthesis Report / 深度整合报告</h2>
      {report_html}
    </section>

    <section id="evidence-explorer" class="panel">
      <h2>Interactive Evidence Ledger / 可筛选信源台账 ({len(cards)})</h2>
      <div class="filter-bar">
        <button class="filter-btn active" onclick="filterCards('ALL', this)">All ({len(cards)})</button>
        <button class="filter-btn" onclick="filterCards('S', this)">S ({grade_counts['S']})</button>
        <button class="filter-btn" onclick="filterCards('A', this)">A ({grade_counts['A']})</button>
        <button class="filter-btn" onclick="filterCards('B', this)">B ({grade_counts['B']})</button>
        <button class="filter-btn" onclick="filterCards('DROP', this)">DROP ({grade_counts['DROP']})</button>
        <input type="search" id="ev-search" class="search-input" placeholder="Filter by domain, title, fact..." oninput="applySearch()"/>
      </div>
      <div id="ev-list">
        {"".join(ev_cards_html) or '<p class="muted">No evidence cards recorded.</p>'}
      </div>
    </section>

    <section id="drop-audit" class="panel">
      <h2>Noise &amp; Drop Transparency Audit / 淘汰降噪审计 ({len(dropped) + len(dropped_llm)})</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Stage / 阶段</th><th>Domain / 域名</th><th>Title / 标题</th><th>Reason / 淘汰原因</th></tr></thead>
          <tbody>{drop_table_body}</tbody>
        </table>
      </div>
    </section>

    <section id="hop-timeline" class="panel">
      <h2>Retrieval Traceability Timeline / 检索跳数轨迹 ({len(hops)})</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Hop</th><th>Type</th><th>Perspective</th><th>Channel</th><th>Query</th><th>Hits</th></tr></thead>
          <tbody>{hop_table_body}</tbody>
        </table>
      </div>
    </section>

    <footer>Generated locally by <strong>deep-intel-curator</strong> · Standalone Zero-CDN Visual Intelligence Report</footer>
  </main>
</div>
<script>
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
  function filterCards(grade, btn) {{
    activeGrade = grade;
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    applySearch();
  }}
  function applySearch() {{
    const q = (document.getElementById('ev-search').value || '').trim().toLowerCase();
    document.querySelectorAll('.ev-card').forEach(card => {{
      const gOk = (activeGrade === 'ALL') || (card.dataset.grade === activeGrade);
      const qOk = !q || (card.dataset.search || '').includes(q);
      card.style.display = (gOk && qOk) ? '' : 'none';
    }});
  }}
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
