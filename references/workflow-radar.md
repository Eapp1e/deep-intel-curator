# Radar Mode Playbook (Recent 7–30 Day Intelligence Digest)

Optimized for answering "What happened recently in X?" with high signal-to-noise
ratio and strict recency anchoring (half-life = 14 days).

## Execution Steps

1. **Initialize**:
   ```bash
   python "<SKILL_DIR>/scripts/ledger.py" init --topic "<TOPIC>" --mode radar --out-dir "<WORK_DIR>/runs"
   ```
2. **Plan (3 required perspectives)**:
   Cover at least `primary_official` (new releases/papers), `domain_analysis`
   (newsletters/vertical analysis), and `community_feedback` (HN/Reddit/V2EX/Juejin),
   plus at least 1 `counterevidence` query if the topic is controversial.
3. **Harvest with Recency Window**:
   ```bash
   python "<SKILL_DIR>/scripts/harvester.py" harvest \
     --query "<EN_QUERY>" --channels hackernews,arxiv,github,reddit,rss --days 30 --run-dir "<RUN_DIR>"
   python "<SKILL_DIR>/scripts/harvester.py" harvest \
     --query "<ZH_QUERY>" --channels v2ex,juejin,rss --days 30 --run-dir "<RUN_DIR>"
   ```
   Supplement with 2–4 targeted `search_web` queries anchored to the current
   year/month (`anchor_date`) and ingest via `ledger.py ingest`.
4. **Score & Fetch**:
   - Run `scorer.py score --run-dir "<RUN_DIR>"` (automatically applies 14-day half-life + per-platform log1p engagement scaling + RRF fusion).
   - Run `fetcher.py fetch --run-dir "<RUN_DIR>" --top 15` to read top stories beyond headlines.
5. **Grade, Gate & Deliver**:
   - Grade Top 12–15 items via `ledger.py add-evidence`.
   - Pass `gate_check.py --stage coverage` (≥ 8 independent domains, ≥ 6 S/A items).
   - Synthesize using the **Radar Template** in [report-templates.md](./report-templates.md), highlighting cross-source corroboration ("discussed simultaneously on GitHub + HN + V2EX").
   - Verify with `gate_check.py --stage report`.
