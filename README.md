<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="72" height="72" />

# Deep Intel Curator

**An Anti-Laziness Agent Skill for Multi-Source Information Discovery, Filtering, Two-Stage Scoring, and Citation-Verified Synthesis**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skill](https://img.shields.io/badge/Standard-Agent%20Skills%20(SKILL.md)-10B981.svg)](./SKILL.md)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

**English** | [简体中文](./README.zh-CN.md)

</div>

---

## Why Deep Intel Curator?

Asking an AI agent directly to "search and summarize topic X" often leads to two structural failure modes:

- **Retrieval Laziness**: Running 1–2 shallow queries, judging pages from 2-line search snippets, skipping primary documentation or counter-evidence, and stopping prematurely.
- **Context Degradation**: Flooding the model's context window with SEO content farms, syndicated duplicates, and raw HTML—causing hallucinated citations, confirmation bias, and superficial conclusions.

**Deep Intel Curator** fixes this with **deterministic engineering guardrails** instead of wishful prompting:

| Failure Mode | Deterministic Fix in `deep-intel-curator` |
| :--- | :--- |
| Shallow single-angle search & domain lock-in | **Universal Dynamic Source Discovery + Optional Domain Packs**: Instead of hardcoding vertical platforms into the core, Stage 1a (`registry_cli.py discover-plan` + `ledger.py register-sources`) automatically discovers authoritative bodies, databases, vertical press, and practitioner communities for **any** field (finance, medicine, law, consumer, humanities, etc.), while hot domains like AI/Tech/Academic/Coding auto-load `resources/domain_packs/tech_ai_coding.yaml` (`GitHub`, `Hugging Face`, `arXiv`, `OpenReview`, `Linux.do`, `V2EX`, `HN`, etc.) |
| Snippet-only skimming | **Tiered Full-Text Extraction** (`fetcher.py` saves clean Markdown on disk and tracks `fulltext_read` ratio inside the coverage gate) |
| SEO farms & single-platform dominance | **Intent-Weighted 7-Factor Scoring + CJK/EN Dedup + RRF + Root-Domain Cap** (`scorer.py` evaluates authority, comprehensiveness, discussion volume, info volume, signal-to-noise, timeliness, and verifiability; penalizes clickbait/affiliate spam; caps any single root platform at ≤ 28% of Top-K; and reserves slots across all 5 perspectives & 4 archetypes) |
| Uncalibrated LLM scoring | **Two-Stage Explainable 100-Point Scoring** (0–50 deterministic Python rule score + 0–50 fulltext LLM semantic rubric) |
| Premature wrap-up & hallucinated links | **Tri-Stage Hard Verification Gates** (`gate_check.py`: `--stage breadth` enforces pre-fetch breadth; `--stage coverage` forces Delta search on gaps; `--stage report` blocks hallucinated `[E#]` IDs, truncation placeholders, and undisclosed prompt injections) |
| Ephemeral one-off research | **Self-Evolving Source Flywheel** (`registry_cli.py` nominates newly discovered S/A-tier domains for promotion into `sources_registry.yaml` with OPML 2.0 export) |
| Plain text walls hard to review, share, or hand off to other AIs | **Optional Minimalist Bilingual Multi-Theme Visual HTML Report & AI Handoff Export** (`visualizer.py` inlines `assets/report.css` & `assets/report.js` into a zero-CDN, viewport-adaptive editorial report with 1-click **ZH/EN switching** [`EN`/`中`, auto-detecting companion `report_en.md`/`report_zh.md` for full dual-language prose/TOC/Insights alongside bilingual UI & SVG charts], 1-click Page Size switcher `标准/宽屏/铺满`, distraction-free Report view `正文 / Report` featuring Left/Right switchable TOC with whisper-quiet vertical & horizontal dividers, report-content Visual Analytics tab `洞察 / Insights`, unified `信源 / Sources` tab with source charts + filterable Evidence Cards & CSV export, `审计 / Audit` tab for relocated counterevidence/blind-spots/drops/hops, single-dot 5-theme picker `paper|swiss|nordic|sepia|mono`, embedded SVG favicon, and 1-click **AI Handoff Export** via `ledger.py export-ai` / topbar button) |

---

## Architecture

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
    GATE0 -->|"Exit 0: Pass"| FETCH["fetcher.py: Full-Text Markdown (arXiv HTML5 / PDF / HTML)\n+ SSRF Defense & Stealth Prompt-Injection Scan"]
    FETCH --> S3B["Stage 3b: Archetype-Balanced Batched Grading (0–50)\nledger.py next-batch -> Evidence Cards (E1..En)"]
    S3B --> GATE1{"Gate 2: Coverage Hard Gate\n(gate_check.py --stage coverage)"}
    GATE1 -->|"Exit 2: Gaps Found (max 2 rounds)"| DELTA["Targeted Delta Search"]
    DELTA --> S2B
    GATE1 -->|"Exit 0: Pass"| S5["Stage 5: Evidence-Grounded Synthesis\n(export-brief + Red-Team Critique in ultra mode)"]
    S5 --> GATE2{"Gate 3: Report Hard Gate\n(gate_check.py --stage report)"}
    GATE2 -->|"Exit 1: Fix & Retry (max 3 rounds)"| S5
    GATE2 -->|"Exit 0: Verified"| S6["Stage 6: Delivery + Optional 5-Theme Visual HTML\n+ Source Nomination (OPML 2.0) & Run Diff"]
```

---

## Operating Modes

| Mode | Best For | Min Independent Domains | Key Output |
| :--- | :--- | :---: | :--- |
| **`deep-dive`** *(default)* | Thorough technical, product, or industry research requiring breadth, primary sources, and counter-evidence | ≥ 12 (≥ 30% primary, ≥ 2 counter) | Citation-verified synthesis report + transparent source scoring table + gap disclosure |
| **`ultra`** | High-stakes due diligence or architectural decisions | ≥ 20 + parallel subagents + red-team pass | Full evidence audit trail + adversarially reviewed decision report |
| **`radar`** | Recent 7–30 day news, releases, and community trends (14-day recency half-life) | ≥ 8 | High-signal ranked digest with cross-source corroboration |
| **`source-hunt`** | Discovering and live-testing the best blogs, feeds, repos, and channels for a domain | ≥ 15 live-verified sources | S/A/B tiered source map + OPML 2.0 export |

---

## Two-Stage Explainable Scoring (0–100)

$$\text{TotalScore}(0\text{–}100) = \text{RuleScore}_{\text{Python}}(0\text{–}50) + \text{SemanticScore}_{\text{LLM}}(0\text{–}50)$$

- **Stage 3a — Deterministic Rule Score (`scripts/scorer.py`, 0–50)**:
  - **7-Factor Intent-Weighted Source Quality (0–20)**: Combines universal core weights (`resources/source_matrix.yaml`), dynamically discovered domain authorities (`discovered_sources.json`), optional hot-domain accelerator packs (`resources/domain_packs/tech_ai_coding.yaml`), and `domain_tiers.yaml` across authority, comprehensiveness, discussion volume, info volume, signal-to-noise, timeliness, and verifiability; `Tier D` content farms auto-dropped.
  - **Dynamic Half-Life Recency (0–10)**: $10 \times 2^{-\Delta t / H}$ (`radar`: $H=14\text{d}$; `deep-dive`/`ultra`: $H=180\text{d}$).
  - **RRF Fusion & Normalized Engagement (0–15)**: Reciprocal Rank Fusion ($K=60$) across streams + per-platform $\log(1+x)$ normalized engagement (with fair neutral parity for no-vote academic/official sources).
  - **Signal Density (0–5)**: Rewards concrete numbers/benchmarks/primary artifacts and penalizes clickbait and affiliate/promo spam.
- **Stage 3b — Fulltext LLM Semantic Score (`references/scoring-rubric.md`, 0–50)**:
  - **Information Gain (0–20)** + **Evidence Rigor (0–15)** + **Depth & Actionability (0–15)**.
- **Grades**: **S** (85–100, core pillar) · **A** (70–84, strong support) · **B** (55–69, background context) · **DROP** (< 55, logged in drop summary).

---

## Installation

`deep-intel-curator` follows the open **Agent Skills (`SKILL.md`)** specification and works with **Antigravity**, **Claude Code**, **Cursor**, **Codex**, and any `SKILL.md`-compatible agent harness.

### 1. Clone & Install Core Dependencies

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .
```

Optional full extraction & feed extras (`trafilatura`, `feedparser`, `httpx`, `yt-dlp`):

```bash
pip install -e ".[full]"
```

### 2. Register the Skill in Your Agent

- **Antigravity (Global)**: Symlink or copy this repository into `~/.gemini/config/skills/deep-intel-curator`
- **Antigravity / Codex / Cursor (Workspace)**: Place inside `.agents/skills/deep-intel-curator`
- **Claude Code**: Place inside `~/.claude/skills/deep-intel-curator` or `.claude/skills/deep-intel-curator`

---

## Quick Start

### In Conversation (Agent Mode)

Once installed, simply ask your AI agent naturally:

- *"Use `deep-intel-curator` in `deep-dive` mode to research local-first AI knowledge base architectures in 2026."*
- *"Run `deep-intel-curator` in `radar` mode for high-signal developments in embodied AI over the past 14 days."*
- *"Use `deep-intel-curator` in `source-hunt` mode to find and vet the best primary sources for distributed systems, and export an OPML file."*

### Direct CLI Pipeline Usage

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

# 5. Extract clean fulltext Markdown (incl. arXiv HTML5 fast-path, PDF/RSS/date discovery & SSRF/injection defense)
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

# 8. (Optional) Generate minimalist bilingual 5-theme visual HTML report & structured AI Handoff package (.md / .json)
#    (Place report_en.md or report_zh.md alongside report.md, or pass --report-en / --lang auto|zh|en)
python scripts/visualizer.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
python scripts/ledger.py export-ai --run-dir runs/<run_id> --format md --out runs/<run_id>/ai_handoff.md

# 9. Nominate new domains (with auto-detected RSS feeds), health-check feeds, list/diff runs & export OPML 2.0
python scripts/registry_cli.py profile
python scripts/registry_cli.py nominate --run-dir runs/<run_id>
python scripts/registry_cli.py health-check
python scripts/ledger.py list-runs --runs-root runs
python scripts/ledger.py diff --old runs/<prev_run_id> --new runs/<run_id> --format md
python scripts/registry_cli.py export-opml --out curated_sources.opml
```

---

## Progressive Enhancement (Zero Paid Keys by Default)

| Tier | Configuration | Capabilities |
| :--- | :--- | :--- |
| **L0 — Zero Config** *(default)* | No API keys needed | Host agent web search + keyless **OpenAlex** (250M+ all-domain scholarly works) / HN / arXiv / GitHub / Reddit / V2EX / Juejin / Dev.to / built-in RSS & Atom (`rsshub://` supported via `profile.yaml`) + arXiv HTML5 / `BeautifulSoup` / `trafilatura` / Jina Reader fallback |
| **L1 — Optional Env Adapters** | Set any of `SEARXNG_URL`, `TAVILY_API_KEY`, `EXA_API_KEY`, `BRAVE_API_KEY`, `GITHUB_TOKEN`; optional `scrapling` (`--use-scrapling`) / `crawl4ai` (`--use-crawl4ai`) | Automatically enabled by `harvester.py --channels default` for higher recall; `fetcher.py` adds AutoThrottle, adaptive structural parsing, `robots.txt` compliance (`--respect-robots`), offline `--cache-html` / `--replay-cache`, and `fetcher.py links` (`sitemap.xml` & canonical LinkExtractor) |
| **L2 — Ecosystem Integrations** | Standard RSS/OPML & host-level MCP servers | Import/export OPML 2.0 with **Folo** / **RSSHub**; optionally pair with external MCP servers (e.g. **Firecrawl**, **TrendRadar**) |

---

## Repository Structure

```text
deep-intel-curator/
├── SKILL.md                         # Primary agent skill entry point (progressive disclosure)
├── README.md / README.zh-CN.md      # Bilingual documentation
├── assets/
│   ├── icon.svg                     # Geometric brand icon (used in README & HTML report favicon)
│   ├── report.css                   # Standalone report stylesheet (inlined into zero-CDN HTML at render time)
│   └── report.js                    # Standalone report controller (ZH/EN i18n, TOC dividers, themes, exports)
├── pyproject.toml                   # Package metadata & optional extras
├── scripts/
│   ├── _common.py                   # Canonical URL/DOI/arXiv hashing, CJK similarity, security & CLI helpers
│   ├── ledger.py                    # Deterministic run state machine & evidence ledger CLI
│   ├── harvester.py                 # Concurrent zero-key + L1 multi-source harvester
│   ├── fetcher.py                   # Tiered fulltext Markdown extractor + prompt-injection isolation
│   ├── scorer.py                    # 7-factor intent scoring, blacklist, CJK/EN dedup, RRF & root-domain cap
│   ├── gate_check.py                # Tri-stage hard verification gates (breadth -> coverage -> report)
│   ├── visualizer.py                # Minimalist bilingual 5-theme editorial HTML report generator (zero-CDN SVG)
│   └── registry_cli.py              # 7-factor matrix auditor, breadth planner, registry & OPML 2.0 CLI
├── references/                      # On-demand playbooks loaded per mode
│   ├── workflow-deep-dive.md
│   ├── workflow-radar.md
│   ├── workflow-source-hunt.md
│   ├── scoring-rubric.md
│   └── report-templates.md
├── resources/                       # Universal core configs + optional hot-domain accelerator packs
│   ├── source_matrix.yaml           # Universal 7-factor weights, 4 universal archetypes & cross-domain hubs
│   ├── domain_packs/
│   │   └── tech_ai_coding.yaml      # Optional hot-domain pack for AI / Tech / Academic / Programming
│   ├── sources_registry.yaml        # Curated bilingual seed RSS/official sources
│   ├── domain_tiers.yaml            # S/A/B/C authority tiers & content-farm blacklist
│   └── profile.yaml                 # Default mode, languages, and integration hooks
├── examples/                        # Sample JSON contracts (plan, discovered sources, evidence cards)
└── tests/
    └── test_pipeline.py             # 30-test unit, security & full anti-laziness lifecycle suite
```

---

## Testing

```bash
pip install -e ".[dev]"
pytest -v
```

---

## Security & Untrusted Content Defense

Outbound fetching enforces SSRF/scheme validation (blocking loopback, RFC 1918 private ranges, cloud metadata endpoints, and literal `198.18.0.0/15` targets across redirects). All externally fetched pages undergo zero-width/bidi normalization and bilingual prompt-injection scanning, are isolated inside `<untrusted_source_data>` boundaries with embedded closing-tag neutralization, and require explicit disclosure in the final report whenever an injection-flagged source is cited. Visual HTML reports sanitize untrusted payloads and unsafe URI schemes. See [SECURITY.md](./SECURITY.md) for details.

---

## License & Acknowledgments

Released under the [MIT License](./LICENSE).

This project integrates proven research, fusion, extraction, and agent-verification patterns from the open-source ecosystem—including `mvanhorn/last30days-skill`, `bytedance/deer-flow`, `affaan-m/ECC`, `obra/superpowers`, `D4Vinci/Scrapling`, `assafelovic/gpt-researcher`, and `LearningCircuit/local-deep-research`. See [NOTICE](./NOTICE) for full attributions.
