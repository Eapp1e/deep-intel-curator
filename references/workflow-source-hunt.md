# Source-Hunt Mode Playbook (Discover & Vet High-Value Information Sources)

Use when the user asks: "Where should I follow/subscribe to stay on top of <DOMAIN>?"
Goal: Deliver an empirically tested, tiered source map — NEVER recommend a site
solely from training memory without live verification!

## Execution Steps

1. **Initialize**:
   ```bash
   python "<SKILL_DIR>/scripts/ledger.py" init --topic "<DOMAIN> 高价值信息源" --mode source-hunt --out-dir "<WORK_DIR>/runs"
   ```
2. **Audit Existing Registry First**:
   ```bash
   python "<SKILL_DIR>/scripts/registry_cli.py" list --keyword "<DOMAIN>"
   ```
3. **Multi-Angle Discovery Queries**:
   Search explicitly for:
   - Official labs, standards bodies, GitHub orgs, release changelogs (`primary_official`)
   - Curated newsletters, Substack writers, independent practitioner blogs, podcasts, awesome-lists (`domain_analysis`)
   - Active technical forums, subreddits, Discord/Slack hubs, Chinese communities (`community_feedback`)
   - RSS/Atom feed endpoints or RSSHub routes for every promising source
4. **Empirical Verification (Anti-Dead-Link Rule)**:
   - Ingest at least 25–40 candidate sources across distinct domains (`max_per_domain=2`).
   - Run `scorer.py score` and `fetcher.py fetch` on Top 25 candidates to **prove live accessibility, update cadence, and real content density**!
   - Reject abandoned blogs (last post > 18 months ago unless marked classic archive), SEO aggregators, and pure PR feeds.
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
