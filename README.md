# `waslabs-agent-skills`

Reusable, sandboxed, production-grade AI agent skills maintained by **Waslabs** (`@waslabs`).

Every skill follows the cross-agent `SKILL.md` convention (compatible with **Claude Code**, **Cursor**, **Codex**, and **OpenCode**) paired with a strict machine-readable `skill.json` manifest, deterministic CLI, structured JSON reporting, and automated CI validation.

## Available Skills

| Skill | Version | Package / CLI | Description |
| --- | --- | --- | --- |
| [`docx-to-pdf`](skills/docx-to-pdf/SKILL.md) | `0.1.0` | `waslabs-docx-to-pdf` | Convert local `.docx`/`.doc` Word documents to `.pdf` using isolated headless LibreOffice with timeouts, atomic writes, and path-safety checks. |
| [`repo-understanding`](skills/repo-understanding/SKILL.md) | `0.1.0` | `repo-understand` | Inspect any local GitHub repository statically and export an evidence-grounded dual-audience Markdown briefing with an embedded PNG architecture infographic. |

## Quickstart

### 1. Validate All Skills

```bash
python3 scripts/validate_skills.py
```

### 2. Install & Run `docx-to-pdf`

Prerequisite for live PDF conversion: [LibreOffice](https://www.libreoffice.org/) (`soffice` on `PATH` or macOS `/Applications/LibreOffice.app`).

```bash
# Install the skill package
pip install -e skills/docx-to-pdf

# Convert a Word document with structured JSON reporting
waslabs-docx-to-pdf \
  --input skills/docx-to-pdf/tests/fixtures/sample.docx \
  --output /tmp/sample.pdf \
  --timeout 60 \
  --json
```

### 3. Run Tests

```bash
pytest skills/_template/tests
pytest skills/docx-to-pdf/tests
```

## How to Add a New Skill

Adding a new skill requires **zero edits** to `scripts/validate_skills.py` or `.github/workflows/ci.yml`:

```bash
# 1. Scaffold from skills/_template/
python3 scripts/new_skill.py <skill-name> --description "Short trigger-oriented description"

# 2. Implement your module in skills/<skill-name>/src/
# 3. Add synthetic fixtures in skills/<skill-name>/fixtures/ and tests in skills/<skill-name>/tests/
# 4. Validate and test
python3 scripts/validate_skills.py
pytest skills/<skill-name>/tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/skill-authoring-guide.md](docs/skill-authoring-guide.md) for schema rules, versioning, determinism, sandboxing, observability, and deprecation guidelines.

## Public-Repository Safety & Security Notes

- **Path safety & symlink defense:** Skills reject raw paths containing `..` traversal segments, null bytes, or unsafe symlinks before touching the filesystem.
- **Process isolation:** External tools (such as LibreOffice `soffice --headless`) run with `shell=False`, isolated `HOME`/`XDG_*`/profile directories inside a per-run `tempfile.TemporaryDirectory`, finite subprocess timeouts, and guaranteed cleanup on both success and failure.
- **Atomic outputs:** Generated files are verified and moved into place via `os.replace` so partial outputs are never left behind.
- **Zero secrets & synthetic fixtures only:** Never commit real customer/internal documents, PII, tokens, or internal company names. `scripts/validate_skills.py` scans every skill for common secret patterns on every PR. See [SECURITY.md](SECURITY.md) for reporting vulnerabilities.

## Repository Layout

```text
waslabs-agent-skills/
├── .github/workflows/ci.yml        # Lint (ruff), typecheck (mypy), manifest validator, tests, smoke test
├── docs/skill-authoring-guide.md   # Versioning, determinism, sandboxing, observability, deprecation
├── scripts/
│   ├── new_skill.py                # CLI scaffolder for new skills
│   └── validate_skills.py          # Manifest, entrypoint, and secret-hygiene validator
├── skills/
│   ├── _template/                  # Reusable skill starter template
│   └── docx-to-pdf/                # First complete skill (waslabs-docx-to-pdf)
├── CODEOWNERS
├── CONTRIBUTING.md
├── LICENSE
├── README.md
└── SECURITY.md
```

## Verified Test & CI Status

Local verification results at initial repository creation (Python `3.12.10`, `pytest 8.4.2`):

| Check | Command | Status |
| --- | --- | --- |
| Skill manifest & secret validation | `python3 scripts/validate_skills.py` | **1 passed, 0 failed** (`docx-to-pdf`) |
| Template smoke tests | `pytest skills/_template/tests` | **2 passed** |
| `docx-to-pdf` unit & CLI tests | `pytest skills/docx-to-pdf/tests` | **13 passed, 1 skipped** *(live LibreOffice test skipped when `soffice` is absent)* |
| Scaffolder end-to-end check | `scripts/new_skill.py` + `validate_skills.py` + `pytest` | **Passed** (`2 passed` validation, `2 passed` tests) |
| CI workflow (`.github/workflows/ci.yml`) | `ruff`, `mypy --strict`, `validate_skills.py`, `pytest`, LibreOffice headless smoke test | Configured for GitHub Actions on `push` / `pull_request` |

## License

MIT License — see [LICENSE](LICENSE).
