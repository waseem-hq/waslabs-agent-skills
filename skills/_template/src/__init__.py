"""{{TITLE}} skill package."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

__version__ = "0.1.0"


def run(input_value: str) -> dict[str, object]:
    """Execute the skill logic and return a structured report."""
    return {
        "ok": True,
        "skill": "{{SKILL_NAME}}",
        "version": __version__,
        "input": input_value,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for {{PACKAGE_NAME}}."""
    parser = argparse.ArgumentParser(
        prog="{{PACKAGE_NAME}}",
        description="{{DESCRIPTION}}",
    )
    parser.add_argument("--input", required=True, help="Input value or file path.")
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit JSON output.",
    )
    args = parser.parse_args(argv)

    result = run(args.input)
    if args.as_json:
        print(json.dumps(result))
    else:
        print(f"{result['skill']} completed for input: {result['input']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
