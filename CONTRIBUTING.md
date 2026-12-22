# Contributing to `waslabs-agent-skills`

Thank you for contributing reusable, reliable, and safe AI agent skills to Waslabs!

For architectural guidance on versioning, determinism, sandboxing, observability, and deprecation, read [docs/skill-authoring-guide.md](docs/skill-authoring-guide.md).

## Quick Workflow for Adding a New Skill

Adding a new skill requires **no edits** to `scripts/validate_skills.py` or `.github/workflows/ci.yml`:

1. Scaffold the skill from `skills/_template/`:
   ```bash
   python3 scripts/new_skill.py <skill-name> --description "Short description of what the skill does"
   ```
2. Implement the module under `skills/<skill-name>/src/`.
3. Update `skills/<skill-name>/SKILL.md` and `skills/<skill-name>/skill.json` with accurate triggers, inputs/outputs, dependencies, exit codes, limitations, and security constraints.
4. Add synthetic test fixtures under `skills/<skill-name>/fixtures/` or `skills/<skill-name>/tests/fixtures/` and write deterministic tests under `skills/<skill-name>/tests/`.
5. Run local verification before opening a PR:
   ```bash
   ruff check .
   ruff format --check .
   python3 scripts/validate_skills.py
   pytest skills/<skill-name>
   ```

## Naming & Schema Rules

- **Skill directory & name:** Lowercase `kebab-case` matching `^[a-z0-9]+(?:-[a-z0-9]+)*$` (e.g., `docx-to-pdf`, `csv-normalizer`).
- **Python package name:** `waslabs-<skill-name>` in `pyproject.toml` (importable package name uses underscores: `waslabs_<skill_name>`).
- **Version:** Strict Semantic Versioning (`MAJOR.MINOR.PATCH`) in both `skill.json` and `pyproject.toml`.
- **`SKILL.md` frontmatter:** Must begin with YAML frontmatter containing at least `name` (matching the folder name) and `description` (clear, trigger-oriented summary compatible with Claude Code, Cursor, Codex, and OpenCode).
- **`skill.json` schema:** Must be valid JSON with:
  - `name` (string, matches folder name)
  - `version` (SemVer string)
  - `description` (non-empty string)
  - `entrypoint` (object with `cli` and `module` referencing an existing file under `src/`)
  - `inputs` (non-empty list of typed input parameter specs)
  - `outputs` (non-empty list of typed output specs)
  - `runtime_dependencies` (object specifying `python`, `packages`, and `system_binaries`)
  - `exit_codes` (object mapping numeric exit code strings to human-readable descriptions)

## Skill Authoring Checklist

Before submitting a PR, verify every item:

- [ ] `SKILL.md` clearly documents trigger conditions, inputs/outputs, CLI usage, limitations, failure modes, and security constraints.
- [ ] `skill.json` matches the implementation (flags, defaults, dependencies, exit codes, and entrypoint).
- [ ] Path traversal (`..`) and unsafe symlinks are explicitly rejected and unit-tested.
- [ ] Any external binary runs with `shell=False`, isolated temp profile/HOME, a finite timeout, and guaranteed temp-file cleanup.
- [ ] CLI supports structured JSON reporting (`--json`) and deterministic exit codes.
- [ ] Tests cover happy path, missing/corrupt input, path-traversal/symlink rejection, and timeout/error handling.
- [ ] No hardcoded secrets, PII, real user documents, or internal company names exist anywhere in code, docs, or fixtures.

## Redaction & Public-Repo Hygiene

Before committing any code, test fixture, or log snippet:

1. Never use real documents (contracts, reports, resumes, spreadsheets) as fixtures. Generate minimal synthetic fixtures programmatically or with neutral text like `"Waslabs Sample Document"`.
2. Strip usernames, local absolute paths (e.g., `/Users/...` or `/home/...`), internal domains, tokens, and API keys from sample outputs and documentation.
3. Run `python3 scripts/validate_skills.py` to confirm secret checks pass across all files in `skills/`.

## Pull Request & Evaluation Requirements

Every pull request must:

- Pass all GitHub Actions CI checks (`ruff check`, `ruff format --check`, `mypy`, `validate_skills.py`, per-skill `pytest`, and applicable smoke tests).
- Include a concise summary of what the skill does, what external binaries it depends on, and how it was verified locally.
- Include deterministic unit tests that run even when optional host binaries are absent (via mocking/patching), plus an integration or smoke test guarded cleanly when host binaries are unavailable.
- Receive review approval from `@waslabs` (`CODEOWNERS`).
