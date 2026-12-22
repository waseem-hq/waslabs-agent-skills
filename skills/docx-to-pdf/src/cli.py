"""CLI entrypoint for waslabs-docx-to-pdf."""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence

from .converter import (
    ConversionError,
    ConversionReport,
    convert_docx_to_pdf,
)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="waslabs-docx-to-pdf",
        description=(
            "Convert a .docx or .doc Word document into a .pdf using "
            "isolated headless LibreOffice."
        ),
    )
    parser.add_argument(
        "--input",
        required=True,
        dest="input_path",
        help="Path to the source .docx or .doc document.",
    )
    parser.add_argument(
        "--output",
        required=True,
        dest="output_path",
        help="Destination path for the output .pdf file.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Maximum LibreOffice runtime in seconds (default: 60).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit a structured JSON conversion report to stdout.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Execute the waslabs-docx-to-pdf CLI and return an integer exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    started = time.monotonic()

    try:
        report = convert_docx_to_pdf(
            input_path=args.input_path,
            output_path=args.output_path,
            timeout_seconds=args.timeout,
        )
    except ConversionError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        failure_report = ConversionReport(
            ok=False,
            exit_code=int(exc.exit_code),
            input_path=str(args.input_path),
            output_path=str(args.output_path),
            bytes_written=None,
            duration_ms=elapsed_ms,
            libreoffice_binary=None,
            error_code=exc.code,
            error_message=exc.message,
        )
        if args.as_json:
            print(failure_report.to_json())
        else:
            print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return int(exc.exit_code)

    if args.as_json:
        print(report.to_json())
    else:
        print(
            f"Converted {report.input_path} -> {report.output_path} "
            f"({report.bytes_written} bytes in {report.duration_ms} ms)"
        )
    return int(report.exit_code)


if __name__ == "__main__":
    sys.exit(main())
