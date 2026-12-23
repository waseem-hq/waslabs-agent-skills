"""Unit tests for repo-understanding static repository analyzer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from src.analyzer import AnalysisError, ExitCode, analyze_repository


def _build_python_service_fixture(root: Path) -> Path:
    """Create a realistic synthetic Python FastAPI service repository."""
    repo = root / "billing-api"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "infra").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)

    (repo / "README.md").write_text(
        "# Billing API\n\n"
        "A lightweight FastAPI service that validates invoice payloads and "
        "writes idempotent ledger snapshots.\n",
        encoding="utf-8",
    )
    (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (repo / "SECURITY.md").write_text(
        "# Security\nReport vulnerabilities privately.\n", encoding="utf-8"
    )
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "billing-api"\nversion = "1.0.0"\n'
        'dependencies = ["fastapi>=0.115", "sqlalchemy>=2.0"]\n\n'
        '[project.scripts]\nbilling-serve = "src.main:run"\n',
        encoding="utf-8",
    )
    (repo / "Dockerfile").write_text(
        'FROM python:3.12-slim\nCMD ["billing-serve"]\n', encoding="utf-8"
    )
    (repo / "src" / "main.py").write_text(
        "import os\nfrom fastapi import FastAPI\n\n"
        "app = FastAPI()\n\n"
        "@app.get('/health')\ndef health():\n    return {'ok': True}\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_health.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )
    (repo / "infra" / "service.yaml").write_text(
        "kind: Service\nmetadata:\n  name: billing-api\n", encoding="utf-8"
    )
    (repo / "docs" / "architecture.md").write_text(
        "# Architecture\nStateless API tier.\n", encoding="utf-8"
    )
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        "name: Service CI\non: [push, pull_request]\n"
        "jobs:\n  test:\n    steps:\n      - run: ruff check .\n"
        "      - run: mypy src\n      - run: pytest\n",
        encoding="utf-8",
    )
    return repo


def _build_skills_repo_fixture(root: Path) -> Path:
    """Create a synthetic reusable AI agent skills repository."""
    repo = root / "sample-agent-skills"
    skill_dir = repo / "skills" / "csv-clean"
    (skill_dir / "src").mkdir(parents=True)
    (skill_dir / "tests").mkdir(parents=True)
    (repo / "scripts").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)

    (repo / "README.md").write_text(
        "# Sample Agent Skills\n\n"
        "Curated, sandboxed AI agent skills with deterministic CLIs.\n",
        encoding="utf-8",
    )
    (repo / "CODEOWNERS").write_text("* @sample-org\n", encoding="utf-8")
    (repo / "SECURITY.md").write_text("# Security Policy\n", encoding="utf-8")
    (skill_dir / "SKILL.md").write_text(
        "---\nname: csv-clean\ndescription: Clean CSV files safely.\n---\n",
        encoding="utf-8",
    )
    (skill_dir / "skill.json").write_text(
        json.dumps({
            "name": "csv-clean",
            "version": "0.1.0",
            "entrypoint": {"cli": "waslabs-csv-clean", "module": "src/cli.py"},
            "exit_codes": {"0": "Success", "2": "Invalid input"},
        }),
        encoding="utf-8",
    )
    (skill_dir / "src" / "cli.py").write_text(
        "import argparse, os, tempfile\n"
        "def run(src, dst):\n"
        "    with tempfile.TemporaryDirectory() as tmp:\n"
        "        os.replace(src, dst)\n",
        encoding="utf-8",
    )
    (skill_dir / "tests" / "test_cli.py").write_text(
        "def test_clean():\n    assert True\n", encoding="utf-8"
    )
    (repo / "scripts" / "validate_skills.py").write_text(
        "SECRET_PATTERNS = ()\n", encoding="utf-8"
    )
    (repo / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        "name: Skills CI\non:\n  push:\n  pull_request:\n"
        "jobs:\n  check:\n    steps:\n      - run: python3 scripts/validate_skills.py\n"
        "      - run: pytest\n",
        encoding="utf-8",
    )
    return repo


def _build_sparse_repo_fixture(root: Path) -> Path:
    """Create a minimal repository with missing README, docs, tests, and CI."""
    repo = root / "mystery-tool"
    repo.mkdir(parents=True)
    (repo / "script.py").write_text("print('hello')\n", encoding="utf-8")
    return repo


def test_analyze_python_service_fixture(tmp_path: Path) -> None:
    """Analyzer classifies Python service, maps folders, and detects CI & APIs."""
    repo = _build_python_service_fixture(tmp_path)
    analysis = analyze_repository(repo)

    assert analysis.repo_name == "billing-api"
    assert analysis.archetype == "python-service"
    assert analysis.readme_path == "README.md"
    assert "FastAPI service" in (analysis.readme_summary or "")
    assert analysis.license_name == "MIT"

    folder_names = {f.name for f in analysis.folder_map}
    assert {"src/", "tests/", "infra/", "docs/", ".github/"}.issubset(folder_names)
    assert any("billing-serve" in ep for ep in analysis.entrypoints)
    assert len(analysis.ci_workflows) == 1
    assert "Pytest suite" in analysis.ci_workflows[0].checks
    assert analysis.signals.has_security_policy is True


def test_analyze_skills_repo_fixture(tmp_path: Path) -> None:
    """Analyzer detects skills archetype, skill CLIs, and governance signals."""
    repo = _build_skills_repo_fixture(tmp_path)
    analysis = analyze_repository(repo)

    assert analysis.archetype == "agent-skills-repo"
    assert analysis.discovered_skills == ("csv-clean",)
    assert any("waslabs-csv-clean" in ep for ep in analysis.entrypoints)
    assert analysis.signals.has_codeowners is True
    assert analysis.signals.has_idempotency_signals is True
    assert analysis.signals.has_secret_scanning is True


def test_analyze_sparse_missing_docs_flags_unknowns(tmp_path: Path) -> None:
    """Sparse repo explicitly records missing README, docs, tests, CI, and infra."""
    repo = _build_sparse_repo_fixture(tmp_path)
    analysis = analyze_repository(repo)

    assert analysis.readme_path is None
    assert analysis.readme_summary is None
    assert analysis.ci_workflows == ()
    unknowns_joined = "\n".join(analysis.unknowns)
    assert "No README file was found" in unknowns_joined
    assert "No docs/ directory observed" in unknowns_joined
    assert "No automated tests or evals" in unknowns_joined
    assert "No GitHub Actions workflows found" in unknowns_joined
    assert "No SECURITY.md found" in unknowns_joined


def test_path_traversal_and_symlink_rejected(tmp_path: Path) -> None:
    """Analyzer rejects '..' path traversal and symlinked repo paths."""
    real_repo = _build_sparse_repo_fixture(tmp_path)

    with pytest.raises(AnalysisError) as exc_trav:
        analyze_repository(tmp_path / "sub" / ".." / "mystery-tool")
    assert exc_trav.value.code == "PATH_TRAVERSAL"
    assert exc_trav.value.exit_code == ExitCode.SECURITY_ERROR

    link_repo = tmp_path / "linked-repo"
    link_repo.symlink_to(real_repo)
    with pytest.raises(AnalysisError) as exc_link:
        analyze_repository(link_repo)
    assert exc_link.value.code == "UNSAFE_SYMLINK"
    assert exc_link.value.exit_code == ExitCode.SECURITY_ERROR


def test_missing_repo_raises_invalid_input(tmp_path: Path) -> None:
    """Non-existent repository path fails cleanly with ExitCode.INVALID_INPUT."""
    with pytest.raises(AnalysisError) as exc_info:
        analyze_repository(tmp_path / "does-not-exist")
    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.exit_code == ExitCode.INVALID_INPUT
