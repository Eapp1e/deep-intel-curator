# Contributing to Deep Intel Curator

Thank you for your interest in contributing to **deep-intel-curator**!

## Ways to Contribute

1. **Add Optional Domain Accelerator Packs**: Contribute reusable packs under `resources/domain_packs/<domain>.yaml` (for example, finance, biotech, legal, or design) while keeping `resources/source_matrix.yaml` universal and domain-agnostic.
2. **Add Verified Seed Sources**: Submit live-verified RSS/Atom/RDF feeds or domain tiers to `resources/sources_registry.yaml` and `resources/domain_tiers.yaml` (verify feeds with `python scripts/registry_cli.py health-check`).
3. **Add Keyless Vertical Collectors**: Extend `scripts/harvester.py` with reliable, rate-limit-friendly public API collectors (prefer zero external dependencies or optional extras).
4. **Improve Extraction, Scoring, Gates, or Visualizer**: Refine CJK/EN deduplication, engagement normalization, prompt-injection patterns, mode thresholds, or accessible HTML report features.
5. **Report Issues & Edge Cases**: Open a GitHub Issue with minimal reproducible steps and expected vs actual CLI outputs.

## Development Setup

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e ".[dev]"
pytest -v
```

## Pull Request Checklist

- [ ] Core scripts remain lightweight and run without requiring paid API keys.
- [ ] Core discovery logic remains universal across all domains (vertical presets belong in `resources/domain_packs/`).
- [ ] New or modified logic includes corresponding automated tests in `tests/`.
- [ ] All tests pass (`pytest -v`) and YAML configs load cleanly.
- [ ] No personal paths, API keys, tokens, or local `runs/` artifacts are committed.
- [ ] Third-party code or algorithms are strictly MIT / Apache-2.0 compatible and credited in `NOTICE`.
- [ ] Documentation updates keep `README.md`, `README.zh-CN.md`, and `CHANGELOG.md` in sync when user-facing behavior changes.
