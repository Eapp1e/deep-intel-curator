#!/usr/bin/env python3
"""Minimalist Editorial Standalone Visual HTML Report Generator (Zero-CDN, Bilingual ZH/EN).

Renders a verified deep-intel-curator run into a single-file offline `report_visual.html`:
- Viewport-adaptive fluid typography + 1-click Page Size switcher (Standard / Wide / Full)
- Full Chinese / English switching (`EN` / `中`): switches UI, charts, KPIs, filters, popovers,
  and full report body + TOC + Insights when companion `report_en.md` / `report_zh.md` exists
- Focused Report view (`正文 / Report`) with Left/Right switchable TOC and whisper-quiet
  vertical & horizontal dividers (drag to resize, click to collapse/expand)
- Report-Content Visual Analytics (`洞察 / Insights`), Unified Sources (`信源 / Sources`),
  and Governance Audit (`审计 / Audit`)
- Single-dot 5-theme picker (`paper|swiss|nordic|sepia|mono`), Light/Dark/System mode,
  embedded SVG brand favicon, offline CSV & AI Handoff export, and strict XSS neutralization.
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
    run_state_dir,
    write_run_readme,
)
from ledger import build_ai_handoff
from scorer import infer_source_archetype

ensure_utf8_stdio()

STYLE_PRESETS = ("paper", "swiss", "nordic", "sepia", "mono")
DEFAULT_BRAND_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Deep Intel Curator">'
    '<rect x="2" y="2" width="60" height="60" rx="15" fill="#15181F" stroke="#2D3340" stroke-width="1.5"/>'
    '<path d="M15 25 A19 19 0 0 1 49 25" fill="none" stroke="#F6F4EF" stroke-width="4.6" stroke-linecap="round"/>'
    '<path d="M19.5 31.5 L32 50 L44.5 31.5" fill="none" stroke="#F6F4EF" stroke-width="4.6" stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle cx="32" cy="29.5" r="6.2" fill="#E05536"/></svg>'
)
APPENDIX_HEADING_RE = re.compile(
    r"^(?:信息源评分排行榜与筛选透明表|信源评分(?:排行榜)?与筛选透明表|信息源透明表|参考信源索引|"
    r"完整引用索引|参考资料与引用索引|淘汰与降噪统计|被淘汰低分信源汇总|"
    r"source\s+scoring(?:\s*[&and]+\s*transparency)?|bibliography|references(?:\s+index)?|dropped\s+sources?)(?:\s*[（(].*[）)])?$",
    re.I,
)
PROCESS_HEADING_RE = re.compile(
    r"(?:分歧[、,，]?争议与反面证据|反面证据|counterevidence|信息盲区|公开盲区|抓取边界|"
    r"blind\s*spots?|gaps?\s*(?:&|and)\s*limitations?|红蓝对抗审校|disputes?\s*(?:&|and)\s*counter)",
    re.I,
)
PERSP_BI = {
    "primary_official": ("一手官方", "Primary Official"),
    "domain_analysis": ("垂直深度", "Domain Analysis"),
    "community_feedback": ("社区体感", "Community"),
    "data_benchmarks": ("量化数据", "Benchmarks"),
    "counterevidence": ("反面质疑", "Counterevidence"),
}
ARCH_BI = {
    "primary_authoritative": ("一手权威", "Primary Auth"),
    "structured_data_artifacts": ("数据 / 制品", "Data / Artifacts"),
    "deep_editorial": ("深度专栏", "Deep Editorial"),
    "community_practitioner": ("讨论社区", "Community"),
}
ROLE_BI = {
    "primary": ("一手", "Primary"),
    "secondary": ("分析", "Analysis"),
    "community": ("社区", "Community"),
    "counterevidence": ("反证", "Counter"),
}
CONCEPT_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "have", "has", "not", "but",
    "can", "into", "over", "more", "than", "their", "they", "which", "when", "will", "also", "been", "only",
    "new", "use", "using", "based", "high", "low", "model", "models", "data", "system", "systems", "work",
    "paper", "report", "study", "analysis", "true", "false", "none", "null", "http", "https", "www", "com",
    "org", "github", "arxiv", "tldr", "tl", "dr", "2024", "2025", "2026", "2027", "vs", "via", "per", "all",
})


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _bi(zh: str, en: str) -> str:
    return f'<span class="i18n-zh">{_esc(zh)}</span><span class="i18n-en">{_esc(en)}</span>'


def _bi_svg(zh: str, en: str) -> str:
    return f'<tspan class="i18n-zh">{_esc(zh)}</tspan><tspan class="i18n-en">{_esc(en)}</tspan>'


def _safe_url(url: str) -> str:
    cleaned = str(url or "").strip()
    return _esc(cleaned) if cleaned.lower().startswith(("http://", "https://")) else "#"


def _safe_json_for_script(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _load_asset(name: str, fallback: str = "") -> str:
    p = SKILL_ROOT / "assets" / name
    try:
        return p.read_text(encoding="utf-8") if p.exists() else fallback
    except OSError:
        return fallback


def _load_brand_icon_svg() -> str:
    raw = _load_asset("icon.svg", "").strip()
    return raw if (raw.startswith("<svg") and raw.endswith("</svg>")) else DEFAULT_BRAND_ICON_SVG


def _favicon_data_uri(svg_markup: str) -> str:
    return "data:image/svg+xml," + quote(re.sub(r"\s+", " ", svg_markup).strip(), safe=":/;=?@!$&'()*+,")


def _detect_md_lang(md_text: str) -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", md_text))
    latin = len(re.findall(r"[A-Za-z]{2,}", md_text))
    return "zh" if cjk >= max(20, latin * 0.15) else ("en" if latin >= 30 else "zh")


def _estimate_reading_minutes(md_text: str) -> int:
    clean = re.sub(r"[#*`>|_\-\[\]]", " ", re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md_text))
    return max(1, int(math.ceil(len(re.findall(r"[\u4e00-\u9fff]", clean)) / 420.0 + len(re.findall(r"[A-Za-z0-9]+", clean)) / 230.0)))


def _extract_h1(md_text: str) -> str:
    for ln in md_text.splitlines():
        if m := re.match(r"^#\s+(.*)$", ln.strip()):
            return m.group(1).strip()
    return ""


def split_report_sections(md_text: str) -> tuple[str, str, str]:
    """Split Markdown report into (core_report_md, process_review_md, appendix_md) per H2."""
    buckets: dict[str, list[str]] = {"main": [], "process": [], "appendix": []}
    in_code, target = False, "main"
    for line in md_text.splitlines():
        st = line.strip()
        if st.startswith("```"):
            in_code = not in_code
            buckets[target].append(line)
            continue
        if not in_code and (hm := re.match(r"^##\s+(.*)$", st)):
            hc = re.sub(r"[`*_]", "", hm.group(1)).strip()
            target = "appendix" if APPENDIX_HEADING_RE.match(hc) else ("process" if PROCESS_HEADING_RE.search(hc) else "main")
        buckets[target].append(line)
    for arr in buckets.values():
        while arr and (not arr[-1].strip() or re.fullmatch(r"-{3,}|\*{3,}", arr[-1].strip())):
            arr.pop()
    return "\n".join(buckets["main"]).strip(), "\n".join(buckets["process"]).strip(), "\n".join(buckets["appendix"]).strip()


# ---------------------------------------------------------------------------
# Minimalist Editorial Markdown -> HTML Renderer
# ---------------------------------------------------------------------------

def _render_inline_md(text: str, cards_by_id: dict[str, dict[str, Any]]) -> str:
    escaped = _esc(text)
    code_slots: list[str] = []

    def _stash(m: re.Match[str]) -> str:
        code_slots.append(f"<code>{m.group(1)}</code>")
        return f"\x00CODE{len(code_slots) - 1}\x00"

    escaped = re.sub(r"`([^`]+)`", _stash, escaped)
    escaped = re.sub(
        r"\[([^\]]+)\]\(((?:[^()\s]+|\([^()\s]*\))+)\)",
        lambda m: f'<a href="{_safe_url(html.unescape(m.group(2)))}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
        escaped,
    )
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    escaped = escaped.replace("[单源待核]", f'<span class="mark-warn">{_bi("单源待核", "Single-Source")}</span>')
    escaped = escaped.replace("[Single-Source]", f'<span class="mark-warn">{_bi("单源待核", "Single-Source")}</span>')
    escaped = escaped.replace("【推论】", f'<span class="mark-note">{_bi("推论", "Inference")}</span>')
    escaped = escaped.replace("[Inference]", f'<span class="mark-note">{_bi("推论", "Inference")}</span>')

    def _cite(eid: str) -> str:
        if eid not in cards_by_id:
            return f'<span class="cite-ref cite-missing">[{_esc(eid)}]</span>'
        return f'<a href="#card-{_esc(eid)}" class="cite-ref" data-cite="{_esc(eid)}" onclick="jumpToCard(\'{_esc(eid)}\'); return false;">[{_esc(eid)}]</a>'

    escaped = re.sub(r"\[(E\d+(?:\s*,\s*E\d+)*)\]", lambda m: "".join(_cite(e) for e in re.findall(r"E\d+", m.group(1))), escaped)
    for idx, snippet in enumerate(code_slots):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", snippet)
    return escaped


def markdown_to_html(md_text: str, cards_by_id: dict[str, dict[str, Any]], *, anchor_prefix: str = "sec") -> tuple[str, list[tuple[int, str, str]]]:
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    in_code = in_ul = in_ol = in_tldr = False
    code_buf: list[str] = []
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

    def _close_tldr() -> None:
        nonlocal in_tldr
        if in_tldr:
            out.append("</div>")
            in_tldr = False

    def _split_row(s: str) -> list[str]:
        inner = s.strip().removeprefix("|")
        if inner.endswith("|") and not inner.endswith(r"\|"):
            inner = inner[:-1]
        return [c.replace(r"\|", "|").strip() for c in re.split(r"(?<!\\)\|", inner)]

    def _flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = [_split_row(ln) for ln in table_buf]
        if len(rows) >= 2 and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in rows[1]):
            ths = "".join(f"<th>{_render_inline_md(c, cards_by_id)}</th>" for c in rows[0])
            trs = "".join("<tr>" + "".join(f"<td>{_render_inline_md(c, cards_by_id)}</td>" for c in r) + "</tr>" for r in rows[2:])
            out.append(f'<div class="table-wrap"><table class="prose-table"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table></div>')
        else:
            out.extend(f"<p>{_render_inline_md(ln, cards_by_id)}</p>" for ln in table_buf)
        table_buf = []

    for line in md_text.splitlines():
        st = line.strip()
        if st.startswith("```"):
            _close_lists(); _flush_table()
            if not in_code:
                in_code, code_buf = True, []
            else:
                out.append(f"<pre><code>{_esc(chr(10).join(code_buf))}</code></pre>")
                in_code = False
            continue
        if in_code:
            code_buf.append(line)
            continue
        if st.startswith("|") and "|" in st[1:]:
            _close_lists(); table_buf.append(line); continue
        _flush_table()
        if not st:
            _close_lists(); continue
        if re.fullmatch(r"-{3,}|\*{3,}", st):
            _close_lists(); _close_tldr(); out.append("<hr/>"); continue
        if hm := re.match(r"^(#{1,4})\s+(.*)$", st):
            _close_lists()
            lvl, raw_h = len(hm.group(1)), hm.group(2).strip()
            if lvl == 1:
                continue
            if lvl == 2:
                _close_tldr()
            sec_counter += 1
            anchor = f"{anchor_prefix}-{sec_counter}"
            if lvl in (2, 3):
                toc.append((lvl, anchor, raw_h))
            if lvl == 2 and re.search(r"(?:TL;DR|核心结论|速览|Executive Summary)", raw_h, re.I):
                out.append(f'<div class="summary-block"><h2 id="{anchor}">{_render_inline_md(raw_h, cards_by_id)}</h2>')
                in_tldr = True
            else:
                out.append(f'<h{lvl} id="{anchor}">{_render_inline_md(raw_h, cards_by_id)}</h{lvl}>')
            continue
        if st.startswith("> "):
            _close_lists(); out.append(f"<blockquote>{_render_inline_md(st[2:], cards_by_id)}</blockquote>"); continue
        if um := re.match(r"^[-*+]\s+(.*)$", st):
            if in_ol:
                out.append("</ol>"); in_ol = False
            if not in_ul:
                out.append("<ul>"); in_ul = True
            out.append(f"<li>{_render_inline_md(um.group(1), cards_by_id)}</li>"); continue
        if om := re.match(r"^\d+\.\s+(.*)$", st):
            if in_ul:
                out.append("</ul>"); in_ul = False
            if not in_ol:
                out.append("<ol>"); in_ol = True
            out.append(f"<li>{_render_inline_md(om.group(1), cards_by_id)}</li>"); continue
        _close_lists()
        if sec_counter == 0 and st.startswith("*") and st.endswith("*") and "|" in st:
            continue
        out.append(f"<p>{_render_inline_md(st, cards_by_id)}</p>")

    _close_lists(); _flush_table(); _close_tldr()
    if in_code:
        out.append(f"<pre><code>{_esc(chr(10).join(code_buf))}</code></pre>")
    return "\n".join(out), toc


# ---------------------------------------------------------------------------
# Report-Content Visual Analytics (`洞察 / Insights`) & Source SVGs (`信源` / `审计`)
# ---------------------------------------------------------------------------

def _extract_tldr_cards(main_md: str, cards_by_id: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    items, in_tldr = [], False
    for ln in main_md.splitlines():
        st = ln.strip()
        if hm := re.match(r"^##\s+(.*)$", st):
            if in_tldr:
                break
            in_tldr = bool(re.search(r"(?:TL;DR|核心结论|速览|Executive Summary)", hm.group(1), re.I))
            continue
        if not in_tldr or not (bm := re.match(r"^(?:[-*+]|\d+\.)\s+(.*)$", st)):
            continue
        raw = bm.group(1).strip()
        if mt := re.match(r"^\*\*([^*]+)\*\*\s*[：:]\s*(.*)$", raw):
            head, body = mt.group(1).strip(), mt.group(2).strip()
        else:
            head, body = f"Takeaway {len(items) + 1}", raw
        conf = ""
        if mc := re.search(r"[（(](高置信|中置信|低置信|High(?:\s+Confidence)?|Medium(?:\s+Confidence)?|Low(?:\s+Confidence)?)[）)]", head, re.I):
            conf, head = mc.group(1), head.replace(mc.group(0), "").strip(" —-")
        items.append({"index": f"{len(items) + 1:02d}", "title": head, "confidence": conf, "body_html": _render_inline_md(body, cards_by_id)})
        if len(items) >= 6:
            break
    return items


def _extract_quant_highlights(main_md: str, toc_items: list[tuple[int, str, str]]) -> list[dict[str, str]]:
    metric_re = re.compile(
        r"\*\*((?:\+?[\d,]+(?:\.\d+)?\s*(?:%|×|x|FPS|倍|个|篇|分|次|\+|万|亿|k\+?|M\+?)(?:\s*(?:→|->|至|/)\s*[\d,]+(?:\.\d+)?\s*(?:%|×|x|FPS)?)?)"
        r"|(?:\d[\d,]*(?:\.\d+)?\s*(?:%|×|x)\s*(?:→|->)\s*\d[\d,]*(?:\.\d+)?\s*(?:%|×|x)?)|(?:1024-GPU|8×B200|\$\d+(?:/\$\d+)*))\*\*",
        re.I,
    )
    anchor_by_h = {h: a for _, a, h in toc_items}
    cur_anchor = toc_items[0][1] if toc_items else ""
    seen, out = set(), []
    for ln in main_md.splitlines():
        st = ln.strip()
        if hm := re.match(r"^#{2,3}\s+(.*)$", st):
            cur_anchor = anchor_by_h.get(hm.group(1).strip(), cur_anchor); continue
        if not st or st.startswith("---"):
            continue
        for m in metric_re.finditer(st):
            val = re.sub(r"\s+", " ", m.group(1)).strip()
            norm = val.lower().replace(" ", "")
            if norm in seen or len(val) > 22:
                continue
            clauses = [c.strip() for c in re.split(r"[。；;|]+", st) if c.strip()]
            ctx = re.sub(r"\s+", " ", re.sub(r"\[E\d+(?:,\s*E\d+)*\]", "", re.sub(r"[|*`#]", "", next((c for c in clauses if val in c), st)))).strip(" ，。,.;；:：-")
            if len(ctx) > 72:
                pos = ctx.find(val)
                ctx = ("…" + re.sub(r"^[A-Za-z0-9_-]{1,12}\s+", "", ctx[max(0, pos - 24): min(len(ctx), pos + len(val) + 38)]).strip(" ，。,.;；:：-")) if pos > 30 else (ctx[:70].rstrip(" ，。,.;；:：-") + "…")
            if len(ctx) < 8:
                continue
            seen.add(norm)
            cites = re.findall(r"\[(E\d+)\]", st[max(0, m.start() - 10): min(len(st), m.end() + 90)])
            out.append({"value": val, "context": ctx[:68], "cite": cites[0] if cites else "", "anchor": cur_anchor})
            if len(out) >= 8:
                return out
    return out


def _analyze_report_sections(main_md: str, toc_items: list[tuple[int, str, str]]) -> list[dict[str, Any]]:
    anchor_map = {h: a for _, a, h in toc_items}
    has_h3 = any(t[0] == 3 for t in toc_items)
    sections, cur, in_tbl = [], None, False
    for ln in main_md.splitlines():
        st = ln.strip()
        if hm := re.match(r"^(#{2,3})\s+(.*)$", st):
            lvl, title = len(hm.group(1)), hm.group(2).strip()
            if lvl == 3 or not has_h3 or re.search(r"(?:TL;DR|核心结论|速览|Executive Summary)", title, re.I):
                cur = {"title": re.sub(r"^\d+\.\s*", "", title), "anchor": anchor_map.get(title, ""), "chars": 0, "cites": set(), "tables": 0}
                sections.append(cur); in_tbl = False
            continue
        if cur is None:
            continue
        if st.startswith("|") and "|" in st[1:]:
            if not in_tbl:
                cur["tables"] += 1; in_tbl = True
        else:
            in_tbl = False
        cur["chars"] += len(re.sub(r"\s+", "", st))
        cur["cites"].update(re.findall(r"\[(E\d+)\]", st))
    return [{"title": s["title"], "anchor": s["anchor"], "chars": s["chars"], "cite_count": len(s["cites"]), "tables": s["tables"]} for s in sections if s["chars"] > 40][:10]


def _extract_top_concepts(main_md: str) -> list[tuple[str, int]]:
    cleaned = re.sub(r"\[E\d+(?:,\s*E\d+)*\]", " ", re.sub(r"https?://\S+", " ", main_md))
    counts: Counter[str] = Counter()
    for m in re.findall(r"`([A-Za-z][A-Za-z0-9_./-]{1,28})`", cleaned):
        short = m.strip("`.,/").split("/")[-1]
        if short.lower() not in CONCEPT_STOPWORDS and len(short) >= 2:
            counts[short] += 3
    for m in re.findall(r"\b(?:[A-Z][A-Za-z0-9-]{1,18}|[a-z]+[A-Z][A-Za-z0-9-]{1,16})\b", cleaned):
        if m.lower() not in CONCEPT_STOPWORDS and len(m) >= 2:
            counts[m] += 1
    merged: dict[str, tuple[str, int]] = {}
    for term, cnt in counts.most_common(60):
        k = term.lower()
        merged[k] = (merged[k][0], merged[k][1] + cnt) if k in merged else (term, cnt)
    return sorted(merged.values(), key=lambda x: (-x[1], x[0]))[:10]


def _extract_report_tables(main_md: str, cards_by_id: dict[str, dict[str, Any]], toc_items: list[tuple[int, str, str]], prefix: str) -> list[dict[str, str]]:
    anchor_map = {h: a for _, a, h in toc_items}
    tables, cur_h, cur_a, buf = [], "Comparison Table", "", []

    def _flush() -> None:
        nonlocal buf
        if len(buf) >= 3:
            t_html, _ = markdown_to_html("\n".join(buf), cards_by_id, anchor_prefix=prefix)
            if "<table" in t_html:
                tables.append({"title": cur_h, "anchor": cur_a, "html": t_html})
        buf = []

    for ln in main_md.splitlines():
        st = ln.strip()
        if hm := re.match(r"^#{2,4}\s+(.*)$", st):
            _flush(); cur_h = hm.group(1).strip(); cur_a = anchor_map.get(cur_h, cur_a); continue
        if st.startswith("|") and "|" in st[1:]:
            buf.append(ln)
        else:
            _flush()
    _flush()
    return tables


def _svg_section_depth(sections: list[dict[str, Any]]) -> str:
    if not sections:
        return f'<p class="muted">{_bi("暂无可解析的报告章节结构。", "No report sections parsed yet.")}</p>'
    max_c = max(s["chars"] for s in sections) or 1
    w, row_h, bar_x, bar_w = 760, 34, 240, 390
    h = 26 + len(sections) * row_h + 10
    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Report Section Depth">',
        f'<text x="{bar_x}" y="14" class="svg-muted">{_bi_svg("章节内容深度（点击跳转正文对应章节）", "Section depth (click to jump)")}</text>',
        f'<text x="{w - 8}" y="14" text-anchor="end" class="svg-muted">{_bi_svg("字符 / 引用 / 表格", "Chars / Cites / Tables")}</text>',
    ]
    for idx, s in enumerate(sections):
        y, bw = 26 + idx * row_h, max(6.0, bar_w * (s["chars"] / max_c))
        lbl = s["title"][:26] + ("…" if len(s["title"]) > 26 else "")
        fill, op = ("var(--accent)", "0.88") if idx == 0 else ("var(--ink)", "0.62")
        m_zh = f"{s['chars']}字 · {s['cite_count']}引" + (f" · {s['tables']}表" if s["tables"] else "")
        m_en = f"{s['chars']}c · {s['cite_count']}ref" + (f" · {s['tables']}tbl" if s["tables"] else "")
        parts.append(
            f'<g class="svg-row" onclick="jumpToSection(\'{_esc(s["anchor"])}\')">'
            f'<text x="{bar_x - 14}" y="{y + 14}" text-anchor="end" class="svg-label">{_esc(lbl)}</text>'
            f'<rect x="{bar_x}" y="{y + 6}" width="{bar_w}" height="8" rx="2" fill="var(--surface)"/>'
            f'<rect x="{bar_x}" y="{y + 6}" width="{bw:.1f}" height="8" rx="2" fill="{fill}" opacity="{op}"/>'
            f'<text x="{w - 8}" y="{y + 14}" text-anchor="end" class="svg-muted">{_bi_svg(m_zh, m_en)}</text></g>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_top_concepts(concepts: list[tuple[str, int]]) -> str:
    if not concepts:
        return f'<p class="muted">{_bi("暂无提取到的高频核心实体。", "No key entities extracted yet.")}</p>'
    max_v = max(v for _, v in concepts) or 1
    w, row_h, bar_x, bar_w = 760, 28, 165, 505
    parts = [f'<svg viewBox="0 0 {w} {18 + len(concepts) * row_h + 6}" class="chart-svg chart-wide" role="img" aria-label="Report Key Concepts">']
    for idx, (term, cnt) in enumerate(concepts):
        y, bw = 12 + idx * row_h, max(6.0, bar_w * (cnt / max_v))
        fill, op = ("var(--accent)", "0.88") if idx < 3 else ("var(--ink)", "0.48")
        parts.append(
            f'<text x="{bar_x - 12}" y="{y + 12}" text-anchor="end" class="svg-label mono">{_esc(term)}</text>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bar_w}" height="6" rx="2" fill="var(--surface)"/>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bw:.1f}" height="6" rx="2" fill="{fill}" opacity="{op}"/>'
            f'<text x="{bar_x + bar_w + 14}" y="{y + 12}" class="svg-num">{cnt}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_screening_flow(stages: list[tuple[str, str, int]]) -> str:
    max_v = max((v for _, _, v in stages), default=1) or 1
    w, bar_x, bar_w = 760, 118, 534
    parts = [f'<svg viewBox="0 0 {w} 128" class="chart-svg chart-wide" role="img" aria-label="Screening Flow">']
    for idx, (zh, en, val) in enumerate(stages):
        y, bw = 10 + idx * 28, (max(4.0, bar_w * (val / max_v)) if val > 0 else 0.0)
        fill, op = ("var(--accent)", "0.92") if idx == len(stages) - 1 else ("var(--ink)", f"{0.22 + idx * 0.16:.2f}")
        parts.append(
            f'<text x="{bar_x - 14}" y="{y + 12}" text-anchor="end" class="svg-label">{_bi_svg(zh, en)}</text>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bar_w}" height="7" rx="2" fill="var(--surface)"/>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bw:.1f}" height="7" rx="2" fill="{fill}" opacity="{op}"/>'
            f'<text x="{bar_x + bar_w + 14}" y="{y + 12}" class="svg-num">{val}</text>'
            f'<text x="{w - 6}" y="{y + 12}" text-anchor="end" class="svg-muted">{round((val / max_v) * 100)}%</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_archetype_donut(rows: list[tuple[str, str, int]]) -> str:
    total = sum(v for _, _, v in rows)
    w, cx, cy, r = 420, 84, 88, 56
    circ = 2.0 * math.pi * r
    pal = [("var(--accent)", "0.95"), ("var(--ink)", "0.78"), ("var(--ink)", "0.46"), ("var(--ink)", "0.24")]
    parts = [f'<svg viewBox="0 0 {w} 176" class="chart-svg" role="img" aria-label="Source Archetype Breadth">', f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--surface)" stroke-width="18"/>']
    if total > 0:
        off = 0.0
        for idx, (_, _, val) in enumerate(rows):
            if val <= 0:
                continue
            seg = circ * (val / total)
            sc, op = pal[idx % len(pal)]
            ds = max(2.0, seg - 1.5)
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{sc}" stroke-opacity="{op}" stroke-width="18" stroke-dasharray="{ds:.2f} {circ - ds:.2f}" stroke-dashoffset="{-off:.2f}" transform="rotate(-90 {cx} {cy})"/>')
            off += seg
    parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" class="svg-donut-num">{total}</text><text x="{cx}" y="{cy + 16}" text-anchor="middle" class="svg-muted">{_bi_svg("有效信源", "Verified")}</text>')
    for idx, (zh, en, val) in enumerate(rows):
        y, (sc, op) = 38 + idx * 33, pal[idx % len(pal)]
        parts.append(
            f'<rect x="176" y="{y - 9}" width="10" height="10" rx="2" fill="{sc}" opacity="{op}"/>'
            f'<text x="194" y="{y}" class="svg-label">{_bi_svg(zh, en)}</text>'
            f'<text x="{w - 50}" y="{y}" text-anchor="end" class="svg-num">{val}</text>'
            f'<text x="{w - 8}" y="{y}" text-anchor="end" class="svg-muted">{round(val / total * 100) if total else 0}%</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_perspective_radar(rows: list[tuple[str, str, int]]) -> str:
    n, max_v = len(rows) or 5, max([v for _, _, v in rows] + [1])
    cx, cy, mr = 210, 118, 76
    _pt = lambda i, f: (cx + math.cos(-math.pi / 2 + i * 2 * math.pi / n) * mr * f, cy + math.sin(-math.pi / 2 + i * 2 * math.pi / n) * mr * f)
    parts = ['<svg viewBox="0 0 420 224" class="chart-svg" role="img" aria-label="Perspective Coverage">']
    for frac in (0.33, 0.66, 1.0):
        parts.append(f'<polygon points="{" ".join(f"{_pt(i, frac)[0]:.1f},{_pt(i, frac)[1]:.1f}" for i in range(n))}" fill="none" stroke="var(--line)" stroke-width="1"/>')
    for i in range(n):
        x2, y2 = _pt(i, 1.0)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="var(--line)" stroke-width="1"/>')
    if sum(v for _, _, v in rows) > 0:
        dpts = [_pt(i, max(0.08, v / max_v) if v > 0 else 0.04) for i, (_, _, v) in enumerate(rows)]
        parts.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in dpts)}" fill="var(--accent)" fill-opacity="0.16" stroke="var(--accent)" stroke-width="2"/>')
        parts.extend(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="var(--accent)"/>' for x, y in dpts)
    for i, (zh, en, val) in enumerate(rows):
        ang = -math.pi / 2 + i * 2 * math.pi / n
        lx, ly = cx + math.cos(ang) * (mr + 22), cy + math.sin(ang) * (mr + 20)
        anc = "start" if math.cos(ang) > 0.25 else ("end" if math.cos(ang) < -0.25 else "middle")
        parts.append(f'<text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="{anc}" class="svg-label">{_bi_svg(zh, en)} <tspan class="svg-num">({val})</tspan></text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_score_quadrant(cards: list[dict[str, Any]]) -> str:
    if not cards:
        return f'<p class="muted">{_bi("暂无评分分布数据。", "No score distribution data.")}</p>'
    w, h, pl, pr, pt, pb = 680, 320, 54, 28, 22, 42
    pw, ph = w - pl - pr, h - pt - pb
    _sx = lambda v: pl + (max(0.0, min(50.0, v)) / 50.0) * pw
    _sy = lambda v: pt + ph - (max(0.0, min(50.0, v)) / 50.0) * ph
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Rule vs Semantic Score Quadrant">', f'<rect x="{pl}" y="{pt}" width="{pw}" height="{ph}" fill="var(--surface)" fill-opacity="0.45" rx="3"/>']
    for tk in range(0, 51, 10):
        tx, ty = _sx(tk), _sy(tk)
        parts.append(f'<line x1="{tx:.1f}" y1="{pt}" x2="{tx:.1f}" y2="{pt + ph}" stroke="var(--line)" stroke-width="1"/><text x="{tx:.1f}" y="{pt + ph + 16}" text-anchor="middle" class="svg-muted">{tk}</text><line x1="{pl}" y1="{ty:.1f}" x2="{pl + pw}" y2="{ty:.1f}" stroke="var(--line)" stroke-width="1"/><text x="{pl - 10}" y="{ty + 4:.1f}" text-anchor="end" class="svg-muted">{tk}</text>')
    for th, lbl, col in ((70.0, "A (70)", "var(--muted)"), (85.0, "S (85)", "var(--accent)")):
        x1, x2 = max(0.0, th - 50.0), min(50.0, th)
        parts.append(f'<line x1="{_sx(x1):.1f}" y1="{_sy(th - x1):.1f}" x2="{_sx(x2):.1f}" y2="{_sy(th - x2):.1f}" stroke="{col}" stroke-dasharray="4 3" stroke-width="1.2" opacity="0.75"/><text x="{_sx(x1) + 6:.1f}" y="{_sy(th - x1) + 12:.1f}" class="svg-muted" fill="{col}">{lbl}</text>')
    parts.append(
        f'<text x="{pl + pw / 2:.1f}" y="{h - 6}" text-anchor="middle" class="svg-label">{_bi_svg("Python 规则初筛分 (0–50)", "Deterministic Rule Score (0–50)")}</text>'
        f'<text x="16" y="{pt + ph / 2:.1f}" text-anchor="middle" class="svg-label" transform="rotate(-90 16 {pt + ph / 2:.1f})">{_bi_svg("LLM 原文精读分 (0–50)", "LLM Semantic Score (0–50)")}</text>'
    )
    placed, offsets = [], [(8.0, 3.5), (8.0, -7.5), (-26.0, 3.5), (-26.0, -7.5), (8.0, 12.5), (-26.0, 12.5), (14.0, -14.0)]
    g_style = {"S": ("var(--accent)", 6.2, "0.95"), "A": ("var(--ink)", 5.0, "0.82"), "B": ("var(--muted)", 4.4, "0.70")}
    for c in sorted(cards, key=lambda x: (-float(x.get("total_score", 0)), str(x.get("evidence_id", "")))):
        eid = str(c.get("evidence_id", ""))
        cx, cy = _sx(float(c.get("rule_score", 0))), _sy(float(c.get("semantic_score", 0)))
        fill, rad, op = g_style.get(str(c.get("grade", "B")), ("var(--muted)", 3.8, "0.35"))
        lx, ly = cx + 8.0, cy + 3.5
        for dx, dy in offsets:
            kx, ky = min(pl + pw - 24.0, max(pl + 4.0, cx + dx)), min(pt + ph - 4.0, max(pt + 11.0, cy + dy))
            if all(abs(kx - px) > 24.0 or abs(ky - py) > 10.5 for px, py in placed):
                lx, ly = kx, ky; break
        placed.append((lx, ly))
        parts.append(f'<g class="svg-dot cite-ref" data-cite="{_esc(eid)}" onclick="jumpToCard(\'{_esc(eid)}\')"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{rad}" fill="{fill}" fill-opacity="{op}" stroke="var(--bg)" stroke-width="1.3"/><text x="{lx:.1f}" y="{ly:.1f}" class="svg-dot-lbl">{_esc(eid)}</text></g>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_timeline_bars(cards: list[dict[str, Any]]) -> str:
    valid = [c for c in cards if c.get("grade") != "DROP"]
    iso = [d[:10] for c in valid if re.match(r"^\d{4}-\d{2}-\d{2}", d := str(c.get("published_at") or "").strip())]
    if not iso:
        return f'<p class="muted">{_bi("暂无可解析的发布日期记录。", "No dated sources recorded.")}</p>'
    by_day = len({d[:7] for d in iso}) <= 2
    buckets = sorted((Counter(iso) if by_day else Counter(d[:7] for d in iso)).items())[-14:]
    max_v, w, h, pl, pr, pt, pb = max(v for _, v in buckets) or 1, 680, 190, 34, 18, 26, 46
    pw, ph = w - pl - pr, h - pt - pb
    slot, bw = pw / max(1, len(buckets)), min(34.0, max(10.0, (pw / max(1, len(buckets))) * 0.6))
    cap_zh = f"{'按日分布' if by_day else '按月分布'}（有效信源 {len(iso)}/{len(valid)} 含日期）"
    cap_en = f"{'Daily' if by_day else 'Monthly'} distribution ({len(iso)}/{len(valid)} verified sources dated)"
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Publication Timeline">', f'<text x="{pl}" y="14" class="svg-muted">{_bi_svg(cap_zh, cap_en)}</text>', f'<line x1="{pl}" y1="{pt + ph}" x2="{pl + pw}" y2="{pt + ph}" stroke="var(--line-strong)" stroke-width="1"/>']
    for idx, (lbl, val) in enumerate(buckets):
        bx, bh = pl + idx * slot + (slot - bw) / 2.0, max(4.0, ph * (val / max_v))
        by = pt + ph - bh
        fill, op = ("var(--accent)", "0.90") if idx == len(buckets) - 1 else ("var(--ink)", "0.52")
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{fill}" opacity="{op}"/><text x="{bx + bw / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" class="svg-num">{val}</text><text x="{bx + bw / 2:.1f}" y="{pt + ph + 16}" text-anchor="middle" class="svg-muted">{_esc(lbl[5:] if len(lbl) == 10 else lbl)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _html_heatmap_matrix(valid_cards: list[dict[str, Any]], card_arch: dict[str, str]) -> str:
    grid = Counter((str(c.get("perspective", "domain_analysis")), card_arch.get(str(c.get("evidence_id", "")), "deep_editorial")) for c in valid_cards)
    max_c = max(grid.values(), default=1) or 1
    heads = "".join(f'<th class="num">{_bi(*ARCH_BI[a])}</th>' for a in ARCHETYPES)
    rows = []
    for p in PERSPECTIVES:
        cells = []
        for a in ARCHETYPES:
            v = grid[(p, a)]
            if v == 0:
                cells.append('<td class="hm-cell hm-zero mono">—</td>')
            else:
                pct = int(round(0.10 + 0.34 * (v / max_c), 2) * 100)
                cells.append(f'<td class="hm-cell hm-hit mono" style="background:color-mix(in srgb,var(--accent) {pct}%,transparent)" onclick="filterByMatrix(\'{_esc(a)}\',\'{_esc(p)}\')" data-title-zh="点击筛选下方信源卡片" data-title-en="Click to filter sources below">{v}</td>')
        rows.append(f'<tr><td><strong>{_bi(*PERSP_BI[p])}</strong></td>{"".join(cells)}<td class="num mono"><strong>{sum(grid[(p, a)] for a in ARCHETYPES)}</strong></td></tr>')
    hm_corner = _bi("视角 \\ 生态", "Perspective \\ Archetype")
    return f'<div class="table-wrap"><table class="hm-table" aria-label="Perspective by Archetype Matrix"><thead><tr><th>{hm_corner}</th>{heads}<th class="num">{_bi("合计", "Total")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _html_family_leaderboard(valid_cards: list[dict[str, Any]], card_arch: dict[str, str]) -> str:
    if not valid_cards:
        return f'<p class="muted">{_bi("暂无独立信源家族统计。", "No independent source families yet.")}</p>'
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in valid_cards:
        grouped[str(c.get("source_family") or c.get("domain") or "unknown")].append(c)
    ranked = sorted(
        ((len(its), max(float(i.get("total_score", 0)) for i in its), sum(float(i.get("rule_score", 0)) for i in its) / len(its), sum(float(i.get("semantic_score", 0)) for i in its) / len(its), fam, card_arch.get(str(its[0].get("evidence_id", "")), "deep_editorial"), sorted({str(i.get("source_role", "")) for i in its if i.get("source_role")}), f"{sum(bool(i.get('fulltext_read')) for i in its)}/{len(its)}") for fam, its in grouped.items()),
        key=lambda r: (-r[1], -r[0], r[4]),
    )
    body = [
        f"<tr><td class='mono'><strong>{_esc(fam)}</strong></td><td>{_bi(*ARCH_BI.get(arch, (arch, arch)))}</td>"
        f"<td class='muted'>{' / '.join(_bi(*ROLE_BI.get(rk, (rk, rk))) for rk in rks)}</td>"
        f"<td class='num mono'>{cnt}</td><td class='num mono'>{ar:.1f}</td><td class='num mono'>{asem:.1f}</td>"
        f"<td class='num mono'><strong>{mt:.1f}</strong></td><td class='num mono'>{ft}</td></tr>"
        for cnt, mt, ar, asem, fam, arch, rks, ft in ranked[:15]
    ]
    return (
        f'<div class="table-wrap"><table aria-label="Source Family Leaderboard"><thead><tr>'
        f'<th>{_bi("独立信源家族", "Source Family")}</th><th>{_bi("生态", "Archetype")}</th><th>{_bi("角色", "Role")}</th>'
        f'<th class="num">{_bi("入选", "Count")}</th><th class="num">{_bi("均规则", "Avg Rule")}</th>'
        f'<th class="num">{_bi("均精读", "Avg Sem")}</th><th class="num">{_bi("最高分", "Max")}</th><th class="num">{_bi("全文", "Fulltext")}</th>'
        f'</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
    )


def _svg_top_scores(cards: list[dict[str, Any]]) -> str:
    top = sorted([c for c in cards if c.get("grade") != "DROP"], key=lambda x: (-float(x.get("total_score", 0)), x.get("evidence_id", "")))[:12]
    if not top:
        return f'<p class="muted">{_bi("暂无有效评分记录。", "No verified score records.")}</p>'
    w, row_h, bar_x, bar_max = 760, 27, 205, 468
    h = 38 + len(top) * row_h + 16
    x70, x85 = bar_x + bar_max * 0.70, bar_x + bar_max * 0.85
    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg chart-wide" role="img" aria-label="Top Evidence Scores">',
        f'<rect x="{bar_x}" y="6" width="10" height="5" rx="1.5" fill="var(--ink)" opacity="0.34"/><text x="{bar_x + 15}" y="12" class="svg-muted">{_bi_svg("规则 (0-50)", "Rule (0-50)")}</text>',
        f'<rect x="{bar_x + 112}" y="6" width="10" height="5" rx="1.5" fill="var(--accent)"/><text x="{bar_x + 127}" y="12" class="svg-muted">{_bi_svg("精读 (0-50)", "Semantic (0-50)")}</text>',
        f'<line x1="{x70:.1f}" y1="22" x2="{x70:.1f}" y2="{h - 14}" stroke="var(--line)" stroke-dasharray="2 3" stroke-width="1"/><text x="{x70:.1f}" y="{h - 3}" text-anchor="middle" class="svg-muted">70</text>',
        f'<line x1="{x85:.1f}" y1="22" x2="{x85:.1f}" y2="{h - 14}" stroke="var(--accent)" stroke-dasharray="2 3" stroke-width="1" opacity="0.55"/><text x="{x85:.1f}" y="{h - 3}" text-anchor="middle" class="svg-muted">85</text>',
    ]
    for idx, c in enumerate(top):
        y, eid = 26 + idx * row_h, str(c.get("evidence_id", ""))
        rsc, ssc = max(0.0, min(50.0, float(c.get("rule_score", 0)))), max(0.0, min(50.0, float(c.get("semantic_score", 0))))
        rw, sw = bar_max * (rsc / 100.0), bar_max * (ssc / 100.0)
        parts.append(
            f'<g class="svg-row" onclick="jumpToCard(\'{_esc(eid)}\')">'
            f'<text x="{bar_x - 12}" y="{y + 12}" text-anchor="end" class="svg-label">[{_esc(eid)}] {_esc(str(c.get("domain", ""))[:22])}</text>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{bar_max}" height="6" rx="2" fill="var(--surface)"/>'
            f'<rect x="{bar_x}" y="{y + 5}" width="{rw:.1f}" height="6" rx="1.5" fill="var(--ink)" opacity="0.34"/>'
            f'<rect x="{bar_x + rw:.1f}" y="{y + 5}" width="{sw:.1f}" height="6" rx="1.5" fill="var(--accent)"/>'
            f'<text x="{bar_x + bar_max + 12}" y="{y + 12}" class="svg-num">{float(c.get("total_score", rsc + ssc)):.1f}</text>'
            f'<text x="{w - 6}" y="{y + 12}" text-anchor="end" class="svg-muted">{_esc(c.get("grade", "B"))}</text></g>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Per-Language Document Bundle Builder (Supports Single & Full Dual-Language)
# ---------------------------------------------------------------------------

def _build_doc_bundle(md_text: str, cards_by_id: dict[str, dict[str, Any]], *, fallback_title: str, anchor_date: str, prefix: str) -> dict[str, Any]:
    main_md, proc_md, app_md = split_report_sections(md_text)
    report_html, toc_items = markdown_to_html(main_md, cards_by_id, anchor_prefix=prefix)
    proc_html, _ = markdown_to_html(proc_md, cards_by_id, anchor_prefix=f"{prefix}-p") if proc_md else ("", [])
    app_html, _ = markdown_to_html(app_md, cards_by_id, anchor_prefix=f"{prefix}-a") if app_md else ("", [])
    if not report_html.strip():
        report_html = f'<p class="muted">{_bi("暂无正文内容，请先完成 report.md 撰写。", "No report body drafted yet.")}</p>'

    title = _extract_h1(md_text) or fallback_title
    mins = _estimate_reading_minutes(main_md) if main_md.strip() else 1
    tldr = _extract_tldr_cards(main_md, cards_by_id)
    quant = _extract_quant_highlights(main_md, toc_items)
    sec_stats = _analyze_report_sections(main_md, toc_items)
    concepts = _extract_top_concepts(main_md)
    tables = _extract_report_tables(main_md, cards_by_id, toc_items, prefix=f"{prefix}-tbl")

    tldr_html = ""
    if tldr:
        t_parts = []
        for tc in tldr:
            conf_tag = f'<span class="ins-conf">{_esc(tc["confidence"])}</span>' if tc["confidence"] else ""
            t_parts.append(
                f'<article class="ins-card"><div class="ins-card-head"><span class="ins-idx mono">{tc["index"]}</span>{conf_tag}</div>'
                f'<h3 class="ins-card-title">{_esc(tc["title"])}</h3><p class="ins-card-body">{tc["body_html"]}</p></article>'
            )
        tldr_html = f'<div class="block"><h2 class="block-title">{_bi("核心论点速览", "Key Takeaways")}</h2><div class="ins-grid">{"".join(t_parts)}</div></div>'

    quant_html = ""
    if quant:
        q_parts = []
        for q in quant:
            cite_span = f'<span class="mono ins-q-cite">[{_esc(q["cite"])}]</span>' if q["cite"] else ""
            q_parts.append(
                f'<button type="button" class="kpi-card kpi-click" onclick="jumpToSection(\'{_esc(q["anchor"])}\')">'
                f'<div class="kpi-val mono">{_esc(q["value"])}</div>'
                f'<div class="kpi-sub">{_esc(q["context"])} {cite_span}</div></button>'
            )
        quant_html = f'<div class="block"><div class="block-head"><h2 class="block-title">{_bi("报告关键量化指标", "Key Quantitative Metrics")}</h2><span class="block-hint">{_bi("自动提炼自报告正文，点击跳转对应章节", "Extracted from report prose; click to jump")}</span></div><div class="kpi-grid kpi-quant">{"".join(q_parts)}</div></div>'

    tables_html = ""
    if tables:
        tb_parts = []
        jump_lbl = _bi("定位正文 →", "Jump to Section →")
        for rt in tables:
            j_btn = f'<button type="button" class="link-btn" onclick="jumpToSection(\'{_esc(rt["anchor"])}\')">{jump_lbl}</button>' if rt["anchor"] else ""
            tb_parts.append(f'<div class="hub-tbl"><div class="block-head"><h3 class="hub-tbl-title">{_esc(rt["title"])}</h3>{j_btn}</div>{rt["html"]}</div>')
        tables_html = f'<div class="block"><h2 class="block-title">{_bi(f"报告核心对比矩阵汇总 ({len(tables)})", f"Comparison Tables Hub ({len(tables)})")}</h2>{"".join(tb_parts)}</div>'

    insights_html = (
        f'{tldr_html}{quant_html}'
        f'<div class="block"><div class="block-head"><h2 class="block-title">{_bi("报告结构与证据密度分布", "Section Depth & Citation Density")}</h2>'
        f'<span class="block-hint">{_bi("展示各核心章节内容体量、引用支撑与对比表格数量", "Shows per-section volume, citations, and comparison tables")}</span></div>{_svg_section_depth(sec_stats)}</div>'
        f'<div class="block"><div class="block-head"><h2 class="block-title">{_bi("报告高频核心概念与实体图谱", "Key Concepts & Entities")}</h2>'
        f'<span class="block-hint">{_bi("从报告正文自动提炼的关键技术、项目、论文与机构实体", "Top technologies, projects, papers, and organizations in report prose")}</span></div>{_svg_top_concepts(concepts)}</div>'
        f'{tables_html}'
    )
    toc_links_html = "".join(
        f'<a href="#{a}" class="{"toc-sub" if lvl == 3 else "toc-link"}" data-toc="{a}" title="{_esc(h)}">{_esc(h)}</a>'
        for lvl, a, h in toc_items
    )
    byline_zh = " · ".join(p for p in (anchor_date, f"约 {mins} 分钟阅读") if p)
    byline_en = " · ".join(p for p in (anchor_date, f"~{mins} min read") if p)
    return {
        "title": title, "byline_html": _bi(byline_zh, byline_en), "report_html": report_html,
        "toc_links_html": toc_links_html, "has_toc": bool(toc_items), "insights_html": insights_html,
        "process_html": proc_html, "appendix_html": app_html,
        "has_process": bool(proc_md), "has_appendix": bool(app_md),
        "tables_count": len(tables), "quant_count": len(quant),
    }


def _find_companion_report(run_dir: Path, primary_path: Path, target_lang: str, explicit: Path | None) -> Path | None:
    if explicit and explicit.exists():
        return explicit
    candidates = [run_dir / f"report_{target_lang}.md", run_dir / f"report.{target_lang}.md"]
    if primary_path.exists():
        candidates.append(primary_path.with_name(f"{primary_path.stem}_{target_lang}{primary_path.suffix}"))
    return next((c for c in candidates if c.exists() and c.resolve() != primary_path.resolve()), None)


# ---------------------------------------------------------------------------
# Full Standalone Multi-Theme Bilingual HTML Assembly
# ---------------------------------------------------------------------------

def render_visual_report(
    run_dir: Path,
    *,
    report_path: Path | None = None,
    report_en_path: Path | None = None,
    report_zh_path: Path | None = None,
    out_path: Path | None = None,
    title_override: str | None = None,
    default_theme: str = "system",
    default_style: str = "paper",
    default_lang: str = "auto",
) -> dict[str, Any]:
    state = run_state_dir(run_dir)
    manifest = read_json(state / "run_manifest.json", {}) or {}
    hops, raw_items, scored, dropped, cards = (read_jsonl(state / f) for f in ("hops.jsonl", "raw_items.jsonl", "scored_candidates.jsonl", "dropped_items.jsonl", "evidence_cards.jsonl"))
    pack = manifest.get("domain_pack") or detect_domain_pack(manifest.get("topic", ""), "auto")
    effective = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir)
    platforms, discovered = effective["platforms"], effective.get("discovered_platforms") or {}

    md_path = report_path or (run_dir / "report.md")
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    primary_lang = _detect_md_lang(md_text) if md_text.strip() else "zh"
    init_lang = default_lang if default_lang in ("zh", "en") else primary_lang

    comp_lang = "en" if primary_lang == "zh" else "zh"
    comp_explicit = report_en_path if comp_lang == "en" else report_zh_path
    comp_path = _find_companion_report(run_dir, md_path, comp_lang, comp_explicit)
    comp_text = comp_path.read_text(encoding="utf-8") if (comp_path and comp_path.exists()) else ""
    has_dual_lang = bool(md_text.strip() and comp_text.strip())

    fallback_title = title_override or manifest.get("topic") or run_dir.name
    anchor_date, mode, stage = manifest.get("anchor_date", ""), manifest.get("mode", "deep-dive"), manifest.get("current_stage", "")
    cards_by_id = {c["evidence_id"]: c for c in cards if c.get("evidence_id")}

    if has_dual_lang:
        zh_md, en_md = (md_text, comp_text) if primary_lang == "zh" else (comp_text, md_text)
        b_zh = _build_doc_bundle(zh_md, cards_by_id, fallback_title=fallback_title, anchor_date=anchor_date, prefix="zh")
        b_en = _build_doc_bundle(en_md, cards_by_id, fallback_title=fallback_title, anchor_date=anchor_date, prefix="en")
        if title_override:
            b_zh["title"] = b_en["title"] = title_override
        header_html = f'<div class="lang-zh"><h1>{_esc(b_zh["title"])}</h1><div class="article-byline mono">{b_zh["byline_html"]}</div></div><div class="lang-en"><h1>{_esc(b_en["title"])}</h1><div class="article-byline mono">{b_en["byline_html"]}</div></div>'
        prose_body_html = f'<div class="lang-zh">{b_zh["report_html"]}</div><div class="lang-en">{b_en["report_html"]}</div>'
        toc_inner_html = f'<div class="lang-zh">{b_zh["toc_links_html"]}</div><div class="lang-en">{b_en["toc_links_html"]}</div>'
        insights_inner_html = f'<div class="lang-zh">{b_zh["insights_html"]}</div><div class="lang-en">{b_en["insights_html"]}</div>'
        proc_inner = (f'<div class="lang-zh">{b_zh["process_html"]}</div>' if b_zh["process_html"] else "") + (f'<div class="lang-en">{b_en["process_html"]}</div>' if b_en["process_html"] else "")
        app_inner = (f'<div class="lang-zh">{b_zh["appendix_html"]}</div>' if b_zh["appendix_html"] else "") + (f'<div class="lang-en">{b_en["appendix_html"]}</div>' if b_en["appendix_html"] else "")
        has_toc = b_zh["has_toc"] or b_en["has_toc"]
        report_titles = {"zh": b_zh["title"], "en": b_en["title"]}
        meta_stats = (b_zh["has_process"] or b_en["has_process"], b_zh["has_appendix"] or b_en["has_appendix"], b_zh["tables_count"], b_zh["quant_count"])
    else:
        b = _build_doc_bundle(md_text, cards_by_id, fallback_title=fallback_title, anchor_date=anchor_date, prefix="sec")
        if title_override:
            b["title"] = title_override
        header_html = f'<h1>{_esc(b["title"])}</h1><div class="article-byline mono">{b["byline_html"]}</div>'
        prose_body_html, toc_inner_html, insights_inner_html = b["report_html"], b["toc_links_html"], b["insights_html"]
        proc_inner, app_inner, has_toc = b["process_html"], b["appendix_html"], b["has_toc"]
        report_titles = {"zh": b["title"], "en": b["title"]}
        meta_stats = (b["has_process"], b["has_appendix"], b["tables_count"], b["quant_count"])

    valid_cards = [c for c in cards if c.get("grade") != "DROP"]
    sa_cards = [c for c in valid_cards if c.get("grade") in {"S", "A"}]
    dropped_llm = [c for c in cards if c.get("grade") == "DROP"]
    families = {c.get("source_family") or c.get("domain", "") for c in valid_cards if c.get("domain")}
    primary_cnt = sum(1 for c in valid_cards if c.get("source_role") == "primary")
    counter_cnt = sum(1 for c in valid_cards if c.get("source_role") == "counterevidence" or c.get("perspective") == "counterevidence")
    ft_cnt = sum(1 for c in sa_cards if c.get("fulltext_read"))
    avg_sa = round(sum(float(c.get("total_score", 0)) for c in sa_cards) / len(sa_cards), 1) if sa_cards else 0.0
    primary_pct = round(primary_cnt / len(valid_cards) * 100.0, 1) if valid_cards else 0.0
    ft_pct = round(ft_cnt / len(sa_cards) * 100.0, 1) if sa_cards else 0.0

    persp_counts, arch_counts, grade_counts = {p: 0 for p in PERSPECTIVES}, {a: 0 for a in ARCHETYPES}, {"S": 0, "A": 0, "B": 0, "DROP": 0}
    card_arch: dict[str, str] = {}
    for c in cards:
        g = c.get("grade", "DROP")
        grade_counts[g] = grade_counts.get(g, 0) + 1
        arch = infer_source_archetype(c.get("domain", ""), c.get("raw_url", ""), platforms)
        card_arch[c.get("evidence_id", "")] = arch
        if g != "DROP":
            if (p := c.get("perspective", "domain_analysis")) in persp_counts:
                persp_counts[p] += 1
            arch_counts[arch] = arch_counts.get(arch, 0) + 1

    selected_cnt = sum(1 for s in scored if s.get("selected_for_fetch")) or len(cards)
    ft_downloaded = len(list((state / "fulltexts").glob("*.md"))) if (state / "fulltexts").exists() else ft_cnt
    flow_svg = _svg_screening_flow([("原始采集", "Raw Harvested", max(len(raw_items), len(cards))), ("去重清洗", "Deduplicated", max(len(scored), len(cards))), ("全文抽取", "Fulltext Read", max(ft_downloaded, ft_cnt)), ("有效入选", "Verified Kept", len(valid_cards))])
    arch_svg = _svg_archetype_donut([(*ARCH_BI[a], arch_counts.get(a, 0)) for a in ARCHETYPES])
    persp_svg = _svg_perspective_radar([(*PERSP_BI[p], persp_counts.get(p, 0)) for p in PERSPECTIVES])
    quadrant_svg, timeline_svg, bars_svg = _svg_score_quadrant(cards), _svg_timeline_bars(cards), _svg_top_scores(cards)
    heatmap_html, family_table_html = _html_heatmap_matrix(valid_cards, card_arch), _html_family_leaderboard(valid_cards, card_arch)

    handoff_pkg = build_ai_handoff(run_dir, report_path=md_path if md_path.exists() else None)
    ai_md, ai_json = handoff_pkg["markdown_handoff"], {k: v for k, v in handoff_pkg.items() if k != "markdown_handoff"}
    slug_safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", manifest.get("run_id") or run_dir.name).strip("_")[:48] or "report"

    cite_preview = {
        eid: {
            "id": eid, "grade": c.get("grade", "B"), "total": round(float(c.get("total_score", 0)), 1),
            "rule": round(float(c.get("rule_score", 0)), 1), "sem": round(float(c.get("semantic_score", 0)), 1),
            "arch": ARCH_BI.get(card_arch.get(eid, ""), ("", ""))[0], "arch_en": ARCH_BI.get(card_arch.get(eid, ""), ("", ""))[1],
            "domain": c.get("domain", ""), "date": c.get("published_at") or "n.d.",
            "title": str(c.get("title", ""))[:105], "fact": str((c.get("key_facts") or [""])[0])[:165], "inj": bool(c.get("injection_warning")),
        }
        for eid, c in cards_by_id.items()
    }

    ev_rows, export_rows = [], []
    for c in sorted(cards, key=lambda x: (-float(x.get("total_score", 0)), x.get("evidence_id", ""))):
        eid_r, grade_r, role_r, persp_r = str(c.get("evidence_id", "")), str(c.get("grade", "DROP")), str(c.get("source_role", "secondary")), str(c.get("perspective", "domain_analysis"))
        arch, dom_r, title_r, url_r, pub_r = card_arch.get(eid_r, "deep_editorial"), str(c.get("domain", "")), str(c.get("title", "Untitled")), str(c.get("raw_url", "")), str(c.get("published_at") or "n.d.")
        tot, rsc, ssc = float(c.get("total_score", 0)), float(c.get("rule_score", 0)), float(c.get("semantic_score", 0))
        export_rows.append({"id": eid_r, "grade": grade_r, "total": round(tot, 1), "rule": round(rsc, 1), "sem": round(ssc, 1), "archetype": arch, "perspective": persp_r, "role": role_r, "fulltext": bool(c.get("fulltext_read")), "date": pub_r, "domain": dom_r, "title": title_r, "url": url_r if url_r.lower().startswith(("http://", "https://")) else ""})
        facts_li = "".join(f"<li>{_esc(f)}</li>" for f in (c.get("key_facts") or []))
        quotes_h = "".join(f'<blockquote class="ev-quote">{_esc(q)}</blockquote>' for q in (c.get("quotes") or []))
        lim = _esc(c.get("limitations") or "")
        lim_html = f'<div class="ev-lim">{_bi("局限：", "Limitation: ")}{lim}</div>' if lim else ""
        drawer = f'<details class="ev-drawer"><summary>{_bi("引文与局限", "Quotes & Limitations")}</summary>{quotes_h}{lim_html}</details>' if (quotes_h or lim) else ""
        ev_rows.append(
            f'<article id="card-{_esc(eid_r)}" class="ev-row" data-eid="{_esc(eid_r)}" data-grade="{_esc(grade_r)}" data-arch="{_esc(arch)}" data-persp="{_esc(persp_r)}" data-total="{tot:.2f}" data-rule="{rsc:.2f}" data-sem="{ssc:.2f}" data-date="{_esc(pub_r)}" data-search="{_esc((title_r + " " + dom_r + " " + " ".join(c.get("key_facts") or [])).lower())}">'
            f'<div class="ev-head"><div class="ev-meta-left"><span class="g-tag g-{_esc(grade_r.lower())}">{_esc(grade_r)}</span><span class="mono ev-id">[{_esc(eid_r)}]</span>'
            f'<span class="ev-meta">{_esc(dom_r)} · {_esc(pub_r)} · {_bi(*ARCH_BI.get(arch, (arch, arch)))} · {_bi(*PERSP_BI.get(persp_r, (persp_r, persp_r)))} · {_bi(*ROLE_BI.get(role_r, (role_r, role_r)))} · {_bi("全文", "Fulltext") if c.get("fulltext_read") else _bi("摘要", "Snippet")}</span>'
            f'{"<span class=mark-danger>Prompt-Injection Flagged</span>" if c.get("injection_warning") else ""}</div>'
            f'<div class="ev-score-group"><button class="copy-btn" data-title-zh="复制 Markdown 引用" data-title-en="Copy Markdown citation" aria-label="Copy citation" onclick="copyCite(\'{_esc(eid_r)}\',this)"><svg class="icon-svg" viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg></button>'
            f'<span class="ev-score-sub mono">{rsc:.1f} + {ssc:.1f}</span><span class="ev-score-main mono">{tot:.1f}</span></div></div>'
            f'<h3 class="ev-title"><a href="{_safe_url(url_r)}" target="_blank" rel="noopener noreferrer">{_esc(title_r)}</a></h3>'
            f'<div class="hair-bar" aria-hidden="true"><span class="hb-rule" style="width:{min(50.0, rsc):.1f}%"></span><span class="hb-sem" style="width:{min(50.0, ssc):.1f}%"></span></div>'
            f'{f"<ul class=ev-facts>{facts_li}</ul>" if facts_li else ""}{drawer}</article>'
        )

    disc_html = f'<div class="block disc-block"><h2 class="block-title">{_bi(f"动态寻源 ({len(discovered)})", f"Discovered Sources ({len(discovered)})")}</h2><div class="disc-list">' + "".join(f'<span class="disc-item mono">{_esc(d)} <em>{_bi(*ARCH_BI.get(str(p.get("archetype", "")), ("", "")))}</em></span>' for d, p in sorted(discovered.items())) + "</div></div>" if discovered else ""
    proc_block = f'<div class="block audit-prose"><div class="block-head"><h2 class="block-title">{_bi("争议反证、盲区与运行边界（调研治理记录）", "Counterevidence, Blind Spots & Scope Governance")}</h2><span class="block-hint">{_bi("已从正文页剥离，便于核验反面证据与信息缺口", "Relocated from prose for transparent critique & gap auditing")}</span></div><div class="prose audit-prose-inner">{proc_inner}</div></div>' if proc_inner.strip() else ""
    app_block = f'<div class="block"><details class="appendix-drawer"><summary class="block-title">{_bi("原始 Markdown 信源透明表与引用附录", "Raw Markdown Scoring Table & Bibliography Appendix")}</summary><div class="appendix-body">{app_inner}</div></details></div>' if app_inner.strip() else ""

    drop_rows = [
        f"<tr><td class='mono'>{_esc(d.get('drop_stage', ''))}</td><td class='mono'>{_esc(d.get('domain', ''))}</td><td>{_esc(d.get('title', '')[:80])}</td><td class='muted'>{_esc(d.get('drop_reason', ''))}</td></tr>"
        for d in dropped
    ] + [
        f"<tr><td class='mono'>low_score</td><td class='mono'>{_esc(d.get('domain', ''))}</td><td>{_esc(d.get('title', '')[:80])}</td><td class='muted'>{float(d.get('total_score', 0)):.1f} — {_esc(d.get('drop_reason', 'score < 55'))}</td></tr>"
        for d in dropped_llm
    ]
    hop_rows = [f"<tr><td class='mono'>H{int(h.get('hop', 0)):02d}</td><td class='mono'>{_esc(h.get('hop_type', 'seed'))}</td><td class='mono'>{_esc(h.get('perspective', ''))}</td><td class='mono'>{_esc(h.get('channel', ''))}</td><td>{_esc(h.get('query', ''))}</td><td class='num mono'>{int(h.get('hits_count', 0))}</td></tr>" for h in hops]

    toc_splitter = (
        '<div id="toc-splitter" class="toc-splitter" role="separator" aria-orientation="vertical" data-title-zh="点击收起 / 展开目录，左右拖动调整宽度" data-title-en="Click to toggle TOC, drag horizontally to resize">'
        '<button id="toc-splitter-toggle" class="toc-splitter-toggle" type="button" aria-label="Toggle TOC" aria-expanded="true">'
        '<svg class="toc-chev" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3.5L10.5 8L6 12.5"/></svg></button></div>'
    ) if has_toc else ""
    toc_aside = (
        f'<aside id="toc-rail" class="toc-rail"><div id="toc-head-bar" class="toc-head-bar"><span class="toc-head">{_bi("目录", "Contents")}</span>'
        '<div class="toc-actions"><button type="button" class="toc-act-btn" id="toc-side-btn" aria-label="Swap TOC side" onclick="toggleTocSide()">'
        '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M8 7l-5 5 5 5"/><path d="M16 7l5 5-5 5"/><line x1="3" y1="12" x2="21" y2="12"/></svg></button></div></div>'
        '<div id="toc-head-divider" class="toc-head-divider" role="separator" aria-orientation="horizontal" tabindex="0" aria-label="Toggle TOC header" aria-expanded="true">'
        '<span class="toc-hdiv-grip" aria-hidden="true"><svg class="toc-hchev" viewBox="0 0 16 16"><path d="M4 10L8 6L12 10"/></svg></span></div>'
        f'<nav id="toc-nav">{toc_inner_html}</nav></aside>'
    ) if has_toc else ""

    gate_word = "OVERRIDE" if manifest.get("coverage_override_used") else ("VERIFIED" if ("verified" in stage or "passed" in stage or "finalized" in stage) else stage.upper() or "DRAFT")
    style_val = default_style if default_style in STYLE_PRESETS else "paper"
    mode_val = default_theme if default_theme in ("system", "light", "dark") else "system"
    init_scheme = mode_val if mode_val in ("light", "dark") else "light"
    favicon_href = _favicon_data_uri(_load_brand_icon_svg())
    brand_mark = '<svg class="brand-mark" viewBox="0 0 64 64" aria-hidden="true"><rect x="2" y="2" width="60" height="60" rx="15" fill="var(--ink)"/><path d="M15 25 A19 19 0 0 1 49 25" fill="none" stroke="var(--bg)" stroke-width="5" stroke-linecap="round"/><path d="M19.5 31.5 L32 50 L44.5 31.5" fill="none" stroke="var(--bg)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/><circle cx="32" cy="29.5" r="6.5" fill="var(--accent)"/></svg>'
    css_text, js_text = _load_asset("report.css"), _load_asset("report.js")

    page_html = f"""<!DOCTYPE html>
<html lang="{"en" if init_lang == "en" else "zh-CN"}" data-lang="{init_lang}" data-style="{_esc(style_val)}" data-mode="{_esc(mode_val)}" data-scheme="{_esc(init_scheme)}" data-width="wide" data-toc-side="right" data-toc-collapsed="false" data-toc-head-collapsed="false" data-active-tab="report">
<head>
<meta charset="UTF-8"/><meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{_esc(report_titles[init_lang])}</title>
<link rel="icon" type="image/svg+xml" href="{favicon_href}"/><link rel="shortcut icon" type="image/svg+xml" href="{favicon_href}"/>
<style>{css_text}</style>
</head>
<body>
<div id="read-progress" class="progress-line"></div>
<div id="cite-popover" class="cite-popover" role="tooltip"></div>
<div id="ui-toast" class="ui-toast" role="status" aria-live="polite"></div>

<nav class="topbar"><div class="topbar-inner">
  <button class="brand" type="button" onclick="switchTab('report',null)" data-title-zh="返回正文顶部" data-title-en="Back to Report top">{brand_mark}<span class="brand-name">Deep Intel</span></button>
  <div class="nav-tabs" role="tablist">
    <button class="tab-btn active" data-tab="report" onclick="switchTab('report',this)">{_bi("正文", "Report")}</button>
    <button class="tab-btn" data-tab="insights" onclick="switchTab('insights',this)">{_bi("洞察", "Insights")}</button>
    <button class="tab-btn" data-tab="ledger" onclick="switchTab('ledger',this)">{_bi("信源", "Sources")}</button>
    <button class="tab-btn" data-tab="audit" onclick="switchTab('audit',this)">{_bi("审计", "Audit")}</button>
  </div>
  <div class="controls">
    <div class="pop-wrap">
      <button id="theme-picker-btn" class="theme-trigger" type="button" data-title-zh="切换配色主题" data-title-en="Switch color theme" aria-label="Switch color theme" aria-expanded="false" onclick="dicToggleMenu('theme-menu',this,event)"><span id="theme-dot-cur" class="theme-dot-cur sw-{_esc(style_val)}"></span></button>
      <div id="theme-menu" class="menu-popover theme-menu" role="menu" aria-label="Theme style">
        <button type="button" class="theme-opt" data-style-opt="paper" onclick="setStyle('paper',true)"><span class="swatch sw-paper"></span>{_bi("报刊", "Paper")}</button>
        <button type="button" class="theme-opt" data-style-opt="swiss" onclick="setStyle('swiss',true)"><span class="swatch sw-swiss"></span>{_bi("瑞士", "Swiss")}</button>
        <button type="button" class="theme-opt" data-style-opt="nordic" onclick="setStyle('nordic',true)"><span class="swatch sw-nordic"></span>{_bi("北欧", "Nordic")}</button>
        <button type="button" class="theme-opt" data-style-opt="sepia" onclick="setStyle('sepia',true)"><span class="swatch sw-sepia"></span>{_bi("宣纸", "Sepia")}</button>
        <button type="button" class="theme-opt" data-style-opt="mono" onclick="setStyle('mono',true)"><span class="swatch sw-mono"></span>{_bi("黑白", "Mono")}</button>
      </div>
    </div>
    <div class="scheme-switch" role="group" aria-label="Color mode">
      <button class="icon-btn" data-mode-opt="light" data-title-zh="浅色" data-title-en="Light" aria-label="Light" onclick="setColorMode('light')"><svg class="icon-svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg></button>
      <button class="icon-btn" data-mode-opt="dark" data-title-zh="深色" data-title-en="Dark" aria-label="Dark" onclick="setColorMode('dark')"><svg class="icon-svg" viewBox="0 0 24 24"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg></button>
      <button class="icon-btn" data-mode-opt="system" data-title-zh="跟随系统" data-title-en="System" aria-label="System" onclick="setColorMode('system')"><svg class="icon-svg" viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/></svg></button>
    </div>
    <button id="page-size-btn" class="icon-solo" aria-label="Cycle page width" onclick="cyclePageWidth()"><svg class="icon-svg" viewBox="0 0 24 24"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg></button>
    <div class="pop-wrap">
      <button id="ai-export-btn" class="icon-solo" type="button" data-title-zh="导出给其他 AI 使用的结构化文件" data-title-en="Export structured AI handoff file" aria-label="Export AI handoff" aria-expanded="false" onclick="dicToggleMenu('ai-menu',this,event)"><svg class="icon-svg" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><path d="M9 15l2 2 4-4"/></svg></button>
      <div id="ai-menu" class="menu-popover ai-menu" role="menu" aria-label="AI Handoff Export">
        <button type="button" class="ai-opt" onclick="exportAiHandoff('md')"><strong>{_bi("导出 AI 交接文件 (.md)", "Export AI Handoff (.md)")}</strong><small>{_bi("XML 语义分块 + 引用映射，适合直接投喂给任意 AI", "XML-delimited findings & citations for any AI")}</small></button>
        <button type="button" class="ai-opt" onclick="copyAiHandoff()"><strong>{_bi("复制 AI 交接上下文", "Copy AI Handoff Context")}</strong><small>{_bi("一键复制到剪贴板，粘贴即可衔接下一步工作", "One-click copy to continue in another AI chat")}</small></button>
        <button type="button" class="ai-opt" onclick="exportAiHandoff('json')"><strong>{_bi("导出结构化 JSON (.json)", "Export Structured JSON (.json)")}</strong><small>{_bi("机器可读 Schema，适合 Agent 编排与脚本处理", "Machine-readable schema for scripts & agents")}</small></button>
      </div>
    </div>
    <button class="icon-solo" data-title-zh="打印 / PDF" data-title-en="Print / PDF" aria-label="Print or PDF" onclick="window.print()"><svg class="icon-svg" viewBox="0 0 24 24"><path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg></button>
    <button id="lang-toggle-btn" class="icon-solo lang-btn mono" type="button" onclick="toggleLang()" title="Switch to English (切换英文)" aria-label="Switch language">{"中" if init_lang == "en" else "EN"}</button>
  </div>
</div></nav>

<main class="page">
  <section id="view-report" class="view active">
    <div class="{"reading-layout" if has_toc else "reading-layout reading-single"}">
      <article class="prose">
        <header class="article-header">{header_html}</header>
        {prose_body_html}
        <footer class="report-foot">
          <span>{_bi(f"本文基于 {len(valid_cards)} 条已核验信源（{len(families)} 个独立信源家族）综合而成", f"Synthesized from {len(valid_cards)} verified sources ({len(families)} independent families)")}</span>
          <div class="report-foot-links">
            <button type="button" class="link-btn" onclick="switchTab('insights',null)">{_bi("查看内容洞察 →", "View Insights →")}</button>
            <button type="button" class="link-btn" onclick="switchTab('ledger',null)">{_bi("查看信源与分析 →", "View Sources →")}</button>
            <button type="button" class="link-btn" onclick="switchTab('audit',null)">{_bi("查看反证与审计 →", "View Audit →")}</button>
          </div>
        </footer>
      </article>
      {toc_splitter}{toc_aside}
    </div>
  </section>

  <section id="view-insights" class="view">{insights_inner_html}</section>

  <section id="view-ledger" class="view">
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-lbl">{_bi("独立信源家族", "Source Families")}</div><div class="kpi-val mono">{len(families)}</div><div class="kpi-sub">{_bi(f"原始采集 {max(len(raw_items), len(cards))} 条", f"{max(len(raw_items), len(cards))} raw collected")}</div></div>
      <div class="kpi-card"><div class="kpi-lbl">{_bi("S / A 级精选", "S / A Selected")}</div><div class="kpi-val mono">{len(sa_cards)}</div><div class="kpi-sub">S: {grade_counts['S']} · A: {grade_counts['A']} · B: {grade_counts['B']}</div></div>
      <div class="kpi-card"><div class="kpi-lbl">{_bi("一手信源占比", "Primary Ratio")}</div><div class="kpi-val mono">{primary_pct:.0f}%</div><div class="kpi-sub">{_bi(f"共 {primary_cnt} 篇一手源", f"{primary_cnt} primary sources")}</div></div>
      <div class="kpi-card"><div class="kpi-lbl">{_bi("S/A 全文精读率", "Fulltext Read Rate")}</div><div class="kpi-val mono">{ft_pct:.0f}%</div><div class="kpi-sub">{_bi(f"反面证据 {counter_cnt} 篇", f"{counter_cnt} counterevidence")}</div></div>
      <div class="kpi-card"><div class="kpi-lbl">{_bi("S/A 综合均分", "S/A Mean Score")}</div><div class="kpi-val mono">{avg_sa:.1f}</div><div class="kpi-sub">{_esc(mode)} · {_esc(gate_word)}</div></div>
    </div>

    <details class="src-charts-drawer" open>
      <summary>{_bi("信源质量与分布可视化图表（象限散点 · 生态环形 · 五维雷达 · 交叉热力 · 时效 · 排行）", "Source Analytics Charts (Quadrant · Archetypes · Radar · Heatmap · Timeline · Top 12)")}</summary>
      <div class="block"><div class="block-head"><h2 class="block-title">{_bi("规则初筛分 vs 全文精读分象限分布", "Rule Score vs Semantic Score Quadrant")}</h2><span class="block-hint">{_bi("悬浮查看摘要，点击散点直达下方对应信源卡片", "Hover for preview; click any point to jump below")}</span></div>{quadrant_svg}</div>
      <div class="block"><div class="cols-2"><div><h2 class="block-title">{_bi(f"信源生态构成 ({sum(v > 0 for v in arch_counts.values())}/4)", f"Source Archetypes ({sum(v > 0 for v in arch_counts.values())}/4)")}</h2>{arch_svg}</div><div><h2 class="block-title">{_bi(f"五维视角覆盖雷达 ({sum(v > 0 for v in persp_counts.values())}/5)", f"5-Perspective Radar ({sum(v > 0 for v in persp_counts.values())}/5)")}</h2>{persp_svg}</div></div></div>
      <div class="block"><div class="block-head"><h2 class="block-title">{_bi("视角 × 生态 交叉覆盖矩阵", "Perspective × Archetype Heatmap")}</h2><span class="block-hint">{_bi("点击任意有值单元格直接筛选下方信源列表", "Click any non-zero cell to filter sources below")}</span></div>{heatmap_html}</div>
      <div class="block"><h2 class="block-title">{_bi("信源时效分布时间线", "Publication Timeline")}</h2>{timeline_svg}</div>
      <div class="block"><h2 class="block-title">{_bi("高分信源结构拆解 (Top 12)", "Top 12 Score Breakdown")}</h2>{bars_svg}</div>
      <div class="block"><h2 class="block-title">{_bi("独立信源家族产出与评分排行", "Source Family Leaderboard")}</h2>{family_table_html}</div>
    </details>

    <div class="toolbar">
      <div class="filter-tabs">
        <button class="f-btn active" onclick="setGrade('ALL',this)">{_bi(f"全部 ({len(cards)})", f"All ({len(cards)})")}</button>
        <button class="f-btn" onclick="setGrade('S',this)">S ({grade_counts['S']})</button>
        <button class="f-btn" onclick="setGrade('A',this)">A ({grade_counts['A']})</button>
        <button class="f-btn" onclick="setGrade('B',this)">B ({grade_counts['B']})</button>
        <button class="f-btn" onclick="setGrade('DROP',this)">{_bi(f"淘汰 ({grade_counts['DROP']})", f"Dropped ({grade_counts['DROP']})")}</button>
      </div>
      <select id="arch-filter" class="ctrl" onchange="applyFilters()" aria-label="Archetype filter"><option value="ALL">全部生态</option><option value="primary_authoritative">一手权威</option><option value="structured_data_artifacts">数据 / 制品</option><option value="deep_editorial">深度专栏</option><option value="community_practitioner">讨论社区</option></select>
      <select id="persp-filter" class="ctrl" onchange="applyFilters()" aria-label="Perspective filter"><option value="ALL">全部视角</option><option value="primary_official">一手官方</option><option value="domain_analysis">垂直深度</option><option value="community_feedback">社区体感</option><option value="data_benchmarks">量化数据</option><option value="counterevidence">反面质疑</option></select>
      <select id="sort-by" class="ctrl" onchange="sortCards()" aria-label="Sort by"><option value="total">按总分</option><option value="sem">按精读分</option><option value="rule">按规则分</option><option value="date">按日期</option></select>
      <input type="search" id="ev-search" class="ctrl ctrl-search" placeholder="筛选 (按 / 聚焦)..." oninput="applyFilters()"/>
      <span id="ev-count" class="ev-count mono">{len(cards)}/{len(cards)}</span>
      <button class="icon-solo" data-title-zh="导出 CSV" data-title-en="Export CSV" aria-label="Export CSV" onclick="exportCsv()"><svg class="icon-svg" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg></button>
    </div>
    <div id="ev-list">{"".join(ev_rows) or f'<p class="muted">{_bi("暂无证据记录。", "No evidence records.")}</p>'}</div>
    {disc_html}
  </section>

  <section id="view-audit" class="view">
    <div class="audit-summary">
      <div class="kicker mono">{_esc(mode)} · {_esc(anchor_date or 'N/A')} · {_esc(gate_word)} · {len(hops)} HOPS</div>
      <div class="metric-strip">
        <span>{_bi("信源家族", "Families")}<strong>{len(families)}</strong></span>
        <span>{_bi("S/A 精选", "S/A")}<strong>{len(sa_cards)}</strong></span>
        <span>{_bi("一手占比", "Primary")}<strong>{primary_pct:.0f}%</strong></span>
        <span>{_bi("精读率", "Fulltext")}<strong>{ft_pct:.0f}%</strong></span>
        <span>{_bi("反证", "Counter")}<strong>{counter_cnt}</strong></span>
        <span>{_bi("均分", "Mean")}<strong>{avg_sa:.1f}</strong></span>
      </div>
    </div>
    <div class="block"><h2 class="block-title">{_bi("筛选漏斗", "Screening Funnel")}</h2>{flow_svg}</div>
    {proc_block}
    <div class="block"><h2 class="block-title">{_bi(f"淘汰记录 ({len(dropped) + len(dropped_llm)})", f"Drop Audit ({len(dropped) + len(dropped_llm)})")}</h2><div class="table-wrap"><table><thead><tr><th>{_bi("阶段", "Stage")}</th><th>{_bi("域名", "Domain")}</th><th>{_bi("标题", "Title")}</th><th>{_bi("原因", "Reason")}</th></tr></thead><tbody>{"".join(drop_rows) or f'<tr><td colspan="4" class="muted">{_bi("无淘汰记录", "No dropped records")}</td></tr>'}</tbody></table></div></div>
    <div class="block"><h2 class="block-title">{_bi(f"检索轨迹 ({len(hops)})", f"Retrieval Hops ({len(hops)})")}</h2><div class="table-wrap"><table><thead><tr><th>Hop</th><th>{_bi("类型", "Type")}</th><th>{_bi("视角", "Perspective")}</th><th>{_bi("通道", "Channel")}</th><th>{_bi("查询词", "Query")}</th><th class="num">{_bi("命中", "Hits")}</th></tr></thead><tbody>{"".join(hop_rows) or f'<tr><td colspan="6" class="muted">{_bi("无检索记录", "No hops recorded")}</td></tr>'}</tbody></table></div></div>
    {app_block}
  </section>
</main>

<button id="back-top" class="back-top" data-title-zh="回到顶部" data-title-en="Back to top" aria-label="Back to top" onclick="window.scrollTo({{top:0,behavior:'smooth'}})"><svg class="icon-svg" viewBox="0 0 24 24"><polyline points="18 15 12 9 6 15"/></svg></button>

<script>
const CITE_DATA = {_safe_json_for_script(cite_preview)};
const EXPORT_DATA = {_safe_json_for_script(export_rows)};
const AI_HANDOFF_MD = {_safe_json_for_script(ai_md)};
const AI_HANDOFF_JSON = {_safe_json_for_script(ai_json)};
const AI_HANDOFF_SLUG = {_safe_json_for_script(slug_safe)};
const REPORT_TITLES = {_safe_json_for_script(report_titles)};
const HAS_DUAL_LANG = {"true" if has_dual_lang else "false"};
{js_text}
</script>
</body>
</html>
"""

    target_out = out_path or (run_dir / "report_visual.html")
    target_out.parent.mkdir(parents=True, exist_ok=True)
    target_out.write_text(page_html, encoding="utf-8")
    if target_out.parent.resolve() == run_dir.resolve() and (state / "run_manifest.json").exists():
        write_run_readme(run_dir)
    return {
        "status": "ok", "output_html": str(target_out.resolve()), "bytes": len(page_html.encode("utf-8")),
        "style": style_val, "color_mode": mode_val, "default_lang": init_lang, "dual_language_body": has_dual_lang,
        "evidence_cards_rendered": len(cards), "dropped_audit_rows": len(dropped) + len(dropped_llm),
        "hops_rendered": len(hops), "selected_for_fetch": selected_cnt, "archetypes_rendered": arch_counts,
        "process_sections_relocated": meta_stats[0], "appendix_relocated": meta_stats[1],
        "insights_tables_count": meta_stats[2], "insights_quant_metrics": meta_stats[3],
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="visualizer.py", description="Render minimalist bilingual multi-theme standalone HTML report")
    pr = p.add_subparsers(dest="cmd", required=True).add_parser("render", help="Generate standalone report_visual.html for a run directory")
    pr.add_argument("--run-dir", required=True)
    pr.add_argument("--report", help="Primary report.md path")
    pr.add_argument("--report-en", help="Optional English companion report (auto-detects report_en.md)")
    pr.add_argument("--report-zh", help="Optional Chinese companion report (auto-detects report_zh.md)")
    pr.add_argument("--lang", choices=["auto", "zh", "en"], default="auto", help="Initial display language")
    pr.add_argument("--out", help="Output HTML path (defaults to <run-dir>/report_visual.html)")
    pr.add_argument("--title", help="Optional override title")
    pr.add_argument("--theme", choices=["system", "light", "dark"], default="system")
    pr.add_argument("--style", choices=list(STYLE_PRESETS), default="paper")
    return p


def main() -> int:
    args = build_parser().parse_args()
    res = render_visual_report(
        Path(args.run_dir).expanduser().resolve(),
        report_path=Path(args.report).expanduser().resolve() if args.report else None,
        report_en_path=Path(args.report_en).expanduser().resolve() if args.report_en else None,
        report_zh_path=Path(args.report_zh).expanduser().resolve() if args.report_zh else None,
        out_path=Path(args.out).expanduser().resolve() if args.out else None,
        title_override=args.title, default_theme=args.theme, default_style=args.style, default_lang=args.lang,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
