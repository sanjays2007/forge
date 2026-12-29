"""Deterministic value normalisation (no machine learning).

Functions here turn raw invoice text into comparable values while keeping the
original text available to the caller.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

CURRENCY_SYMBOLS = {
    "₹": "INR",
    "rs": "INR",
    "rs.": "INR",
    "inr": "INR",
    "€": "EUR",
    "eur": "EUR",
    "$": "USD",
    "usd": "USD",
    "£": "GBP",
    "gbp": "GBP",
}
CURRENCY_CODES = {"INR", "USD", "EUR", "GBP"}

_AMOUNT_RE = re.compile(
    r"(?P<currency>₹|\$|€|£|INR|USD|EUR|GBP|Rs\.?)?\s*"
    r"(?P<number>\d{1,3}(?:[,\s]\d{2,3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def currency_code(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    key = token.strip().lower()
    return CURRENCY_SYMBOLS.get(key)


def parse_amount(raw: str) -> dict:
    """Parse an amount from raw text.

    Returns {"value": float|None, "currency": str|None, "ambiguous": bool}.
    Decimal comma (e.g. "25.000,00") is not guessed: it is reported ambiguous.
    A number with extra words around it (e.g. "2 items") is not an amount and
    gives value None.
    """
    if not raw:
        return {"value": None, "currency": None, "ambiguous": False}
    text = raw.strip()

    # Reject values that look like a decimal-comma format; do not guess.
    if re.search(r"\d\.\d{3},\d{2}", text):
        return {"value": None, "currency": currency_code(_first_currency(text)), "ambiguous": True}

    match = _AMOUNT_RE.search(text)
    if not match:
        return {"value": None, "currency": None, "ambiguous": False}

    currency_token = match.group("currency") or _first_currency(text)
    currency = currency_code(currency_token)

    # Only a currency token (or the word "only") may sit next to the number.
    # This stops counts like "Total: 2 items" from becoming an amount.
    leading = text[: match.start()].strip()
    trailing = text[match.end() :].strip()
    if leading and currency_code(_first_currency(leading)) is None:
        return {"value": None, "currency": currency, "ambiguous": False}
    if trailing and not re.fullmatch(
        r"₹|\$|€|£|(?:INR|USD|EUR|GBP|Rs\.?)\.?|only", trailing, re.IGNORECASE
    ):
        return {"value": None, "currency": currency, "ambiguous": False}

    number_text = match.group("number").replace(",", "").replace(" ", "")
    try:
        value = round(float(number_text), 2)
    except ValueError:
        return {"value": None, "currency": currency, "ambiguous": False}
    return {"value": value, "currency": currency, "ambiguous": False}


def _first_currency(text: str) -> Optional[str]:
    match = re.search(r"₹|\$|€|£|\b(?:INR|USD|EUR|GBP|Rs\.?)\b", text, re.IGNORECASE)
    return match.group(0) if match else None


_DATE_PATTERNS = (
    # 2026-12-30
    ("iso", re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")),
    # 30/12/2026, 30-12-2026, 30.12.2026
    ("dmy_or_mdy", re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")),
    # 30 December 2026 / 30 Dec 2026 / 30December2026 (OCR without spaces)
    ("d_mon_y", re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*([A-Za-z]{3,9})\.?,?\s*(\d{4})\b")),
    # December 30, 2026 / Dec 30 2026 / December302026
    ("mon_d_y", re.compile(r"\b([A-Za-z]{3,9})\.?\s*(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{4})\b")),
)


def parse_date(raw: str) -> dict:
    """Parse a date to ISO (YYYY-MM-DD).

    Returns {"value": str|None, "ambiguous": bool}.
    Numeric dates where both day and month are <= 12 are treated as ambiguous
    (day/month order is unknown) and are not converted.
    """
    if not raw:
        return {"value": None, "ambiguous": False}
    text = raw.strip()

    for kind, pattern in _DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        try:
            if kind == "iso":
                y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
            elif kind == "dmy_or_mdy":
                a, b, y = int(match.group(1)), int(match.group(2)), int(match.group(3))
                if y < 100:
                    y += 2000
                if a <= 12 and b <= 12 and a != b:
                    return {"value": None, "ambiguous": True}
                if a > 12:
                    d, m = a, b
                elif b > 12:
                    d, m = b, a
                else:
                    d, m = a, b  # a == b, unambiguous
            elif kind == "d_mon_y":
                d = int(match.group(1))
                m = MONTHS.get(match.group(2).lower())
                y = int(match.group(3))
                if m is None:
                    continue
            else:  # mon_d_y
                m = MONTHS.get(match.group(1).lower())
                d = int(match.group(2))
                y = int(match.group(3))
                if m is None:
                    continue
            return {"value": date(y, m, d).isoformat(), "ambiguous": False}
        except ValueError:
            return {"value": None, "ambiguous": False}
    return {"value": None, "ambiguous": False}


def normalise_name(value: str) -> str:
    """Normalise a party name for comparison only. Never used to replace data."""
    cleaned = re.sub(r"[^\w\s]", " ", value.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def names_match(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return False
    return normalise_name(a) == normalise_name(b)
