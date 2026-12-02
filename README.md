<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="76" height="76" />

# Deep Intel Curator

**An Anti-Laziness Agent Skill for Multi-Source Discovery, Resilient Extraction, Two-Stage Scoring, Citation-Verified Synthesis & Bilingual Visual Reports**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skills%20(SKILL.md)-10B981.svg)](./SKILL.md)
[![Zero API Keys](https://img.shields.io/badge/Paid%20API%20Keys-Zero%20Required-F59E0B.svg)](#progressive-enhancement-zero-paid-keys-by-default)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

**English** | [简体中文](./README.zh-CN.md)

[Product Showcase](#-product-showcase) · [Why It Works](#-why-deep-intel-curator) · [Quick Start](#-quick-start) · [Modes](#-operating-modes) · [Architecture](#-architecture) · [Security](#-security--untrusted-content-defense)

<br />

<img src="./docs/images/report-en-dark.png" alt="Deep Intel Curator — Editorial Dark Report with Right-Aligned Language Toggle and Collapsible TOC" width="100%" />

<sub><em>Zero-CDN standalone HTML report generated from a real run: adaptive typography, clickable <code>[E#]</code> citation verification, whisper-quiet collapsible TOC, 5 themes &amp; instant <code>EN / 中</code> switching.</em></sub>

</div>

---

## ✨ Product Showcase

Every verified research run can be delivered not only as clean Markdown, but also as a **zero-CDN, single-file offline HTML editorial report** and a **structured AI Handoff package** ready to feed into any downstream LLM or agent.

### 1. Bilingual Editorial Reading (`Report / 正文`) — 5 Themes · Adaptive Screen · Whisper-Quiet TOC

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/report-en-dark.png" alt="English Dark Report" />
      <p align="center"><sub><b>English · Paper Dark · Right TOC</b> — Clean serif prose focused strictly on research findings, clickable <code>[E#]</code> citations, and right-aligned <code>中 / EN</code> switch.</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/report-zh-light.png" alt="Chinese Light Report with Left TOC" />
      <p align="center"><sub><b>Chinese · Paper Light · Left TOC</b> — One-click bilingual switch (UI, charts, and dual-language body via companion <code>report_en.md</code>/<code>report_zh.md</code>), swappable Left/Right TOC &amp; borderless drag/click dividers.</sub></p>
    </td>
  </tr>
</table>

- **Instant `EN / 中` Switching**: Topbar right-edge toggle persists in `localStorage`, flipping 100% of UI chrome, SVG `<tspan>` chart labels, KPIs, filters, popovers, and—when a companion `report_en.md` / `report_zh.md` exists—the full report prose, TOC, Insights, and Audit tabs.
- **Built for Every Display**: Viewport-adaptive fluid typography + 1-click **Page Size** switcher (`Standard / Wide / Full`) so 27"+ external monitors read comfortably without zooming.
- **Minimalist Controls**: Collapsed single-dot **5-Theme Picker** (`paper`, `swiss`, `nordic`, `sepia`, `mono`), Light/Dark/System toggle, custom embedded SVG favicon, and print-to-PDF layout.
- **Ultra-Clean TOC Dividers**: Swap TOC between Left and Right; drag the hairline center vertical divider to resize or click it to collapse/expand; click/drag the horizontal line under the TOC heading to tuck away the header bar.

### 2. Report-Content Visual Analytics (`Insights / 洞察`) & Unified Source Intelligence (`Sources / 信源`)

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/insights-dashboard.png" alt="Insights Visual Analytics Tab" />
      <p align="center"><sub><b>Insights (洞察)</b> — Dedicated to <i>report content itself</i>: Key Takeaway cards, auto-extracted Quantitative Metrics (click to jump to prose), Section Depth &amp; Citation Density, Key Concepts, and a Comparison Tables Hub.</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/sources-analytics.png" alt="Sources Analytics & Evidence Ledger Tab" />
      <p align="center"><sub><b>Sources (信源)</b> — All source analytics consolidated with the searchable Evidence Ledger: 5 KPI cards, Rule-vs-Semantic Quadrant, 4-Archetype Donut, 5-Perspective Radar, clickable 5×4 Heatmap, Timeline, Top-12 bars &amp; CSV export.</sub></p>
    </td>
  </tr>
</table>

### 3. Governance Audit (`Audit / 审计`) & 1-Click AI Handoff Export

<img src="./docs/images/audit-ai-handoff.png" alt="Audit Tab and AI Handoff Export Dropdown in Nordic Light Theme" width="100%" />

- **Distraction-Free Separation**: Counterevidence matrices, blind spots, screening funnel, dropped-source logs, retrieval hops, and raw Markdown bibliographies are automatically relocated into **`Audit / 审计`** so the main Report view stays laser-focused on conclusions.
- **Hand Off Research to Any Other AI**: Click the topbar **AI Handoff** button (or run `ledger.py export-ai --format md|json`) to download or copy an XML-delimited Markdown context (`.md`) or machine-readable `.json` schema with verified claims, `[E#]` URL mappings, and explicit gap notes—ready to paste straight into another AI chat or agent workflow.

---

## 🎯 Why Deep Intel Curator?

Asking an AI agent directly to *"search and summarize topic X"* routinely triggers two structural failures: **retrieval laziness** (1–2 shallow queries, judging pages from 2-line snippets, skipping primary docs and counter-evidence) and **context degradation** (SEO content farms, syndicated duplicates, and raw HTML flooding the prompt).

**Deep Intel Curator** replaces wishful prompting with **deterministic Python engineering guardrails**:

| Common Failure Mode | Engineering Fix in `deep-intel-curator` |
| :--- | :--- |
| **Domain lock-in & shallow angle** | **Universal Dynamic Source Discovery + Domain Packs**: Automatically discovers authoritative institutions, databases, vertical press, and practitioner forums for *any* domain (`finance`, `medicine`, `law`, `design`, etc.), while hot domains auto-load optional packs like `resources/domain_packs/tech_ai_coding.yaml`. |
| **Snippet-only skimming & brittle scraping** | **Scrapling-Inspired Resilient Full-Text Fetcher (`fetcher.py`)**: Per-domain latency-adaptive `DomainAutoThrottle`, `429/503` `Retry-After` backoff, adaptive structural main-content fingerprinting (`domain_fingerprints.json`), HTML `<table>` & CJK charset preservation, arXiv HTML5 / PDF fast-paths, `--respect-robots`, offline `--cache-html`/`--replay-cache`, and `fetcher.py links` (`sitemap.xml` + canonical LinkExtractor). |
| **SEO farms & single-platform bias** | **7-Factor Intent-Weighted Scoring + CJK/EN Dedup + RRF + Root-Domain Cap (`scorer.py`)**: Evaluates 7 quality factors, drops `Tier D` content farms, fuses streams via Reciprocal Rank Fusion (`K=60`), caps any root domain at `<= 28%` of Top-K, and reserves slots across all 5 perspectives × 4 archetypes. |
| **Uncalibrated LLM scoring** | **Two-Stage Explainable 100-Point Scoring**: `RuleScore (0–50, deterministic Python)` + `SemanticScore (0–50, batched fulltext LLM rubric)` → strict `S / A / B / DROP` tiers. |
| **Premature wrap-up & hallucinated citations** | **Tri-Stage Hard Gates (`gate_check.py`)**: `--stage breadth` enforces pre-fetch breadth; `--stage coverage` triggers targeted Delta searches on gaps; `--stage report` blocks fabricated `[E#]` IDs, truncation placeholders, and undisclosed prompt injections. |
| **One-off disposable runs** | **Self-Evolving Source Flywheel (`registry_cli.py`)**: Nominates newly discovered S/A domains with auto-detected RSS/Atom feeds, runs `health-check`, diffs recurring runs (`ledger.py diff`), and exports OPML 2.0. |

---

## ⚡ Quick Start

Follows the open **[Agent Skills (`SKILL.md`)](https://agentskills.io)** specification—works seamlessly with **Antigravity**, **Claude Code**, **Cursor**, **Codex**, and any `SKILL.md`-compatible agent.

### 1. Install the Skill

**Option A — One-command install via Skills CLI (Recommended):**

```bash
npx skills add Eapp1e/deep-intel-curator
pip install pyyaml requests beautifulsoup4
```

**Option B — Clone & install locally (with optional full extraction extras):**

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .            # Core (zero paid keys)
# pip install -e ".[full]"  # Optional: trafilatura, feedparser, httpx, yt-dlp
# pip install -e ".[scrapling]"  # Optional: Scrapling HTTP fetcher
```

<details>
<summary><b>Manual skill registration paths (Antigravity / Claude Code / Cursor / Codex)</b></summary>

- **Antigravity (Global)**: Symlink or copy this repository into `~/.gemini/config/skills/deep-intel-curator`
- **Antigravity / Codex / Cursor (Workspace)**: Place inside `.agents/skills/deep-intel-curator`
- **Claude Code**: Place inside `~/.claude/skills/deep-intel-curator` or `.claude/skills/deep-intel-curator`

</details>

### 2. Trigger Naturally in Conversation

Once installed, just ask your agent:

- *"Use `deep-intel-curator` in `deep-dive` mode to research local-first AI knowledge base architectures in 2026 and generate a bilingual visual HTML report."*
- *"Run `deep-intel-curator` in `radar` mode for high-signal developments in embodied AI over the past 14 days."*
- *"Use `deep-intel-curator` in `ultra` mode to evaluate vector database architectures for production RAG, including adversarial counter-evidence."*
- *"Use `deep-intel-curator` in `source-hunt` mode to find and live-test the best primary sources for distributed systems, and export an OPML file."*

### 3. Direct Standalone CLI Pipeline

<details>
<summary><b>Expand full 9-step standalone CLI reference</b></summary>

```bash
# 1. Initialize run with temporal anchor
python scripts/ledger.py init --topic "AI Agent Memory" --mode deep-dive --out-dir runs

# 2. Register 5-perspective query matrix (rejects missing perspectives)
python scripts/ledger.py plan --run-dir runs/<run_id> --file examples/sample_plan.json

# 3. Harvest bilingual vertical sources in one concurrent call (auto-adapts to domain pack)
python scripts/harvester.py harvest --query "AI agent memory" --zh-query "AI 智能体记忆" --days 30 --limit 10 --run-dir runs/<run_id>

# 4. Deterministic 7-factor rule score + dedup + RRF + Top-K + Gate 1 (Breadth Gate)
python scripts/scorer.py score --run-dir runs/<run_id>
python scripts/gate_check.py --stage breadth --run-dir runs/<run_id>

# 5. Extract clean fulltext Markdown (arXiv HTML5, AutoThrottle, adaptive BS4, SSRF & injection defense)
python scripts/fetcher.py fetch --run-dir runs/<run_id>

# 6. Fetch archetype-balanced grading batches, log Stage 3b evidence cards & run Gate 2 (Coverage Gate)
python scripts/ledger.py next-batch --run-dir runs/<run_id> --size 6 --include-preview
python scripts/ledger.py add-evidence --run-dir runs/<run_id> --file examples/sample_evidence_cards.json
python scripts/gate_check.py --stage coverage --run-dir runs/<run_id>

# 7. Export bibliography + synthesis brief, verify ledger integrity & run Gate 3 (Report Audit Gate)
python scripts/ledger.py export-bib --run-dir runs/<run_id> --out runs/<run_id>/bib_appendix.md
python scripts/ledger.py export-brief --run-dir runs/<run_id> --out runs/<run_id>/synthesis_brief.md
python scripts/ledger.py verify-integrity --run-dir runs/<run_id>
python scripts/gate_check.py --stage report --run-dir runs/<run_id> --report runs/<run_id>/report.md

# 8. Render bilingual 5-theme visual HTML report (auto-detects companion report_en.md / report_zh.md) & AI Handoff
python scripts/visualizer.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
python scripts/ledger.py export-ai --run-dir runs/<run_id> --format md --out runs/<run_id>/ai_handoff.md

# 9. Source flywheel: profile, nominate new domains, feed health-check, list/diff runs & OPML 2.0 export
python scripts/registry_cli.py profile
python scripts/registry_cli.py nominate --run-dir runs/<run_id>
python scripts/registry_cli.py health-check
python scripts/ledger.py list-runs --out-dir runs
python scripts/ledger.py diff --old runs/<prev_run_id> --new runs/<run_id> --format md
python scripts/registry_cli.py export-opml --out curated_sources.opml
```

</details>

---

## 🧭 Operating Modes

| Mode | Best For | Min Independent Families | Key Output |
| :--- | :--- | :---: | :--- |
| **`deep-dive`** *(default)* | Thorough technical, product, or industry research requiring breadth, primary sources & counter-evidence | ≥ 12 *(≥ 30% primary, ≥ 2 counter)* | Citation-verified report + source transparency + gap disclosure |
| **`ultra`** | High-stakes due diligence or architectural decisions | ≥ 20 + parallel subagents + red-team pass | Full evidence audit trail + adversarially reviewed report + visual HTML |
| **`radar`** | Recent 7–30 day news, releases & community trends *(14-day half-life)* | ≥ 8 | High-signal ranked digest with cross-source corroboration |
| **`source-hunt`** | Discovering and live-testing the best blogs, feeds, repos & channels for a domain | ≥ 15 live-verified sources | S/A/B tiered source map + OPML 2.0 subscription file |

---

## 🏗️ Architecture

```mermaid
flowchart TD
    S0["Stage 0: Temporal Anchor & Profile"] --> S1["Stage 1a/1b: Dynamic Source Discovery\n& 5-Perspective Breadth Matrix"]
    S1 --> S2A["Channel A: Zero-Key Multi-Source Harvester\n(OpenAlex / HN / arXiv / GitHub / Reddit / V2EX / Juejin / RSS)"]
    S1 --> S2B["Channel B: Bilingual Open Web Search\n(Host Web Search / Parallel Subagents)"]
    S2A --> INGEST["ledger.py ingest: Canonical DOI/arXiv/URL Merge"]
    S2B --> INGEST
    INGEST --> S3A["Stage 3a: 7-Factor Intent Rule Score (0–50)\nBlacklist + CJK/EN Dedup + RRF + Root-Domain Cap"]
    S3A --> GATE0{"Gate 1: Breadth Hard Gate\n(gate_check.py --stage breadth)"}
    GATE0 -->|"Exit 2: Broaden"| S2B
    GATE0 -->|"Exit 0: Pass"| FETCH["fetcher.py: Full-Text Markdown + AutoThrottle\n+ Adaptive Parsing + SSRF & Injection Defense"]
    FETCH --> S3B["Stage 3b: Archetype-Balanced Batched Grading (0–50)\nledger.py next-batch -> Evidence Cards (E1..En)"]
    S3B --> GATE1{"Gate 2: Coverage Hard Gate\n(gate_check.py --stage coverage)"}
    GATE1 -->|"Exit 2: Gaps Found (max 2 rounds)"| DELTA["Targeted Delta Search"]
    DELTA --> S2B
    GATE1 -->|"Exit 0: Pass"| S5["Stage 5: Evidence-Grounded Synthesis\n(export-brief + Red-Team Critique in ultra mode)"]
    S5 --> GATE2{"Gate 3: Report Hard Gate\n(gate_check.py --stage report)"}
    GATE2 -->|"Exit 1: Fix & Retry (max 3 rounds)"| S5
    GATE2 -->|"Exit 0: Verified"| S6["Stage 6: Delivery + Bilingual Visual HTML\n+ AI Handoff (.md/.json) + Source Flywheel (OPML 2.0)"]
```

### Two-Stage Explainable Scoring (0–100)

$$\text{TotalScore}(0\text{–}100) = \text{RuleScore}_{\text{Python}}(0\text{–}50) + \text{SemanticScore}_{\text{LLM}}(0\text{–}50)$$

- **Stage 3a — Deterministic Rule Score (`scripts/scorer.py`, 0–50)**: 7-factor intent-weighted source quality (`0–20`) + dynamic half-life recency (`0–10`, $H=14\text{d}$ for `radar`, $180\text{d}$ for `deep-dive`/`ultra`) + RRF fusion (`K=60`) & per-platform $\log(1+x)$ normalized engagement (`0–15`) + signal density (`0–5`).
- **Stage 3b — Fulltext LLM Semantic Score (`references/scoring-rubric.md`, 0–50)**: Information Gain (`0–20`) + Evidence Rigor (`0–15`, capped `<= 8.0` if fulltext unread) + Depth & Actionability (`0–15`).
- **Grades**: **S** (`85–100`) · **A** (`70–84`) · **B** (`55–69`) · **DROP** (`< 55`).

---

## 🔌 Progressive Enhancement (Zero Paid Keys by Default)

| Tier | Configuration | Capabilities |
| :--- | :--- | :--- |
| **L0 — Zero Config** *(default)* | No API keys needed | Host web search + keyless **OpenAlex** (250M+ scholarly works) / HN / arXiv / GitHub / Reddit / V2EX / Juejin / Dev.to / built-in RSS & Atom (`rsshub://` supported via `profile.yaml`) + arXiv HTML5 / adaptive `BeautifulSoup` / `trafilatura` / Jina Reader fallback |
| **L1 — Optional Env Adapters** | Set any of `SEARXNG_URL`, `TAVILY_API_KEY`, `EXA_API_KEY`, `BRAVE_API_KEY`, `GITHUB_TOKEN`; optional `scrapling` (`--use-scrapling`) / `crawl4ai` (`--use-crawl4ai`) | Auto-detected by `harvester.py --channels default` for higher recall; `fetcher.py` supports `--respect-robots`, `--cache-html`/`--replay-cache`, and `fetcher.py links` (`sitemap.xml` & canonical LinkExtractor) |
| **L2 — Ecosystem Integrations** | Standard RSS/OPML & host-level MCP servers | Import/export OPML 2.0 with **Folo** / **RSSHub**; optionally pair with external MCP servers (e.g. **Firecrawl**, **TrendRadar**) |

---

## 📂 Clean Repository Structure

Designed strictly around the **[Agent Skills (`agentskills.io`)](https://agentskills.io)** progressive-disclosure standard—lightweight `SKILL.md` entry point (< 230 lines), deterministic scripts, on-demand mode playbooks, compact YAML configs, and separated static web assets:

```text
deep-intel-curator/
├── SKILL.md                         # Primary Agent Skill entry point (progressive disclosure)
├── README.md / README.zh-CN.md      # Bilingual showcase documentation
├── assets/                          # Runtime assets (inlined at render time for zero-CDN HTML)
│   ├── icon.svg                     # Brand vector icon & HTML favicon
│   ├── report.css                   # 5-theme WCAG AA editorial stylesheet
│   └── report.js                    # Bilingual i18n, TOC dividers, theme & export controller
├── scripts/                         # Deterministic zero-key Python pipeline
│   ├── _common.py                   # Canonical URL/DOI/arXiv hashing, CJK similarity, security & CLI utils
│   ├── ledger.py                    # Atomic run state machine, evidence ledger & AI handoff CLI
│   ├── harvester.py                 # Concurrent bilingual L0 + L1 multi-source harvester
│   ├── fetcher.py                   # Resilient fulltext extractor (AutoThrottle, adaptive BS4, SSRF defense)
│   ├── scorer.py                    # 7-factor intent scoring, CJK/EN dedup, RRF & root-domain cap
│   ├── gate_check.py                # Tri-stage hard gates (breadth -> coverage -> report)
│   ├── visualizer.py                # Bilingual 5-theme single-file HTML report generator
│   └── registry_cli.py              # Source discovery, 7-factor matrix, feed health-check & OPML 2.0
├── references/                      # On-demand mode playbooks, scoring rubric & report templates
├── resources/                       # Compact universal configs + extensible domain_packs/
├── examples/                        # Sample JSON contracts (plan, discovered sources, evidence cards)
├── docs/images/                     # README showcase screenshots
└── tests/
    └── test_pipeline.py             # 31-test unit, security, Skill-contract & end-to-end suite
```

---

## 🛡️ Security & Untrusted Content Defense

Outbound fetching enforces SSRF/scheme validation (blocking loopback, RFC 1918 private ranges, cloud metadata endpoints, and literal `198.18.0.0/15` targets across redirects). All externally fetched pages undergo zero-width/bidi normalization and bilingual prompt-injection scanning, are isolated inside `<untrusted_source_data>` boundaries with embedded closing-tag neutralization, and require explicit disclosure in the final report whenever an injection-flagged source is cited. Visual HTML reports sanitize untrusted payloads and unsafe URI schemes with verified WCAG AA contrast across all 10 palettes. See [SECURITY.md](./SECURITY.md) for details.

---

## 🧪 Testing & Contributing

```bash
pip install -e ".[dev]"
pytest -v
```

Contributions—especially new domain accelerator packs under `resources/domain_packs/` and keyless vertical collectors—are welcome! See [CONTRIBUTING.md](./CONTRIBUTING.md).

---

## 📄 License & Acknowledgments

Released under the [MIT License](./LICENSE).

This project integrates proven research, fusion, extraction, and agent-verification patterns from the open-source ecosystem—including `mvanhorn/last30days-skill`, `bytedance/deer-flow`, `affaan-m/ECC`, `obra/superpowers`, `D4Vinci/Scrapling`, `assafelovic/gpt-researcher`, and `LearningCircuit/local-deep-research`. See [NOTICE](./NOTICE) for full attributions.
