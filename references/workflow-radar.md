# Radar Mode Playbook (Recent 7–30 Day Intelligence Digest)

Optimized for answering "What happened recently in X?" with high signal-to-noise
ratio and strict recency anchoring (half-life = 14 days).

## Execution Steps

1. **Initialize (Auto-Detects Domain Pack & Recency Half-Life = 14d)**:
   ```bash
   python "<SKILL_DIR>/scripts/ledger.py" init --topic "<TOPIC>" --mode radar --intent industry_news --domain auto --out-dir "<WORK_DIR>/runs"
   ```
2. **Stage 1 — Dynamic Discovery (`universal` mode) & Breadth Plan**:
   - If `domain_pack == "universal"`, run `registry_cli.py discover-plan` and `ledger.py register-sources` first.
   - Generate and register the bilingual query matrix (`ledger.py plan`, ≥ 3 required perspectives: `primary_official`, `domain_analysis`, `community_feedback`, plus `counterevidence` when controversial).
3. **Harvest with Recency Window (Single Bilingual Concurrent Call)**:
   ```bash
   python "<SKILL_DIR>/scripts/harvester.py" harvest \
     --query "<EN_QUERY>" --zh-query "<ZH_QUERY>" --days 14 --run-dir "<RUN_DIR>"
   ```
   Supplement with 2–4 targeted `search_web` queries anchored to the current
   year/month (`anchor_date`) and ingest via `ledger.py ingest`.
4. **Score, Gate 1 (Breadth) & Fetch**:
   - Run `scorer.py score --run-dir "<RUN_DIR>"` (14-day half-life + 7-factor intent weighting + root-domain cap).
   - Pass `gate_check.py --stage breadth --run-dir "<RUN_DIR>"`.
   - Run `fetcher.py fetch --run-dir "<RUN_DIR>" --top 15` to read top stories beyond headlines.
5. **Grade, Gate 2/3 & Optional Delta Diff**:
   - Grade Top 12–15 items via `ledger.py next-batch` + `ledger.py add-evidence`.
   - Pass `gate_check.py --stage coverage` (≥ 8 independent domains, ≥ 6 S/A items).
   - Synthesize using the **Radar Template** in [report-templates.md](./report-templates.md), pass `gate_check.py --stage report`, and close with `ledger.py finalize --run-dir "<RUN_DIR>"`.
   - For weekly/periodic tracking, run `ledger.py diff --old "<PREV_RUN_DIR>" --new "<RUN_DIR>" --format md`.
