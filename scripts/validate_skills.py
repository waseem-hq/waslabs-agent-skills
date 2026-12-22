#!/usr/bin/env python3
"""Validate Waslabs skills for manifests, entrypoints, and secret hygiene."""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
TEMPLATE_PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")

SKIP_DIR_NAMES = frozenset({
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".git",
    "node_modules",
    ".venv",
    "venv",
})

BINARY_SUFFIXES = frozenset({
    ".docx",
    ".doc",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".zip",
    ".gz",
    ".tar",
    ".whl",
    ".pyc",
})

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Private key block",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ),
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub classic token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("GitHub fine-grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("Generic sk- API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("Stripe live secret key", re.compile(r"\bsk_live_[A-Za-z0-9]{16,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "Hardcoded secret assignment",
        re.compile(
            r"(?i)\b(?:api_key|secret_key|private_key|access_token|"
            r"""auth_token|password)\s*[:=]\s*["']([^"'\s]{12,})["']"""
        ),
    ),
)

ALLOWED_SECRET_PLACEHOLDERS = frozenset({
    "REPLACE_ME_WITH_REAL_KEY",
    "example-placeholder-value",
})


@dataclass
class SkillValidationResult:
    """Validation outcome for a single skill directory."""

    skill_name: str
    path: Path
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Return True when no validation errors were recorded."""
        return len(self.errors) == 0


def parse_frontmatter(markdown: str) -> tuple[dict[str, str], str]:
    """Parse minimal YAML frontmatter from SKILL.md without external dependencies."""
    lines = markdown.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(
            "SKILL.md must begin with YAML frontmatter delimited by '---'."
        )

    closing_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break

    if closing_idx is None:
        raise ValueError(
            "SKILL.md YAML frontmatter is missing a closing '---' delimiter."
        )

    frontmatter: dict[str, str] = {}
    for raw_line in lines[1:closing_idx]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise ValueError(f"Malformed frontmatter line: {raw_line!r}")
        key, raw_value = stripped.split(":", 1)
        key = key.strip()
        value = raw_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        frontmatter[key] = value

    body = "\n".join(lines[closing_idx + 1 :]).strip()
    return frontmatter, body


def _module_defines_symbol(module_path: Path, symbol: str) -> bool:
    """Verify via AST that a Python file defines a function, class, or assignment."""
    source = module_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(module_path))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == symbol:
                return True
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == symbol:
                    return True
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == symbol:
                return True
    return False


def _validate_skill_md(skill_dir: Path, result: SkillValidationResult) -> None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        result.errors.append("Missing required file: SKILL.md")
        return

    content = skill_md.read_text(encoding="utf-8")
    if TEMPLATE_PLACEHOLDER_RE.search(content):
        result.errors.append(
            "SKILL.md contains unresolved template placeholders ({{...}})."
        )

    try:
        frontmatter, body = parse_frontmatter(content)
    except ValueError as exc:
        result.errors.append(str(exc))
        return

    fm_name = frontmatter.get("name", "")
    if fm_name != result.skill_name:
        result.errors.append(
            f"SKILL.md frontmatter 'name' ({fm_name!r}) must match folder name "
            f"({result.skill_name!r})."
        )

    fm_desc = frontmatter.get("description", "")
    if len(fm_desc.strip()) < 15:
        result.errors.append(
            "SKILL.md frontmatter 'description' must be at least 15 characters long."
        )

    if len(body) < 40:
        result.errors.append(
            "SKILL.md body is too short; document triggers, I/O, and safety."
        )


def _validate_entrypoint(
    skill_dir: Path,
    entrypoint: object,
    result: SkillValidationResult,
) -> None:
    if not isinstance(entrypoint, dict):
        result.errors.append("skill.json 'entrypoint' must be an object.")
        return

    cli_name = entrypoint.get("cli")
    module_rel = entrypoint.get("module")
    callable_name = entrypoint.get("callable")

    if not isinstance(cli_name, str) or not cli_name.strip():
        result.errors.append("skill.json 'entrypoint.cli' must be a non-empty string.")

    if not isinstance(module_rel, str) or not module_rel.strip():
        result.errors.append(
            "skill.json 'entrypoint.module' must be a non-empty relative path."
        )
        return

    rel_path = Path(module_rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        result.errors.append(
            f"skill.json 'entrypoint.module' ({module_rel!r}) "
            "must be a safe relative path."
        )
        return

    module_path = (skill_dir / rel_path).resolve()
    try:
        module_path.relative_to(skill_dir.resolve())
    except ValueError:
        result.errors.append(
            f"skill.json 'entrypoint.module' ({module_rel!r}) "
            "escapes the skill directory."
        )
        return

    if not module_path.is_file():
        result.errors.append(f"skill.json entrypoint module not found: {module_rel}")
        return

    if callable_name is not None:
        if not isinstance(callable_name, str) or not callable_name.isidentifier():
            result.errors.append(
                f"skill.json 'entrypoint.callable' ({callable_name!r}) "
                "must be a valid identifier."
            )
            return
        try:
            if not _module_defines_symbol(module_path, callable_name):
                result.errors.append(
                    f"Entrypoint callable {callable_name!r} not found in {module_rel}."
                )
        except SyntaxError as exc:
            result.errors.append(
                f"Syntax error in entrypoint module {module_rel}: {exc}"
            )


def _validate_manifest(
    skill_dir: Path,
    result: SkillValidationResult,
) -> dict[str, object] | None:
    manifest_path = skill_dir / "skill.json"
    if not manifest_path.is_file():
        result.errors.append("Missing required file: skill.json")
        return None

    raw_text = manifest_path.read_text(encoding="utf-8")
    if TEMPLATE_PLACEHOLDER_RE.search(raw_text):
        result.errors.append(
            "skill.json contains unresolved template placeholders ({{...}})."
        )

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        result.errors.append(f"Invalid JSON in skill.json: {exc}")
        return None

    if not isinstance(data, dict):
        result.errors.append("skill.json root must be a JSON object.")
        return None

    required_fields = (
        "name",
        "version",
        "description",
        "entrypoint",
        "inputs",
        "outputs",
        "runtime_dependencies",
        "exit_codes",
    )
    for field_name in required_fields:
        if field_name not in data:
            result.errors.append(f"skill.json missing required field: {field_name!r}")

    if data.get("name") != result.skill_name:
        result.errors.append(
            f"skill.json 'name' ({data.get('name')!r}) must match folder name "
            f"({result.skill_name!r})."
        )

    version = data.get("version")
    if not isinstance(version, str) or not SEMVER_RE.match(version):
        result.errors.append(
            f"skill.json 'version' ({version!r}) must be valid SemVer."
        )

    description = data.get("description")
    if not isinstance(description, str) or len(description.strip()) < 10:
        result.errors.append(
            "skill.json 'description' must be a string of at least 10 characters."
        )

    if "entrypoint" in data:
        _validate_entrypoint(skill_dir, data["entrypoint"], result)

    inputs = data.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        result.errors.append("skill.json 'inputs' must be a non-empty list.")
    else:
        for idx, item in enumerate(inputs):
            if not isinstance(item, dict):
                result.errors.append(f"skill.json 'inputs[{idx}]' must be an object.")
                continue
            for key in ("name", "type", "required", "description"):
                if key not in item:
                    result.errors.append(
                        f"skill.json 'inputs[{idx}]' missing key {key!r}."
                    )

    outputs = data.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        result.errors.append("skill.json 'outputs' must be a non-empty list.")
    else:
        for idx, item in enumerate(outputs):
            if not isinstance(item, dict):
                result.errors.append(f"skill.json 'outputs[{idx}]' must be an object.")
                continue
            for key in ("name", "type", "description"):
                if key not in item:
                    result.errors.append(
                        f"skill.json 'outputs[{idx}]' missing key {key!r}."
                    )

    deps = data.get("runtime_dependencies")
    if not isinstance(deps, dict):
        result.errors.append("skill.json 'runtime_dependencies' must be an object.")
    else:
        if not isinstance(deps.get("python"), str):
            result.errors.append(
                "skill.json 'runtime_dependencies.python' must be a string."
            )
        if not isinstance(deps.get("packages"), list):
            result.errors.append(
                "skill.json 'runtime_dependencies.packages' must be a list."
            )
        if not isinstance(deps.get("system_binaries"), list):
            result.errors.append(
                "skill.json 'runtime_dependencies.system_binaries' must be a list."
            )

    exit_codes = data.get("exit_codes")
    if not isinstance(exit_codes, dict) or not exit_codes:
        result.errors.append("skill.json 'exit_codes' must be a non-empty object.")
    else:
        if "0" not in exit_codes:
            result.errors.append("skill.json 'exit_codes' must define exit code '0'.")
        for code_key, meaning in exit_codes.items():
            if not isinstance(code_key, str) or not code_key.isdigit():
                result.errors.append(
                    f"skill.json 'exit_codes' key {code_key!r} "
                    "must be a numeric string."
                )
            if not isinstance(meaning, str) or not meaning.strip():
                result.errors.append(
                    f"skill.json 'exit_codes[{code_key!r}]' must be a non-empty string."
                )

    return data


def _validate_pyproject(
    skill_dir: Path,
    manifest: dict[str, object] | None,
    result: SkillValidationResult,
) -> None:
    pyproject_path = skill_dir / "pyproject.toml"
    if not pyproject_path.is_file():
        return

    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        result.errors.append(f"Invalid TOML in pyproject.toml: {exc}")
        return

    project = data.get("project")
    if not isinstance(project, dict):
        result.errors.append("pyproject.toml missing [project] table.")
        return

    expected_pkg = f"waslabs-{result.skill_name}"
    actual_pkg = project.get("name")
    if actual_pkg != expected_pkg:
        result.errors.append(
            f"pyproject.toml project.name ({actual_pkg!r}) must be {expected_pkg!r}."
        )

    if manifest is not None:
        manifest_version = manifest.get("version")
        pyproject_version = project.get("version")
        if manifest_version != pyproject_version:
            result.errors.append(
                f"Version mismatch: skill.json ({manifest_version!r}) != "
                f"pyproject.toml ({pyproject_version!r})."
            )


def _validate_structure_and_secrets(
    skill_dir: Path,
    result: SkillValidationResult,
) -> None:
    if not (skill_dir / "src" / "__init__.py").is_file():
        result.errors.append("Missing required file: src/__init__.py")

    tests_dir = skill_dir / "tests"
    if not tests_dir.is_dir():
        result.errors.append("Missing required directory: tests/")
    else:
        test_files = list(tests_dir.glob("test_*.py"))
        if not test_files:
            result.errors.append("tests/ must contain at least one test_*.py file.")

    resolved_root = skill_dir.resolve()
    for path in sorted(skill_dir.rglob("*")):
        rel_parts = path.relative_to(skill_dir).parts
        if any(part in SKIP_DIR_NAMES for part in rel_parts):
            continue

        if path.is_symlink():
            try:
                path.resolve().relative_to(resolved_root)
            except ValueError:
                rel_sym = path.relative_to(skill_dir)
                result.errors.append(f"Symlink escapes skill directory: {rel_sym}")
            continue

        if not path.is_file():
            continue
        if path.suffix.lower() in BINARY_SUFFIXES:
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue

        rel_display = path.relative_to(skill_dir)
        for label, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                captured = match.group(1) if match.lastindex else match.group(0)
                if captured in ALLOWED_SECRET_PLACEHOLDERS:
                    continue
                line_num = text.count("\n", 0, match.start()) + 1
                result.errors.append(
                    f"Potential hardcoded secret ({label}) in {rel_display}:{line_num}"
                )


def validate_skill_dir(skill_dir: Path) -> SkillValidationResult:
    """Validate a single skill folder."""
    result = SkillValidationResult(skill_name=skill_dir.name, path=skill_dir)
    if not SKILL_NAME_RE.match(skill_dir.name):
        result.errors.append(
            f"Skill directory name {skill_dir.name!r} must be lowercase kebab-case."
        )

    _validate_skill_md(skill_dir, result)
    manifest = _validate_manifest(skill_dir, result)
    _validate_pyproject(skill_dir, manifest, result)
    _validate_structure_and_secrets(skill_dir, result)
    return result


def validate_all_skills(skills_dir: Path) -> list[SkillValidationResult]:
    """Discover and validate all non-template skills under skills_dir."""
    if not skills_dir.is_dir():
        raise FileNotFoundError(f"Skills directory not found: {skills_dir}")

    results: list[SkillValidationResult] = []
    for entry in sorted(skills_dir.iterdir()):
        if (
            not entry.is_dir()
            or entry.name.startswith("_")
            or entry.name.startswith(".")
        ):
            continue
        results.append(validate_skill_dir(entry))
    return results


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="validate_skills.py",
        description="Validate all Waslabs agent skills.",
    )
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=REPO_ROOT / "skills",
        help="Path to the skills/ directory (defaults to repo skills/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit validation report as JSON.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    try:
        results = validate_all_skills(args.skills_dir.resolve())
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not results:
        print(f"Error: No skills found in {args.skills_dir}", file=sys.stderr)
        return 1

    all_ok = all(item.ok for item in results)
    if args.as_json:
        payload = {
            "ok": all_ok,
            "skills_checked": len(results),
            "results": [
                {
                    "skill": item.skill_name,
                    "ok": item.ok,
                    "errors": item.errors,
                }
                for item in results
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        for item in results:
            status = "PASS" if item.ok else "FAIL"
            print(f"[{status}] {item.skill_name}")
            for err in item.errors:
                print(f"  - {err}")
        passed = sum(1 for item in results if item.ok)
        failed = len(results) - passed
        print(f"\nValidated {len(results)} skill(s): {passed} passed, {failed} failed.")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
