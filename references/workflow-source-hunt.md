# Source-Hunt Mode Playbook (Discover & Vet High-Value Information Sources)

Use when the user asks: "Where should I follow/subscribe to stay on top of <DOMAIN>?"
Goal: Deliver an empirically tested, tiered source map — NEVER recommend a site
solely from training memory without live verification!

## Standardized Execution Steps (Universal Dynamic Discovery → Verification → Tiering SOP)

1. **Initialize with Auto Domain Detection & Intent**:
   ```bash
   python "<SKILL_DIR>/scripts/ledger.py" init --topic "<DOMAIN> 高价值信息源" --mode source-hunt --domain auto --intent "<projects_tools|research_papers|industry_news|product_experience|general>" --out-dir "<WORK_DIR>/runs"
   ```
2. **Stage 1a — Dynamic Meta-Discovery of Domain Authorities (Mandatory for Non-Preset Domains)**:
   ```bash
   python "<SKILL_DIR>/scripts/registry_cli.py" list --keyword "<DOMAIN>"
   python "<SKILL_DIR>/scripts/registry_cli.py" discover-plan --topic "<DOMAIN>" --en-topic "<EN_DOMAIN>" --run-dir "<RUN_DIR>"
   ```
   Execute the 4 meta-discovery queries (`D1..D4`), evaluate newly discovered domain
   authorities on the 7 universal factors across the 4 universal archetypes
   (`primary_authoritative`, `structured_data_artifacts`, `deep_editorial`,
   `community_practitioner`), and register them via `ledger.py register-sources --run-dir "<RUN_DIR>"`.
3. **Stage 1b — Generate & Register Standardized Breadth Matrix (`B1..B10`)**:
   ```bash
   python "<SKILL_DIR>/scripts/registry_cli.py" breadth-plan --run-dir "<RUN_DIR>" --topic "<DOMAIN>" --en-topic "<EN_DOMAIN>" --intent "<INTENT>" --out "<RUN_DIR>/_workspace/tmp/plan_input.json"
   python "<SKILL_DIR>/scripts/ledger.py" plan --run-dir "<RUN_DIR>" --file "<RUN_DIR>/_workspace/tmp/plan_input.json"
   ```
   Sweep all 4 universal archetypes across this domain's real authoritative
   institutions, databases, trade publications, and practitioner communities (plus
   RSS/RSSHub feeds).
4. **Gate 1 — Pre-Fetch Breadth Check & Empirical Verification (Anti-Dead-Link Rule)**:
   - Ingest ≥ 25 candidate sources across ≥ 10 distinct root domains (`max_per_domain=2`).
   - Run `scorer.py score` then `gate_check.py --stage breadth` (must exit `0` before fetching).
   - Run `fetcher.py fetch` on Top 25 candidates to **prove live accessibility, update cadence, and real content density**!
   - Reject abandoned blogs (last post > 18 months ago unless marked classic archive), SEO aggregators, affiliate spam, and pure PR feeds.
5. **Grade as Source Cards**:
   In `add-evidence`, treat each candidate source's latest representative article/homepage as the evidence item:
   - `information_gain`: Originality & signal-to-noise ratio of the publication
   - `evidence_rigor`: First-hand authority, sourcing standards, author track record
   - `depth_actionability`: Practical depth & update reliability
6. **Gate, Deliver & Export OPML**:
   - Pass `gate_check.py --stage coverage` (≥ 15 verified independent domains, ≥ 10 S/A sources).
   - Write report using the **Source-Hunt Template** in [report-templates.md](./report-templates.md), clearly grouping into **S-Tier (Must Follow) / A-Tier (High Signal) / B-Tier (Supplementary)** with RSS/RSSHub links and update frequency.
   - Pass `gate_check.py --stage report`.
   - Run `registry_cli.py nominate --run-dir "<RUN_DIR>"`, offer one-click promotion (`registry_cli.py promote`) + OPML export (`registry_cli.py export-opml --out "<RUN_DIR>/curated_sources.opml"`), and finish with `ledger.py finalize --run-dir "<RUN_DIR>"`.
