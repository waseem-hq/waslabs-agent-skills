---
name: repo-understanding
description: Inspect any local GitHub repository and generate a natural, evidence-grounded Markdown architecture briefing and embedded PNG infographic for technical and non-technical readers.
---

# Repository Understanding (`repo-understanding`)

Inspects a local GitHub repository statically and produces a dual-audience Markdown architecture briefing (`brief.md`) paired with an embedded visual infographic (`arch.png`). Every claim is grounded in observed repository files, manifests, workflows, and code signals, with unknowns called out explicitly.

## Trigger Conditions

Use this skill when:
- A user or agent needs to quickly understand an unfamiliar GitHub repository (what it does, who it serves, how its folders map to responsibilities, and how data/control flows end-to-end).
- You need a shareable `.md` executive + engineering briefing with a visual architecture diagram (`.png`) for onboarding, architecture reviews, or stakeholder handoffs.

Do **not** use this skill when:
- You need live runtime profiling, dynamic penetration testing, or execution of untrusted repository code (this skill performs static read-only inspection only).
- The target is a single isolated file rather than a repository directory.

## Inputs and Outputs

### Inputs
- `--repo <path>` *(required)*: Path to a local repository root directory. Must not contain `..` traversal segments or traverse unsafe symlinks.
- `--out <brief.md>` *(required)*: Destination path for the Markdown briefing (`.md`).
- `--diagram <arch.png>` *(required)*: Destination path for the infographic image (`.png`), embedded via relative Markdown image link inside `--out`.
- `--json` *(optional flag)*: Emit a structured JSON summary report to `stdout`.

### Outputs
- **Markdown briefing (`--out`):**
  1. Conversational executive summary (what it is, who it serves, why it matters).
  2. Embedded PNG infographic (`![...](<relative-path-to-diagram>)`).
  3. Folder responsibility map (`src/`/`apps/`, `skills/`/`modules/`, `tests/`/`evals/`, `infra/`/`deploy/`, `docs/`, `scripts/`).
  4. End-to-end purpose: inputs, state & side-effect governance, failure modes, and value delivery.
  5. Technicalities translated into plain-English analogies paired with concrete engineering contracts (APIs/CLIs, auth/secrets, idempotency, CI gates, tests/evals).
  6. Evidence inventory and explicit unknowns / verification gaps.
- **Infographic (`--diagram`):** A deterministic 1200x760 PNG visual overview of inputs, core modules, governance/safety, outputs/value, and observed gaps.
- **JSON report (`--json`):**
  ```json
  {
    "ok": true,
    "exit_code": 0,
    "repo_path": "/path/to/repo",
    "out_path": "/path/to/brief.md",
    "diagram_path": "/path/to/arch.png",
    "repo_name": "example-repo",
    "archetype": "python-service",
    "files_scanned": 24,
    "folders_mapped": 5,
    "unknowns_count": 2,
    "diagram_bytes": 18420,
    "duration_ms": 48,
    "error_code": null,
    "error_message": null
  }
  ```

## Execution Steps

```bash
# Install in editable mode
pip install -e skills/repo-understanding

# Generate the Markdown briefing and PNG infographic
repo-understand \
  --repo /path/to/local/repo \
  --out ./repo-brief.md \
  --diagram ./repo-arch.png \
  --json
```

Internally, execution follows four deterministic stages:
1. **Path safety validation:** Rejects `..` traversal, null bytes, and unsafe symlinks across `--repo`, `--out`, and `--diagram`.
2. **Static repository inspection (`src/analyzer.py`):** Scans the directory tree (without following symlinks or executing code), parses manifests (`pyproject.toml`, `package.json`, `skill.json`, `Dockerfile`, workflows), detects entrypoints and governance signals, and records unknowns.
3. **Infographic rendering (`src/renderer.py`):** Draws a self-contained PNG architecture diagram using pure Python stdlib and writes it atomically (`os.replace`).
4. **Briefing rendering (`src/renderer.py`):** Generates the dual-audience Markdown briefing referencing the PNG via relative path and writes it atomically.

## Anti-Hallucination Rules

- **Evidence first:** Never claim a framework, API, database, auth layer, deployment target, or SLA exists unless backed by an observed file or manifest in the repository.
- **Explicit unknowns:** Whenever README docs, tests/evals, CI workflows, infra/deploy configs, or security policies are absent, explicitly list them under **Explicit Unknowns & Verification Gaps** rather than speculating.
- **Static scope boundary:** Always note that production traffic, live secrets, cloud IAM bindings, and runtime SLAs cannot be verified from static source inspection alone.
- **No code execution:** Never import or execute repository code while analyzing it.

## Limitations and Exit Codes

| Exit Code | Error Code | Meaning |
| --- | --- | --- |
| `0` | `null` | Analysis, PNG rendering, and Markdown export succeeded. |
| `2` | `INVALID_INPUT`, `UNSUPPORTED_FORMAT` | Missing repo directory, non-directory `--repo`, or wrong output extension (must be `.md` / `.png`). |
| `3` | `PATH_TRAVERSAL`, `UNSAFE_SYMLINK` | Any input or output path contains `..`, null bytes, or unsafe symlinks. |
| `6` | `ANALYSIS_FAILED` | Unexpected read or rendering failure. |

## Security Constraints

- Performs strictly read-only static inspection of `--repo`; never executes target code or shell commands (`shell=False` / no subprocesses).
- Never follows symlinks during directory traversal (`followlinks=False`) and skips `.git/`, virtual environments, and build caches.
- Never prints raw secret values or `.env` file contents into the Markdown report or PNG infographic (only notes whether `.env.example` or secret-governance patterns are observed).
- Writes both `--diagram` and `--out` atomically using same-directory temporary files and `os.replace`.
