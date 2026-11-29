# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
- **Seed Configs & Test Suite**: 29 curated bilingual seed sources, authority/blacklist tiers, and `pytest` verification suite with GitHub Actions CI.
