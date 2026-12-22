"""Smoke tests for skill structure and manifest integrity."""

from __future__ import annotations

import json
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_skill_markdown_exists() -> None:
    """Ensure SKILL.md exists and is non-empty."""
    skill_md = SKILL_DIR / "SKILL.md"
    assert skill_md.is_file()
    content = skill_md.read_text(encoding="utf-8")
    assert content.startswith("---\n")
    assert "name:" in content
    assert "description:" in content


def test_skill_manifest_is_valid_json() -> None:
    """Ensure skill.json parses and defines required top-level fields."""
    manifest_path = SKILL_DIR / "skill.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in (
        "name",
        "version",
        "description",
        "entrypoint",
        "inputs",
        "outputs",
        "runtime_dependencies",
        "exit_codes",
    ):
        assert key in manifest, f"Missing required manifest field: {key}"
