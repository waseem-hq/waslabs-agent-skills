"""Unit and integration tests for waslabs-docx-to-pdf."""

from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path
from unittest import mock

import pytest
from src.cli import main as cli_main
from src.converter import (
    ConversionError,
    ExitCode,
    convert_docx_to_pdf,
    find_libreoffice_binary,
)

FIXTURE_DOCX = Path(__file__).resolve().parent / "fixtures" / "sample.docx"
MINIMAL_PDF_BYTES = (
    b"%PDF-1.4\n"
    b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
    b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
    b"trailer << /Root 1 0 R >>\n%%EOF\n"
)


def _create_minimal_docx(target: Path, text: str = "Waslabs synthetic test") -> Path:
    """Generate a minimal, valid OOXML .docx archive for testing."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document_xml)
    return target


def test_committed_fixture_is_valid_docx() -> None:
    """Ensure the committed sample.docx fixture exists and is a valid OOXML file."""
    assert FIXTURE_DOCX.is_file()
    with zipfile.ZipFile(FIXTURE_DOCX, "r") as archive:
        names = set(archive.namelist())
        assert "[Content_Types].xml" in names
        assert "word/document.xml" in names


def test_valid_conversion_with_isolated_profile_and_cleanup(tmp_path: Path) -> None:
    """Verify headless invocation flags, temp isolation, atomic write, and cleanup."""
    output_pdf = tmp_path / "nested" / "result.pdf"
    captured_tmp_roots: list[Path] = []

    def fake_run(
        cmd: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: float,
        check: bool,
        env: dict[str, str],
        cwd: str,
    ) -> subprocess.CompletedProcess[str]:
        assert capture_output is True
        assert text is True
        assert check is False
        assert timeout == 30.0
        assert "--headless" in cmd
        assert "--convert-to" in cmd
        assert "pdf" in cmd

        profile_args = [arg for arg in cmd if arg.startswith("-env:UserInstallation=")]
        assert len(profile_args) == 1
        assert profile_args[0].startswith("-env:UserInstallation=file://")

        tmp_root = Path(cwd)
        captured_tmp_roots.append(tmp_root)
        assert Path(env["HOME"]).is_relative_to(tmp_root)
        assert Path(env["XDG_CONFIG_HOME"]).is_relative_to(tmp_root)

        out_dir = Path(cmd[cmd.index("--outdir") + 1])
        staged_in = Path(cmd[-1])
        assert staged_in.is_file()
        assert staged_in.parent.is_relative_to(tmp_root)
        (out_dir / f"{staged_in.stem}.pdf").write_bytes(MINIMAL_PDF_BYTES)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        mock.patch(
            "src.converter.find_libreoffice_binary",
            return_value="/bin/soffice",
        ),
        mock.patch("src.converter.subprocess.run", side_effect=fake_run),
    ):
        report = convert_docx_to_pdf(FIXTURE_DOCX, output_pdf, timeout_seconds=30.0)

    assert report.ok is True
    assert report.exit_code == ExitCode.SUCCESS
    assert report.bytes_written == len(MINIMAL_PDF_BYTES)
    assert report.libreoffice_binary == "/bin/soffice"
    assert output_pdf.read_bytes() == MINIMAL_PDF_BYTES
    assert len(captured_tmp_roots) == 1
    assert not captured_tmp_roots[0].exists(), "Temporary directory was not cleaned up"


def test_missing_input_file_raises_invalid_input(tmp_path: Path) -> None:
    """Missing input files fail cleanly with ExitCode.INVALID_INPUT."""
    missing = tmp_path / "does-not-exist.docx"
    output = tmp_path / "out.pdf"
    with pytest.raises(ConversionError) as exc_info:
        convert_docx_to_pdf(missing, output)

    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.exit_code == ExitCode.INVALID_INPUT


def test_corrupt_docx_rejected(tmp_path: Path) -> None:
    """Corrupt or non-OOXML .docx inputs are rejected before launching LibreOffice."""
    bad_docx = tmp_path / "corrupt.docx"
    bad_docx.write_bytes(b"not a valid zip file")
    output = tmp_path / "out.pdf"

    with pytest.raises(ConversionError) as exc_info:
        convert_docx_to_pdf(bad_docx, output)

    assert exc_info.value.code == "CORRUPT_INPUT"
    assert exc_info.value.exit_code == ExitCode.INVALID_INPUT


def test_docx_missing_ooxml_entries_rejected(tmp_path: Path) -> None:
    """A valid ZIP lacking word/document.xml is rejected as corrupt."""
    empty_zip = tmp_path / "incomplete.docx"
    with zipfile.ZipFile(empty_zip, "w") as archive:
        archive.writestr("readme.txt", "not a word doc")
    output = tmp_path / "out.pdf"

    with pytest.raises(ConversionError) as exc_info:
        convert_docx_to_pdf(empty_zip, output)

    assert exc_info.value.code == "CORRUPT_INPUT"
    assert exc_info.value.exit_code == ExitCode.INVALID_INPUT


def test_corrupt_doc_rejected(tmp_path: Path) -> None:
    """Corrupt .doc inputs lacking OLE2/RTF headers are rejected."""
    bad_doc = tmp_path / "corrupt.doc"
    bad_doc.write_bytes(b"plain garbage bytes")
    output = tmp_path / "out.pdf"

    with pytest.raises(ConversionError) as exc_info:
        convert_docx_to_pdf(bad_doc, output)

    assert exc_info.value.code == "CORRUPT_INPUT"
    assert exc_info.value.exit_code == ExitCode.INVALID_INPUT


def test_unsupported_extensions_rejected(tmp_path: Path) -> None:
    """Unsupported input or output file extensions are rejected."""
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("hello", encoding="utf-8")
    with pytest.raises(ConversionError) as exc_info:
        convert_docx_to_pdf(txt_file, tmp_path / "notes.pdf")
    assert exc_info.value.code == "UNSUPPORTED_FORMAT"
    assert exc_info.value.exit_code == ExitCode.INVALID_INPUT

    valid_docx = _create_minimal_docx(tmp_path / "valid.docx")
    with pytest.raises(ConversionError) as exc_info_out:
        convert_docx_to_pdf(valid_docx, tmp_path / "out.txt")
    assert exc_info_out.value.code == "UNSUPPORTED_FORMAT"
    assert exc_info_out.value.exit_code == ExitCode.INVALID_INPUT


def test_path_traversal_rejected_for_input_and_output(tmp_path: Path) -> None:
    """Paths containing '..' segments are rejected with ExitCode.SECURITY_ERROR."""
    valid_docx = _create_minimal_docx(tmp_path / "valid.docx")
    traversal_in = tmp_path / "sub" / ".." / "valid.docx"
    with pytest.raises(ConversionError) as exc_in:
        convert_docx_to_pdf(traversal_in, tmp_path / "out.pdf")
    assert exc_in.value.code == "PATH_TRAVERSAL"
    assert exc_in.value.exit_code == ExitCode.SECURITY_ERROR

    traversal_out = tmp_path / "sub" / ".." / "out.pdf"
    with pytest.raises(ConversionError) as exc_out:
        convert_docx_to_pdf(valid_docx, traversal_out)
    assert exc_out.value.code == "PATH_TRAVERSAL"
    assert exc_out.value.exit_code == ExitCode.SECURITY_ERROR


def test_symlink_input_and_output_rejected(tmp_path: Path) -> None:
    """Direct symlinks and symlinked parent directories are rejected."""
    real_docx = _create_minimal_docx(tmp_path / "real.docx")
    link_docx = tmp_path / "link.docx"
    link_docx.symlink_to(real_docx)

    with pytest.raises(ConversionError) as exc_link_in:
        convert_docx_to_pdf(link_docx, tmp_path / "out.pdf")
    assert exc_link_in.value.code == "UNSAFE_SYMLINK"
    assert exc_link_in.value.exit_code == ExitCode.SECURITY_ERROR

    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    link_dir = tmp_path / "link_dir"
    link_dir.symlink_to(real_dir)

    with pytest.raises(ConversionError) as exc_link_out_dir:
        convert_docx_to_pdf(real_docx, link_dir / "out.pdf")
    assert exc_link_out_dir.value.code == "UNSAFE_SYMLINK"
    assert exc_link_out_dir.value.exit_code == ExitCode.SECURITY_ERROR


def test_missing_libreoffice_binary_reports_dependency_error(tmp_path: Path) -> None:
    """Missing soffice binary returns ExitCode.DEPENDENCY_MISSING."""
    valid_docx = _create_minimal_docx(tmp_path / "valid.docx")
    output = tmp_path / "out.pdf"

    with mock.patch("src.converter.find_libreoffice_binary", return_value=None):
        with pytest.raises(ConversionError) as exc_info:
            convert_docx_to_pdf(valid_docx, output)

    assert exc_info.value.code == "MISSING_DEPENDENCY"
    assert exc_info.value.exit_code == ExitCode.DEPENDENCY_MISSING
    assert not output.exists()


def test_timeout_error_and_temp_cleanup(tmp_path: Path) -> None:
    """Subprocess timeouts return ExitCode.TIMEOUT and leave no temp/output files."""
    valid_docx = _create_minimal_docx(tmp_path / "valid.docx")
    output = tmp_path / "out.pdf"
    captured_tmp_roots: list[Path] = []

    def timeout_run(
        cmd: list[str],
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        cwd = kwargs.get("cwd")
        assert isinstance(cwd, str)
        captured_tmp_roots.append(Path(cwd))
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=1.0)

    with (
        mock.patch(
            "src.converter.find_libreoffice_binary",
            return_value="/bin/soffice",
        ),
        mock.patch("src.converter.subprocess.run", side_effect=timeout_run),
    ):
        with pytest.raises(ConversionError) as exc_info:
            convert_docx_to_pdf(valid_docx, output, timeout_seconds=1.0)

    assert exc_info.value.code == "TIMEOUT"
    assert exc_info.value.exit_code == ExitCode.TIMEOUT
    assert not output.exists()
    assert len(captured_tmp_roots) == 1
    assert not captured_tmp_roots[0].exists()


def test_nonzero_libreoffice_exit_reports_conversion_failed(tmp_path: Path) -> None:
    """Non-zero LibreOffice exits return ExitCode.CONVERSION_FAILED with details."""
    valid_docx = _create_minimal_docx(tmp_path / "valid.docx")
    output = tmp_path / "out.pdf"
    failed_proc = subprocess.CompletedProcess(
        args=["/bin/soffice"],
        returncode=1,
        stdout="",
        stderr="Error: source file could not be loaded",
    )

    with (
        mock.patch(
            "src.converter.find_libreoffice_binary",
            return_value="/bin/soffice",
        ),
        mock.patch("src.converter.subprocess.run", return_value=failed_proc),
    ):
        with pytest.raises(ConversionError) as exc_info:
            convert_docx_to_pdf(valid_docx, output)

    assert exc_info.value.code == "CONVERSION_FAILED"
    assert exc_info.value.exit_code == ExitCode.CONVERSION_FAILED
    assert "could not be loaded" in exc_info.value.message
    assert not output.exists()


def test_cli_json_success_and_error_reporting(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI emits structured JSON reports and returns matching exit codes."""
    output_pdf = tmp_path / "cli-out.pdf"

    def fake_run(
        cmd: list[str],
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        out_dir = Path(cmd[cmd.index("--outdir") + 1])
        staged_in = Path(cmd[-1])
        (out_dir / f"{staged_in.stem}.pdf").write_bytes(MINIMAL_PDF_BYTES)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        mock.patch(
            "src.converter.find_libreoffice_binary",
            return_value="/bin/soffice",
        ),
        mock.patch("src.converter.subprocess.run", side_effect=fake_run),
    ):
        rc = cli_main([
            "--input",
            str(FIXTURE_DOCX),
            "--output",
            str(output_pdf),
            "--timeout",
            "45",
            "--json",
        ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["exit_code"] == 0
    assert payload["bytes_written"] == len(MINIMAL_PDF_BYTES)

    # Error path via CLI --json
    err_rc = cli_main([
        "--input",
        str(tmp_path / ".." / "escape.docx"),
        "--output",
        str(output_pdf),
        "--json",
    ])
    assert err_rc == int(ExitCode.SECURITY_ERROR)
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["ok"] is False
    assert err_payload["error_code"] == "PATH_TRAVERSAL"


@pytest.mark.skipif(
    find_libreoffice_binary() is None,
    reason="LibreOffice (soffice) is not installed on this host.",
)
def test_live_libreoffice_conversion(tmp_path: Path) -> None:
    """End-to-end conversion test using a real LibreOffice installation."""
    output_pdf = tmp_path / "live-sample.pdf"
    report = convert_docx_to_pdf(FIXTURE_DOCX, output_pdf, timeout_seconds=60.0)

    assert report.ok is True
    assert report.exit_code == 0
    assert output_pdf.is_file()
    data = output_pdf.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 100
