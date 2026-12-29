# AEGIS AI Agent - Integration Note

For the backend and frontend teammates. Full details are in `README.md`.

## Start the agent

```bash
python -m pip install -r ai_agent/requirements.txt
python -m ai_agent.service          # http://127.0.0.1:8790
```

Check: `GET http://127.0.0.1:8790/health` returns
`{"ok": true, "service": "aegis-ai-agent", "ocr_engine": "rapidocr"}`.

Only CPU is needed. First OCR call can take a few seconds while models load.
OCR and extraction run in a worker thread, so a slow document does not block
other requests.

## Call the agent (backend)

`POST /extract` with `multipart/form-data`:

- `file`: PDF, PNG, or JPG (max 10 MB)
- `expected_beneficiary` (optional): reference beneficiary for a mismatch warning
- `invoice_id` (optional): your invoice record ID, used in the proposed action

The agent always returns HTTP 200 with a JSON body that follows
`ai_agent/schemas/output.schema.json`. Check the body `status` field:
`success`, `incomplete`, or `failed`. On `failed`, `error.code` and
`error.message` say why.

Suggested mapping (already implemented in `server.js`):

| Agent status | Invoice status | Store |
|---|---|---|
| `success` | `Processed` | extracted fields + `proposed_action` |
| `incomplete` | `Needs review` | extracted fields + `warnings`; `proposed_action` may be `null` |
| `failed` | `Failed` | `agent_error`, `warnings`; no extracted values |

Values must come from `extracted_data.<field>.value` only when the field's
`status` is `extracted`. Otherwise store `null` or show a placeholder. Do not
fill them yourself.

## Changes already made in this branch

`server.js`:
- `processInvoice(id)` now sends the stored upload to `AI_AGENT_URL/extract`
  (default `http://127.0.0.1:8790`) instead of the old timer simulation.
- Timeout: `AI_AGENT_TIMEOUT_MS` (default 30000). On timeout or connection
  failure the invoice becomes `Failed` with `agent_error.code = "agent_unreachable"`.
- Stored on the invoice: existing display fields (`supplier`, `beneficiary`,
  `amount`, `currency`, `due`, `confidence`, `warnings`) plus
  `proposed_action`, `extracted_data`, `agent_status`, `agent_error`,
  `agent_result`.

`app.js` (invoice detail view only):
- Shows warnings from the agent.
- Shows the proposed payment action, labelled as data only and not executed.
- Shows "Invoice not found" for unknown IDs instead of another invoice.

## What the frontend can display

- Extracted fields: invoice number, supplier, beneficiary, bank account,
  amount (with original text), currency, due date, description.
- Field status: `extracted`, `missing`, `unreadable`, `uncertain`, `conflicting`.
- Warnings: `warnings[].message` (machine code in `warnings[].code`).
- Processing failures: `error.code`, `error.message`.
- Proposed action: `proposed_action.action`, `beneficiary`, `amount`,
  `currency`, `status` (`proposed`). Show it as a draft only.

## Error and status conventions

See `README.md` sections "Overall status", "Warning codes", and
"Error codes". The agent never approves or executes a payment.

## Open item for the frontend team (not fixed in the AI/ML branch)

Stored XSS risk in the invoice list. `app.js` `hydrate()` builds invoice rows
with `insertAdjacentHTML` and inserts `i.supplier` without escaping. Supplier
text now comes from an uploaded document, which is untrusted. A crafted
invoice could run script in the list page. The invoice detail page uses
`textContent` and is not affected. Fix belongs to the frontend owner: escape
the values or build the rows with `textContent`. No AI/ML change is needed.
