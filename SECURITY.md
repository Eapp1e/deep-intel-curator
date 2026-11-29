# Security Policy

## Threat Model: Untrusted External Sources

Because `deep-intel-curator` fetches and analyzes arbitrary web pages, RSS feeds, and community threads, **all fetched content is treated as untrusted, attacker-controllable input**:

1. **Boundary Isolation**: `scripts/fetcher.py` wraps every extracted document inside explicit `<untrusted_source_data>` XML delimiters with a warning header.
2. **Prompt-Injection Detection**: `scripts/_common.py` scans extracted fulltext for common English and Chinese indirect prompt-injection patterns and records `injection_warning: true` in `fetch_manifest.json` and `evidence_cards.jsonl`.
3. **Mandatory Disclosure Gate**: `scripts/gate_check.py --stage report` rejects any report that cites an injection-flagged source without explicitly disclosing the manipulation warning.
4. **Secret-Leakage Prevention**: Both `ledger.py` and `gate_check.py` scan evidence cards and final reports for common API key, token, and private key patterns to prevent accidental credential exfiltration.

## Reporting a Vulnerability

Please **do not** open a public issue for security vulnerabilities. Instead, report them privately via GitHub Security Advisories on this repository:

- `https://github.com/Eapp1e/deep-intel-curator/security/advisories/new`

Include a clear description, reproduction steps, and potential impact. We aim to acknowledge reports promptly and coordinate a fix before public disclosure.
