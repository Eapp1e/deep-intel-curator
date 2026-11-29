# Contributing to Deep Intel Curator

Thank you for your interest in contributing to **deep-intel-curator**!

## Ways to Contribute

1. **Add High-Signal Seed Sources**: Submit verified RSS/Atom feeds or domain tiers to `resources/sources_registry.yaml` and `resources/domain_tiers.yaml`.
2. **Add Keyless Vertical Collectors**: Extend `scripts/harvester.py` with reliable, rate-limit-friendly public API collectors (prefer zero external dependencies or optional extras).
3. **Improve Extraction, Scoring, or Gates**: Refine CJK/EN deduplication, engagement normalization, prompt-injection patterns, or mode thresholds.
4. **Report Issues & Edge Cases**: Open a GitHub Issue with minimal reproducible steps and expected vs actual CLI outputs.

## Development Setup

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e ".[dev]"
pytest -v
```

## Pull Request Checklist

- [ ] Core scripts remain lightweight and run without requiring paid API keys.
- [ ] New or modified logic includes corresponding unit tests in `tests/`.
- [ ] All tests pass (`pytest -v`) and YAML configs load cleanly.
- [ ] No personal paths, API keys, tokens, or local `runs/` artifacts are committed.
- [ ] Third-party code or algorithms are strictly MIT / Apache-2.0 compatible and credited in `NOTICE`.
- [ ] Documentation updates keep `README.md` and `README.zh-CN.md` in sync when user-facing behavior changes.
