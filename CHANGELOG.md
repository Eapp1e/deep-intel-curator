# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Universal Dynamic Source Discovery + Domain Accelerator Packs**: Decoupled core source discovery from vertical presets (`registry_cli.py discover-plan`, `ledger.py register-sources`, 4 universal archetypes) while providing an auto-activated hot-domain pack at `resources/domain_packs/tech_ai_coding.yaml` for AI, Tech, Academic, and Programming topics.
- **7-Factor Intent-Weighted Matrix & Gate 1 (`breadth`)**: Intent-weighted scoring across authority, comprehensiveness, discussion volume, information volume, signal-to-noise, timeliness, and verifiability (`resources/source_matrix.yaml`), root-domain cap (`<= 28%` in Top-K), and pre-fetch `gate_check.py --stage breadth`.
- **Zero-Key All-Domain Academic Collector (OpenAlex)**: Added `harvest_openalex` in `scripts/harvester.py` covering 250M+ peer-reviewed works across all disciplines with relevance sorting, article/preprint/review filtering, inverted-index abstract reconstruction, and citation-weighted scoring.
- **Scrapling-Inspired Fetcher Reliability & Adaptive Parsing (`scripts/fetcher.py`)**: Added latency-adaptive per-domain `DomainAutoThrottle` + connection-pooled `requests.Session` + `429/502/503/504` `Retry-After` backoff; adaptive structural main-content container scoring with per-domain fingerprint relocation (`domain_fingerprints.json`), link-density boilerplate pruning, Markdown `<table>` preservation, and CJK `<meta charset>` detection; blocked/paywall/JS-shell/CAPTCHA diagnostics (`detect_blocked_response`, explicitly never bypassing CAPTCHAs); optional `--respect-robots` compliance; atomic incremental `fetch_manifest.json` checkpointing + `--cache-html`/`--replay-cache` offline dev mode; optional L1 `--use-scrapling` HTTP adapter; and `fetcher.py links` (`LinkExtractor` + `sitemap.xml` discovery).
- **arXiv HTML5 Full-Paper & Optional PDF Extraction**: Added arXiv HTML5 fast-path (`_extract_arxiv_paper` handling `/abs/`, `/pdf/`, and `/html/` with `/abs/` fallback) and optional local PDF extraction (`pypdf`/`fitz`) in `scripts/fetcher.py`.
- **Bilingual Harvesting & Feed Automation**: Added `--zh-query` bilingual split harvesting in `scripts/harvester.py`, RSS 1.0/RDF support, URL date fallback parsing, `registry_cli.py health-check`, HTML RSS/Atom/JSON-LD auto-discovery with publish-date backfill, and auto-detected feed surfacing in `registry_cli.py nominate`.
- **Profile & RSSHub Wiring**: Wired `resources/profile.yaml` defaults (`default_mode`, `default_domain`, `default_languages`, `integrations.rsshub_base_url`) into `ledger.py init --profile`, `harvester.py` (`rsshub://` shorthand), and redacted `registry_cli.py profile`.
- **Atomic Ledger, Integrity & Workflow Ergonomics**: Upgraded JSON/JSONL writes to atomic `.tmp + os.replace`, added crash-resilient `read_jsonl`, `ledger.py list-runs`, `ledger.py verify-integrity`, 4-archetype round-robin `ledger.py next-batch`, `ledger.py export-brief`, and cross-run `ledger.py diff` (JSON & Markdown).
- **Minimalist 5-Theme Visual HTML Report, Content Insights (`洞察`), Interactive TOC Dividers & AI Handoff Export**: Redesigned `scripts/visualizer.py` with viewport-adaptive fluid scaling + 1-click Page Size switcher (`标准 / 宽屏 / 铺满`); content-focused Report view (`正文`) separating counterevidence/blind-spots/bibliographies into `审计` via `split_report_sections()`; Left/Right switchable TOC with center vertical divider (`#toc-splitter`) controlling both width resizing and collapse/expand plus horizontal divider (`#toc-head-divider`) collapsing/expanding the TOC header bar; dedicated report-content **`洞察`** Visual Analytics tab (TL;DR takeaway cards, auto-extracted quantitative metrics, Section Depth & Citation Density SVG, Key Concepts SVG, Comparison Tables Hub); consolidated **`信源`** tab merging all source quality charts (Rule-vs-Semantic scatter quadrant, archetype donut, 5-axis radar, clickable 5×4 heatmap, timeline, Top-12 bars, family leaderboard) with filterable Evidence Cards & offline UTF-8 BOM CSV export; collapsed single-dot 5-theme picker (`paper`, `swiss`, `nordic`, `sepia`, `mono`), icon-only Light/Dark/System switcher, custom SVG brand icon/favicon (`assets/icon.svg`), and 1-click **AI Handoff Export** (`ledger.py export-ai --format md|json` + embedded topbar download/copy menu producing XML-delimited Markdown & JSON schema for downstream AI agents).
- **Deeper Structured Report Templates**: Upgraded `references/report-templates.md` with explicit mechanism-depth requirements, multi-dimensional comparative Markdown tables, counterevidence/mitigation matrices, and role-specific action roadmaps.
- **Sample Contracts & Expanded Test Suite**: Added `examples/sample_discovered_sources.json` and expanded `tests/test_pipeline.py` to 30 automated tests covering Scrapling-inspired fetching/caching/link extraction, security, scoring, gating, cross-domain workflows, AI handoff export, and visual rendering.

### Changed
- **Rubric Hard Enforcement & Calibration Checks**: `ledger.py add-evidence` now deterministically caps `evidence_rigor <= 8.0` when `fulltext_read` is false; `gate_check.py --stage coverage` enforces non-empty `key_facts` on S/A cards and emits `calibration_warnings` when semantic scores are overly compressed.
- **Canonicalization & Anti-Sybil Dedup**: Hardened arXiv canonicalization, multi-tenant host source-family separation, future-date clamping, and cross-mirror Sybil clone deduplication.

### Security
- **SSRF Protection**: `scripts/fetcher.py` blocks private, loopback, link-local, cloud metadata, and literal `198.18.0.0/15` targets (including across redirects) while remaining compatible with DNS Fake-IP TUN proxies.
- **Stealth Injection & Delimiter Breakout Defense**: Normalized zero-width/bidi obfuscation prior to bilingual prompt-injection scanning and neutralized embedded `</untrusted_source_data>` tags inside fetched documents.

## [0.1.0] - 2026-11-29

### Added
- **Optional Standalone Visual HTML Report Generator (`scripts/visualizer.py`)**: Zero-CDN interactive dashboard with pure inline SVG charts, clickable `[E#]` citations, searchable ledger, drop audit, hop timeline, light/dark toggle, print-to-PDF layout, and XSS/URL sanitization.
- **Agent Skill Entry & Playbooks**: `SKILL.md` with progressive disclosure playbooks for `deep-dive`, `ultra`, `radar`, and `source-hunt` modes, scoring rubric, and report templates.
- **Deterministic Run Ledger (`scripts/ledger.py`)**: Temporal anchor, 5-perspective orthogonal query matrix validation, retrieval hop tracking, canonical URL/DOI/arXiv deduplication, Evidence Card recording, and Markdown bibliography export.
- **Multi-Source Zero-Key Harvester (`scripts/harvester.py`)**: Concurrent collectors for Hacker News, arXiv, GitHub, Reddit, V2EX, Juejin, Dev.to, and built-in RSS/Atom registry feeds, plus optional env-gated adapters for SearXNG, Tavily, Exa, and Brave.
- **Two-Stage Scoring Engine (`scripts/scorer.py`)**: Domain authority tiers, content-farm blacklist, CJK + English near-duplicate clustering, Reciprocal Rank Fusion (`K=60`), per-platform `log1p` engagement scaling, dynamic recency decay, and perspective diversity reservation.
- **Tiered Full-Text Extractor (`scripts/fetcher.py`)**: Supports `crawl4ai`, `trafilatura`, `BeautifulSoup` semantic extraction, and Jina Reader fallback with bilingual prompt-injection scanning and `<untrusted_source_data>` isolation.
- **Dual Hard Verification Gates (`scripts/gate_check.py`)**: Coverage gate (independent source families, primary ratio, counterevidence, fulltext read ratio) and report audit gate (zero hallucinated citations, anti-truncation placeholders, injection disclosure, secret leakage).
- **Self-Evolving Source Registry (`scripts/registry_cli.py`)**: Automated high-scoring source nomination, promotion, domain blocking, and OPML 2.0 import/export.
- **Seed Configs & Test Suite**: Curated bilingual seed sources, authority/blacklist tiers, and `pytest` verification suite with GitHub Actions CI.
