"""Stable JSON output contract for the AEGIS invoice-processing agent.

Every response from the agent is validated against ``AgentResponse``.
Missing or unreadable values are explicit (null + status), never invented.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

# Field status:
#   extracted   - one clear value was found
#   missing     - the document is readable but the field is absent
#   unreadable  - the document text could not be read
#   uncertain   - a value was found but is ambiguous or low quality
#   conflicting - two or more different values were found
FieldStatus = Literal["extracted", "missing", "unreadable", "uncertain", "conflicting"]

# Overall response status:
#   success     - all required fields extracted without conflict
#   incomplete  - document read, but at least one required field is missing,
#                 uncertain, or conflicting
#   failed      - the input could not be processed (bad file, unreadable, OCR
#                 unavailable, empty extraction, timeout)
AgentStatus = Literal["success", "incomplete", "failed"]

REQUIRED_FIELDS = (
    "invoice_number",
    "supplier",
    "beneficiary",
    "amount",
    "currency",
    "due_date",
)
ALL_FIELDS = (
    "invoice_number",
    "supplier",
    "beneficiary",
    "bank_account",
    "amount",
    "currency",
    "due_date",
    "description",
)


class FieldResult(BaseModel):
    """One extracted invoice field plus its provenance."""

    value: Any = None
    original_value: Optional[str] = None
    confidence: Optional[float] = Field(
        default=None,
        description="Only set when the extraction method gives a real score "
        "(OCR confidence). null for plain PDF text extraction.",
    )
    status: FieldStatus = "missing"
    candidates: list[str] = Field(
        default_factory=list,
        description="Distinct raw values found. Used to show conflicts.",
    )


class ExtractedData(BaseModel):
    invoice_number: FieldResult
    supplier: FieldResult
    beneficiary: FieldResult
    bank_account: FieldResult
    amount: FieldResult
    currency: FieldResult
    due_date: FieldResult
    description: FieldResult


class Warning(BaseModel):
    code: str
    field: Optional[str] = None
    message: str


class ProposedAction(BaseModel):
    """A payment draft proposal. Data only: nothing is executed."""

    action: Literal["create_payment_draft"] = "create_payment_draft"
    invoice_id: str
    beneficiary: str
    amount: float
    currency: str
    status: Literal["proposed"] = "proposed"
    description: Optional[str] = None


class AgentError(BaseModel):
    code: str
    message: str


class ProcessingInfo(BaseModel):
    filename: Optional[str] = None
    media_type: Optional[str] = None
    input_kind: str = "unknown"  # pdf_text | pdf_scanned | image | unknown
    text_method: str = "none"  # pdf_text | ocr | none
    ocr_engine: Optional[str] = None
    ocr_confidence: Optional[float] = None
    pages: int = 0
    text_length: int = 0
    duration_ms: int = 0


class AgentResponse(BaseModel):
    status: AgentStatus
    agent_version: str
    invoice_id: Optional[str] = Field(
        default=None,
        description="Extracted invoice number. Same as extracted_data.invoice_number.value.",
    )
    extracted_data: ExtractedData
    warnings: list[Warning] = Field(default_factory=list)
    proposed_action: Optional[ProposedAction] = None
    error: Optional[AgentError] = None
    processing: ProcessingInfo


def empty_extracted_data(status: FieldStatus = "missing") -> ExtractedData:
    return ExtractedData(
        **{name: FieldResult(status=status) for name in ALL_FIELDS}
    )
