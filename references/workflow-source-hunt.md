# Source-Hunt Mode Playbook (Discover & Vet High-Value Information Sources)

Use when the user asks: "Where should I follow/subscribe to stay on top of <DOMAIN>?"
Goal: Deliver an empirically tested, tiered source map — NEVER recommend a site
solely from training memory without live verification!

## Standardized Execution Steps (Strict Breadth → Verification → Tiering SOP)

1. **Initialize with Intent**:
   ```bash
   python "<SKILL_DIR>/scripts/ledger.py" init --topic "<DOMAIN> 高价值信息源" --mode source-hunt --intent "<projects_tools|research_papers|industry_news|product_experience|general>" --out-dir "<WORK_DIR>/runs"
   ```
2. **Audit Registry & 7-Factor Matrix First**:
   ```bash
   python "<SKILL_DIR>/scripts/registry_cli.py" list --keyword "<DOMAIN>"
   python "<SKILL_DIR>/scripts/registry_cli.py" matrix --intent "<INTENT>" --limit 20
   ```
3. **Generate & Register Standardized 10-Step Breadth Matrix (`B1..B10`)**:
   ```bash
   python "<SKILL_DIR>/scripts/registry_cli.py" breadth-plan --topic "<DOMAIN>" --en-topic "<EN_DOMAIN>" --intent "<INTENT>" --out "<RUN_DIR>/plan_input.json"
   python "<SKILL_DIR>/scripts/ledger.py" plan --run-dir "<RUN_DIR>" --file "<RUN_DIR>/plan_input.json"
   ```
   Sweep all 4 archetypes (`official_academic`, `code_ecosystem`, `deep_editorial`,
   `high_discussion_community`) across bilingual hubs (`GitHub`, `Hugging Face`,
   `arXiv`, `OpenReview`, `Linux.do`, `V2EX`, `Zhihu`, `Xiaohongshu`, `HN`, `Reddit`,
   plus RSS/RSSHub feeds).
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
   - Run `registry_cli.py nominate --run-dir "<RUN_DIR>"` and offer one-click promotion (`registry_cli.py promote`) + OPML export (`registry_cli.py export-opml --out "<RUN_DIR>/curated_sources.opml"`).
