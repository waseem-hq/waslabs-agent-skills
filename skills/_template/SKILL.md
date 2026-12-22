---
name: {{SKILL_NAME}}
description: {{DESCRIPTION}}
---

# {{TITLE}}

{{DESCRIPTION}}

## Trigger Conditions

Use this skill when the user or agent needs to perform the `{{SKILL_NAME}}` workflow on local files.

## Inputs and Outputs

- **Inputs:** Define required input paths or parameters in `skill.json` and document CLI flags here.
- **Outputs:** Document output files, formats, and `--json` structured report fields here.

## Usage

```bash
{{PACKAGE_NAME}} --help
```

## Limitations and Failure Modes

- Document unsupported formats, size limits, and host binary requirements.
- Document deterministic exit codes matching `skill.json`.

## Security Constraints

- Reject path traversal (`..`) and unsafe symlinks.
- Never execute external binaries with `shell=True`.
- Isolate temporary files inside a per-run `tempfile.TemporaryDirectory` and clean up on both success and failure.
- Never embed secrets, PII, or real internal documents in fixtures or examples.
