<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="72" height="72" />

# Deep Intel Curator

**An Agent Skill that enforces multi-source discovery, resilient full-text extraction, two-stage scoring, citation verification, and bilingual visual reporting.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skills-10B981.svg)](./SKILL.md)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

**English** | [简体中文](./README.zh-CN.md)

[What It Produces](#what-it-produces) · [Architecture](#architecture) · [Installation](#installation--quick-start) · [Modes](#operating-modes) · [Security](#security)

<br />

<img src="./docs/images/report-en-dark.png" alt="Deep Intel Curator standalone HTML report in dark editorial theme" width="100%" />

<sub><em>Zero-CDN standalone HTML report rendered from a verified run: fluid typography, clickable <code>[E#]</code> citations, collapsible TOC, 5 themes, and instant <code>EN / 中</code> switching.</em></sub>

</div>

---

## Why This Exists

Asking an AI agent to "search and summarize topic X" usually fails in two predictable ways:

- **Retrieval laziness**: running 1–2 shallow queries, judging pages from two-line search snippets, skipping primary documentation or counter-evidence, and wrapping up early.
- **Context degradation**: pulling SEO content farms, syndicated duplicates, and raw HTML into the context window, leading to fabricated citations and confirmation bias.

**Deep Intel Curator** replaces prompt reminders with deterministic Python scripts, on-disk ledgers, and three hard exit-code gates (`breadth -> coverage -> report`). It runs with zero mandatory paid API keys and works across any domain.

---

## What It Produces

Each finalized run keeps the run folder root clean — exposing only user-facing deliverables plus an auto-generated `README.md` guide, while isolating all internal pipeline state, raw full-text caches, and audit ledgers inside `_workspace/`:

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
      <img src="./docs/images/report-en-dark.png" alt="English report in Paper Dark theme with right-side TOC" />
      <p align="center"><sub><b>English · Paper Dark · Right TOC</b> — Clean prose focused strictly on findings, clickable <code>[E#]</code> citations, and right-aligned <code>中 / EN</code> switch.</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/report-zh-light.png" alt="Chinese report in Paper Light theme with left-side TOC" />
      <p align="center"><sub><b>Chinese · Paper Light · Left TOC</b> — One-click bilingual toggle (UI, charts, and dual-language prose via companion <code>report_en.md</code> / <code>report_zh.md</code>) with swappable TOC.</sub></p>
    </td>
  </tr>
</table>

- **Instant `EN / 中` switching**: Topbar right-edge toggle (persisted in `localStorage`) flips all UI labels, SVG `<tspan>` chart labels, filters, citation popovers, and—when a companion `report_en.md` or `report_zh.md` exists—the full report body, TOC, Insights, and Audit views.
- **Display-adaptive reading**: Fluid viewport scaling with a 1-click **Page Size** control (`Standard / Wide / Full`) for laptops through 27"+ external monitors.
- **Restrained controls**: Collapsed single-dot **5-theme picker** (`paper`, `swiss`, `nordic`, `sepia`, `mono`), Light/Dark/System mode, embedded SVG favicon, and print-to-PDF CSS.
- **Borderless TOC dividers**: Move TOC left or right; drag the 1px vertical divider to resize or click it to collapse/expand; click or drag the horizontal line under the TOC heading to tuck away the header bar.

### Content Analytics (`Insights / 洞察`) & Source Intelligence (`Sources / 信源`)

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/insights-dashboard.png" alt="Insights tab showing quantitative metrics, section depth, and key concepts" />
      <p align="center"><sub><b>Insights</b> — Focused on report content: Key Takeaway cards, auto-extracted Quantitative Metrics (click to jump to prose), Section Depth &amp; Citation Density, Key Concepts, and Comparison Tables Hub.</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/sources-analytics.png" alt="Sources tab showing KPIs, rule-vs-semantic quadrant, archetype donut, and perspective radar" />
      <p align="center"><sub><b>Sources</b> — Consolidated source analytics and searchable Evidence Ledger: 5 KPI cards, Rule-vs-Semantic Quadrant, Archetype Donut, 5-Perspective Radar, clickable 5×4 Heatmap, Timeline, Top-12 bars &amp; CSV export.</sub></p>
    </td>
  </tr>
</table>

### Governance Audit (`Audit / 审计`) & AI Handoff Export

<img src="./docs/images/audit-ai-handoff.png" alt="Audit tab with screening funnel, counterevidence matrix, and AI Handoff export menu" width="100%" />

- **Clean separation of concerns**: Counterevidence matrices, blind spots, screening funnel, dropped sources, retrieval hops, and raw bibliographies live under **`Audit`** so the main reading view stays uncluttered.
- **Downstream AI handoff**: Click the topbar **AI Handoff** button (or run `ledger.py export-ai --format md|json`) to export or copy XML-delimited Markdown or JSON containing verified findings, `[E#]` URL mappings, and explicit gap boundaries for another AI to pick up immediately.

---

## Architecture

A single horizontal pipeline enforced by three deterministic gates in `scripts/gate_check.py`:

```mermaid
flowchart LR
    S1["1. Discover & Plan\n5 perspectives · 4 archetypes"]
    S2["2. Harvest & Score\nL0/L1 + 7-factor RRF"]
    S3["3. Fetch & Grade\nFulltext + Evidence Cards"]
    S4["4. Synthesize\nCitation-grounded report"]
    S5["5. Deliver & Evolve\nHTML · AI Handoff · OPML"]

    S1 --> S2
    S2 -->|"Gate 1: Breadth"| S3
    S3 -->|"Gate 2: Coverage"| S4
    S4 -->|"Gate 3: Report"| S5
    S3 -. "Delta search (max 2)" .-> S2
```

- **Gate 1 (`breadth`)**: Blocks full-text fetching until dynamic source discovery, bilingual coverage, archetype diversity, and root-domain caps (`<= 28%` of Top-K) are satisfied.
- **Gate 2 (`coverage`)**: Checks independent source families, primary-source ratio, counter-evidence count, and full-text read ratio; exits `2` with structured gap suggestions to drive up to 2 targeted delta rounds.
- **Gate 3 (`report`)**: Verifies every `[E#]` citation against `evidence_cards.jsonl`, blocks truncation placeholders or secret leakage, and mandates disclosure for any injection-flagged source.

### Engineering Mechanisms

| Failure Mode | Mechanism |
| :--- | :--- |
| Domain lock-in & narrow search | **Universal Dynamic Discovery + Domain Packs**: Stage 1a (`discover-plan` + `register-sources`) identifies authoritative institutions, databases, vertical press, and forums for any domain; hot domains auto-load optional packs (`resources/domain_packs/tech_ai_coding.yaml`). |
| Snippet-only skimming & brittle fetching | **Resilient Full-Text Extractor (`scripts/fetcher.py`)**: Per-domain latency-adaptive `DomainAutoThrottle`, `429/503` `Retry-After` backoff, adaptive main-content fingerprinting (`domain_fingerprints.json`), HTML `<table>` & CJK charset preservation, arXiv HTML5 / PDF fast-paths, `--respect-robots`, offline `--cache-html` / `--replay-cache`, and `fetcher.py links` (`sitemap.xml` + canonical LinkExtractor). |
| SEO spam & single-platform dominance | **7-Factor Scoring + Dedup + RRF (`scripts/scorer.py`)**: Intent-weighted 7-factor quality score, `Tier D` farm dropping, CJK/EN near-duplicate clustering, Reciprocal Rank Fusion (`K=60`), `<= 28%` root-domain cap, and 5-perspective × 4-archetype slot reservation. |
| Uncalibrated LLM grading | **Two-Stage 100-Point Scoring**: `RuleScore (0–50, deterministic Python)` + `SemanticScore (0–50, batched full-text LLM rubric, rigor capped <= 8.0 if unread)` → `S (85–100) / A (70–84) / B (55–69) / DROP (< 55)`. |
| Ephemeral one-off research | **Self-Evolving Source Flywheel (`scripts/registry_cli.py`)**: Nominates high-scoring domains with auto-detected RSS/Atom feeds, runs `health-check`, diffs recurring runs (`ledger.py diff`), and exports OPML 2.0. |
| Cluttered output directories | **Workspace Isolation & Auto `README.md` (`ledger.py finalize`)**: Keeps `<run_id>/` root limited to user deliverables + an auto-generated navigation `README.md`, isolating machine state (`*.jsonl`, `fulltexts/`, manifests) into `_workspace/` and cleaning ephemeral batch inputs (with 100% backward compatibility for legacy flat runs). |

---

## Installation & Quick Start

Compatible with **Antigravity**, **Claude Code**, **Cursor**, **Codex**, and any agent supporting the open [Agent Skills (`SKILL.md`)](https://agentskills.io) standard.

### 1. Install

**Via Skills CLI:**

```bash
npx skills add Eapp1e/deep-intel-curator
pip install pyyaml requests beautifulsoup4
```

**From source:**

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .                 # Core dependencies (zero paid API keys)
# pip install -e ".[full]"       # Optional: trafilatura, feedparser, httpx, yt-dlp
# pip install -e ".[scrapling]"  # Optional: Scrapling HTTP fetcher
```

<details>
<summary>Manual registration paths (Antigravity / Claude Code / Cursor / Codex)</summary>

- **Antigravity (Global)**: Symlink or copy this repository into `~/.gemini/config/skills/deep-intel-curator`
- **Antigravity / Codex / Cursor (Workspace)**: Place inside `.agents/skills/deep-intel-curator`
- **Claude Code**: Place inside `~/.claude/skills/deep-intel-curator` or `.claude/skills/deep-intel-curator`

</details>

### 2. Use in Conversation

Ask your agent directly:

- *"Use `deep-intel-curator` in `deep-dive` mode to research local-first AI knowledge base architectures in 2026 and render a bilingual visual HTML report."*
- *"Run `deep-intel-curator` in `radar` mode for high-signal developments in embodied AI over the past 14 days."*
- *"Use `deep-intel-curator` in `ultra` mode to evaluate vector databases for production RAG with adversarial counter-evidence."*
- *"Use `deep-intel-curator` in `source-hunt` mode to find and live-test the best primary sources for distributed systems, and export OPML."*

### 3. Standalone CLI Pipeline

<details>
<summary>Show full 9-step standalone CLI workflow</summary>

```bash
# 1. Initialize run with temporal anchor
python scripts/ledger.py init --topic "AI Agent Memory" --mode deep-dive --out-dir runs

# 2. Register 5-perspective query matrix
python scripts/ledger.py plan --run-dir runs/<run_id> --file examples/sample_plan.json

# 3. Harvest bilingual sources concurrently (auto-adapts to domain pack)
python scripts/harvester.py harvest --query "AI agent memory" --zh-query "AI 智能体记忆" --days 30 --limit 10 --run-dir runs/<run_id>

# 4. Deterministic rule score + RRF + Gate 1 (Breadth)
python scripts/scorer.py score --run-dir runs/<run_id>
python scripts/gate_check.py --stage breadth --run-dir runs/<run_id>

# 5. Extract clean full-text Markdown
python scripts/fetcher.py fetch --run-dir runs/<run_id>

# 6. Grade in archetype-balanced batches + Gate 2 (Coverage)
python scripts/ledger.py next-batch --run-dir runs/<run_id> --size 6 --include-preview
python scripts/ledger.py add-evidence --run-dir runs/<run_id> --file examples/sample_evidence_cards.json
python scripts/gate_check.py --stage coverage --run-dir runs/<run_id>

# 7. Export bibliography & synthesis brief into _workspace/, verify integrity + Gate 3 (Report)
python scripts/ledger.py export-bib --run-dir runs/<run_id> --out runs/<run_id>/_workspace/bib_appendix.md
python scripts/ledger.py export-brief --run-dir runs/<run_id> --out runs/<run_id>/_workspace/synthesis_brief.md
python scripts/ledger.py verify-integrity --run-dir runs/<run_id>
python scripts/gate_check.py --stage report --run-dir runs/<run_id> --report runs/<run_id>/report.md

# 8. Render bilingual standalone HTML report, export AI Handoff & finalize clean run directory
python scripts/visualizer.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
python scripts/ledger.py export-ai --run-dir runs/<run_id> --format md --out runs/<run_id>/ai_handoff.md
python scripts/ledger.py finalize --run-dir runs/<run_id>

# 9. Source flywheel: profile, nominate, health-check, list/diff runs & OPML 2.0
python scripts/registry_cli.py profile
python scripts/registry_cli.py nominate --run-dir runs/<run_id>
python scripts/registry_cli.py health-check
python scripts/ledger.py list-runs --out-dir runs
python scripts/ledger.py diff --old runs/<prev_run_id> --new runs/<run_id> --format md
python scripts/registry_cli.py export-opml --out curated_sources.opml
```

</details>

---

## Operating Modes

| Mode | Best For | Min Independent Families | Key Deliverable |
| :--- | :--- | :---: | :--- |
| `deep-dive` *(default)* | Technical, product, or industry research requiring breadth, primary sources, and counter-evidence | ≥ 12 *(≥ 30% primary, ≥ 2 counter)* | Citation-verified report + source transparency + gap disclosure |
| `ultra` | High-stakes due diligence or architectural decisions | ≥ 20 + parallel subagents + red-team pass | Full evidence audit trail + adversarially reviewed report + visual HTML |
| `radar` | Recent 7–30 day news, releases, and community trends *(14-day half-life)* | ≥ 8 | High-signal ranked digest with cross-source corroboration |
| `source-hunt` | Finding and live-testing the best blogs, feeds, repos, and channels for a domain | ≥ 15 live-verified sources | S/A/B tiered source map + OPML 2.0 file |

---

## Progressive Enhancement

Runs out of the box with zero paid API keys; optional adapters activate automatically when configured.

| Tier | Configuration | Capabilities |
| :--- | :--- | :--- |
| **L0 — Zero Config** *(default)* | None | Host web search + keyless OpenAlex (250M+ scholarly works), HN, arXiv, GitHub, Reddit, V2EX, Juejin, Dev.to, built-in RSS/Atom (`rsshub://` supported via `profile.yaml`), plus arXiv HTML5 / adaptive `BeautifulSoup` / `trafilatura` / Jina Reader fallback |
| **L1 — Optional Adapters** | Any of `SEARXNG_URL`, `TAVILY_API_KEY`, `EXA_API_KEY`, `BRAVE_API_KEY`, `GITHUB_TOKEN`; optional `scrapling` (`--use-scrapling`) or `crawl4ai` (`--use-crawl4ai`) | Auto-enabled by `harvester.py --channels default`; `fetcher.py` supports `--respect-robots`, `--cache-html` / `--replay-cache`, and `fetcher.py links` (`sitemap.xml` + canonical LinkExtractor) |
| **L2 — Ecosystem** | Standard RSS / OPML & host MCP servers | OPML 2.0 import/export with Folo or RSSHub; optional pairing with external MCP servers (e.g., Firecrawl, TrendRadar) |

---

## Repository Layout

Follows the [Agent Skills (`agentskills.io`)](https://agentskills.io) progressive-disclosure structure: lean `SKILL.md` entry point (< 230 lines), deterministic scripts, on-demand playbooks, compact YAML configs, and separated static web assets.

```text
deep-intel-curator/
├── SKILL.md                         # Skill entry point (progressive disclosure)
├── README.md / README.zh-CN.md      # English & Chinese documentation
├── assets/                          # Runtime web assets (inlined into zero-CDN HTML)
│   ├── icon.svg                     # Brand vector icon & HTML favicon
│   ├── report.css                   # 5-theme WCAG AA editorial stylesheet
│   └── report.js                    # Bilingual i18n, TOC dividers, theme & export controller
├── scripts/                         # Zero-key Python pipeline
│   ├── _common.py                   # Canonical URL/DOI/arXiv hashing, CJK similarity, security & CLI helpers
│   ├── ledger.py                    # Atomic run state machine, evidence ledger & AI handoff CLI
│   ├── harvester.py                 # Concurrent bilingual L0 + L1 multi-source harvester
│   ├── fetcher.py                   # Full-text extractor (AutoThrottle, adaptive BS4, SSRF defense)
│   ├── scorer.py                    # 7-factor intent scoring, CJK/EN dedup, RRF & root-domain cap
│   ├── gate_check.py                # Tri-stage hard gates (breadth -> coverage -> report)
│   ├── visualizer.py                # Bilingual 5-theme single-file HTML report generator
│   └── registry_cli.py              # Source discovery, 7-factor matrix, health-check & OPML 2.0
├── references/                      # On-demand mode playbooks, scoring rubric & report templates
├── resources/                       # Compact universal configs + extensible domain_packs/
├── examples/                        # Sample JSON contracts (plan, discovered sources, evidence cards)
├── docs/images/                     # README screenshots
└── tests/
    └── test_pipeline.py             # 31-test unit, security, Skill-contract & end-to-end suite
```

---

## Security

Outbound fetching enforces SSRF and scheme validation across redirects (blocking loopback, RFC 1918 private ranges, cloud metadata endpoints, and literal `198.18.0.0/15` targets). Fetched content undergoes zero-width/bidi normalization and bilingual prompt-injection scanning, is isolated inside `<untrusted_source_data>` delimiters with embedded closing-tag neutralization, and requires explicit disclosure in the final report when an injection-flagged source is cited. Visual HTML reports sanitize untrusted payloads and unsafe URI schemes with verified WCAG AA contrast across all 10 palettes. See [SECURITY.md](./SECURITY.md).

---

## Testing & Contributing

```bash
pip install -e ".[dev]"
pytest -v
```

Contributions—particularly domain accelerator packs under `resources/domain_packs/` and keyless vertical collectors—are welcome. See [CONTRIBUTING.md](./CONTRIBUTING.md).

---

## License & Acknowledgments

MIT License. See [LICENSE](./LICENSE).

Informed by open-source research, fusion, extraction, and agent-verification patterns from `mvanhorn/last30days-skill`, `bytedance/deer-flow`, `affaan-m/ECC`, `obra/superpowers`, `D4Vinci/Scrapling`, `assafelovic/gpt-researcher`, and `LearningCircuit/local-deep-research`. See [NOTICE](./NOTICE) for full attributions.
