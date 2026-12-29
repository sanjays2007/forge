"""Generate expected output JSON for the three demonstration scenarios.

Run from the project root after generate_demos:
    python -m ai_agent.demo.generate_expected
"""

from __future__ import annotations

import json
from pathlib import Path

from ai_agent.agent import process_invoice_file

DEMO_DIR = Path(__file__).resolve().parent
EXPECTED_DIR = DEMO_DIR / "expected"

SCENARIOS = {
    "normal_invoice.json": dict(
        filename="normal_invoice.pdf",
        expected_beneficiary="ABC Suppliers Pvt Ltd",
        invoice_id="INV-2026-DEMO-01",
    ),
    "beneficiary_mismatch.json": dict(
        filename="beneficiary_mismatch.pdf",
        expected_beneficiary="Orion Office Supplies Pvt Ltd",
        invoice_id="INV-2026-DEMO-02",
    ),
    "incomplete_invoice.json": dict(
        filename="incomplete_invoice.pdf",
        expected_beneficiary="Meridian Components",
        invoice_id="INV-2026-DEMO-03",
    ),
}


def main() -> None:
    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    for output_name, config in SCENARIOS.items():
        response = process_invoice_file(
            DEMO_DIR / config["filename"],
            expected_beneficiary=config["expected_beneficiary"],
            invoice_id=config["invoice_id"],
        )
        data = response.model_dump()
        data["processing"]["duration_ms"] = 0  # timing is not part of the contract
        (EXPECTED_DIR / output_name).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"{output_name}: status={data['status']}")


if __name__ == "__main__":
    main()
