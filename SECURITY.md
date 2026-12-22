# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in `waslabs-agent-skills` or any skill contained in this repository, **do not open a public GitHub issue**.

Instead, report it privately using one of the following channels:

1. **GitHub Security Advisories (preferred):** Open a private vulnerability report via the repository's **Security -> Advisories -> Report a vulnerability** workflow.
2. **Direct maintainer contact:** Reach out to the `@waslabs` maintainers with the subject line `[SECURITY] waslabs-agent-skills: <short summary>`.

Please include:
- The affected skill name and version (`skill.json`).
- A minimal reproduction using synthetic (non-sensitive) data.
- Expected vs. actual security impact.
- Any suggested remediation or mitigation.

We aim to acknowledge reports within **3 business days** and provide an initial assessment or remediation timeline within **7 business days**.

## Safe-Path & Symlink Rules

All skills in this repository handle local files on behalf of AI agents and must enforce strict filesystem safety:

1. **Reject path traversal:** Any raw input or output path containing `..` path segments must be rejected before filesystem operations occur.
2. **Safe symlink handling:**
   - Input symlinks are rejected by default (or must resolve inside an explicitly allowed base directory when symlink following is explicitly enabled and documented).
   - Output targets and their parent components must not traverse unsafe symlinks that redirect writes outside the intended directory.
3. **Extension & type validation:** Skills must validate file extensions against an explicit allowlist and verify basic file signatures/magic bytes where practical.
4. **Atomic output writes:** Generated files should be written into an isolated temporary location and atomically moved into place (`os.replace`) so partial or corrupt outputs are never left at the destination.
5. **Subprocess safety:**
   - Never use `shell=True`. Pass explicit argument arrays only.
   - Isolate tool profiles (`HOME`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, and application-specific profile flags such as LibreOffice `-env:UserInstallation=file://...`) inside a per-run `tempfile.TemporaryDirectory`.
   - Always enforce finite timeouts on external subprocesses.
   - Always clean up temporary directories in `finally` blocks (or context managers) on both success and failure.

## Zero-Secrets & Data Hygiene Policy

This is a **public repository**. Contributors and maintainers must strictly uphold the following rules:

- **No secrets:** Never commit API keys, OAuth tokens, passwords, private keys, `.env` files, or webhook URLs.
- **No real documents or PII:** Never commit customer files, resumes, invoices, contracts, emails, personal addresses, phone numbers, or internal company documents as test fixtures or examples.
- **No internal metadata:** Scrub internal hostnames, private repository URLs, internal project names, and employee usernames before committing.
- **Synthetic fixtures only:** All test fixtures must be minimal, self-contained, and synthetically generated (e.g., programmatic `.docx` files containing generic placeholder text).
- **Automated scanning:** `scripts/validate_skills.py` scans every skill directory for common secret patterns and fails CI if suspicious literals are detected. If a secret is ever accidentally committed, revoke and rotate it immediately and notify `@waslabs` to purge it from git history.
