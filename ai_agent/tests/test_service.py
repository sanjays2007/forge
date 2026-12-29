"""Tests for the HTTP service interface (FastAPI TestClient)."""

from __future__ import annotations

import asyncio
import io
import json
import threading
from pathlib import Path

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient

from ai_agent import service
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


def test_extract_runs_processing_off_the_event_loop(monkeypatch):
    """OCR/extraction must run in a worker thread, not the event loop thread."""
    seen = {}
    real = service.process_invoice

    def spy(*args, **kwargs):
        seen["ident"] = threading.get_ident()
        return real(*args, **kwargs)

    monkeypatch.setattr(service, "process_invoice", spy)
    event_loop_ident = threading.get_ident()
    payload = (DEMO / "normal_invoice.pdf").read_bytes()

    async def call():
        upload = UploadFile(filename="normal_invoice.pdf", file=io.BytesIO(payload))
        response = await service.extract(file=upload, expected_beneficiary=None, invoice_id=None)
        return json.loads(response.body)

    body = asyncio.run(call())
    assert body["status"] == "success"
    assert seen["ident"] != event_loop_ident
