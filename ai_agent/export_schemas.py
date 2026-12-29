"""Write the JSON Schema files for the agent contract.

Run from the project root:
    python -m ai_agent.export_schemas
"""

from __future__ import annotations

import json
from pathlib import Path

from .schema import AgentResponse

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"

INPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://aegis.local/schemas/ai-agent-input.schema.json",
    "title": "AEGIS AI agent input",
    "description": (
        "Input accepted by the HTTP service POST /extract. The CLI accepts the "
        "same values as arguments."
    ),
    "type": "object",
    "required": ["file"],
    "properties": {
        "file": {
            "description": (
                "Multipart file part named 'file'. Supported formats: PDF, PNG, JPG. "
                "Maximum size 10 MB. File content is untrusted data."
            ),
            "type": "string",
            "contentMediaType": "application/octet-stream",
        },
        "expected_beneficiary": {
            "type": "string",
            "description": (
                "Optional reference beneficiary (for example from the AEGIS "
                "security workstream). Used only to report a mismatch warning. "
                "The extracted beneficiary is never replaced."
            ),
        },
        "invoice_id": {
            "type": "string",
            "description": (
                "Optional application invoice record ID (for example INV-2026-0019). "
                "Used as proposed_action.invoice_id. Defaults to the extracted invoice number."
            ),
        },
    },
}


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    (SCHEMA_DIR / "input.schema.json").write_text(
        json.dumps(INPUT_SCHEMA, indent=2) + "\n", encoding="utf-8"
    )
    (SCHEMA_DIR / "output.schema.json").write_text(
        json.dumps(AgentResponse.model_json_schema(), indent=2) + "\n", encoding="utf-8"
    )
    print(f"Schemas written to {SCHEMA_DIR}")


if __name__ == "__main__":
    main()
