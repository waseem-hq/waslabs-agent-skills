# Skill Authoring Guide

This guide defines the engineering standards for building, testing, and maintaining production-grade AI agent skills in `waslabs-agent-skills`.

## 1. Cross-Agent Compatibility (`SKILL.md` + `skill.json`)

Every skill under `skills/<skill-name>/` provides two complementary interfaces:

- **`SKILL.md` (Agent Instructions):** Follows the cross-tool convention supported by Claude Code, Cursor, Codex, and OpenCode. It begins with minimal YAML frontmatter (`name`, `description`) so agent routers can index and trigger the skill accurately, followed by concise operational instructions: trigger conditions, exact CLI invocation, inputs/outputs, limitations, failure modes, and security boundaries.
- **`skill.json` (Machine-Readable Manifest):** Provides strict structured metadata (`name`, `version`, `entrypoint`, `inputs`, `outputs`, `runtime_dependencies`, `exit_codes`) validated automatically by `scripts/validate_skills.py` in CI.

## 2. Versioning

All skills follow [Semantic Versioning 2.0.0](https://semver.org/):

- **MAJOR (`X.0.0`):** Breaking changes to CLI flags, JSON output schema, exit code meanings, or supported input formats.
- **MINOR (`0.Y.0`):** Backwards-compatible feature additions (new optional flags, additional JSON report fields, newly supported input formats).
- **PATCH (`0.0.Z`):** Bug fixes, security hardening, performance improvements, or documentation updates that preserve contracts.

Keep `skill.json` (`version`) and `pyproject.toml` (`project.version`) synchronized on every release.

## 3. Determinism

AI agents frequently chain tool invocations and retry on transient errors. Skills must behave predictably:

- **Explicit arguments over ambient state:** Never rely on the current working directory or user shell config (`~/.config`, `~/.libreoffice`) for formatting or behavior.
- **Atomic outputs:** Write outputs to an isolated temporary directory first, verify the generated artifact is non-empty and valid, and move it into place using `os.replace` (or atomic copy + replace across filesystems). Never leave half-written outputs on error.
- **Idempotent execution:** Running a skill twice with the same inputs and output path should produce consistent results without polluting temp directories or mutating the input file.
- **Deterministic tests:** Unit tests must mock external processes and clocks where appropriate so CI never flakes.

## 4. Sandboxing & Filesystem Safety

Skills often process untrusted or user-supplied paths proposed by an LLM. Treat all arguments as untrusted input:

- **Path traversal rejection:** Reject any path whose raw components contain `..` before resolving it.
- **Symlink discipline:** Reject symlinked inputs and symlinked output targets/ancestors unless an explicit, documented security boundary allows them. Use `os.path.lexists` / `Path.is_symlink()` checks on raw paths before resolution.
- **Input validation:** Enforce an explicit allowlist of file extensions, ensure inputs are regular files (not directories, FIFOs, or device nodes), and check basic structural validity (e.g., ZIP magic bytes for `.docx`).
- **Process isolation:**
  - Always invoke subprocesses with `shell=False` and an explicit argument list.
  - Run external converters with a fresh `tempfile.TemporaryDirectory(prefix="waslabs-<skill>-")` and point `HOME`, `TMPDIR`, `XDG_CONFIG_HOME`, and `XDG_CACHE_HOME` inside it.
  - Set a strict finite timeout (`--timeout`, defaulting to a safe upper bound like `60` seconds).
  - Clean up temporary directories in `finally` blocks / context managers regardless of whether the operation succeeds, fails, or times out.

## 5. Observability

Skills should be equally ergonomic for humans and autonomous agents:

- **Structured JSON output (`--json`):** Emit a single machine-parseable JSON object containing at minimum `ok`, `exit_code`, `input_path`, `output_path`, `duration_ms`, and `error` (null on success, structured `{code, message}` on failure).
- **Predictable exit codes:** Document every exit code in `skill.json` and `SKILL.md` (e.g., `0` success, `2` invalid input/usage, `3` security/path violation, `4` missing runtime dependency, `5` timeout, `6` conversion/runtime failure).
- **Sanitized diagnostics:** Truncate noisy subprocess `stderr` and never dump environment variables, credentials, or unrelated host paths into error messages.

## 6. Deprecation & Lifecycle

When a skill is superseded or retired:

1. Add `"status": "deprecated"` and `"deprecated_reason"` / `"replacement"` metadata to `skill.json`.
2. Add a prominent deprecation notice at the top of `SKILL.md` pointing agents and users to the replacement skill.
3. Keep the deprecated skill functional and tested in CI for at least one minor release cycle (or 90 days) unless a critical security issue requires immediate removal.
4. Document removal in `README.md` and release notes when retiring the folder.
