"""Static, evidence-grounded repository analyzer for repo-understanding."""

from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path

SKIP_DIRS = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    "target",
    ".next",
    ".nuxt",
    "coverage",
})

MACOS_SYSTEM_SYMLINKS = frozenset({
    Path("/tmp"),  # noqa: S108
    Path("/var"),
    Path("/etc"),
})

EXT_TO_LANGUAGE: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".rb": "Ruby",
    ".sh": "Shell",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".tf": "Terraform",
    ".sql": "SQL",
    ".md": "Markdown",
    ".json": "JSON",
    ".toml": "TOML",
}

FOLDER_BUCKETS: dict[str, tuple[str, str]] = {
    "src": ("Core Runtime", "Primary application or library source code"),
    "app": ("Core Runtime", "Primary service or application runtime code"),
    "apps": ("Core Runtime", "Deployable application services or frontends"),
    "lib": ("Core Runtime", "Shared internal libraries and domain logic"),
    "skills": ("Modular Capabilities", "Reusable agent skills and manifests"),
    "modules": ("Modular Capabilities", "Self-contained feature modules"),
    "packages": ("Modular Capabilities", "Workspace packages and shared modules"),
    "plugins": ("Modular Capabilities", "Extensible plugin integrations"),
    "tests": ("Verification & Evals", "Automated unit and integration test suites"),
    "test": ("Verification & Evals", "Automated test suites"),
    "evals": ("Verification & Evals", "Behavioral evaluations and benchmarks"),
    "infra": ("Infra & Delivery", "Infrastructure definitions and runtime config"),
    "deploy": ("Infra & Delivery", "Deployment manifests and release config"),
    "terraform": ("Infra & Delivery", "Infrastructure-as-code (Terraform)"),
    "k8s": ("Infra & Delivery", "Kubernetes deployment manifests"),
    ".github": ("Infra & Delivery", "GitHub Actions CI/CD workflows and templates"),
    "docs": ("Documentation", "Architecture guides, specs, and operational docs"),
    "scripts": ("Automation Tooling", "Developer CLIs, scaffolders, and validators"),
}

WEB_FRAMEWORKS: tuple[tuple[str, str], ...] = (
    ("fastapi", "FastAPI"),
    ("flask", "Flask"),
    ("django", "Django"),
    ("starlette", "Starlette"),
    ("aiohttp", "aiohttp"),
    ("express", "Express"),
    ("next", "Next.js"),
    ("fastify", "Fastify"),
)

CI_CHECK_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("ruff", "Ruff lint/format"),
    ("mypy", "Mypy typecheck"),
    ("pytest", "Pytest suite"),
    ("flake8", "Flake8 lint"),
    ("eslint", "ESLint"),
    ("jest", "Jest tests"),
    ("vitest", "Vitest tests"),
    ("validate_skills.py", "Skill manifest & secret validator"),
    ("docker", "Container build/test"),
    ("terraform", "Terraform check"),
    ("go test", "Go test suite"),
    ("cargo test", "Cargo test suite"),
)

MAX_TEXT_READ_BYTES = 128_000


class ExitCode(IntEnum):
    """Deterministic exit codes matching skill.json."""

    SUCCESS = 0
    INVALID_INPUT = 2
    SECURITY_ERROR = 3
    ANALYSIS_FAILED = 6


class AnalysisError(Exception):
    """Structured error raised on invalid input or security violations."""

    def __init__(self, code: str, message: str, exit_code: ExitCode) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


@dataclass(frozen=True)
class FolderSummary:
    """Observed responsibility and evidence for a top-level repository folder."""

    name: str
    bucket: str
    responsibility: str
    file_count: int
    sample_files: tuple[str, ...]


@dataclass(frozen=True)
class CIWorkflowSummary:
    """Observed CI workflow file, triggers, and automated gates."""

    path: str
    name: str
    triggers: tuple[str, ...]
    checks: tuple[str, ...]


@dataclass(frozen=True)
class ArchitectureSignals:
    """End-to-end architectural observations grounded in scanned files."""

    inputs_flow: tuple[str, ...]
    state_governance: tuple[str, ...]
    failure_modes: tuple[str, ...]
    value_delivery: tuple[str, ...]
    has_security_policy: bool
    has_codeowners: bool
    has_auth_signals: bool
    has_idempotency_signals: bool
    has_secret_scanning: bool


@dataclass(frozen=True)
class TechnicalTranslation:
    """Plain-English analogy paired with concrete engineering contract."""

    concept: str
    plain_english: str
    engineering_contract: str


@dataclass(frozen=True)
class RepoAnalysis:
    """Complete, evidence-grounded static analysis of a repository."""

    repo_name: str
    repo_path: str
    archetype: str
    readme_path: str | None
    readme_summary: str | None
    license_name: str | None
    files_scanned: int
    language_counts: dict[str, int]
    folder_map: tuple[FolderSummary, ...]
    absent_buckets: tuple[str, ...]
    manifests: tuple[str, ...]
    entrypoints: tuple[str, ...]
    discovered_skills: tuple[str, ...]
    dependencies: tuple[str, ...]
    ci_workflows: tuple[CIWorkflowSummary, ...]
    signals: ArchitectureSignals
    translations: tuple[TechnicalTranslation, ...]
    unknowns: tuple[str, ...] = field(default_factory=tuple)


def _is_benign_os_symlink(path: Path) -> bool:
    """Allow standard macOS root-level OS symlinks (/var, /tmp, /etc -> /private/*)."""
    if path not in MACOS_SYSTEM_SYMLINKS:
        return False
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    return resolved == Path("/private") / path.name


def validate_safe_path(raw_path: Path, label: str) -> Path:
    """Reject null bytes, path traversal ('..'), and unsafe symlinks."""
    raw_str = str(raw_path)
    if not raw_str or "\x00" in raw_str:
        raise AnalysisError(
            "PATH_TRAVERSAL",
            f"Invalid {label} path: empty or contains null byte.",
            ExitCode.SECURITY_ERROR,
        )

    if ".." in raw_path.parts:
        raise AnalysisError(
            "PATH_TRAVERSAL",
            f"Rejected {label} path containing '..' traversal segment: {raw_path}",
            ExitCode.SECURITY_ERROR,
        )

    expanded = raw_path if raw_path.is_absolute() else (Path.cwd() / raw_path)

    if expanded.is_symlink():
        raise AnalysisError(
            "UNSAFE_SYMLINK",
            f"Rejected symlinked {label} path: {raw_path}",
            ExitCode.SECURITY_ERROR,
        )

    for ancestor in expanded.parents:
        if ancestor.is_symlink() and not _is_benign_os_symlink(ancestor):
            raise AnalysisError(
                "UNSAFE_SYMLINK",
                f"Rejected {label} path traversing symlinked directory: {ancestor}",
                ExitCode.SECURITY_ERROR,
            )

    return expanded.resolve(strict=False)


def _safe_read_text(path: Path) -> str | None:
    """Read a UTF-8 text file up to MAX_TEXT_READ_BYTES without failing on binary."""
    try:
        if path.stat().st_size > MAX_TEXT_READ_BYTES:
            with path.open("rb") as handle:
                raw = handle.read(MAX_TEXT_READ_BYTES)
            return raw.decode("utf-8", errors="ignore")
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def _extract_readme_summary(repo_root: Path) -> tuple[str | None, str | None]:
    """Return (relative_readme_path, concise_first_paragraph) if README exists."""
    for candidate in ("README.md", "README.rst", "README.txt", "readme.md"):
        readme = repo_root / candidate
        if not readme.is_file() or readme.is_symlink():
            continue
        text = _safe_read_text(readme)
        if not text:
            return candidate, None

        paragraph_lines: list[str] = []
        in_code_block = False
        for raw_line in text.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block:
                continue
            if not stripped:
                if paragraph_lines:
                    break
                continue
            if stripped.startswith("#") or stripped.startswith("!["):
                continue
            if stripped.startswith("[![") or stripped.startswith("<"):
                continue
            if stripped.startswith(("|", "---", "===")):
                continue
            paragraph_lines.append(stripped)

        summary = " ".join(paragraph_lines).strip()
        summary = re.sub(r"`([^`]+)`", r"\1", summary)
        summary = re.sub(r"\*\*([^*]+)\*\*", r"\1", summary)
        summary = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", summary)
        if len(summary) > 320:
            summary = f"{summary[:317].rstrip()}..."
        return candidate, summary or None
    return None, None


def _detect_license(repo_root: Path) -> str | None:
    """Detect license type from LICENSE file if present."""
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
        path = repo_root / name
        if not path.is_file() or path.is_symlink():
            continue
        text = (_safe_read_text(path) or "").lower()
        if "mit license" in text:
            return "MIT"
        if "apache license" in text:
            return "Apache-2.0"
        if "gnu general public license" in text:
            return "GPL"
        if "bsd" in text:
            return "BSD"
        return "Custom/Present"
    return None


def _parse_ci_workflow(workflow_path: Path, rel_path: str) -> CIWorkflowSummary:
    """Extract workflow name, triggers, and observed check commands."""
    text = _safe_read_text(workflow_path) or ""
    wf_name = workflow_path.stem
    name_match = re.search(r"^name:\s*(.+)$", text, flags=re.MULTILINE)
    if name_match:
        wf_name = name_match.group(1).strip().strip("'\"")

    triggers: list[str] = []
    for trig in ("push", "pull_request", "schedule", "workflow_dispatch"):
        if re.search(rf"^\s*{trig}\s*:", text, flags=re.MULTILINE) or re.search(
            rf"^on:\s*\[.*\b{trig}\b.*\]", text, flags=re.MULTILINE
        ):
            triggers.append(trig)

    lowered = text.lower()
    checks = [
        label for keyword, label in CI_CHECK_KEYWORDS if keyword in lowered
    ]
    return CIWorkflowSummary(
        path=rel_path,
        name=wf_name,
        triggers=tuple(triggers) or ("unspecified",),
        checks=tuple(checks),
    )


def _walk_repository(repo_root: Path) -> tuple[list[Path], dict[str, int]]:
    """Walk all non-symlink files while skipping VCS/cache directories."""
    files: list[Path] = []
    lang_counts: dict[str, int] = {}

    for dirpath, dirnames, filenames in os.walk(repo_root, followlinks=False):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in SKIP_DIRS and not (Path(dirpath) / d).is_symlink()
        )
        for filename in sorted(filenames):
            full_path = Path(dirpath) / filename
            if full_path.is_symlink():
                continue
            files.append(full_path)
            lang = EXT_TO_LANGUAGE.get(full_path.suffix.lower())
            if lang:
                lang_counts[lang] = lang_counts.get(lang, 0) + 1

    return files, lang_counts


def _build_folder_map(
    repo_root: Path,
    all_files: list[Path],
    discovered_skills: list[str],
) -> tuple[tuple[FolderSummary, ...], tuple[str, ...]]:
    """Map top-level directories to observed responsibilities and sample files."""
    by_top: dict[str, list[str]] = {}
    for file_path in all_files:
        rel = file_path.relative_to(repo_root)
        if len(rel.parts) < 2:
            continue
        top = rel.parts[0]
        by_top.setdefault(top, []).append(rel.as_posix())

    summaries: list[FolderSummary] = []
    seen_buckets: set[str] = set()

    for folder_name in sorted(by_top):
        rel_files = by_top[folder_name]
        bucket, base_resp = FOLDER_BUCKETS.get(
            folder_name,
            ("Supporting Module", f"Project directory '{folder_name}/'"),
        )
        seen_buckets.add(bucket)

        responsibility = base_resp
        if folder_name == "skills" and discovered_skills:
            skill_list = ", ".join(discovered_skills[:5])
            responsibility = (
                f"Reusable agent skills ({len(discovered_skills)} discovered: "
                f"{skill_list})"
            )
        elif folder_name == ".github":
            wf_count = sum(1 for f in rel_files if f.startswith(".github/workflows/"))
            if wf_count:
                responsibility = (
                    f"CI/CD automation ({wf_count} GitHub Actions workflow file(s))"
                )

        summaries.append(
            FolderSummary(
                name=f"{folder_name}/",
                bucket=bucket,
                responsibility=responsibility,
                file_count=len(rel_files),
                sample_files=tuple(rel_files[:4]),
            )
        )

    expected_buckets = (
        ("Core Runtime", "top-level src/ or apps/"),
        ("Modular Capabilities", "skills/ or modules/"),
        ("Verification & Evals", "top-level tests/ or evals/"),
        ("Infra & Delivery", "infra/, deploy/, or .github/"),
        ("Documentation", "docs/"),
    )
    absent = [
        f"{label} ({hint})"
        for label, hint in expected_buckets
        if label not in seen_buckets
    ]
    return tuple(summaries), tuple(absent)


def _infer_archetype(
    discovered_skills: list[str],
    manifests: list[str],
    frameworks: set[str],
    lang_counts: dict[str, int],
) -> str:
    """Classify the repository archetype from observed manifests and signals."""
    if discovered_skills:
        return "agent-skills-repo"
    if frameworks & {"FastAPI", "Flask", "Django", "Starlette", "aiohttp"}:
        return "python-service"
    if frameworks & {"Express", "Next.js", "Fastify"}:
        return "node-service"
    if any(m.endswith("Dockerfile") for m in manifests) and lang_counts.get("Python"):
        return "python-service"
    if any(m.endswith("pyproject.toml") or m.endswith("setup.py") for m in manifests):
        return "python-package"
    if any(m.endswith("package.json") for m in manifests):
        return "node-package"
    if any(m.endswith("go.mod") for m in manifests):
        return "go-service"
    if any(m.endswith("Cargo.toml") for m in manifests):
        return "rust-project"
    return "general-codebase"


def _build_translations(
    entrypoints: list[str],
    frameworks: set[str],
    ci_workflows: list[CIWorkflowSummary],
    signals: ArchitectureSignals,
    has_tests: bool,
    test_file_count: int,
    exit_code_docs: list[str],
) -> tuple[TechnicalTranslation, ...]:
    """Build plain-English analogies paired with observed engineering contracts."""
    if entrypoints or frameworks:
        fw_note = f" ({', '.join(sorted(frameworks))})" if frameworks else ""
        ep_preview = ", ".join(entrypoints[:4]) if entrypoints else "HTTP handlers"
        api_contract = f"Observed entrypoints{fw_note}: {ep_preview}."
    else:
        api_contract = (
            "No formal HTTP API or CLI script entrypoint was declared in manifests."
        )

    if signals.has_auth_signals or signals.has_security_policy:
        parts: list[str] = []
        if signals.has_security_policy:
            parts.append("SECURITY.md policy present")
        if signals.has_secret_scanning:
            parts.append("automated secret pattern scanning observed")
        if signals.has_auth_signals:
            parts.append("auth/environment secret references found in source")
        auth_contract = "; ".join(parts) + "."
    else:
        auth_contract = (
            "No authentication middleware, secrets manager, or SECURITY.md observed "
            "(static check only)."
        )

    if signals.has_idempotency_signals:
        idem_contract = (
            "Observed atomic file replacement (os.replace), temp-directory isolation, "
            "or idempotent design markers in source."
        )
    else:
        idem_contract = (
            "No explicit idempotency keys or atomic-write guards were detected in "
            "static scan."
        )

    if ci_workflows:
        all_checks: list[str] = []
        for wf in ci_workflows:
            for chk in wf.checks:
                if chk not in all_checks:
                    all_checks.append(chk)
        checks_str = ", ".join(all_checks) if all_checks else "custom workflow steps"
        ci_contract = (
            f"{len(ci_workflows)} workflow(s) configured ({checks_str})."
        )
    else:
        ci_contract = "No CI workflow files found under .github/workflows/."

    if has_tests:
        exit_note = (
            f" Documented exit codes in {', '.join(exit_code_docs[:2])}."
            if exit_code_docs
            else ""
        )
        eval_contract = (
            f"Observed {test_file_count} automated test/eval file(s).{exit_note}"
        )
    else:
        eval_contract = (
            "No automated test or evaluation files (tests/, evals/, test_*.py) found."
        )

    return (
        TechnicalTranslation(
            concept="APIs & Entrypoints",
            plain_english=(
                "Think of entrypoints like the front reception desk of a building: "
                "they define the exact doors and forms people or automated tools use "
                "to request work."
            ),
            engineering_contract=api_contract,
        ),
        TechnicalTranslation(
            concept="Auth, Secrets & Security",
            plain_english=(
                "Like keeping house keys in a locked safe instead of taped to the "
                "front door, credentials and access rules should stay outside source "
                "code and guard what callers can touch."
            ),
            engineering_contract=auth_contract,
        ),
        TechnicalTranslation(
            concept="Idempotency & Safe Side Effects",
            plain_english=(
                "Like pressing an elevator button twice without calling two "
                "elevators, safe operations produce consistent outputs and avoid "
                "leaving half-finished files behind on retry."
            ),
            engineering_contract=idem_contract,
        ),
        TechnicalTranslation(
            concept="CI Quality Gates",
            plain_english=(
                "An automated pre-flight inspection checklist that runs on every "
                "proposed change before it is allowed to land on the main branch."
            ),
            engineering_contract=ci_contract,
        ),
        TechnicalTranslation(
            concept="Tests & Evals",
            plain_english=(
                "Repeatable rehearsal scenarios that prove the software handles "
                "normal requests, bad inputs, and edge cases without breaking."
            ),
            engineering_contract=eval_contract,
        ),
    )


def analyze_repository(repo_path: str | Path) -> RepoAnalysis:
    """Perform static, read-only architectural analysis of a local repository."""
    resolved_repo = validate_safe_path(Path(repo_path), "repo")
    if not resolved_repo.exists():
        raise AnalysisError(
            "INVALID_INPUT",
            f"Repository path does not exist: {resolved_repo}",
            ExitCode.INVALID_INPUT,
        )
    if not resolved_repo.is_dir():
        raise AnalysisError(
            "INVALID_INPUT",
            f"Repository path must be a directory: {resolved_repo}",
            ExitCode.INVALID_INPUT,
        )

    all_files, lang_counts = _walk_repository(resolved_repo)
    rel_paths = [p.relative_to(resolved_repo).as_posix() for p in all_files]
    readme_path, readme_summary = _extract_readme_summary(resolved_repo)
    license_name = _detect_license(resolved_repo)

    manifests: list[str] = []
    entrypoints: list[str] = []
    dependencies: list[str] = []
    discovered_skills: list[str] = []
    ci_workflows: list[CIWorkflowSummary] = []
    frameworks: set[str] = set()
    exit_code_docs: list[str] = []

    repo_display_name = resolved_repo.name

    # Code signal accumulators
    has_cli_parser = False
    has_http_routes = False
    has_db_clients = False
    has_subprocess = False
    has_temp_isolation = False
    has_atomic_replace = False
    has_path_guards = False
    has_timeout_guards = False
    has_auth_signals = False
    has_secret_scanning = False
    test_file_count = 0

    for full_path, rel in zip(all_files, rel_paths, strict=True):
        name = full_path.name
        lower_rel = rel.lower()

        if (
            "/tests/" in f"/{lower_rel}"
            or "/evals/" in f"/{lower_rel}"
            or name.startswith("test_")
            or name.endswith(("_test.py", ".spec.ts", ".test.ts", ".test.js"))
        ):
            test_file_count += 1

        if name in (
            "pyproject.toml",
            "package.json",
            "requirements.txt",
            "Dockerfile",
            "docker-compose.yml",
            "compose.yml",
            "Makefile",
            "go.mod",
            "Cargo.toml",
            "skill.json",
        ):
            manifests.append(rel)

        # Parse pyproject.toml
        if name == "pyproject.toml":
            text = _safe_read_text(full_path)
            if text:
                try:
                    data = tomllib.loads(text)
                except tomllib.TOMLDecodeError:
                    data = {}
                project = data.get("project", {})
                if isinstance(project, dict):
                    if rel == "pyproject.toml" and isinstance(project.get("name"), str):
                        repo_display_name = project["name"]
                    deps = project.get("dependencies", [])
                    if isinstance(deps, list):
                        for dep in deps:
                            if isinstance(dep, str):
                                dependencies.append(dep)
                                dep_low = dep.lower()
                                for key, label in WEB_FRAMEWORKS:
                                    if key in dep_low:
                                        frameworks.add(label)
                    scripts = project.get("scripts", {})
                    if isinstance(scripts, dict):
                        for cli_name, target in scripts.items():
                            if "{{" not in str(cli_name):
                                entrypoints.append(f"CLI `{cli_name}` -> `{target}`")

        # Parse package.json
        elif name == "package.json":
            text = _safe_read_text(full_path)
            if text:
                try:
                    pkg = json.loads(text)
                except json.JSONDecodeError:
                    pkg = {}
                if isinstance(pkg, dict):
                    if rel == "package.json" and isinstance(pkg.get("name"), str):
                        repo_display_name = pkg["name"]
                    for dep_section in ("dependencies", "devDependencies"):
                        dep_map = pkg.get(dep_section, {})
                        if isinstance(dep_map, dict):
                            for dep_name in dep_map:
                                dependencies.append(dep_name)
                                dep_low = dep_name.lower()
                                for key, label in WEB_FRAMEWORKS:
                                    if key == dep_low:
                                        frameworks.add(label)
                    pkg_scripts = pkg.get("scripts", {})
                    if isinstance(pkg_scripts, dict):
                        for script_name in ("start", "dev", "build", "serve"):
                            if script_name in pkg_scripts:
                                entrypoints.append(
                                    f"npm script `{script_name}` ({rel})"
                                )

        # Parse skill.json
        elif name == "skill.json":
            parts = Path(rel).parts
            is_skill_dir = (
                len(parts) >= 3
                and parts[0] == "skills"
                and not parts[1].startswith("_")
            )
            if is_skill_dir:
                discovered_skills.append(parts[1])
                text = _safe_read_text(full_path)
                if text:
                    try:
                        skill_meta = json.loads(text)
                    except json.JSONDecodeError:
                        skill_meta = {}
                    if isinstance(skill_meta, dict):
                        ep = skill_meta.get("entrypoint", {})
                        if isinstance(ep, dict) and isinstance(ep.get("cli"), str):
                            entrypoints.append(
                                f"Skill CLI `{ep['cli']}` ({parts[1]})"
                            )
                        if isinstance(skill_meta.get("exit_codes"), dict):
                            exit_code_docs.append(rel)

        # Parse Dockerfile
        elif name == "Dockerfile":
            text = _safe_read_text(full_path) or ""
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith(("CMD ", "ENTRYPOINT ")):
                    entrypoints.append(f"Container `{stripped}` ({rel})")

        # Parse CI workflows
        elif rel.startswith(".github/workflows/") and full_path.suffix in (
            ".yml",
            ".yaml",
        ):
            ci_workflows.append(_parse_ci_workflow(full_path, rel))

        # Static source signal inspection (skip test fixtures to avoid false positives)
        is_test_file = (
            "/tests/" in f"/{lower_rel}"
            or "/evals/" in f"/{lower_rel}"
            or name.startswith("test_")
        )
        if not is_test_file and full_path.suffix.lower() in (
            ".py",
            ".ts",
            ".tsx",
            ".js",
            ".go",
        ):
            src_text = _safe_read_text(full_path) or ""
            src_low = src_text.lower()
            if re.search(
                r"^\s*(?:import|from)\s+(?:argparse|click|typer)\b",
                src_text,
                flags=re.MULTILINE,
            ):
                has_cli_parser = True
            for key, label in WEB_FRAMEWORKS:
                if re.search(
                    rf"^\s*(?:import|from)\s+{key}\b|"
                    rf"""\brequire\(\s*['"]{key}['"]\s*\)|"""
                    rf"""\bfrom\s+['"]{key}['"]""",
                    src_text,
                    flags=re.MULTILINE | re.IGNORECASE,
                ):
                    has_http_routes = True
                    frameworks.add(label)
            if re.search(
                r"^\s*(?:import|from)\s+(?:sqlalchemy|psycopg|sqlite3|redis)\b",
                src_text,
                flags=re.MULTILINE,
            ):
                has_db_clients = True
            if re.search(r"\bsubprocess\.run\s*\(", src_text):
                has_subprocess = True
            if "TemporaryDirectory(" in src_text:
                has_temp_isolation = True
            if "os.replace(" in src_text:
                has_atomic_replace = True
            if ".is_symlink(" in src_text or '".."' in src_text:
                has_path_guards = True
            if "timeout=" in src_text and (
                "subprocess" in src_low or "httpx" in src_low
            ):
                has_timeout_guards = True
            if re.search(
                r"\bos\.environ\b|\bAuthorization\b|\bOAuth2\b",
                src_text,
            ):
                has_auth_signals = True
            if "SECRET_PATTERNS" in src_text:
                has_secret_scanning = True

    discovered_skills = sorted(set(discovered_skills))
    entrypoints = list(dict.fromkeys(entrypoints))
    dependencies = sorted(set(dependencies))

    folder_map, absent_buckets = _build_folder_map(
        resolved_repo, all_files, discovered_skills
    )
    archetype = _infer_archetype(
        discovered_skills, manifests, frameworks, lang_counts
    )

    has_security_policy = (resolved_repo / "SECURITY.md").is_file()
    has_codeowners = (
        (resolved_repo / "CODEOWNERS").is_file()
        or (resolved_repo / ".github" / "CODEOWNERS").is_file()
    )

    # Assemble end-to-end architectural flow statements strictly from evidence
    inputs_flow: list[str] = []
    if has_http_routes or frameworks:
        fw_list = ", ".join(sorted(frameworks)) or "HTTP routing"
        inputs_flow.append(f"HTTP/API requests handled via {fw_list}.")
    if has_cli_parser or any(e.startswith(("CLI ", "Skill CLI ")) for e in entrypoints):
        inputs_flow.append(
            "Command-line invocations with explicit flags/arguments "
            f"({len(entrypoints)} declared entrypoint(s))."
        )
    if discovered_skills:
        inputs_flow.append(
            "Agent skill discovery via SKILL.md frontmatter and skill.json manifests."
        )
    if not inputs_flow:
        inputs_flow.append(
            "No explicit HTTP or CLI entrypoint detected; inputs likely enter via "
            "direct library imports or undocumented scripts."
        )

    state_governance: list[str] = []
    if has_db_clients:
        state_governance.append(
            "Persistent data-store client usage detected (database/cache libraries)."
        )
    if has_temp_isolation:
        state_governance.append(
            "Temporary workspace isolation via TemporaryDirectory keeps scratch "
            "state contained and cleaned up."
        )
    if has_atomic_replace:
        state_governance.append(
            "Atomic file writes (os.replace) prevent partially written outputs."
        )
    if has_path_guards:
        state_governance.append(
            "Explicit path-traversal and symlink checks guard filesystem boundaries."
        )
    if has_subprocess:
        timeout_note = " with subprocess timeouts" if has_timeout_guards else ""
        state_governance.append(
            f"External binary execution via subprocess.run{timeout_note}."
        )
    if has_security_policy or has_codeowners:
        gov_pairs = (
            ("SECURITY.md", has_security_policy),
            ("CODEOWNERS", has_codeowners),
        )
        gov_files = [f for f, ok in gov_pairs if ok]
        state_governance.append(
            f"Repository governance documented via {', '.join(gov_files)}."
        )
    if not state_governance:
        state_governance.append(
            "No explicit state-isolation, persistence, or security-governance "
            "controls were observed in static files."
        )

    failure_modes: list[str] = []
    if exit_code_docs:
        failure_modes.append(
            "Explicit numeric exit-code contracts declared in "
            f"{', '.join(exit_code_docs[:3])}."
        )
    if has_subprocess:
        failure_modes.append(
            "External subprocess dependency failures (missing host binaries, "
            "non-zero exit codes, or execution timeouts)."
        )
    if has_http_routes or has_db_clients:
        failure_modes.append(
            "Network, upstream service, or database availability/validation errors."
        )
    if test_file_count == 0:
        failure_modes.append(
            "Regression risk: no automated test suite was found to catch breakages."
        )
    if not failure_modes:
        failure_modes.append(
            "Input validation and runtime I/O errors; specific error contracts are "
            "not centrally documented."
        )

    value_delivery: list[str] = []
    if archetype == "agent-skills-repo":
        value_delivery.append(
            "Delivers reusable, cross-agent skills (SKILL.md + deterministic CLIs) "
            "validated by automated manifest and hygiene checks."
        )
    elif archetype in ("python-service", "node-service", "go-service"):
        value_delivery.append(
            "Delivers an executable backend/API service with packaged runtime "
            "configuration and endpoints."
        )
    elif archetype in ("python-package", "node-package"):
        value_delivery.append(
            "Delivers a reusable installable software package/library."
        )
    else:
        value_delivery.append(
            "Delivers source code and project artifacts organized under the "
            "observed repository directories."
        )
    if ci_workflows:
        value_delivery.append(
            f"Automated verification via {len(ci_workflows)} CI workflow(s) "
            "protects releases."
        )

    signals = ArchitectureSignals(
        inputs_flow=tuple(inputs_flow),
        state_governance=tuple(state_governance),
        failure_modes=tuple(failure_modes),
        value_delivery=tuple(value_delivery),
        has_security_policy=has_security_policy,
        has_codeowners=has_codeowners,
        has_auth_signals=has_auth_signals,
        has_idempotency_signals=has_atomic_replace or has_temp_isolation,
        has_secret_scanning=has_secret_scanning,
    )

    translations = _build_translations(
        entrypoints=entrypoints,
        frameworks=frameworks,
        ci_workflows=ci_workflows,
        signals=signals,
        has_tests=test_file_count > 0,
        test_file_count=test_file_count,
        exit_code_docs=exit_code_docs,
    )

    # Explicitly record unknowns and verification gaps (anti-hallucination core)
    unknowns: list[str] = []
    if readme_path is None:
        unknowns.append(
            "No README file was found; project intent and target audience are "
            "inferred only from code and manifests."
        )
    elif readme_summary is None:
        unknowns.append(
            f"{readme_path} exists but contains no descriptive overview paragraph."
        )
    if not (resolved_repo / "docs").is_dir():
        unknowns.append(
            "No docs/ directory observed; architecture decisions and runbooks "
            "may live outside this repository."
        )
    if test_file_count == 0:
        unknowns.append(
            "No automated tests or evals were detected; runtime correctness and "
            "edge-case coverage cannot be verified."
        )
    if not ci_workflows:
        unknowns.append(
            "No GitHub Actions workflows found under .github/workflows/; CI/CD "
            "gates and deployment pipelines are unknown."
        )
    if not any(
        (resolved_repo / d).is_dir()
        for d in ("infra", "deploy", "terraform", "k8s")
    ) and not any(m.endswith("Dockerfile") for m in manifests):
        unknowns.append(
            "No infra/, deploy/, or Dockerfile manifests found; target hosting "
            "environment and scaling topology are unknown."
        )
    if not has_security_policy:
        unknowns.append(
            "No SECURITY.md found; vulnerability disclosure process is undocumented."
        )
    unknowns.append(
        "Static inspection only: production traffic volume, live secrets, IAM "
        "permissions, and runtime SLAs cannot be verified from source files alone."
    )

    return RepoAnalysis(
        repo_name=repo_display_name,
        repo_path=str(resolved_repo),
        archetype=archetype,
        readme_path=readme_path,
        readme_summary=readme_summary,
        license_name=license_name,
        files_scanned=len(all_files),
        language_counts=dict(
            sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ),
        folder_map=folder_map,
        absent_buckets=absent_buckets,
        manifests=tuple(sorted(manifests)),
        entrypoints=tuple(entrypoints),
        discovered_skills=tuple(discovered_skills),
        dependencies=tuple(dependencies),
        ci_workflows=tuple(ci_workflows),
        signals=signals,
        translations=translations,
        unknowns=tuple(unknowns),
    )
