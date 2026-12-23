"""Unit and CLI tests for repo-understanding Markdown and PNG renderers."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest
from src.analyzer import ExitCode, analyze_repository
from src.cli import main as cli_main
from src.renderer import (
    export_brief_and_diagram,
    render_infographic_png,
    render_markdown,
)


def _make_python_service(root: Path) -> Path:
    repo = root / "orders-svc"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / "README.md").write_text(
        "# Orders Service\n\nProcesses customer order events safely.\n",
        encoding="utf-8",
    )
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "orders-svc"\nversion = "0.2.0"\n'
        'dependencies = ["fastapi"]\n',
        encoding="utf-8",
    )
    (repo / "src" / "app.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8"
    )
    (repo / "tests" / "test_app.py").write_text(
        "def test_ok():\n    assert 1 == 1\n", encoding="utf-8"
    )
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        "name: CI\non: [push]\njobs:\n  t:\n    steps:\n      - run: pytest\n",
        encoding="utf-8",
    )
    return repo


def _make_sparse_repo(root: Path) -> Path:
    repo = root / "bare-repo"
    repo.mkdir(parents=True)
    (repo / "run.py").write_text("x = 1\n", encoding="utf-8")
    return repo


def test_render_infographic_png_produces_valid_1200x760_png(tmp_path: Path) -> None:
    """Infographic renderer writes a valid 1200x760 RGB PNG atomically."""
    repo = _make_python_service(tmp_path)
    analysis = analyze_repository(repo)
    diagram_path = tmp_path / "out" / "arch.png"

    written = render_infographic_png(analysis, diagram_path)
    assert diagram_path.is_file()
    raw = diagram_path.read_bytes()
    assert written == len(raw)
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    assert b"IHDR" in raw[:32]
    assert b"IDAT" in raw
    assert raw.endswith(b"IEND\xaeB`\x82")

    width, height = struct.unpack("!II", raw[16:24])
    assert (width, height) == (1200, 760)


def test_render_markdown_contains_all_required_sections(tmp_path: Path) -> None:
    """Markdown brief contains summary, embedded PNG, folder map, and translations."""
    repo = _make_python_service(tmp_path)
    analysis = analyze_repository(repo)
    md = render_markdown(analysis, "images/arch.png")

    assert "# Repository Briefing: `orders-svc`" in md
    assert "![Architecture Infographic for orders-svc](images/arch.png)" in md
    assert "## Main Folders & Real Responsibilities" in md
    assert "| `src/` |" in md
    assert "## End-to-End Purpose & System Flow" in md
    assert "### 1. How Inputs Enter" in md
    assert "### 2. How State & Side Effects Are Governed" in md
    assert "### 3. Where Failure Modes Live" in md
    assert "### 4. How Value Is Delivered" in md
    assert "## Technical Concepts in Plain English & Engineering Contracts" in md
    assert "**APIs & Entrypoints**" in md
    assert "**CI Quality Gates**" in md
    assert "## Explicit Unknowns & Verification Gaps" in md


def test_export_computes_relative_diagram_link(tmp_path: Path) -> None:
    """Exported brief embeds a portable relative path to the generated diagram."""
    repo = _make_sparse_repo(tmp_path)
    analysis = analyze_repository(repo)

    out_md = tmp_path / "reports" / "brief.md"
    out_png = tmp_path / "reports" / "assets" / "arch.png"
    md_bytes, png_bytes = export_brief_and_diagram(analysis, out_md, out_png)

    assert md_bytes > 200
    assert png_bytes > 1000
    content = out_md.read_text(encoding="utf-8")
    assert "](assets/arch.png)" in content
    assert "No descriptive README summary was found" in content


def test_cli_end_to_end_json_and_error_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI repo-understand exports artifacts, emits JSON, and enforces safety."""
    repo = _make_python_service(tmp_path)
    out_md = tmp_path / "brief.md"
    out_png = tmp_path / "arch.png"

    rc = cli_main([
        "--repo",
        str(repo),
        "--out",
        str(out_md),
        "--diagram",
        str(out_png),
        "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["repo_name"] == "orders-svc"
    assert payload["archetype"] == "python-service"
    assert out_md.is_file()
    assert out_png.is_file()

    # Invalid diagram extension
    bad_ext_rc = cli_main([
        "--repo",
        str(repo),
        "--out",
        str(out_md),
        "--diagram",
        str(tmp_path / "arch.jpg"),
        "--json",
    ])
    assert bad_ext_rc == int(ExitCode.INVALID_INPUT)
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["ok"] is False
    assert err_payload["error_code"] == "UNSUPPORTED_FORMAT"

    # Path traversal rejected
    trav_rc = cli_main([
        "--repo",
        str(repo),
        "--out",
        str(tmp_path / ".." / "escape.md"),
        "--diagram",
        str(out_png),
        "--json",
    ])
    assert trav_rc == int(ExitCode.SECURITY_ERROR)
    trav_payload = json.loads(capsys.readouterr().out)
    assert trav_payload["error_code"] == "PATH_TRAVERSAL"
