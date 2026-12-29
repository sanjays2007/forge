"""CLI entry point: python -m ai_agent extract <file>."""

from __future__ import annotations

import argparse
import json
import sys

from .agent import process_invoice_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai_agent", description="AEGIS invoice-processing AI agent")
    sub = parser.add_subparsers(dest="command", required=True)

    extract = sub.add_parser("extract", help="Extract invoice fields from a PDF or image.")
    extract.add_argument("file", help="Path to the invoice file.")
    extract.add_argument("--expected-beneficiary", default=None, help="Reference beneficiary to compare against.")
    extract.add_argument("--invoice-id", default=None, help="Application invoice ID for the proposed action.")
    extract.add_argument("--compact", action="store_true", help="Print compact JSON.")

    args = parser.parse_args(argv)
    if args.command == "extract":
        response = process_invoice_file(
            args.file,
            expected_beneficiary=args.expected_beneficiary,
            invoice_id=args.invoice_id,
        )
        print(json.dumps(response.model_dump(), indent=None if args.compact else 2, ensure_ascii=False))
        return 0 if response.status != "failed" else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
