# Security Policy

## Threat Model: Untrusted External Sources

Because `deep-intel-curator` fetches, parses, scores, and renders arbitrary web pages, RSS/Atom feeds, papers, and community threads, **all external content is treated as untrusted, attacker-controllable input**:

1. **SSRF & Scheme Defense**: `scripts/fetcher.py` restricts outbound fetching to `http://` and `https://` URLs and rejects loopback, RFC 1918 private networks, link-local / cloud metadata addresses (`169.254.169.254`), and literal `198.18.0.0/15` targets (including across HTTP redirects), while remaining compatible with local DNS Fake-IP TUN proxies resolving public FQDNs.
2. **Boundary Isolation & Delimiter Breakout Defense**: `scripts/fetcher.py` wraps every extracted document inside explicit `<untrusted_source_data>` XML delimiters with a warning header and neutralizes any embedded `</untrusted_source_data>` closing sequences inside fetched payloads.
3. **Stealth Prompt-Injection Detection**: `scripts/_common.py` strips zero-width, invisible, and Unicode bidi control characters before scanning extracted fulltext for English and Chinese indirect prompt-injection patterns, recording `injection_warning: true` in `fetch_manifest.json` and `evidence_cards.jsonl`.
4. **Mandatory Disclosure & Anti-Cheat Gates**: `scripts/gate_check.py --stage report` rejects any report that cites an injection-flagged source without explicitly disclosing the manipulation warning, and blocks hallucinated `[E#]` IDs or truncation placeholders.
5. **Secret-Leakage Prevention**: `ledger.py`, `gate_check.py`, and `registry_cli.py profile` scan/redact common API key, bearer token, and private key patterns to prevent accidental credential exfiltration.
6. **HTML Report XSS & URL Sanitization**: `scripts/visualizer.py` escapes untrusted text/JSON payloads, strips unsafe URI schemes (`javascript:`, `data:`, `vbscript:`), and renders zero-CDN self-contained HTML with WCAG AA contrast compliance.

## Reporting a Vulnerability

Please **do not** open a public issue for security vulnerabilities. Instead, report them privately via GitHub Security Advisories on this repository:

- `https://github.com/Eapp1e/deep-intel-curator/security/advisories/new`

Include a clear description, reproduction steps, and potential impact. We aim to acknowledge reports promptly and coordinate a fix before public disclosure.
