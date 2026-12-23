"""CLI entrypoint for repo-understand (waslabs-repo-understanding)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from .analyzer import (
    AnalysisError,
    ExitCode,
    analyze_repository,
    validate_safe_path,
)
from .renderer import export_brief_and_diagram


def build_parser() -> argparse.ArgumentParser:
    """Create the repo-understand argument parser."""
    parser = argparse.ArgumentParser(
        prog="repo-understand",
        description=(
            "Inspect a local repository statically and export an evidence-grounded "
            "Markdown briefing with an embedded PNG architecture infographic."
        ),
    )
    parser.add_argument(
        "--repo",
        required=True,
        dest="repo_path",
        help="Path to the local GitHub repository directory to inspect.",
    )
    parser.add_argument(
        "--out",
        required=True,
        dest="out_path",
        help="Destination path for the Markdown briefing (.md).",
    )
    parser.add_argument(
        "--diagram",
        required=True,
        dest="diagram_path",
        help="Destination path for the PNG architecture infographic (.png).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit a structured JSON execution report to stdout.",
    )
    return parser


def _validate_output_target(path: Path, expected_suffix: str, label: str) -> Path:
    """Validate output path safety and expected file extension."""
    resolved = validate_safe_path(path, label)
    if resolved.suffix.lower() != expected_suffix:
        raise AnalysisError(
            "UNSUPPORTED_FORMAT",
            (
                f"Output {label} must end with {expected_suffix!r}, "
                f"got {resolved.suffix!r}."
            ),
            ExitCode.INVALID_INPUT,
        )
    if resolved.exists() and resolved.is_dir():
        raise AnalysisError(
            "INVALID_INPUT",
            f"Output {label} points to an existing directory: {resolved}",
            ExitCode.INVALID_INPUT,
        )
    return resolved


def main(argv: Sequence[str] | None = None) -> int:
    """Execute repo-understand CLI and return a deterministic exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    started = time.monotonic()

    try:
        out_path = _validate_output_target(Path(args.out_path), ".md", "brief")
        diagram_path = _validate_output_target(
            Path(args.diagram_path), ".png", "diagram"
        )
        analysis = analyze_repository(args.repo_path)
        md_bytes, diagram_bytes = export_brief_and_diagram(
            analysis, out_path, diagram_path
        )
    except AnalysisError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        payload = {
            "ok": False,
            "exit_code": int(exc.exit_code),
            "repo_path": str(args.repo_path),
            "out_path": str(args.out_path),
            "diagram_path": str(args.diagram_path),
            "duration_ms": elapsed_ms,
            "error_code": exc.code,
            "error_message": exc.message,
        }
        if args.as_json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return int(exc.exit_code)
    except OSError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        payload = {
            "ok": False,
            "exit_code": int(ExitCode.ANALYSIS_FAILED),
            "repo_path": str(args.repo_path),
            "out_path": str(args.out_path),
            "diagram_path": str(args.diagram_path),
            "duration_ms": elapsed_ms,
            "error_code": "ANALYSIS_FAILED",
            "error_message": str(exc),
        }
        if args.as_json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"Error [ANALYSIS_FAILED]: {exc}", file=sys.stderr)
        return int(ExitCode.ANALYSIS_FAILED)

    elapsed_ms = int((time.monotonic() - started) * 1000)
    success_payload = {
        "ok": True,
        "exit_code": int(ExitCode.SUCCESS),
        "repo_path": analysis.repo_path,
        "out_path": str(out_path),
        "diagram_path": str(diagram_path),
        "repo_name": analysis.repo_name,
        "archetype": analysis.archetype,
        "files_scanned": analysis.files_scanned,
        "folders_mapped": len(analysis.folder_map),
        "unknowns_count": len(analysis.unknowns),
        "brief_bytes": md_bytes,
        "diagram_bytes": diagram_bytes,
        "duration_ms": elapsed_ms,
        "error_code": None,
        "error_message": None,
    }
    if args.as_json:
        print(json.dumps(success_payload, indent=2))
    else:
        print(
            f"Analyzed '{analysis.repo_name}' ({analysis.archetype}, "
            f"{analysis.files_scanned} files) -> {out_path} + {diagram_path} "
            f"in {elapsed_ms} ms"
        )
    return int(ExitCode.SUCCESS)


if __name__ == "__main__":
    sys.exit(main())
