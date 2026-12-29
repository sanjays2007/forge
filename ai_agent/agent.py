"""Orchestration for the AEGIS invoice-processing agent.

Public entry point: ``process_invoice``. It accepts invoice bytes plus the
filename (or a path), runs the pipeline, and returns an ``AgentResponse``
validated against the stable schema.

Pipeline:
    validate -> read (PDF text or OCR) -> extract -> compare with reference
    -> propose action -> validate schema -> return JSON
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from . import __version__
from .documents import AgentInputError, DocumentText, read_document
from .extract import extract_fields
from .normalise import names_match
from .proposed_action import build_proposed_action
from .schema import (
    REQUIRED_FIELDS,
    AgentError,
    AgentResponse,
    FieldResult,
    ProcessingInfo,
    Warning,
    empty_extracted_data,
)


def process_invoice(
    filename: Optional[str],
    data: bytes,
    *,
    expected_beneficiary: Optional[str] = None,
    invoice_id: Optional[str] = None,
) -> AgentResponse:
    """Process one invoice file and return a schema-validated response."""
    started = time.perf_counter()
    processing = ProcessingInfo(filename=filename)

    try:
        doc = read_document(filename, data)
    except AgentInputError as exc:
        return _failed_response(exc.code, exc.message, processing, started)
    except Exception as exc:  # unexpected failure must still give valid JSON
        return _failed_response("processing_error", f"Unexpected error while reading the document: {exc}", processing, started)

    processing.media_type = doc.media_type
    processing.input_kind = doc.input_kind
    processing.text_method = doc.text_method
    processing.ocr_engine = doc.ocr_engine
    processing.ocr_confidence = doc.ocr_confidence
    processing.pages = doc.pages
    processing.text_length = len(doc.text)

    fields, raw_warnings = extract_fields(doc)

    # An unreadable/empty result is a failure, not an incomplete invoice.
    extracted_any = any(f.status == "extracted" for f in fields.values())
    required_extracted_any = any(fields[name].status == "extracted" for name in REQUIRED_FIELDS)
    if not extracted_any or not required_extracted_any:
        try:
            extracted = _validate_data(fields)
        except Exception:
            extracted = empty_extracted_data("unreadable")
        return _finish(
            AgentResponse(
                status="failed",
                agent_version=__version__,
                invoice_id=None,
                extracted_data=extracted,
                warnings=[Warning(**w) for w in raw_warnings],
                proposed_action=None,
                error=AgentError(
                    code="empty_extraction",
                    message="The document was readable, but no invoice fields could be extracted.",
                ),
                processing=_processing_done(processing, started),
            )
        )

    extracted = _validate_data(fields)
    warnings: list[Warning] = [Warning(**w) for w in raw_warnings]

    # Required-field warnings.
    for name in REQUIRED_FIELDS:
        result: FieldResult = getattr(extracted, name)
        if result.status == "missing":
            warnings.append(
                Warning(
                    code="missing_field",
                    field=name,
                    message=f"Required field '{name}' was not found in the document.",
                )
            )
        elif result.status == "unreadable":
            warnings.append(
                Warning(code="unreadable_field", field=name, message=f"Field '{name}' could not be read.")
            )

    # Reference comparison: report a mismatch, never replace the extracted value.
    if expected_beneficiary:
        beneficiary = extracted.beneficiary
        if beneficiary.status == "extracted" and not names_match(str(beneficiary.value), expected_beneficiary):
            warnings.append(
                Warning(
                    code="beneficiary_mismatch",
                    field="beneficiary",
                    message=(
                        f"Invoice beneficiary '{beneficiary.value}' does not match the "
                        f"expected beneficiary '{expected_beneficiary}'. "
                        "The extracted value was kept unchanged."
                    ),
                )
            )

    action, withhold_reason = build_proposed_action(fields, reference_invoice_id=invoice_id)
    if withhold_reason:
        warnings.append(Warning(code="proposed_action_withheld", message=withhold_reason))

    complete = all(getattr(extracted, name).status == "extracted" for name in REQUIRED_FIELDS)
    status = "success" if complete else "incomplete"

    invoice_number = (
        str(extracted.invoice_number.value) if extracted.invoice_number.status == "extracted" else None
    )

    return _finish(
        AgentResponse(
            status=status,
            agent_version=__version__,
            invoice_id=invoice_number,
            extracted_data=extracted,
            warnings=warnings,
            proposed_action=action,
            error=None,
            processing=_processing_done(processing, started),
        )
    )


def process_invoice_file(path: str | Path, **kwargs: Any) -> AgentResponse:
    file_path = Path(path)
    return process_invoice(file_path.name, file_path.read_bytes(), **kwargs)


def _validate_data(fields: dict[str, FieldResult]):
    from .schema import ExtractedData

    return ExtractedData(**fields)


def _processing_done(processing: ProcessingInfo, started: float) -> ProcessingInfo:
    processing.duration_ms = int((time.perf_counter() - started) * 1000)
    return processing


def _finish(response: AgentResponse) -> AgentResponse:
    """Final schema validation so callers always get the documented shape."""
    return AgentResponse.model_validate(response.model_dump())


def _failed_response(
    code: str, message: str, processing: ProcessingInfo, started: float
) -> AgentResponse:
    processing.text_method = "none"
    return _finish(
        AgentResponse(
            status="failed",
            agent_version=__version__,
            invoice_id=None,
            extracted_data=empty_extracted_data("unreadable"),
            warnings=[],
            proposed_action=None,
            error=AgentError(code=code, message=message),
            processing=_processing_done(processing, started),
        )
    )
