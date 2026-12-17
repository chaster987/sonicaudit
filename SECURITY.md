# Security Policy

## Reporting a Vulnerability

`sonicaudit` parses untrusted binary headers, audio metadata, and CUE sheets from user music libraries. If you discover a crash, denial-of-service (e.g. unbounded memory allocation or infinite loop on crafted input), or unsafe path handling during `--fix`:

- Please report it privately via GitHub Security Advisories on [chaster987/sonicaudit](https://github.com/chaster987/sonicaudit/security/advisories), or open a minimal issue if the bug is non-sensitive.
- Include a minimal reproducer (or hex dump of the triggering header) and your Python/`sonicaudit` version.
