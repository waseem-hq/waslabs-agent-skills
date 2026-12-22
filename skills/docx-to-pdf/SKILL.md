---
name: docx-to-pdf
description: Convert local Microsoft Word (.docx or .doc) documents into PDF files using headless LibreOffice with isolated temp profiles, strict path safety, timeouts, and structured JSON reports.
---

# DOCX to PDF Converter (`docx-to-pdf`)

Deterministically converts `.docx` and `.doc` Word documents into `.pdf` files via headless LibreOffice (`soffice`) with sandboxing, path-traversal and symlink protection, atomic output writes, and structured reporting.

## Trigger Conditions

Use this skill when:
- The user or an upstream workflow needs to convert a local `.docx` or `.doc` document to `.pdf`.
- An agent needs a deterministic CLI command with structured JSON output and explicit exit codes for Word-to-PDF conversion.

Do **not** use this skill when:
- The input is Markdown, HTML, plain text, or an image (use a format-specific converter instead).
- The file is encrypted/password-protected (headless conversion will fail without interactive decryption).

## Inputs and Outputs

### Inputs
- `--input <path>` *(required)*: Local path to an existing `.docx` or `.doc` file. Must not contain `..` traversal segments or traverse unsafe symlinks.
- `--output <path>` *(required)*: Destination `.pdf` file path. Parent directories are created if absent; output is moved atomically.
- `--timeout <seconds>` *(optional, default: `60`)*: Maximum subprocess runtime in seconds (`1`–`600`).
- `--json` *(optional flag)*: Emit a single structured JSON report to `stdout`.

### Outputs
- A valid `.pdf` file written atomically to `--output`.
- When `--json` is passed, a JSON object on `stdout`:
  ```json
  {
    "ok": true,
    "exit_code": 0,
    "input_path": "/path/to/sample.docx",
    "output_path": "/path/to/sample.pdf",
    "bytes_written": 12480,
    "duration_ms": 842,
    "libreoffice_binary": "/usr/bin/soffice",
    "error_code": null,
    "error_message": null
  }
  ```

## Usage

```bash
# Install the skill package in editable mode
pip install -e skills/docx-to-pdf

# Convert a document with structured JSON output
waslabs-docx-to-pdf \
  --input skills/docx-to-pdf/tests/fixtures/sample.docx \
  --output /tmp/sample.pdf \
  --timeout 60 \
  --json
```

## Limitations

- Requires LibreOffice (`soffice` or `libreoffice`) installed on the host machine.
- Font rendering depends on fonts installed on the host OS; missing proprietary fonts may trigger LibreOffice font substitution.
- Embedded VBA macros and external linked objects are not executed.
- Password-protected or structurally corrupted `.docx`/`.doc` files cannot be converted.

## Failure Modes and Exit Codes

| Exit Code | Error Code | Meaning |
| --- | --- | --- |
| `0` | `null` | Conversion succeeded and output PDF verified (`%PDF-` header). |
| `2` | `INVALID_INPUT`, `UNSUPPORTED_FORMAT`, `CORRUPT_INPUT` | Missing file, bad extension, invalid timeout, or corrupt document. |
| `3` | `PATH_TRAVERSAL`, `UNSAFE_SYMLINK` | Input or output path contains `..` segments, null bytes, or unsafe symlinks. |
| `4` | `MISSING_DEPENDENCY` | LibreOffice (`soffice`) binary was not found on the host. |
| `5` | `TIMEOUT` | Conversion exceeded `--timeout` seconds and was terminated. |
| `6` | `CONVERSION_FAILED` | LibreOffice exited non-zero or failed to produce a valid PDF. |

## Security Constraints

- Rejects raw paths containing `..` traversal segments or null bytes before touching the filesystem.
- Rejects symlinked inputs, symlinked outputs, and unsafe symlinked parent directories.
- Stages input under a sanitized filename inside a per-run `tempfile.TemporaryDirectory` so unusual filenames cannot be misinterpreted as CLI flags.
- Runs `soffice --headless --convert-to pdf` with `shell=False`, isolated `HOME`/`XDG_*` variables, and `-env:UserInstallation=file://...` inside the per-run temporary directory.
- Enforces finite subprocess timeouts and cleans up all temporary files on both success and failure.
- Moves verified PDF output into place atomically (`os.replace`) so partial or corrupted PDFs are never left at `--output`.
