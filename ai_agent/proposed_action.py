"""Proposed payment-action generation (data only).

The agent only proposes a draft action. It does not authorise, approve,
schedule, or execute a payment and uses no payment credentials. Authorisation
is a separate AEGIS security workstream.
"""

from __future__ import annotations

from typing import Optional

from .schema import FieldResult, ProposedAction

# Fields that must be extracted without conflict before a proposal is made.
_REQUIRED_FOR_ACTION = ("invoice_number", "beneficiary", "amount", "currency")


def build_proposed_action(
    fields: dict[str, FieldResult],
    reference_invoice_id: Optional[str] = None,
) -> tuple[Optional[ProposedAction], Optional[str]]:
    """Return (proposed_action, withhold_reason).

    A proposal is produced only when invoice number, beneficiary, amount and
    currency are all clearly extracted. Missing, uncertain or conflicting
    values withhold the proposal instead of inventing data.
    """
    blocked = [name for name in _REQUIRED_FOR_ACTION if fields[name].status != "extracted"]
    if blocked:
        return None, (
            "Proposed action withheld because these fields are not clearly extracted: "
            + ", ".join(blocked)
        )

    invoice_number = str(fields["invoice_number"].value)
    beneficiary = str(fields["beneficiary"].value)
    amount = fields["amount"].value
    currency = str(fields["currency"].value)
    description = fields["description"].value if fields["description"].status == "extracted" else None

    action = ProposedAction(
        action="create_payment_draft",
        invoice_id=reference_invoice_id or invoice_number,
        beneficiary=beneficiary,
        amount=float(amount),
        currency=currency,
        status="proposed",
        description=str(description) if description else None,
    )
    return action, None
