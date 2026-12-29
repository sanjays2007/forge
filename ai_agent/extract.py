"""Deterministic invoice field extraction and validation.

Extraction is rule-based, not machine learning and not an LLM. Invoice text is
treated as untrusted data: text inside the document cannot change what the
agent does or its output contract.

Rules:
- Only labelled values are extracted. A missing label gives status "missing",
  never a guess.
- Two different values for one field give status "conflicting" with value null.
- Original text is kept in "original_value" and "candidates".
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from .documents import DocumentText, TextLine
from .normalise import currency_code, parse_amount, parse_date
from .schema import ALL_FIELDS, FieldResult

LOW_CONFIDENCE = 0.60  # OCR lines below this mark a field as uncertain

# Optional hint keywords that should NOT be read as the target field.
_NON_TARGET_PREFIX = re.compile(
    r"^\s*(?:sub[\s-]?total|tax|vat|gst|discount|shipping|freight|balance\s+forward)\b",
    re.IGNORECASE,
)


def _label_regex(labels: str, value: str = ".+?") -> re.Pattern:
    # Labels use \s* so OCR text without spaces ("DueDate:") still matches.
    return re.compile(
        rf"^\s*(?P<label>{labels})\b\s*(?:no\.?|number|#)?\s*[:\-]\s*(?P<value>{value})\s*$",
        re.IGNORECASE,
    )


# Label patterns anchored to the start of a line (or after bullet chars).
_PATTERNS: dict[str, list[re.Pattern]] = {
    "invoice_number": [
        # Only labelled numbers: "Invoice Number: X", "Invoice No: X", "Inv #: X".
        # A bare title like "INVOICE - ABC Suppliers" is not an invoice number.
        _label_regex(
            r"invoice\s*(?:number|no\.?|num\.?|#)|inv(?:oice)?\s*(?:no\.?|#)",
            value=r"[A-Za-z0-9][A-Za-z0-9\-\/_]{1,}",
        ),
        _label_regex(r"invoice", value=r"[A-Za-z0-9][A-Za-z0-9\-\/_]{1,}"),
    ],
    "supplier": [
        _label_regex(r"supplier|vendor|seller|issued\s*by|billed\s*by"),
    ],
    "beneficiary": [
        _label_regex(r"beneficiary(?:\s*name)?|payee(?:\s*name)?|pay\s*to|payable\s*to"),
    ],
    "bank_account": [
        _label_regex(r"bank\s*account(?:\s*(?:no\.?|number|ref(?:erence)?))?|account\s*(?:no\.?|number)|iban"),
    ],
    "due_date": [
        _label_regex(r"due\s*date|payment\s*due(?:\s*date)?|due\s*on|date\s*due"),
    ],
    "description": [
        _label_regex(r"description|particulars|line\s*items?|items?\s*description"),
    ],
}

_AMOUNT_LABEL = _label_regex(
    r"grand\s*total|invoice\s*total|total\s*amount|amount\s*due|total\s*due|balance\s*due|amount\s*payable|invoice\s*amount|amount|total"
)

# "From: Acme" is an accepted supplier label. "Pay to" is never a supplier.
_FROM_LINE = re.compile(r"^\s*from\s*[:\-]\s*(?P<value>.+?)\s*$", re.IGNORECASE)


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" \t-–—|")


def _scan(lines: list[TextLine]) -> list[tuple[str, Optional[float]]]:
    """Collect raw candidates for text-like fields from labelled lines."""
    found: dict[str, list[tuple[str, Optional[float]]]] = {name: [] for name in ALL_FIELDS}
    for line in lines:
        text = _clean(line.text)
        if not text:
            continue
        for field_name, patterns in _PATTERNS.items():
            for index, pattern in enumerate(patterns):
                match = pattern.match(text)
                if not match:
                    continue
                value = _clean(match.group("value"))
                # A bare "Invoice: X" value must contain a digit.
                if field_name == "invoice_number" and index == 1 and not any(ch.isdigit() for ch in value):
                    break
                if value:
                    found[field_name].append((value, line.confidence))
                break
        # Collect every "From:" line so different values are reported as a
        # conflict instead of keeping only the first one.
        match = _FROM_LINE.match(text)
        if match:
            value = _clean(match.group("value"))
            if value:
                found["supplier"].append((value, line.confidence))
    return found  # type: ignore[return-value]


def _distinct(candidates: list[tuple[str, Optional[float]]]) -> list[tuple[str, Optional[float]]]:
    """Keep the first candidate for each normalised key."""
    seen: dict[str, tuple[str, Optional[float]]] = {}
    for raw, conf in candidates:
        key = re.sub(r"\s+", " ", raw.lower()).strip()
        if key not in seen:
            seen[key] = (raw, conf)
        elif seen[key][1] is None and conf is not None:
            seen[key] = (raw, conf)
    return list(seen.values())


def _text_field(candidates: list[tuple[str, Optional[float]]], transform: Optional[Callable] = None) -> tuple[FieldResult, list[str]]:
    """Build a FieldResult for a text field. Returns (result, warning_codes)."""
    unique = _distinct(candidates)
    warning_codes: list[str] = []
    if not unique:
        return FieldResult(status="missing"), warning_codes
    if len(unique) > 1:
        return (
            FieldResult(
                value=None,
                original_value=None,
                confidence=None,
                status="conflicting",
                candidates=[raw for raw, _ in unique],
            ),
            ["field_conflict"],
        )
    raw, conf = unique[0]
    value = transform(raw) if transform else raw
    if value is None:
        return FieldResult(status="uncertain", original_value=raw, candidates=[raw]), ["field_uncertain"]
    status = "extracted"
    if conf is not None and conf < LOW_CONFIDENCE:
        status = "uncertain"
        warning_codes.append("low_ocr_confidence")
    return (
        FieldResult(
            value=value,
            original_value=raw,
            confidence=conf,
            status=status,
            candidates=[raw],
        ),
        warning_codes,
    )


def _date_field(candidates: list[tuple[str, Optional[float]]]) -> tuple[FieldResult, list[str]]:
    unique = _distinct(candidates)
    if not unique:
        return FieldResult(status="missing"), []
    if len(unique) > 1:
        # Different raw strings can still be the same date (e.g. "30 Dec 2026"
        # and "30 December 2026"). Compare normalised dates first.
        parsed = [(raw, conf, parse_date(raw)) for raw, conf in unique]
        iso_values = {p["value"] for _, _, p in parsed if p["value"]}
        if len(iso_values) == 1 and all(p["value"] or p["ambiguous"] for _, _, p in parsed):
            first_ok = next((p for _, _, p in parsed if p["value"]), None)
            raw, conf = unique[0]
            return (
                FieldResult(
                    value=first_ok["value"] if first_ok else None,
                    original_value=raw,
                    confidence=conf,
                    status="extracted",
                    candidates=[r for r, _ in unique],
                ),
                [],
            )
        return (
            FieldResult(
                value=None,
                original_value=None,
                status="conflicting",
                candidates=[r for r, _ in unique],
            ),
            ["field_conflict"],
        )
    raw, conf = unique[0]
    parsed = parse_date(raw)
    if parsed["ambiguous"]:
        return (
            FieldResult(value=None, original_value=raw, confidence=conf, status="uncertain", candidates=[raw]),
            ["ambiguous_date"],
        )
    if not parsed["value"]:
        return (
            FieldResult(value=None, original_value=raw, confidence=conf, status="uncertain", candidates=[raw]),
            ["unparseable_date"],
        )
    status = "extracted"
    codes: list[str] = []
    if conf is not None and conf < LOW_CONFIDENCE:
        status = "uncertain"
        codes.append("low_ocr_confidence")
    return (
        FieldResult(value=parsed["value"], original_value=raw, confidence=conf, status=status, candidates=[raw]),
        codes,
    )


def _scan_amounts(lines: list[TextLine]) -> list[tuple[str, Optional[float], dict]]:
    """Collect (raw, ocr_confidence, parsed_amount) candidates."""
    found: list[tuple[str, Optional[float], dict]] = []
    for line in lines:
        text = _clean(line.text)
        if not text or _NON_TARGET_PREFIX.match(text):
            continue
        match = _AMOUNT_LABEL.match(text)
        if not match:
            continue
        value_text = _clean(match.group("value"))
        parsed = parse_amount(value_text)
        if parsed["value"] is not None or parsed["ambiguous"]:
            found.append((value_text, line.confidence, parsed))
    return found


def _amount_fields(lines: list[TextLine]) -> tuple[FieldResult, FieldResult, list[str]]:
    found = _scan_amounts(lines)
    if not found:
        return FieldResult(status="missing"), FieldResult(status="missing"), []

    unique: dict[tuple, tuple[str, Optional[float], dict]] = {}
    for raw, conf, parsed in found:
        key = (parsed["value"], parsed["currency"], parsed["ambiguous"])
        if key not in unique:
            unique[key] = (raw, conf, parsed)

    if len(unique) > 1:
        raws = [raw for raw, _, _ in unique.values()]
        return (
            FieldResult(status="conflicting", candidates=raws),
            FieldResult(status="conflicting", candidates=raws),
            ["field_conflict"],
        )

    raw, conf, parsed = next(iter(unique.values()))
    if parsed["ambiguous"]:
        return (
            FieldResult(
                value=None,
                original_value=raw,
                confidence=conf,
                status="uncertain",
                candidates=[raw],
            ),
            FieldResult(
                value=parsed["currency"],
                original_value=raw,
                confidence=conf,
                status="extracted" if parsed["currency"] else "missing",
                candidates=[raw],
            ),
            ["ambiguous_amount"],
        )

    status = "extracted"
    codes: list[str] = []
    if conf is not None and conf < LOW_CONFIDENCE:
        status = "uncertain"
        codes.append("low_ocr_confidence")
    amount = FieldResult(
        value=parsed["value"],
        original_value=raw,
        confidence=conf,
        status=status,
        candidates=[raw],
    )
    if parsed["currency"]:
        currency = FieldResult(
            value=parsed["currency"],
            original_value=_currency_token(raw) or raw,
            confidence=conf,
            status="extracted",
            candidates=[raw],
        )
    else:
        currency = FieldResult(status="missing")
    return amount, currency, codes


def _currency_token(raw: str) -> Optional[str]:
    match = re.search(r"₹|\$|€|£|\b(?:INR|USD|EUR|GBP|Rs\.?)\b", raw, re.IGNORECASE)
    return match.group(0) if match else None


def extract_fields(doc: DocumentText) -> tuple[dict[str, FieldResult], list[dict]]:
    """Extract all fields from document lines.

    Returns (fields_by_name, warnings_as_dicts).
    """
    raw_candidates = _scan(doc.lines)  # type: ignore[assignment]
    fields: dict[str, FieldResult] = {}
    warnings: list[dict] = []

    amount, currency, amount_codes = _amount_fields(doc.lines)
    fields["amount"] = amount
    fields["currency"] = currency

    for field_name in ALL_FIELDS:
        if field_name in ("amount", "currency"):
            continue
        if field_name == "due_date":
            result, codes = _date_field(raw_candidates[field_name])
        else:
            result, codes = _text_field(raw_candidates[field_name])
        fields[field_name] = result

        for code in codes:
            warnings.append(_field_warning(code, field_name, result))

    for code in amount_codes:
        warnings.append(_field_warning(code, "amount", amount))

    # If the amount had no currency token, look for a standalone currency code.
    if fields["currency"].status == "missing":
        codes_found: dict[str, str] = {}
        for line in doc.lines:
            for match in re.finditer(r"₹|\$|€|£|\b(?:INR|USD|EUR|GBP|Rs\.?)\b", line.text, re.IGNORECASE):
                code = currency_code(match.group(0))
                if code and code not in codes_found:
                    codes_found[code] = match.group(0)
        if len(codes_found) == 1:
            code, token = next(iter(codes_found.items()))
            fields["currency"] = FieldResult(
                value=code,
                original_value=token,
                confidence=None,
                status="extracted",
                candidates=[token],
            )
        elif len(codes_found) > 1:
            fields["currency"] = FieldResult(
                value=None, status="conflicting", candidates=list(codes_found.values())
            )
            warnings.append(_field_warning("field_conflict", "currency", fields["currency"]))

    return fields, warnings


def _field_warning(code: str, field_name: str, result: FieldResult) -> dict:
    if code == "field_conflict":
        message = (
            f"Conflicting values were found for {field_name}: "
            + "; ".join(result.candidates)
            + ". No value was selected."
        )
    elif code == "ambiguous_date":
        message = (
            f"The {field_name} value '{result.original_value}' has an ambiguous day/month order "
            "and was not converted."
        )
    elif code == "ambiguous_amount":
        message = (
            f"The {field_name} value '{result.original_value}' has an ambiguous number format "
            "and was not converted."
        )
    elif code == "unparseable_date":
        message = f"The {field_name} value '{result.original_value}' could not be parsed as a date."
    elif code == "low_ocr_confidence":
        message = (
            f"The {field_name} value '{result.original_value}' was read by OCR with low "
            f"confidence ({result.confidence:.2f})."
        )
    else:
        message = f"{field_name} needs review ({code})."
    return {"code": code, "field": field_name, "message": message}
