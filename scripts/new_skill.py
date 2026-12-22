#!/usr/bin/env python3
"""Scaffold a new Waslabs agent skill from skills/_template/."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED_NAMES = frozenset({"_template", "template"})
REPO_ROOT = Path(__file__).resolve().parents[1]


def validate_skill_name(name: str) -> str:
    """Validate that a skill name is safe lowercase kebab-case."""
    if name in RESERVED_NAMES:
        raise ValueError(f"Skill name {name!r} is reserved.")
    if not SKILL_NAME_RE.match(name):
        raise ValueError(
            f"Invalid skill name {name!r}. "
            "Use lowercase kebab-case (e.g. 'pdf-to-markdown')."
        )
    return name


def build_replacements(skill_name: str, description: str) -> dict[str, str]:
    """Return template placeholder substitutions for a new skill."""
    title = " ".join(part.capitalize() for part in skill_name.split("-"))
    package_name = f"waslabs-{skill_name}"
    module_name = f"waslabs_{skill_name.replace('-', '_')}"
    return {
        "{{SKILL_NAME}}": skill_name,
        "{{PACKAGE_NAME}}": package_name,
        "{{MODULE_NAME}}": module_name,
        "{{TITLE}}": title,
        "{{DESCRIPTION}}": description,
    }


def render_text(content: str, replacements: dict[str, str]) -> str:
    """Substitute all template placeholders in text."""
    rendered = content
    for placeholder, value in replacements.items():
        rendered = rendered.replace(placeholder, value)
    return rendered


def scaffold_skill(
    skill_name: str,
    description: str | None = None,
    skills_dir: Path | None = None,
) -> Path:
    """Create a new skill directory from skills/_template/."""
    validated_name = validate_skill_name(skill_name)
    target_skills_dir = (skills_dir or (REPO_ROOT / "skills")).resolve()
    template_dir = target_skills_dir / "_template"

    if not template_dir.is_dir():
        raise FileNotFoundError(f"Template directory not found: {template_dir}")

    dest_dir = target_skills_dir / validated_name
    if dest_dir.exists():
        raise FileExistsError(f"Skill directory already exists: {dest_dir}")

    effective_description = (
        description.strip()
        if description and description.strip()
        else f"Reusable Waslabs agent skill for {validated_name} workflows."
    )
    replacements = build_replacements(validated_name, effective_description)

    dest_dir.mkdir(parents=True, exist_ok=False)

    for src_path in sorted(template_dir.rglob("*")):
        rel_path = src_path.relative_to(template_dir)
        if "__pycache__" in rel_path.parts or src_path.suffix == ".pyc":
            continue
        dst_path = dest_dir / rel_path
        if src_path.is_dir():
            dst_path.mkdir(parents=True, exist_ok=True)
            continue
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        raw_text = src_path.read_text(encoding="utf-8")
        dst_path.write_text(render_text(raw_text, replacements), encoding="utf-8")

    # Ensure standard directories exist, including fixtures/ for synthetic test data.
    for subdir in ("src", "tests", "fixtures"):
        (dest_dir / subdir).mkdir(parents=True, exist_ok=True)
    gitkeep = dest_dir / "fixtures" / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.write_text("", encoding="utf-8")

    return dest_dir


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="new_skill.py",
        description="Scaffold a new Waslabs agent skill from skills/_template/.",
    )
    parser.add_argument(
        "name",
        help="Skill name in lowercase kebab-case (e.g. pdf-to-markdown).",
    )
    parser.add_argument(
        "--description",
        default=None,
        help="Concise trigger-oriented description for SKILL.md and skill.json.",
    )
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=None,
        help="Optional override for the skills root directory.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    try:
        created = scaffold_skill(
            skill_name=args.name,
            description=args.description,
            skills_dir=args.skills_dir,
        )
    except (ValueError, FileExistsError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Scaffolded skill at: {created}")
    print("Next steps:")
    print(f"  1. Implement your module in {created / 'src'}")
    print(f"  2. Add synthetic fixtures in {created / 'fixtures'}")
    print(f"  3. Update {created / 'SKILL.md'} and {created / 'skill.json'}")
    print("  4. Verify with: python3 scripts/validate_skills.py")
    print(f"  5. Run tests:   pytest {created / 'tests'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
