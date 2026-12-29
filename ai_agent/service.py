"""HTTP service interface for backend integration (FastAPI + Uvicorn).

Run:
    python -m ai_agent.service
    # or
    uvicorn ai_agent.service:app --host 127.0.0.1 --port 8790

Endpoints:
    GET  /health   -> {"ok": true, "service": "aegis-ai-agent", ...}
    POST /extract  -> multipart form: file (required),
                      expected_beneficiary (optional), invoice_id (optional)
                      Returns the AgentResponse JSON.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import __version__
from .agent import process_invoice
from .documents import MAX_FILE_BYTES, detect_ocr_engine

app = FastAPI(title="AEGIS invoice-processing AI agent", version=__version__)


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "service": "aegis-ai-agent",
        "version": __version__,
        "ocr_engine": detect_ocr_engine(),
    }


@app.post("/extract")
async def extract(
    file: UploadFile = File(...),
    expected_beneficiary: str | None = Form(default=None),
    invoice_id: str | None = Form(default=None),
):
    # Read at most MAX_FILE_BYTES + 1 to detect oversize input without loading
    # unbounded data into memory.
    data = await file.read(MAX_FILE_BYTES + 1)
    # OCR and extraction are CPU-bound and synchronous. Run them in a worker
    # thread so one slow document does not block other API requests.
    response = await run_in_threadpool(
        process_invoice,
        file.filename,
        data,
        expected_beneficiary=expected_beneficiary or None,
        invoice_id=invoice_id or None,
    )
    return JSONResponse(content=response.model_dump())


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("AI_AGENT_HOST", "127.0.0.1")
    port = int(os.environ.get("AI_AGENT_PORT", "8790"))
    uvicorn.run(app, host=host, port=port, log_level="info")
