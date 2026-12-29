"""Tests for the HTTP service interface (FastAPI TestClient)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_agent.service import app

DEMO = Path(__file__).resolve().parents[1] / "demo"
client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["service"] == "aegis-ai-agent"


def test_extract_normal_pdf():
    with (DEMO / "normal_invoice.pdf").open("rb") as handle:
        response = client.post(
            "/extract",
            files={"file": ("normal_invoice.pdf", handle, "application/pdf")},
            data={"invoice_id": "INV-2026-0019", "expected_beneficiary": "ABC Suppliers Pvt Ltd"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["extracted_data"]["amount"]["value"] == 25000.0
    assert body["proposed_action"]["invoice_id"] == "INV-2026-0019"
    assert body["proposed_action"]["status"] == "proposed"


def test_extract_mismatch_warning_over_http():
    with (DEMO / "beneficiary_mismatch.pdf").open("rb") as handle:
        response = client.post(
            "/extract",
            files={"file": ("beneficiary_mismatch.pdf", handle, "application/pdf")},
            data={"expected_beneficiary": "Orion Office Supplies Pvt Ltd"},
        )
    body = response.json()
    assert body["status"] == "success"
    assert body["extracted_data"]["beneficiary"]["value"] == "Global Trade Services LLC"
    assert any(w["code"] == "beneficiary_mismatch" for w in body["warnings"])


def test_extract_unsupported_file_returns_failed_json():
    response = client.post(
        "/extract",
        files={"file": ("unsupported.txt", b"Invoice Number: X", "text/plain")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "unsupported_format"


def test_extract_requires_file():
    response = client.post("/extract")
    assert response.status_code == 422
