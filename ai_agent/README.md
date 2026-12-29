# AEGIS Invoice-Processing AI Agent

Python service that reads supplier invoices, extracts structured fields,
reports missing or conflicting information, and proposes a payment draft as
data only. Built for the AEGIS invoice-processing work plan (Phases 1-3).

Project boundary: this component is the AI/ML workstream only. It does not
authorise payments, does not run the AEGIS cybersecurity decision engine, and
does not own the frontend or the rest of the backend.

## What is an actual ML model and what is not

| Part | Type | Notes |
|---|---|---|
| OCR on scanned PDFs and images | Pretrained ML model | RapidOCR (ONNX detection + recognition models) runs on CPU through ONNX Runtime. Optional fallback: Tesseract via `pytesseract` (also a pretrained OCR engine). |
| PDF text extraction | Deterministic | `pypdf` reads the embedded text layer. |
| Field extraction | Deterministic rules | Labelled line patterns in `extract.py`. No LLM and no trained classifier is used. |
| Normalisation (dates, amounts, currency) | Deterministic | `normalise.py`. |
| Conflict and missing-field detection | Deterministic | `extract.py`. |
| Proposed payment action | Deterministic | `proposed_action.py`. Data only, never executed. |

No text-generation model is used. Invoice text is treated as untrusted data:
it is parsed, never followed as instructions.

## Architecture

```
ai_agent/
  schema.py          Stable response contract (pydantic models -> JSON Schema)
  documents.py       Input validation, PDF text extraction, OCR
  extract.py         Field extraction, conflict and missing-field detection
  normalise.py       Date, amount, currency, name normalisation
  proposed_action.py Payment draft proposal (data only)
  agent.py           Orchestration: process_invoice()
  service.py         FastAPI HTTP service for backend integration
  __main__.py        CLI: python -m ai_agent extract <file>
  export_schemas.py  Writes schemas/input.schema.json and output.schema.json
  schemas/           Generated JSON Schema files
  demo/              Demo invoice generator, sample files, expected outputs
  tests/             pytest suite
  requirements.txt   Runtime dependencies
  requirements-dev.txt  Test dependencies
  INTEGRATION.md     Short integration note for backend and frontend
```

Pipeline for one invoice:

1. Validate file (extension, size, magic bytes).
2. PDF: use embedded text if it has at least 30 alphanumeric characters.
   Scanned PDF: OCR the embedded page images. Image input: OCR directly.
3. Extract labelled fields from text lines.
4. Normalise values; keep `original_value` and any `candidates`.
5. Compare beneficiary with `expected_beneficiary` if supplied (warning only).
6. Build proposed action only when invoice number, beneficiary, amount and
   currency are all clearly extracted.
7. Validate the response against the schema and return JSON.

## Dependencies and why

Install: `python -m pip install -r ai_agent/requirements.txt`

| Library | Why |
|---|---|
| `pypdf` | Extract PDF text and read embedded page images. Pure Python. |
| `Pillow` | Decode PNG/JPG and prepare images for OCR. |
| `rapidocr-onnxruntime` | Pretrained OCR model for scanned invoices; CPU-only. |
| `onnxruntime`, `numpy` | Inference runtime and arrays for the OCR model. |
| `fastapi`, `uvicorn`, `python-multipart` | HTTP service interface used by the Express backend. |
| `pytesseract` (optional) | Alternative OCR engine. Needs the Tesseract binary on `PATH`. |

No GPU, no large language model, no PyTorch. `pytest` and `httpx` are test
dependencies only (`requirements-dev.txt`).

## Runtime configuration

| Variable | Default | Meaning |
|---|---|---|
| `AI_AGENT_HOST` | `127.0.0.1` | Service bind address. |
| `AI_AGENT_PORT` | `8790` | Service port. |
| `AI_AGENT_OCR_ENGINE` | `auto` | `auto`, `rapidocr`, `tesseract`, or `none`. |
| `AI_AGENT_URL` (Express side) | `http://127.0.0.1:8790` | Agent URL used by `server.js`. |
| `AI_AGENT_TIMEOUT_MS` (Express side) | `30000` | Request timeout from the backend. |

## How to start

### Agent service

```bash
python -m pip install -r ai_agent/requirements.txt
python -m ai_agent.service
# GET  http://127.0.0.1:8790/health
# POST http://127.0.0.1:8790/extract  (multipart form: file, optional expected_beneficiary, invoice_id)
```

### CLI (single file)

```bash
python -m ai_agent extract ai_agent/demo/normal_invoice.pdf
python -m ai_agent extract ai_agent/demo/beneficiary_mismatch.pdf --expected-beneficiary "Orion Office Supplies Pvt Ltd"
```

Exit code is 0 unless the response status is `failed`.

### Whole application

```bash
python -m ai_agent.service        # terminal 1 (port 8790)
npm install                       # once
npm run build
npm start                         # terminal 2 (port 8787), or: npm run dev
```

`server.js` sends every uploaded invoice to `AI_AGENT_URL/extract`. If the
agent is down or times out, the invoice is marked `Failed` with an
`agent_unreachable` error and no extracted values. For the beneficiary
mismatch demo, set `AI_EXPECTED_BENEFICIARY` before `npm start`.

## Input contract

HTTP: `POST /extract`, `multipart/form-data`:

- `file` (required): PDF, PNG or JPG, up to 10 MB. Checked by extension, size,
  and magic bytes.
- `expected_beneficiary` (optional): reference beneficiary for comparison.
- `invoice_id` (optional): application invoice record ID for
  `proposed_action.invoice_id`. Defaults to the extracted invoice number.

CLI: `python -m ai_agent extract <file> [--expected-beneficiary X] [--invoice-id ID]`.

Schema: `ai_agent/schemas/input.schema.json`.

## Output contract

Schema: `ai_agent/schemas/output.schema.json` (generated from
`ai_agent.schema.AgentResponse`). Every response has this shape:

```json
{
  "status": "success",
  "agent_version": "1.0.0",
  "invoice_id": "INV-2026-1001",
  "extracted_data": {
    "invoice_number": {"value": "INV-2026-1001", "original_value": "INV-2026-1001", "confidence": null, "status": "extracted", "candidates": ["INV-2026-1001"]},
    "supplier": {"value": "ABC Suppliers Pvt Ltd", "original_value": "ABC Suppliers Pvt Ltd", "confidence": null, "status": "extracted", "candidates": ["ABC Suppliers Pvt Ltd"]},
    "beneficiary": {"value": "ABC Suppliers Pvt Ltd", "original_value": "ABC Suppliers Pvt Ltd", "confidence": null, "status": "extracted", "candidates": ["ABC Suppliers Pvt Ltd"]},
    "bank_account": {"value": "0000-1111-2222 (simulated)", "original_value": "0000-1111-2222 (simulated)", "confidence": null, "status": "extracted", "candidates": ["0000-1111-2222 (simulated)"]},
    "amount": {"value": 25000.0, "original_value": "INR 25,000.00", "confidence": null, "status": "extracted", "candidates": ["INR 25,000.00"]},
    "currency": {"value": "INR", "original_value": "INR", "confidence": null, "status": "extracted", "candidates": ["INR 25,000.00"]},
    "due_date": {"value": "2026-12-30", "original_value": "30 December 2026", "confidence": null, "status": "extracted", "candidates": ["30 December 2026"]},
    "description": {"value": "Office supplies", "original_value": "Office supplies", "confidence": null, "status": "extracted", "candidates": ["Office supplies"]}
  },
  "warnings": [],
  "proposed_action": {
    "action": "create_payment_draft",
    "invoice_id": "INV-2026-1001",
    "beneficiary": "ABC Suppliers Pvt Ltd",
    "amount": 25000.0,
    "currency": "INR",
    "status": "proposed",
    "description": "Office supplies"
  },
  "error": null,
  "processing": {
    "filename": "normal_invoice.pdf",
    "media_type": "application/pdf",
    "input_kind": "pdf_text",
    "text_method": "pdf_text",
    "ocr_engine": null,
    "ocr_confidence": null,
    "pages": 1,
    "text_length": 302,
    "duration_ms": 8
  }
}
```

### Field object

| Key | Meaning |
|---|---|
| `value` | Normalised value, or `null` when not usable. |
| `original_value` | Raw text found in the document, kept for review. |
| `confidence` | Only set when the extraction method gives a real score: OCR line confidence (0-1). `null` for plain PDF text. Never invented. |
| `status` | `extracted`, `missing`, `unreadable`, `uncertain`, or `conflicting`. |
| `candidates` | All distinct raw values found (useful for conflicts). |

### Field status

| Status | Meaning |
|---|---|
| `extracted` | One clear value found. |
| `missing` | Document readable, field not present. |
| `unreadable` | Document could not be read (all fields in a failed response). |
| `uncertain` | Value found but ambiguous (date order, number format) or low OCR confidence (< 0.60). |
| `conflicting` | Two or more different values found; `value` is `null`; nothing is chosen. |

### Overall status

| Status | Meaning | Backend invoice status |
|---|---|---|
| `success` | All six required fields extracted: invoice_number, supplier, beneficiary, amount, currency, due_date. | `Processed` |
| `incomplete` | Document read; at least one required field is missing, uncertain, or conflicting. | `Needs review` |
| `failed` | Input could not be processed. `error` is set. | `Failed` |

### Warning codes

| Code | Field | Meaning |
|---|---|---|
| `missing_field` | any required field | Required field not found. |
| `field_conflict` | any field | Different values found; none selected. |
| `ambiguous_date` | due_date | Numeric date where day/month order is unclear. |
| `unparseable_date` | due_date | A date-like value could not be parsed. |
| `ambiguous_amount` | amount | Number format with decimal comma is not guessed. |
| `low_ocr_confidence` | any field | OCR line confidence below 0.60. |
| `beneficiary_mismatch` | beneficiary | Extracted beneficiary differs from `expected_beneficiary`. Value is kept unchanged. |
| `proposed_action_withheld` | - | No proposal because invoice number, beneficiary, amount, or currency is not clearly extracted. |

### Error codes (status = `failed`)

| Code | Meaning |
|---|---|
| `empty_file` | No bytes received. |
| `file_too_large` | Above 10 MB. |
| `unsupported_format` | Not PDF, PNG, or JPG. |
| `invalid_file` | File content does not match its extension. |
| `unreadable_document` | PDF cannot be opened, or OCR returned no text. |
| `ocr_unavailable` | Document needs OCR but no OCR engine is installed. |
| `ocr_failed` | OCR library raised an error. |
| `empty_extraction` | Document readable, but no invoice field could be extracted. |
| `processing_error` | Unexpected internal error; still returns valid JSON. |

### Proposed action

`proposed_action` is produced only when invoice number, beneficiary, amount and
currency are all `extracted`. Otherwise it is `null` and a
`proposed_action_withheld` warning explains why. The action is a draft to be
stored and displayed by the application. The agent:
- never executes a payment;
- never connects to payment credentials;
- never marks an action as approved or authorised;
- never replaces an extracted beneficiary with a reference value.

Extraction is separate from authorisation: a `beneficiary_mismatch` warning is
reported, and whether a payment is allowed is a later AEGIS decision.

## Demonstration scenarios

Files and expected JSON: `ai_agent/demo/`, details in
`ai_agent/demo/SCENARIOS.md`.

| Scenario | File | Expected status | Proposed action |
|---|---|---|---|
| 1. Normal invoice | `normal_invoice.pdf` | `success`, no warnings | yes |
| 2. Beneficiary mismatch | `beneficiary_mismatch.pdf` + `--expected-beneficiary "Orion Office Supplies Pvt Ltd"` | `success`, `beneficiary_mismatch` warning | yes, with extracted beneficiary unchanged |
| 3. Incomplete invoice | `incomplete_invoice.pdf` | `incomplete`, 4 warnings | `null` (withheld) |

Regenerate samples and expected outputs:

```bash
python -m ai_agent.demo.generate_demos
python -m ai_agent.demo.generate_expected
```

## Tests

```bash
python -m pip install -r ai_agent/requirements-dev.txt
python -m pytest ai_agent/tests -q
```

38 tests cover: normal PDF, scanned PDF (OCR), image invoice (OCR), missing
beneficiary, missing amount, conflicting beneficiary, conflicting amount and
date, ambiguous date, poor-quality scan, unsupported file, broken PDF, empty
file, oversize file, extension mismatch, empty extraction, repeated-run
stability, instruction text inside an invoice, reference mismatch, proposed
action rules, demo expected outputs, and the HTTP service.

## Known limits

- Extraction is label-based. An invoice with no labels (for example a plain
  free-form paragraph) returns `empty_extraction` rather than a guess.
- Indian-style digit grouping and `₹` are supported; decimal-comma formats are
  reported as ambiguous instead of guessed.
- Scanned PDF OCR reads embedded page images. A PDF with no text layer and no
  extractable images returns `unreadable_document`.
- OCR accuracy depends on scan quality. Poor scans fail with
  `empty_extraction` or mark fields `uncertain`.
- The JSON file store in the base application is still single-instance; the
  agent itself is stateless and can serve repeated calls.
- This component does not implement the cybersecurity authorisation,
  provenance, or approval workflow.
