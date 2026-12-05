<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="72" height="72" />

# Deep Intel Curator

**A lightweight Agent Skill with one unified CLI that enforces multi-source discovery, resilient full-text extraction, two-stage scoring, citation verification, and bilingual visual reporting.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skills-10B981.svg)](./SKILL.md)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

**English** | [简体中文](./README.zh-CN.md)

[What It Produces](#what-it-produces) · [Architecture](#architecture) · [Installation](#installation--quick-start) · [Modes](#operating-modes) · [Security](#security)

<br />

<img src="./assets/previews/report-en-dark.png" alt="Deep Intel Curator standalone HTML report in dark editorial theme" width="100%" />

<sub><em>Zero-CDN standalone HTML report rendered from a verified run: fluid typography, clickable <code>[E#]</code> citations, collapsible TOC, 5 themes, and right-aligned <code>EN / 中</code> switching.</em></sub>

</div>

---

## Why This Exists

Asking an AI agent to "search and summarize topic X" usually fails in two predictable ways:

- **Retrieval laziness**: running 1–2 shallow queries, judging pages from two-line search snippets, skipping primary documentation or counter-evidence, and wrapping up early.
- **Context degradation**: pulling SEO content farms, syndicated duplicates, and raw HTML into the context window, leading to fabricated citations and confirmation bias.

**Deep Intel Curator** enforces a deterministic Python pipeline and three exit-code gates (`breadth -> coverage -> report`) behind **a single unified CLI (`scripts/curator.py`)** with zero mandatory paid API keys.

---

## What It Produces

Each finalized run keeps the output folder spotless — exposing only user-facing deliverables plus an auto-generated `README.md` guide, while isolating all pipeline state, raw full-text snapshots, and audit ledgers inside `_workspace/`:

```text
runs/<date>_<topic>/
├── README.md            # Auto-generated guide: what to open first, file sizes, when to use each file
├── report_visual.html   # Start here: zero-CDN interactive report (EN/ZH toggle, charts, source filters)
├── report.md            # Full citation-verified Markdown report (for Obsidian/Notion & editing)
├── report_en.md         # Optional bilingual companion Markdown
├── ai_handoff.md        # Compact XML-delimited context package for downstream AI agents
└── _workspace/          # Internal ledgers, fulltexts/, query matrix & audit trail (ignore for reading)
```

### Bilingual Editorial Report (`Report / 正文`)

<table>
  <tr>
    <td width="50%">
      <img src="./assets/previews/report-en-dark.png" alt="English report in Paper Dark theme with right-side TOC" />
      <p align="center"><sub><b>English · Paper Dark · Right TOC</b> — Clean prose focused strictly on findings, clickable <code>[E#]</code> citations, and right-aligned <code>中 / EN</code> switch.</sub></p>
    </td>
    <td width="50%">
      <img src="./assets/previews/report-zh-light.png" alt="Chinese report in Paper Light theme with left-side TOC" />
      <p align="center"><sub><b>Chinese · Paper Light · Left TOC</b> — One-click bilingual toggle (UI, SVG charts, and dual-language prose via companion <code>report_en.md</code> / <code>report_zh.md</code>) with swappable TOC.</sub></p>
    </td>
  </tr>
</table>

- **Instant `EN / 中` switching**: Topbar right-edge toggle (persisted in `localStorage`) flips all UI labels, SVG `<tspan>` chart labels, filters, citation popovers, and—when a companion `report_en.md` or `report_zh.md` exists—the full report prose, TOC, Insights, and Audit views.
- **Display-adaptive reading**: Fluid viewport scaling with 1-click **Page Size** (`Standard / Wide / Full`) for laptops through 27"+ monitors, single-dot **5-theme picker** (`paper`, `swiss`, `nordic`, `sepia`, `mono`), Light/Dark/System mode, and print-to-PDF CSS.
- **Borderless TOC dividers**: Move TOC left or right; drag or click the 1px vertical divider to resize or collapse/expand; click the horizontal line under the TOC heading to tuck away the header bar.

### Content Analytics (`Insights / 洞察`) & Source Intelligence (`Sources / 信源`)

<table>
  <tr>
    <td width="50%">
      <img src="./assets/previews/insights-dashboard.png" alt="Insights tab showing quantitative metrics, section depth, and key concepts" />
      <p align="center"><sub><b>Insights</b> — Key Takeaway cards, auto-extracted Quantitative Metrics (click to jump to prose), Section Depth &amp; Citation Density, Key Concepts, and Comparison Tables Hub.</sub></p>
    </td>
    <td width="50%">
      <img src="./assets/previews/sources-analytics.png" alt="Sources tab showing KPIs, rule-vs-semantic quadrant, archetype donut, and perspective radar" />
      <p align="center"><sub><b>Sources</b> — 5 KPI cards, Rule-vs-Semantic Quadrant, Archetype Donut, 5-Perspective Radar, clickable 5×4 Heatmap, Timeline, Top-12 bars, searchable ledger &amp; CSV export.</sub></p>
    </td>
  </tr>
</table>

### Governance Audit (`Audit / 审计`) & AI Handoff Export

<img src="./assets/previews/audit-ai-handoff.png" alt="Audit tab with screening funnel, counterevidence matrix, and AI Handoff export menu" width="100%" />

- **Clean separation of concerns**: Counterevidence matrices, blind spots, screening funnel, dropped sources, retrieval hops, and raw bibliographies live under **`Audit`** so the main reading view stays uncluttered.
- **Downstream AI handoff**: Exported automatically as `ai_handoff.md` (or via the topbar menu as `.md` / `.json`) with XML-delimited findings, `[E#]` URL mappings, and explicit gap boundaries for another AI to continue seamlessly.

---

## Architecture

One horizontal pipeline controlled by `scripts/curator.py` and three hard exit-code gates:

```mermaid
flowchart LR
    S1["1. Init & Plan\n5 perspectives · 4 archetypes"]
    S2["2. Harvest & Score\nL0/L1 + 7-factor RRF"]
    S3["3. Fetch & Grade\nFulltext + Evidence Cards"]
    S4["4. Synthesize\nCitation-grounded report"]
    S5["5. Render & Ship\nHTML · AI Handoff · README"]

    S1 --> S2
    S2 -->|"Gate 1: Breadth"| S3
    S3 -->|"Gate 2: Coverage"| S4
    S4 -->|"Gate 3: Report"| S5
    S3 -. "Delta search (max 2)" .-> S2
```

| Failure Mode | Mechanism |
| :--- | :--- |
| Domain lock-in & narrow search | **Universal Discovery + Optional Packs (`assets/sources.yaml`)**: `curator.py plan` generates 4-archetype discovery & bilingual breadth queries for any domain; AI/tech/coding auto-loads `tech_ai_coding`. |
| Snippet skimming & brittle fetching | **Resilient Full-Text Engine (`scripts/fetch.py`)**: Per-domain latency-adaptive `DomainAutoThrottle`, `429/503` `Retry-After` backoff, adaptive structural BS4 fingerprinting (`domain_fingerprints.json`), HTML `<table>` & CJK charset preservation, arXiv HTML5 / PDF fast-paths, `--respect-robots`, offline `--cache-html` / `--replay-cache`, and `--links` (`sitemap.xml` + canonical LinkExtractor). |
| SEO spam & platform monopoly | **7-Factor Scoring + Dedup + RRF (`scripts/harvest.py`)**: Intent-weighted 7-factor quality score, `Tier D` farm dropping, CJK/EN near-duplicate clustering, RRF (`K=60`), `<= 28%` root-domain cap, and 5-perspective × 4-archetype diversity reservation. |
| Uncalibrated LLM grading | **Two-Stage 100-Point Scoring**: `RuleScore (0–50)` + `SemanticScore (0–50, rigor capped <= 8.0 if unread)` → `S (85–100) / A (70–84) / B (55–69) / DROP (< 55)`. |
| Cluttered output directories | **Workspace Isolation & Auto `README.md`**: `curator.py render` / `finalize` keeps `<run_id>/` limited to user deliverables + navigation `README.md`, isolating machine state into `_workspace/`. |

---

## Installation & Quick Start

Compatible with **Antigravity**, **Claude Code**, **Cursor**, **Codex**, and any agent supporting the open [Agent Skills (`SKILL.md`)](https://agentskills.io) standard.

```bash
# Via Skills CLI
npx skills add Eapp1e/deep-intel-curator
pip install pyyaml requests beautifulsoup4

# Or from source
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .                 # Zero mandatory paid API keys
# pip install -e ".[full]"       # Optional: trafilatura, feedparser, httpx
# pip install -e ".[scrapling]"  # Optional: Scrapling HTTP fetcher
```

<details>
<summary>Standalone 7-step CLI walkthrough (one script: <code>scripts/curator.py</code>)</summary>

```bash
# 1. Initialize run (creates clean root with README.md + _workspace/)
python scripts/curator.py init --topic "AI Agent Memory" --mode deep-dive --out-dir runs

# 2. Generate & register 5-perspective bilingual query matrix
python scripts/curator.py plan --run-dir runs/<run_id> --en-topic "AI Agent Memory" --register

# 3. Harvest Channel A concurrently (auto-ingests & logs hop) + ingest Channel B batches
python scripts/curator.py harvest --run-dir runs/<run_id> --query "AI agent memory" --zh-query "AI 智能体记忆" --days 30
python scripts/curator.py check --stage breadth --run-dir runs/<run_id>

# 4. Extract clean full-text Markdown & grade in archetype-balanced batches
python scripts/curator.py fetch --run-dir runs/<run_id>
python scripts/curator.py grade --run-dir runs/<run_id> --size 6 --include-preview
python scripts/curator.py grade --run-dir runs/<run_id> --file runs/<run_id>/_workspace/tmp/cards.json

# 5. Verify Gate 2 (auto-exports _workspace/bib_appendix.md & synthesis_brief.md on pass)
python scripts/curator.py check --stage coverage --run-dir runs/<run_id>

# 6. Draft runs/<run_id>/report.md, then run Gate 3 (integrity + citations + secrets)
python scripts/curator.py check --stage report --run-dir runs/<run_id>

# 7. Render bilingual HTML report, export ai_handoff.md, clean temp files & refresh README.md
python scripts/curator.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
```

</details>

---

## Operating Modes

| Mode | Best For | Independent Families Gate | Key Deliverable |
| :--- | :--- | :---: | :--- |
| `deep-dive` *(default)* | Thorough technical, product, or industry research | ≥ 12 *(≥ 30% primary, ≥ 2 counter)* | Verified report + visual HTML + AI handoff |
| `ultra` | High-stakes due diligence or architectural decisions | ≥ 20 + parallel subagents + red-team pass | Full evidence audit + adversarially reviewed report |
| `radar` | Recent 7–30 day news, releases & trends *(14d half-life)* | ≥ 8 | High-signal ranked digest + `curator.py diff` |
| `source-hunt` | Discovering and live-testing the best sources for a domain | ≥ 15 live-verified sources | S/A/B tiered source map |

---

## Repository Layout

Follows the minimal [Agent Skills (`agentskills.io`)](https://agentskills.io) structure — **4 folders + 5 root files**:

```text
deep-intel-curator/
├── SKILL.md                  # Lean Skill entry (~125 lines, single CLI SOP)
├── README.md / README.zh-CN.md
├── LICENSE                   # MIT + third-party attributions
├── pyproject.toml            # Python package & optional extras
├── scripts/
│   ├── curator.py            # Single unified CLI (init, plan, harvest, ingest, fetch, grade, check, render)
│   ├── _core.py              # Canonicalization, CJK similarity, security, _workspace/ & auto-README
│   ├── harvest.py            # Keyless + L1 collectors, 7-factor scoring, dedup & RRF
│   ├── fetch.py              # SSRF-safe fulltext extractor, AutoThrottle, adaptive BS4 & link/sitemap parser
│   └── render.py             # Bilingual zero-CDN HTML renderer & AI Handoff builder
├── references/
│   ├── rubric.md             # Mode thresholds, workflows & 100-point semantic rubric
│   └── templates.md          # Structured report templates
├── assets/
│   ├── sources.yaml          # Unified domain tiers, 7-factor matrix, domain pack & RSS seeds
│   ├── icon.svg / report.css / report.js
│   └── previews/             # README showcase screenshots
└── tests/
    └── test_curator.py       # Offline automated test suite (CI across Ubuntu & Windows, Python 3.10–3.12)
```

---

## Security

- **SSRF defense**: Blocks private, loopback, link-local, cloud metadata, and literal `198.18.0.0/15` addresses across redirects.
- **Prompt-injection isolation**: Normalizes zero-width/bidi obfuscation, flags bilingual manipulation patterns, neutralizes `</untrusted_source_data>` breakout tags, and mandates disclosure in Gate 3.
- **Secret-leak & XSS protection**: Scans evidence cards and reports for leaked tokens/keys; neutralizes raw HTML/script payloads in rendered reports.
- **Ethical scraping**: Never bypasses CAPTCHAs or login paywalls; supports `--respect-robots` and polite per-domain throttling. See [.github/SECURITY.md](./.github/SECURITY.md) and [.github/CONTRIBUTING.md](./.github/CONTRIBUTING.md).

## License

[MIT](./LICENSE).
