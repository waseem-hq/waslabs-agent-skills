"""Secure, isolated DOCX/DOC to PDF converter powered by headless LibreOffice."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

SUPPORTED_INPUT_EXTENSIONS = frozenset({".docx", ".doc"})
SUPPORTED_OUTPUT_EXTENSION = ".pdf"
MAX_TIMEOUT_SECONDS = 600.0
MIN_TIMEOUT_SECONDS = 0.1
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
RTF_MAGIC = b"{\\rtf"
PDF_MAGIC = b"%PDF-"

MACOS_SYSTEM_SYMLINKS = frozenset({
    Path("/tmp"),  # noqa: S108
    Path("/var"),
    Path("/etc"),
})

MACOS_SOFFICE_PATH = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")

SAFE_ENV_PASSTHROUGH = (
    "PATH",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "FONTCONFIG_PATH",
    "FONTCONFIG_FILE",
    "LD_LIBRARY_PATH",
    "DYLD_LIBRARY_PATH",
    "SYSTEMROOT",
)


class ExitCode(IntEnum):
    """Deterministic exit codes matching skill.json."""

    SUCCESS = 0
    INVALID_INPUT = 2
    SECURITY_ERROR = 3
    DEPENDENCY_MISSING = 4
    TIMEOUT = 5
    CONVERSION_FAILED = 6


class ConversionError(Exception):
    """Structured error raised when document validation or conversion fails."""

    def __init__(
        self,
        code: str,
        message: str,
        exit_code: ExitCode,
        *,
        stderr_snippet: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.stderr_snippet = stderr_snippet


@dataclass(frozen=True)
class ConversionReport:
    """Structured result emitted by convert_docx_to_pdf and the CLI."""

    ok: bool
    exit_code: int
    input_path: str
    output_path: str
    bytes_written: int | None
    duration_ms: int
    libreoffice_binary: str | None
    error_code: str | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize report into a JSON-compatible dictionary."""
        return {
            "ok": self.ok,
            "exit_code": self.exit_code,
            "input_path": self.input_path,
            "output_path": self.output_path,
            "bytes_written": self.bytes_written,
            "duration_ms": self.duration_ms,
            "libreoffice_binary": self.libreoffice_binary,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }

    def to_json(self) -> str:
        """Serialize report to a JSON string."""
        return json.dumps(self.to_dict(), indent=2)


def _is_benign_os_symlink(path: Path) -> bool:
    """Allow standard macOS root-level OS symlinks (/var, /tmp, /etc -> /private/*)."""
    if path not in MACOS_SYSTEM_SYMLINKS:
        return False
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    return resolved == Path("/private") / path.name


def _validate_safe_path(
    raw_path: Path,
    label: str,
    *,
    allowed_root: Path | None = None,
) -> Path:
    """Reject null bytes, path traversal ('..'), and unsafe symlinks."""
    raw_str = str(raw_path)
    if not raw_str or "\x00" in raw_str:
        raise ConversionError(
            "PATH_TRAVERSAL",
            f"Invalid {label} path: empty or contains null byte.",
            ExitCode.SECURITY_ERROR,
        )

    if ".." in raw_path.parts:
        raise ConversionError(
            "PATH_TRAVERSAL",
            f"Rejected {label} path containing '..' traversal segment: {raw_path}",
            ExitCode.SECURITY_ERROR,
        )

    expanded = raw_path if raw_path.is_absolute() else (Path.cwd() / raw_path)

    if expanded.is_symlink():
        raise ConversionError(
            "UNSAFE_SYMLINK",
            f"Rejected symlinked {label} path: {raw_path}",
            ExitCode.SECURITY_ERROR,
        )

    for ancestor in expanded.parents:
        if ancestor.is_symlink() and not _is_benign_os_symlink(ancestor):
            raise ConversionError(
                "UNSAFE_SYMLINK",
                f"Rejected {label} path traversing symlinked directory: {ancestor}",
                ExitCode.SECURITY_ERROR,
            )

    resolved = expanded.resolve(strict=False)
    if allowed_root is not None:
        resolved_root = allowed_root.resolve(strict=False)
        try:
            resolved.relative_to(resolved_root)
        except ValueError as exc:
            raise ConversionError(
                "PATH_TRAVERSAL",
                f"Resolved {label} path escapes allowed root {resolved_root}.",
                ExitCode.SECURITY_ERROR,
            ) from exc

    return resolved


def _validate_input_document(input_path: Path) -> None:
    """Ensure input exists, is a regular non-empty file, and looks valid."""
    if not input_path.exists():
        raise ConversionError(
            "INVALID_INPUT",
            f"Input file does not exist: {input_path}",
            ExitCode.INVALID_INPUT,
        )

    try:
        file_stat = os.lstat(input_path)
    except OSError as exc:
        raise ConversionError(
            "INVALID_INPUT",
            f"Unable to stat input file: {exc}",
            ExitCode.INVALID_INPUT,
        ) from exc

    if not stat.S_ISREG(file_stat.st_mode):
        raise ConversionError(
            "INVALID_INPUT",
            f"Input path must be a regular file: {input_path}",
            ExitCode.INVALID_INPUT,
        )

    if file_stat.st_size == 0:
        raise ConversionError(
            "CORRUPT_INPUT",
            f"Input document is empty (0 bytes): {input_path}",
            ExitCode.INVALID_INPUT,
        )

    suffix = input_path.suffix.lower()
    if suffix not in SUPPORTED_INPUT_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_INPUT_EXTENSIONS))
        raise ConversionError(
            "UNSUPPORTED_FORMAT",
            f"Unsupported input extension {suffix!r}. Expected one of: {allowed}.",
            ExitCode.INVALID_INPUT,
        )

    if suffix == ".docx":
        try:
            with zipfile.ZipFile(input_path, "r") as archive:
                names = set(archive.namelist())
                required_entries = {"[Content_Types].xml", "word/document.xml"}
                if not required_entries.issubset(names):
                    raise ConversionError(
                        "CORRUPT_INPUT",
                        "Input .docx archive is missing required OOXML entries.",
                        ExitCode.INVALID_INPUT,
                    )
        except zipfile.BadZipFile as exc:
            raise ConversionError(
                "CORRUPT_INPUT",
                f"Input .docx file is not a valid ZIP/OOXML document: {exc}",
                ExitCode.INVALID_INPUT,
            ) from exc
    elif suffix == ".doc":
        try:
            with input_path.open("rb") as handle:
                header = handle.read(8)
        except OSError as exc:
            raise ConversionError(
                "INVALID_INPUT",
                f"Failed to read input .doc file: {exc}",
                ExitCode.INVALID_INPUT,
            ) from exc
        if not (header.startswith(OLE2_MAGIC) or header.startswith(RTF_MAGIC)):
            raise ConversionError(
                "CORRUPT_INPUT",
                "Input .doc file does not have a valid Word/OLE2 or RTF header.",
                ExitCode.INVALID_INPUT,
            )


def _validate_output_path(output_path: Path) -> None:
    """Validate destination PDF path requirements."""
    if output_path.suffix.lower() != SUPPORTED_OUTPUT_EXTENSION:
        raise ConversionError(
            "UNSUPPORTED_FORMAT",
            f"Output path must end with '.pdf', got {output_path.suffix!r}.",
            ExitCode.INVALID_INPUT,
        )
    if output_path.exists() and output_path.is_dir():
        raise ConversionError(
            "INVALID_INPUT",
            f"Output path points to an existing directory: {output_path}",
            ExitCode.INVALID_INPUT,
        )


def _validate_timeout(timeout_seconds: float) -> float:
    """Validate finite subprocess timeout bounds."""
    if timeout_seconds < MIN_TIMEOUT_SECONDS or timeout_seconds > MAX_TIMEOUT_SECONDS:
        raise ConversionError(
            "INVALID_INPUT",
            (
                f"Timeout must be between {MIN_TIMEOUT_SECONDS} and "
                f"{MAX_TIMEOUT_SECONDS} seconds, got {timeout_seconds}."
            ),
            ExitCode.INVALID_INPUT,
        )
    return float(timeout_seconds)


def find_libreoffice_binary(explicit_binary: str | None = None) -> str | None:
    """Locate the LibreOffice soffice executable on the host."""
    if explicit_binary is not None:
        candidate = Path(explicit_binary)
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        return shutil.which(explicit_binary)

    for binary_name in ("soffice", "libreoffice"):
        found = shutil.which(binary_name)
        if found:
            return found

    if MACOS_SOFFICE_PATH.is_file() and os.access(MACOS_SOFFICE_PATH, os.X_OK):
        return str(MACOS_SOFFICE_PATH)

    return None


def _build_isolated_env(home_dir: Path, tmp_dir: Path) -> dict[str, str]:
    """Construct a minimal, profile-isolated environment for headless LibreOffice."""
    env: dict[str, str] = {}
    for key in SAFE_ENV_PASSTHROUGH:
        value = os.environ.get(key)
        if value is not None:
            env[key] = value

    xdg_config = home_dir / ".config"
    xdg_cache = home_dir / ".cache"
    xdg_data = home_dir / ".local" / "share"
    for directory in (home_dir, xdg_config, xdg_cache, xdg_data):
        directory.mkdir(parents=True, exist_ok=True)

    env["HOME"] = str(home_dir)
    env["TMPDIR"] = str(tmp_dir)
    env["XDG_CONFIG_HOME"] = str(xdg_config)
    env["XDG_CACHE_HOME"] = str(xdg_cache)
    env["XDG_DATA_HOME"] = str(xdg_data)
    env["SAL_USE_VCLPLUGIN"] = "svp"
    return env


def _atomic_move_file(source: Path, destination: Path) -> int:
    """Atomically move source to destination, even across filesystems."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_target: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=".waslabs-pdf-",
            suffix=".tmp",
            delete=False,
        ) as tmp_handle:
            tmp_target = Path(tmp_handle.name)
            with source.open("rb") as src_handle:
                shutil.copyfileobj(src_handle, tmp_handle)
            tmp_handle.flush()
            os.fsync(tmp_handle.fileno())
            size_bytes = tmp_target.stat().st_size

        os.replace(tmp_target, destination)
        tmp_target = None
        return size_bytes
    finally:
        if tmp_target is not None and tmp_target.exists():
            tmp_target.unlink(missing_ok=True)


def _truncate_diagnostic(text: str | None, max_chars: int = 400) -> str | None:
    """Sanitize and bound subprocess stderr output for error reports."""
    if not text:
        return None
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return None
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[:max_chars]}..."


def convert_docx_to_pdf(
    input_path: str | Path,
    output_path: str | Path,
    *,
    timeout_seconds: float = 60.0,
    soffice_binary: str | None = None,
    allowed_root: Path | None = None,
) -> ConversionReport:
    """Convert a .docx or .doc file to .pdf using isolated headless LibreOffice."""
    started = time.monotonic()

    validated_timeout = _validate_timeout(timeout_seconds)
    resolved_input = _validate_safe_path(
        Path(input_path), "input", allowed_root=allowed_root
    )
    resolved_output = _validate_safe_path(
        Path(output_path), "output", allowed_root=allowed_root
    )
    _validate_input_document(resolved_input)
    _validate_output_path(resolved_output)

    binary = find_libreoffice_binary(soffice_binary)
    if binary is None:
        raise ConversionError(
            "MISSING_DEPENDENCY",
            (
                "LibreOffice ('soffice') binary was not found. "
                "Install LibreOffice Writer to run docx-to-pdf conversions."
            ),
            ExitCode.DEPENDENCY_MISSING,
        )

    with tempfile.TemporaryDirectory(prefix="waslabs-docx-to-pdf-") as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        profile_dir = tmp_root / "lo_profile"
        home_dir = tmp_root / "home"
        stage_dir = tmp_root / "in"
        out_dir = tmp_root / "out"
        for directory in (profile_dir, home_dir, stage_dir, out_dir):
            directory.mkdir(parents=True, exist_ok=True)

        # Stage input with a safe neutral filename to prevent flag injection.
        staged_input = stage_dir / f"document{resolved_input.suffix.lower()}"
        shutil.copy2(resolved_input, staged_input)

        env = _build_isolated_env(home_dir, tmp_root)
        cmd = [
            binary,
            "--headless",
            "--nologo",
            "--nodefault",
            "--nofirststartwizard",
            "--norestore",
            f"-env:UserInstallation={profile_dir.as_uri()}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(staged_input),
        ]

        try:
            proc = subprocess.run(  # noqa: S603
                cmd,
                capture_output=True,
                text=True,
                timeout=validated_timeout,
                check=False,
                env=env,
                cwd=str(tmp_root),
            )
        except subprocess.TimeoutExpired as exc:
            raise ConversionError(
                "TIMEOUT",
                f"LibreOffice conversion timed out after {validated_timeout:g}s.",
                ExitCode.TIMEOUT,
            ) from exc
        except OSError as exc:
            raise ConversionError(
                "CONVERSION_FAILED",
                f"Failed to launch LibreOffice binary: {exc}",
                ExitCode.CONVERSION_FAILED,
            ) from exc

        if proc.returncode != 0:
            detail = _truncate_diagnostic(proc.stderr or proc.stdout)
            msg = f"LibreOffice exited with status {proc.returncode}."
            if detail:
                msg = f"{msg} Details: {detail}"
            raise ConversionError(
                "CONVERSION_FAILED",
                msg,
                ExitCode.CONVERSION_FAILED,
                stderr_snippet=detail,
            )

        generated_pdf = out_dir / "document.pdf"
        if not generated_pdf.is_file():
            raise ConversionError(
                "CONVERSION_FAILED",
                "LibreOffice completed without producing an output PDF file.",
                ExitCode.CONVERSION_FAILED,
            )

        with generated_pdf.open("rb") as pdf_handle:
            magic = pdf_handle.read(len(PDF_MAGIC))
        if magic != PDF_MAGIC:
            raise ConversionError(
                "CONVERSION_FAILED",
                "Generated output does not contain a valid '%PDF-' header.",
                ExitCode.CONVERSION_FAILED,
            )

        bytes_written = _atomic_move_file(generated_pdf, resolved_output)

    elapsed_ms = int((time.monotonic() - started) * 1000)
    return ConversionReport(
        ok=True,
        exit_code=int(ExitCode.SUCCESS),
        input_path=str(resolved_input),
        output_path=str(resolved_output),
        bytes_written=bytes_written,
        duration_ms=elapsed_ms,
        libreoffice_binary=binary,
    )
