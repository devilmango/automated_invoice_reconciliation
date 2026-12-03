# invoice-match

**A lightweight, self-hosted three-way invoice matching engine for SMB finance teams.**

`invoice-match` compares a purchase order (PO), goods receipt, and supplier invoice. It identifies quantity, price, vendor, currency, and tax discrepancies, places exceptions in a review queue, and records approval decisions in an audit trail.

Documents enter as validated JSON or CSV, can be fetched through an AP adapter, or captured from PDF/email for OCR-assisted field extraction and human review. Reviewer pages provide an exception queue and a separate capture inbox for previewing source documents and correcting extracted invoice fields.

## Features

- **Cumulative three-way matching:** Compare PO, distinct receipt documents, and invoice lines by SKU; retain ordered, received, invoiced, backordered, and still-invoiceable quantities across partial bills.
- **Financial terms:** Check line discounts, tax codes and rates, invoice tax, freight, document discounts, totals, and currency conversion.
- **Currency precision:** Configure conversion rates and minor-unit precision for currencies such as JPY and KWD.
- **Rule-driven approvals:** Select approval policies by amount, variance, supplier, or cost center, with role, assignment, named delegates, approval count, and SLA; simulate proposed rules against sample invoices before saving.
- **Exception queue:** List, approve, and reject discrepancies through the API.
- **Reviewer queue controls:** Search and filter exceptions, page through results, make atomic bulk decisions, and escalate overdue items to an admin queue.
- **Versioned rule controls:** Create validated rule drafts, activate them with a second admin, and inspect rule change history; every match retains its rule snapshot and digest.
- **Authenticated integrations:** Protect matching, CSV intake, and AP export routes with service bearer tokens.
- **Idempotency and duplicate detection:** Replay safe request retries, reject exact duplicate supplier invoices, and route likely amount/date/number/line-similar duplicates into the reviewer queue across configured supplier aliases.
- **AP export outbox:** Poll approved payables as structured JSON and acknowledge downstream delivery.
- **AP adapter contract:** Fetch POs and receipts and send payables through generic REST or local filesystem adapters.
- **Scheduled procurement sync:** Synchronize purchase orders and their receipts into the database using filesystem or generic REST adapters; reruns update the stored snapshot.
- **Invoice inbox intake:** Poll a mounted directory of PDF, EML, and text invoices, submit each capture for OCR-assisted review, and archive accepted/duplicate files while leaving transient failures ready for retry.
- **Accounting exports:** Create mapped QuickBooks Bills/VendorCredits or Xero AP invoices/credit notes with encrypted, refreshable OAuth tokens and provider-side duplicate checks.
- **Bank statement reconciliation:** Import CSV, OFX, or supported BAI2 activity with account-scoped transaction identity, statement balances, bank-specific transaction codes, and guided reviewer decisions.
- **Accounting master-data sync:** Refresh supplier, item, tax, and currency reference data from QuickBooks or Xero; review fuzzy mapping suggestions before applying mappings.
- **Credit note workflow:** Export approved supplier credits and apply them to linked, open invoices with balance checks, approver identity, and audit events.
- **OIDC reviewer login:** Add organization SSO with Authorization Code + PKCE, RS256 ID-token validation, company claim scoping, and explicit group-to-role mapping.
- **Accounting status resilience:** Back off failed status lookups with persisted retry schedules and visible attempt/error information.
- **Durable delivery workers:** Poll AP, notification, and credit-application outboxes, retry with configurable exponential backoff, dead-letter exhausted deliveries, and report worker health.
- **PDF/email capture:** Extract candidate invoice fields with confidence and require human verification before matching.
- **Capture review inbox:** Preview source documents, inspect field confidence and extraction notes, correct invoice fields, and verify with a distinct approver.
- **Vendor extraction profiles:** Configure supplier aliases, custom invoice labels, date formats, default currencies, and SKU aliases in YAML.
- **Procurement edge cases:** Support cumulative partial invoices, multiple receipts, revisioned POs, credit notes, and configured unit conversions.
- **CSV intake:** Submit line-oriented PO, receipt, and invoice CSVs through the same matching pipeline.
- **Reviewer roles:** Separate read-only reviewers, approvers, and admins; support distinct reviewers for multi-step approval.
- **Company isolation:** Bind reviewer and integration credentials to a company ID and scope persisted records and uniqueness rules to that company. Existing rows are assigned to `default` during migration.
- **Audit history:** Record integration and reviewer identities, approval votes, decisions, and AP acknowledgements.
- **Database migrations:** Evolve PostgreSQL and SQLite schemas with Alembic revisions.
- **Persistent storage:** Use PostgreSQL in Docker Compose or SQLite for local development.
- **Two interfaces:** Run one-off matches from the CLI or submit matches to the FastAPI service.
- **Continuous integration:** Run the matching and reviewer workflow suite on pushes and pull requests.

## How matching works

For each SKU, the engine checks that invoice quantities do not exceed received quantities or the PO quantity beyond the configured tolerance. Partial receipts and partial invoices are allowed. A receipt quantity below the PO quantity is not itself an exception.

The engine also compares net unit prices after discounts and currency conversion. It checks tax codes/rates, tax amounts when enough PO tax information exists, freight and document discounts against the PO, and reported invoice totals against line, tax, freight, and discount arithmetic. It does not guess missing tax rates. Monetary arithmetic uses configured minor-unit precision and `ROUND_HALF_UP`.

When a document contains the same SKU on multiple rows, quantities are combined and unit prices are compared using the weighted average price for those rows. The matcher returns a primary reason at the top level and includes all detected issues in `discrepancies`.

## Requirements

- Python 3.11 or newer for local use
- Docker and Docker Compose for the containerized PostgreSQL setup
- pypdf dependency for PDF text extraction (included in the standard install)

## Quick start: CLI

Clone the repository and install it in an isolated Python environment (replace `YOUR-ORG` with the GitHub account or organization hosting the repository):

```bash
git clone https://github.com/YOUR-ORG/automated_invoice_reconciliation.git
cd automated_invoice_reconciliation
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
```

Run the included example:

```bash
invoice-match match \
  --po examples/po.json \
  --receipt examples/receipt.json \
  --invoice examples/invoice.json
```

The example has 100 units on the PO and invoice, but only 95 received. The command prints a JSON `EXCEPTION` with reason `RECEIPT_QUANTITY_MISMATCH`, expected quantity 95, invoiced quantity 100, and variance 5. It exits with status `2` for an exception and `0` for a match. This makes the CLI suitable for scripts that branch on the result.

Use another rule file with `--rules`:

```bash
invoice-match match \
  --po examples/po.json \
  --receipt examples/receipt.json \
  --invoice examples/invoice.json \
  --rules config/rules.yaml
```

See available commands and options:

```bash
invoice-match --help
invoice-match match --help
invoice-match match-ap --help
invoice-match procurement-sync --help
invoice-match capture-inbox --help
invoice-match deliver --help
```

### Connect to an AP provider

The provider-neutral adapter contract exposes `fetch_purchase_order`, `fetch_receipts`, and `submit_invoice`. `match-ap` fetches source documents and matches a local invoice JSON file. `deliver` sends approved outbox payloads and records successes and failures; failed entries are retried on a bounded exponential schedule, and deliveries use the match ID as their idempotency key. Use `invoice-match worker` or the Compose `worker` service for continuous delivery.

The local filesystem adapter expects `purchase_orders/<PO_NUMBER>.json` and `receipts/<PO_NUMBER>.json` under its directory and writes payables to `invoices/<MATCH_ID>.json`:

```bash
cp -R examples/ap-adapter-data /tmp/ap-adapter-demo
invoice-match match-ap --adapter filesystem --directory /tmp/ap-adapter-demo \
  --po-number PO-10291 --invoice examples/invoice.json
invoice-match deliver --adapter filesystem --directory /tmp/ap-adapter-demo
```

The fixture intentionally has a short receipt, so the match command exits with status `2` and reports an exception. The delivery command operates on the persistent API outbox; run it after starting the API and approving an exception.

### Synchronize purchase orders and receipts

The filesystem adapter discovers JSON files in `purchase_orders/` and includes POs whose order or receipt file changed since the last successful sync. The generic HTTP adapter uses `GET /purchase-orders` for a list (a JSON list or `{"purchase_orders": [...]}`) and passes an ISO-8601 `updated_since` query parameter after the first successful run; its per-PO receipt route supplies the current receipt snapshot. Both must return documents that match the project's PO and receipt JSON schemas.

Run a sync manually or schedule it with cron/systemd/Docker:

```bash
invoice-match procurement-sync --adapter filesystem --directory ./ap-adapter-data
# Or, in the Compose service configured by .env:
docker compose exec -T api invoice-match procurement-sync
```

Each successful run upserts the latest PO and receipt snapshot and advances a per-adapter checkpoint. If one PO fails validation or its receipt fetch fails, other POs still synchronize and the checkpoint does not advance; the next run re-fetches all changes since the last fully successful run, so failed documents are retried. The CLI returns a nonzero exit code with per-PO errors. `POST /admin/procurement/sync` triggers the configured adapter from the API (admin bearer token required); integrations can read the saved snapshot from `GET /integrations/procurement/purchase-orders/{po_number}`. Schedule `procurement-sync` at the cadence appropriate for the provider; the command is intentionally a one-shot job rather than an in-process scheduler.

### Process a mounted invoice inbox

Place `.pdf`, `.eml`, or `.txt` invoices in the configured inbox directory. The intake command posts each file to the existing capture and extraction pipeline; invoices remain `REVIEW_REQUIRED` until a separate approver verifies the extracted fields. With Docker Compose, set `INVOICE_MATCH_CAPTURE_INBOX_DIRECTORY` in `.env` to the host folder and `INVOICE_MATCH_INTEGRATION_TOKEN` to a token configured in `INTEGRATION_TOKENS`:

```bash
invoice-match capture-inbox --directory ./invoice-inbox --token "$INVOICE_MATCH_INTEGRATION_TOKEN"
# With the Compose volume and environment configured:
docker compose exec -T api invoice-match capture-inbox
```

The command processes up to 100 files per run by default (`--limit` changes this). Accepted files and duplicate uploads move to `processed/`; permanent client-side rejections and unsupported/oversized files move to `rejected/`; timeouts and server errors stay in the inbox for the next run. Content-hash deduplication in the capture API makes retries safe. A mounted object-storage or mailbox-export folder can feed the same inbox; the repository does not currently connect to a mailbox or cloud-storage API directly.

The generic HTTP adapter uses this REST contract relative to `AP_ADAPTER_URL`:

| Method | Path | Contract |
| --- | --- | --- |
| `GET` | `/purchase-orders?updated_since=<ISO-8601>` | JSON array or `{ "purchase_orders": [...] }` for incremental procurement sync; query omitted on first run |
| `GET` | `/purchase-orders/{po_number}` | PO JSON object or `{ "purchase_order": ... }` |
| `GET` | `/purchase-orders/{po_number}/receipts` | Receipt JSON array or `{ "receipts": [...] }` |
| `POST` | `/invoices` | AP export JSON with `Authorization` and `Idempotency-Key` headers |

Set `AP_ADAPTER_URL` and `AP_ADAPTER_TOKEN`, then pass `--adapter http`. This is a generic contract; vendor-specific adapters should translate provider APIs to these methods.

## Run the API locally

For local use, the API stores data in SQLite. Configure reviewer and integration identities, then apply database migrations before starting the API:

```bash
export DATABASE_URL='sqlite:///./invoice_match.db'
export REVIEWER_TOKENS='{"finance-reviewer":{"token":"replace-with-a-random-reviewer-token-at-least-32-chars","roles":["reviewer"]},"finance-manager":{"token":"replace-with-a-different-approver-token-at-least-32-chars","roles":["reviewer","approver"]},"finance-admin":{"token":"replace-with-a-different-admin-token-at-least-32-chars","roles":["reviewer","approver","admin"]}}'
export INTEGRATION_TOKENS='{"ap-import":"replace-with-a-random-integration-token-at-least-32-chars"}'
alembic upgrade head
invoice-match serve
```

Reviewer routes fail closed with HTTP `503` when `REVIEWER_TOKENS` is absent or invalid. Each reviewer needs a unique bearer token (at least 32 characters) and roles from `reviewer`, `approver`, and `admin`. Integration routes similarly require `INTEGRATION_TOKENS`, a JSON map of service names to unique tokens at least 32 characters long. Keep real tokens in a secret manager or local environment file; never commit them.

The service listens on `http://127.0.0.1:8000`. Open [the interactive Swagger UI](http://127.0.0.1:8000/docs) or [the ReDoc API reference](http://127.0.0.1:8000/redoc).

To bind a different host or port:

```bash
invoice-match serve --host 0.0.0.0 --port 8080
```

### Submit a match

The API accepts the same three documents in a single request. The combined example is [examples/match-request.json](examples/match-request.json).

```bash
curl --request POST http://127.0.0.1:8000/matches \
  --header 'Content-Type: application/json' \
  --header 'Authorization: Bearer replace-with-a-random-integration-token-at-least-32-chars' \
  --header 'Idempotency-Key: erp-invoice-INV-2044-v1' \
  --data-binary @examples/match-request.json
```

The integration identity is recorded in the audit log; the client cannot supply an actor name. Idempotency keys are required (8–128 characters). Repeating the same key and request returns the original match with HTTP `200`; reusing the key with different content returns `409`. Call `POST /matches/duplicate-check` first to receive `CLEAR`, `REVIEW`, or `DUPLICATE` and up to five candidates without creating a record. Submission blocks exact duplicates with `409 DUPLICATE_SUPPLIER_INVOICE`; likely near-matches are saved into the exception queue with reason `DUPLICATE_INVOICE_RISK`, candidate evidence, and normal approval controls so finance can confirm a legitimate repeat or reject it. Similarity evidence can include normalized invoice number, amount, date, and line-item similarity. Rejected invoices are excluded from duplicate candidates.

Each match response includes `po_line_balances`, with ordered, cumulatively received, cumulatively invoiced, backordered, and still-invoiceable quantities by SKU. Earlier non-rejected invoice quantities are reserved against the PO, including invoices awaiting approval, so concurrent partial invoices cannot exceed the ordered or received quantity beyond the configured quantity tolerance. Numbered goods receipts are summed once per distinct receipt number across invoices. A repeated receipt number is treated as an updated snapshot. When receipt numbers are absent, the largest submitted receipt quantity is treated as a snapshot; provide stable receipt numbers to accurately add separate deliveries. Unreceived PO quantities remain backordered and do not block invoicing against quantities already received.

### Import CSV documents

`POST /imports/csv` accepts three CSV strings in JSON and uses the same integration bearer token and idempotency header. Each CSV has one document per request and one row per line item. Required columns are `number,vendor,sku,qty` for PO; `sku,qty` for receipt; and `number,sku,qty` for invoice. Unit `price` is optional, as it is in the JSON schema. Optional columns map to the input schema: `invoice_date`, `currency`, `cost_center`, `tax_rate`, `tax_code`, `tax_amount`, `discount_rate`, `freight_amount`, `discount_amount`, `total_amount`, `description`, and `unit`. Document-level values may appear on the first row or repeat consistently on every row. Invalid data returns HTTP `422`.

The JSON body has string fields `po_csv`, `receipt_csv`, and `invoice_csv`. Start with [examples/csv-import.json](examples/csv-import.json), or see the `CsvMatchRequest` schema in `/docs`.

### Capture and verify PDF/email invoices

Send raw PDF, RFC 822 `.eml`, or UTF-8 text bytes to `POST /documents/extract` with an integration token and `X-Filename`. Uploads are limited to 10 MiB. The service stores the source document, SHA-256, extracted candidates, per-field confidence, and notes. Identical uploads are rejected. Every capture remains `REVIEW_REQUIRED`, even when extraction confidence is high.

```bash
curl --request POST http://127.0.0.1:8000/documents/extract \
  --header 'Authorization: Bearer replace-with-a-random-integration-token-at-least-32-chars' \
  --header 'X-Filename: supplier-invoice.pdf' \
  --header 'Content-Type: application/pdf' \
  --data-binary @supplier-invoice.pdf
```

Reviewers can open [http://127.0.0.1:8000/reviewer/captures](http://127.0.0.1:8000/reviewer/captures) to search pending captures, preview the original file, inspect extracted field confidence and notes, edit invoice fields and line items, and submit verification. The same operations are available through `GET /documents`, `GET /documents/{document_id}`, `GET /documents/{document_id}/audit`, `GET /documents/{document_id}/source`, and `POST /documents/{document_id}/verify`. An approver verifies corrected fields; the person who uploaded the capture cannot verify it. Only after verification can an integration submit the related PO and receipts to `POST /documents/{document_id}/match`.

Verification supplies the corrected invoice schema. Matching then supplies the PO and receipt documents, plus an idempotency key:

```bash
curl --request POST http://127.0.0.1:8000/documents/DOCUMENT_ID/verify \
  --header 'Authorization: Bearer replace-with-a-random-approver-token-at-least-32-chars' \
  --header 'Content-Type: application/json' \
  --data '{"invoice":{"number":"INV-2044","vendor":"ABC Supplies","currency":"USD","items":[{"sku":"A100","qty":100,"price":10}]}}'

curl --request POST http://127.0.0.1:8000/documents/DOCUMENT_ID/match \
  --header 'Authorization: Bearer replace-with-a-random-integration-token-at-least-32-chars' \
  --header 'Idempotency-Key: captured-invoice-INV-2044-v1' \
  --header 'Content-Type: application/json' \
  --data '{"po":{"number":"PO-10291","vendor":"ABC Supplies","items":[{"sku":"A100","qty":100,"price":10}]},"receipt":{"receipts":[{"number":"GR-2044-A","items":[{"sku":"A100","qty":60}]},{"number":"GR-2044-B","items":[{"sku":"A100","qty":40}]}]}}'
```

PDF extraction reads text layers first. If a PDF has no usable text layer, the service attempts local OCR with Poppler (`pdftoppm`) and Tesseract when both are installed. Every captured invoice remains `REVIEW_REQUIRED`; OCR output is a candidate and must be checked by an approver before matching. If either executable is missing, OCR is disabled, a document exceeds the OCR page limit, or recognition fails, the capture is retained with an extraction note for manual entry. Email PDF attachments use the same OCR path.

#### Supplier-specific extraction profiles

Set `INVOICE_MATCH_VENDOR_PROFILES` to a YAML file. The default is `config/vendor_profiles.yaml` (empty profiles); copy [config/vendor_profiles.example.yaml](config/vendor_profiles.example.yaml) and tailor it to your suppliers. Profiles map supplier aliases to one canonical name, add supplier-specific field labels, specify a date format or default currency, and map supplier SKUs to internal SKU values. Matching also treats configured supplier aliases as the same vendor. Profile application is recorded in capture extraction notes.

```yaml
vendors:
  - name: ABC Supplies
    aliases: [ABC Supply Ltd.]
    labels:
      number: [Invoice Ref]
      invoice_date: [Billing date]
      total_amount: [Balance payable]
    date_format: "%d/%m/%Y"
    default_currency: USD
    sku_aliases:
      A-100: A100
```

Near-duplicate checks compare records for the same canonical vendor and currency. An exact normalized invoice number is blocked. A possible duplicate is flagged when totals are within 0.5% and either normalized invoice numbers are at least 92% similar (unless dates differ by more than seven days), invoice dates are within three days, or both line details are at least 85% similar and invoice numbers are at least 90% similar. The combined line and number signal helps avoid flagging routine repeat purchases with identical line items. The preflight and submission response includes up to five candidate match IDs, prior invoice number/date/amount, number and line similarity, and evidence. Use the preflight to surface a review choice before submitting; rejected matches are ignored.

The Docker image installs `poppler-utils` and `tesseract-ocr`. For non-Docker deployments, install those system packages separately. OCR uses English by default and is limited to 20 pages, rendered at 200 DPI. Configure it with:

| Variable | Default | Purpose |
| --- | --- | --- |
| `INVOICE_MATCH_OCR_ENABLED` | `true` | Set to `false` to disable OCR attempts. |
| `INVOICE_MATCH_OCR_ENGINE` | `tesseract` | Tesseract executable name or path. |
| `INVOICE_MATCH_PDF_RENDERER` | `pdftoppm` | Poppler PDF renderer executable name or path. |
| `INVOICE_MATCH_OCR_LANGUAGE` | `eng` | Tesseract language code. |
| `INVOICE_MATCH_OCR_MAX_PAGES` | `20` | Maximum scanned PDF pages processed (hard cap: 20). |

### Reviewer dashboard

Open [http://127.0.0.1:8000/reviewer](http://127.0.0.1:8000/reviewer) for the browser-based exception queue. Connect with a reviewer bearer token configured in `REVIEWER_TOKENS`. The dashboard searches and filters open exceptions, shows SLA and escalation state, displays the PO/receipt/invoice input and mismatch details, identifies the applied rule snapshot, and presents audit history. Approvers can record an optional note and approve or reject from the detail panel. The token is held in the browser tab's session storage and sent only in the Authorization header; it is cleared when the tab session ends or the API rejects it. API authorization still enforces reviewer roles, assignments, separation of duties, and approval policy.

Open [http://127.0.0.1:8000/reviewer/captures](http://127.0.0.1:8000/reviewer/captures) to access the capture review inbox. It uses the same tab-scoped bearer session, previews PDF and text/email sources, displays per-field extraction confidence and notes, and submits corrected invoice details to the existing verification endpoint.

The dashboard uses the same authenticated API routes documented below. `GET /matches/{match_id}/documents` returns the stored PO, receipt, and invoice inputs to reviewers for comparison. The dashboard route itself serves only the static UI; queue and document data remain protected by reviewer authentication.

### Review and decide an exception

Reviewer routes require an `Authorization: Bearer <token>` header. The example below uses the `finance-reviewer` token configured above. List open exceptions, oldest first:

```bash
curl http://127.0.0.1:8000/exceptions \
  --header 'Authorization: Bearer replace-with-a-long-random-secret'
```

Get all exceptions, including closed items:

```bash
curl 'http://127.0.0.1:8000/exceptions?status=ALL' \
  --header 'Authorization: Bearer replace-with-a-long-random-secret'
```

Approve or reject a pending exception using its `match_id`:

```bash
curl --request POST http://127.0.0.1:8000/exceptions/MATCH_ID/approve \
  --header 'Authorization: Bearer replace-with-a-long-random-secret' \
  --header 'Content-Type: application/json' \
  --data '{"comment":"Approved against supplier confirmation."}'
```

```bash
curl --request POST http://127.0.0.1:8000/exceptions/MATCH_ID/reject \
  --header 'Authorization: Bearer replace-with-a-long-random-secret' \
  --header 'Content-Type: application/json' \
  --data '{"comment":"Please request a corrected invoice."}'
```

Retrieve the decision history for a match:

```bash
curl http://127.0.0.1:8000/matches/MATCH_ID/audit \
  --header 'Authorization: Bearer replace-with-a-long-random-secret'
```

Approvers and admins may decide exceptions; a `reviewer` role is read-only. A policy requiring `admin` rejects approver decisions, and assigned items can only be decided by the named reviewer or an admin. Multi-step policies require distinct reviewers; partial approval leaves the item pending and open. Audit identity comes from the token, never the request body. Repeated votes return HTTP `409`; unknown matches return `404`; missing or invalid credentials return `401`.

The queue supports search and filters such as `q`, `vendor`, `po_number`, `invoice_number`, `reason`, `assigned_to`, `overdue_only`, and `escalated_only`, plus `limit` and `offset`. `q` searches supplier, PO number, and invoice number. Bulk operations accept up to 100 unique match IDs and are atomic: if one item cannot be decided, none of the batch is changed.

```bash
curl 'http://127.0.0.1:8000/exceptions?q=ABC&overdue_only=true&limit=50&offset=0' \
  --header 'Authorization: Bearer replace-with-a-long-random-secret'

curl --request POST http://127.0.0.1:8000/exceptions/bulk-approve \
  --header 'Authorization: Bearer replace-with-a-long-random-secret' \
  --header 'Content-Type: application/json' \
  --data '{"match_ids":["MATCH_ID_1","MATCH_ID_2"],"comment":"Reviewed as a batch."}'
```

Run `POST /exceptions/escalate-overdue` from a scheduler to flag open items past their SLA. Escalation is recorded in the match audit history, clears any named assignment, and changes the required decision role to the configured policy `escalation_role` (defaults to `admin`). The endpoint requires an approver or admin bearer token and returns the escalated match IDs. Add `escalation_role: approver` or `escalation_role: admin` to an approval policy in `config/rules.yaml` to control its escalation destination.

Exception creation queues a webhook notification immediately. A scheduled worker also queues one due-soon reminder inside the configured window, daily overdue reminders, and escalation notices. Run the worker every 15 minutes with cron, a Kubernetes CronJob, or an equivalent scheduler:

```bash
invoice-match notifications-run --window-hours 24 --limit 100
# With Docker Compose, run it against the service's configured database and secrets:
docker compose exec api invoice-match notifications-run --window-hours 24
```

Example host crontab (adjust paths and log handling for your deployment):

```cron
*/15 * * * * cd /srv/automated-invoice-reconciliation && docker compose exec -T api invoice-match notifications-run --window-hours 24 >> /var/log/invoice-match-notifications.log 2>&1
```

Set `NOTIFICATION_WEBHOOK_URL` to an HTTPS endpoint. Optional `NOTIFICATION_WEBHOOK_TOKEN` sends a bearer credential; `NOTIFICATION_WEBHOOK_SECRET` adds an HMAC-SHA256 signature in `X-Invoice-Match-Signature` over the exact JSON request body. Every delivery includes an `Idempotency-Key` header. Failures retry with exponential backoff up to eight attempts, then enter the `DEAD` state. Inspect `GET /notifications/outbox`; an admin can requeue a dead letter with `POST /notifications/outbox/{notification_id}/retry`. The receiver should deduplicate by idempotency key because webhook delivery is at-least-once.

### Manage rule versions

Admins can submit a YAML rule set as a draft. The API validates it with the same parser used for matching, computes a SHA-256 digest, and assigns a monotonically increasing version. A different admin must activate it; a creator cannot activate their own draft. The currently active version replaces the previous one for new matches. Existing matches retain the exact normalized rule snapshot and digest used to evaluate them, including when an exception is approved later.

```bash
curl --request POST http://127.0.0.1:8000/rules/versions \
  --header 'Authorization: Bearer replace-with-a-random-admin-token-at-least-32-chars' \
  --header 'Content-Type: application/json' \
  --data "$(python -c 'import json,pathlib; print(json.dumps({"content":pathlib.Path("config/rules.yaml").read_text()}))')"

# Activate using a different admin's token.
curl --request POST http://127.0.0.1:8000/rules/versions/RULE_VERSION_ID/activate \
  --header 'Authorization: Bearer another-random-admin-token-at-least-32-chars'

curl http://127.0.0.1:8000/rules/versions \
  --header 'Authorization: Bearer replace-with-a-random-admin-token-at-least-32-chars'
curl http://127.0.0.1:8000/rules/versions/RULE_VERSION_ID/audit \
  --header 'Authorization: Bearer replace-with-a-random-admin-token-at-least-32-chars'
```

Rule version endpoints require an `admin` role. Rule drafts are immutable; submit a new version for each proposed change. Use `POST /admin/approval-policies/simulate` to try proposed YAML against sample PO/receipt/invoice sets and a reviewer-role directory before saving a draft. Each approval policy can include `assigned_to` and `delegates: [reviewer-name]`; the simulator reports role eligibility, delegation candidates, thresholds, SLA and escalation roles, self-approval exclusions, and whether enough distinct approvers remain. A configured delegate can decide for the assigned reviewer, but only one member of that assignment/delegate group may vote on a given exception. The match submitter also cannot approve or reject that match, and the person who captured an invoice cannot verify that capture.

### Deliver approved payables to an AP system

Poll pending entries, persist each payload to the accounting system, then acknowledge the match ID after the downstream system confirms delivery:

```bash
curl 'http://127.0.0.1:8000/integrations/ap/outbox?limit=100' \
  --header 'Authorization: Bearer replace-with-a-random-integration-token-at-least-32-chars'

curl --request POST http://127.0.0.1:8000/integrations/ap/outbox/MATCH_ID/ack \
  --header 'Authorization: Bearer replace-with-a-random-integration-token-at-least-32-chars'
```

Each payload contains invoice and PO identifiers, supplier, currency, cost center, lines, subtotal, tax, freight, discounts, total, and approval status. Delivery is at-least-once; consumers should deduplicate by `match_id` and acknowledge only after a successful AP write.

### AP delivery recovery and operations reporting

Open [http://127.0.0.1:8000/reviewer/operations](http://127.0.0.1:8000/reviewer/operations) to review match rate, vendor outcomes, exception reasons, approval turnaround, overdue work, and export backlog for a date range. The export table shows attempts, most recent failure, acknowledgement state, and external accounting reference. Pending entries older than one hour are marked stalled; failed entries show their last delivery error. The worker health endpoint reports its latest completed poll cycle.

An admin can retry pending or dead-lettered exports from this page. Set `AP_DELIVERY_ADAPTER` to the same adapter used by the worker (`filesystem`, `http`, `quickbooks`, or `xero`); retries use the match ID as an idempotency key and record request, success, and failure events in the match audit trail. Acknowledged exports can be reconciled by saving the external AP/ERP reference. Integration clients can also include `{"external_reference":"AP-BILL-123"}` in the acknowledgement request so the provider reference is stored as part of the initial delivery audit.

The report endpoint accepts optional UTC date filters, for example `GET /reviewer/reports/operations?start_date=2026-10-01&end_date=2026-10-31`. Ranges are limited to 366 days. Reviewer tokens can read reports and export state; admin tokens are required to retry deliveries or change a reconciled reference.

### Company accounting connections, status sync, and payment reconciliation

Accounting connections are configured per company by an admin. Generate a Fernet key with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`, set it as `ACCOUNTING_CONNECTIONS_ENCRYPTION_KEY` for both the API and worker, then save a provider configuration. The outer key encrypts the complete provider configuration in the database; provider OAuth token keys continue to encrypt the rotated provider tokens. Store both keys in your deployment secret manager and keep backups of the outer key, because losing it makes saved connection settings unreadable.

```bash
curl --request PUT http://127.0.0.1:8000/admin/accounting-connections/quickbooks \
  --header 'Authorization: Bearer <admin-token>' \
  --header 'Content-Type: application/json' \
  --data '{"configuration":{"client_id":"...","client_secret":"...","realm_id":"123456","refresh_token":"...","token_encryption_key":"<provider-fernet-key>","environment":"sandbox","vendor_map":{"ABC Supplies":"37"},"item_map":{"A100":"12"}},"enabled":true}'

curl http://127.0.0.1:8000/admin/accounting-connections \
  --header 'Authorization: Bearer <admin-token>'
```

The list response contains provider/account metadata and configured field names, never secret values. `DELETE /admin/accounting-connections/{quickbooks|xero}` disables a connection while preserving its encrypted configuration and audit history. A configured company connection takes precedence over `AP_DELIVERY_ADAPTER` when the worker or an admin retries an export. `/reviewer/ap-outbox/{match_id}/sync-status` (admin) checks an acknowledged invoice with an external reference against QuickBooks or Xero and records status changes in the match audit log. The current status and last check time appear in reviewer AP outbox responses. Status lookup is not available for filesystem or generic HTTP adapters.

Admins maintain connector mappings through `GET /admin/accounting-connections/{provider}/mappings` and `PUT /admin/accounting-connections/{provider}/mappings/{supplier|item|tax|currency}`. Each PUT replaces the selected category with a JSON object, for example `{"mappings":{"ABC Supplies":"vendor-37"}}`. The keys are normalized by the connector for matching. `DELETE /admin/accounting-connections/{provider}/mappings/{category}/{source_key}` removes one entry. Mapping changes are encrypted with the connection and audited. Currency mappings are optional; an unmapped currency is passed through unchanged unless a currency map has been configured, in which case the preflight flags missing entries.

Reviewer AP outbox rows include `mapping_issues`, and `GET /reviewer/ap-outbox/{match_id}/mapping-check` provides a focused check before an export retry. The API blocks manual retries when required supplier, item, or tax mappings are absent and records the block in the match audit trail. The operations page exposes the mapping editor to admins and shows missing mappings beside the affected export.

Admins can refresh the available supplier/item/tax/currency references with `POST /admin/accounting-connections/{provider}/sync-masters`, then inspect them at `GET /admin/accounting-connections/{provider}/master-data`. The operations page's **Mapping suggestions** queue shows candidate confidence and review state. Accepting a candidate applies its provider ID to the encrypted connection mapping and records an `ACCOUNTING_MAPPING_SUGGESTION_ACCEPTED` audit event; dismissing a candidate is also recorded and remains visible as dismissed. `POST /admin/accounting-connections/{provider}/mapping-suggestions/review` accepts `{ "category": "supplier", "source_label": "ABC Supplies", "suggested_source_id": "vendor-1", "decision": "ACCEPT" }` or `"DISMISS"`.

Admins can configure each provider's recurring master-data refresh from the operations page or with `PUT /admin/accounting-connections/{provider}/sync-schedule` using `enabled`, `interval_minutes`, and `stale_after_minutes` (each interval must be at least five minutes). The same schedule controls provider connection checks with `connection_check_enabled` and `connection_check_interval_minutes`. The existing `invoice-match worker` runs both jobs; health results, last and next check times, and auth/connection errors appear in sync status. Authentication failures include reconnect guidance; successful checks clear previous failures. `GET /admin/accounting-connections/sync-status` reports sync and health schedules, last start, last success, next run, last error, and a status of `CURRENT`, `STALE`, `FAILED`, `NEVER_SYNCED`, `OVERDUE`, or `DISABLED`. Scheduled sync failures retry in five minutes and remain visible until a successful refresh clears the error. Manual refreshes also update last-success and error state. A failed invoice-status lookup records the attempt and error, then schedules another attempt after 60 seconds, doubling to a 24-hour ceiling. HTTP 429 responses use the provider's `Retry-After` value when present, with a five-minute minimum when it is absent. Reviewer AP outbox rows expose `accounting_status_attempt_count`, `accounting_status_next_retry_at`, and `accounting_status_error`; worker polling skips rows until their retry time. An admin can trigger an immediate check with `POST /reviewer/ap-outbox/{match_id}/sync-status`.

`POST /admin/accounting-connections/{provider}/sync-preview` fetches and compares provider records without changing local data. The operations page renders the proposed additions, changes, and deactivations; **Apply sync** is a separate action. Applied sync history retains record-level before/after names and active states alongside category counts. Mapping saves and accepted suggestions require active provider IDs, and reject duplicate target IDs; the coverage report flags pre-existing unknown, inactive, and duplicate targets with a shortcut to the affected category editor. `GET /admin/accounting-connections/{provider}/sync-history` returns recent run status, trigger, actor, duration, item counts, and per-category added/changed/deactivated totals. The operations page also shows unmapped vendor/SKU/tax labels and close competing suggestions. Failed syncs and freshness-window breaches enter the same retryable webhook outbox as reviewer alerts and include an operations-page link. Set `INVOICE_MATCH_ADMIN_URL` to the externally reachable operations page base URL when webhook consumers need an absolute link (the default is `/reviewer/operations`).

Provider sync alerts appear in the operations page with delivery attempts and errors. Admins can acknowledge or snooze an alert; those decisions are recorded in provider event history, while delivery state remains visible. When a provider sync succeeds after a failure, a `MASTER_DATA_SYNC_RECOVERED` notice is queued and linked to the failed alert, which is automatically marked resolved. Unacknowledged alerts escalate through the configured webhook after their response window; an active snooze defers escalation until its displayed expiry. Use `GET /admin/alerts`, `POST /admin/alerts/{alert_id}/acknowledge`, and `POST /admin/alerts/{alert_id}/snooze` to manage provider alerts. Month-end records can be downloaded as CSV from the operations page or `GET /admin/accounting-connections/audit-export?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`; the export includes sync runs, approval events, mapping revisions, connection checks, and alert lifecycle/delivery events. The maximum export interval is 367 calendar days.

Audit export requests accept optional exact-match `provider`, `event_type`, and `actor` filters. Every generated CSV ends with an `EXPORT_MANIFEST` row that records its export ID, generator, selected date range and filters, row count, and SHA-256 checksum. The checksum covers the exact bytes through the regular CSV data rows; `data_bytes` gives the prefix length used for verification. The export is also persisted with its manifest and checksum for retrieval: use `GET /admin/accounting-connections/audit-exports` to list prior exports, `GET /admin/accounting-connections/audit-exports/{export_id}/manifest` to inspect the manifest, and `GET /admin/accounting-connections/audit-exports/{export_id}` to download the unchanged artifact. The initial response includes the checksum and manifest URL in response headers. Export creation itself records the requesting admin and selected range in the accounting event log.

The operations page also displays accounting trends over the selected report date range. `GET /admin/accounting-connections/trends?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&bucket=day` returns per-period sync counts and success rates, repeated provider errors, alert acknowledgement/resolution times, and mapping revision counts by category. Set `bucket=week` for Monday-based weekly grouping; use the optional `provider` filter to focus the report.

### Period close controls

Admins can preview an inclusive invoice-date range before closing it. `GET /admin/period-closes/preview?period_start=YYYY-MM-DD&period_end=YYYY-MM-DD` lists open exceptions, pending invoice and credit syncs, and failed or running provider master-data syncs. A close is rejected with HTTP `409` and the live blocker report until all items are resolved. Sign off with `POST /admin/period-closes` and a `period_start`, `period_end`, and required `signoff_note`; the saved close includes the report snapshot, signer, timestamp, and append-only close/reopen events. Active ranges cannot overlap.

Once locked, new invoice matches and credit applications dated in that period return HTTP `423`. To record an authorized adjustment, use `POST /admin/period-closes/{close_id}/reopen` with a reason in `note`; reopening is retained in the close history, and a cleared range can be signed off again. Use `GET /admin/period-closes` to list close records and `GET /admin/period-closes/{close_id}` to inspect the original sign-off snapshot and full history. Close ranges are limited to 367 inclusive days.

For a full close package, configure task templates and staged roles at `PUT /admin/period-close-configuration`. Create a package with `POST /admin/period-close-packages`, record each task and evidence reference at `PUT /admin/period-close-packages/{package_id}/tasks/{task_key}`, then collect ordered, distinct-person approvals with `POST /admin/period-close-packages/{package_id}/signoffs`. The final stage refreshes the period snapshot, checks exceptions, disputes, supplier statements, AP/credit syncs and provider sync status, then locks the date range. Inspect tasks, evidence, snapshot and append-only events at `GET /admin/period-close-packages/{package_id}`. Configure no tasks/stages to retain the lightweight single sign-off route.

### Supplier statements, invoice aging, and disputes

Import JSON statements at `POST /admin/supplier-statements/import`, or upload CSV bytes to `POST /admin/supplier-statements/import-csv` with `vendor`, `statement_date`, `currency`, and optional opening/closing balances as query parameters. CSV columns are `line_type` (`INVOICE`, `CREDIT`, `PAYMENT`), `amount`, and optional `transaction_date`, `invoice_number`, `reference`, `description`, and `currency`. Reconciliation compares vendor invoice/credit numbers and amounts to matched invoices and credit notes, checks statement payment lines against recorded remittances, and verifies the opening-to-closing balance movement. Missing invoices, unapplied credits, amount/currency mismatches, unrecorded payments, and statement balance differences remain visible on the batch detail route. Close package previews flag unreconciled statements.

`GET /reviewer/reports/invoice-aging?as_of=YYYY-MM-DD&net_days=30` returns open invoice balances grouped by vendor and aging bucket, including disputes. Due dates can be passed as `invoice.due_date`; otherwise aging uses `invoice_date` (or match creation date) plus `net_days`. Approvers can open a dispute at `POST /reviewer/invoices/{match_id}/dispute` and resolve it at `POST /reviewer/invoice-disputes/{dispute_id}/resolve`; the history is retained, and open disputes hold payment-run lines and block close sign-off.

### Payment run preparation

Create a draft at `POST /admin/payment-runs` with a `payment_date` and optional invoice match IDs. The run reports cash requirements per currency, available early-payment discounts, and invoice holds for approval, export, dispute, due-date, or balance issues. Invoice requests may include `due_date`, `early_payment_discount_rate`, and `early_payment_discount_due_date`. A different approver must approve the run at `POST /admin/payment-runs/{run_id}/approve`; before approval, balances, disputes, approvals, due dates, and export state are rechecked. Download the approved payment CSV from `GET /admin/payment-runs/{run_id}/export`. This creates a payment instruction file only: it does not submit payments or contact a bank.

### Provider adapter contract tests

The QuickBooks and Xero contract tests run offline with deterministic HTTP response fixtures in `tests/fixtures/providers/`. They exercise OAuth refresh and token rotation, one retry after an expired access token, preservation of provider idempotency keys across retries, and propagation of HTTP 429 status and `Retry-After`. No provider sandbox credentials are needed for the normal test suite. Run them with `pytest tests/test_provider_contracts.py`; the existing adapter suites also cover payload mapping and duplicate-safe exports.

For an opt-in live sandbox probe, use `invoice-match provider-contract quickbooks --company-id <company> --sandbox` with a QuickBooks connection configured for its sandbox realm. For Xero, pass `--sandbox --sandbox-tenant-id <demo-tenant>` (or set `XERO_SANDBOX_TENANT_ID`) and ensure it matches the configured Xero demo tenant. The command calls the provider organization/company endpoint, validates required response fields, and computes a structure-only schema fingerprint that contains no response values. Save an initial baseline with `--update-baseline`; subsequent runs compare against it and exit with a drift status if the response shape changes. Normal CI never runs this command and requires no live credentials.

Trend anomaly alerts are configured per provider with `PUT /admin/accounting-connections/{provider}/trend-alert-settings`. Choose a rolling `window_hours`, sync failure count, minimum-sampled average alert acknowledgement time, mapping revision count, and alert cooldown. The worker queues one webhook per anomaly type and cooldown window. Each notice includes the metric, threshold, window, and `trend_url` to the related provider/date range. Trend table rows include **Inspect** links to the underlying sync runs, alerts, or mapping revisions via `GET /admin/accounting-connections/trends/drilldown`.

To repeatably validate a saved audit artifact, call `POST /admin/accounting-connections/audit-exports/{export_id}/verify`. The response checks the stored CSV data-prefix checksum against both the saved manifest and persisted checksum record, checks the embedded manifest and metadata, and verifies row counts. Each verification records the admin, timestamp, and result; inspect prior checks at `GET /admin/accounting-connections/audit-exports/{export_id}/verifications`.

### Guarding high-risk provider syncs

Use `POST /admin/accounting-connections/{provider}/sync-preview` to inspect the record diff. Configure `max_deactivations` and `max_diff_records` on the provider's `PUT /admin/accounting-connections/{provider}/sync-schedule` schedule; exceeding either limit creates a 30-minute approval request. The admin who requested the preview cannot approve it. A second admin approves with `POST /admin/accounting-connections/{provider}/sync-approvals/{approval_id}/approve`, then an admin applies it using `POST /admin/accounting-connections/{provider}/sync-masters?approval_id={approval_id}`. Before applying, the service fetches the provider snapshot again and compares its fingerprint, including current local master data, with the approved preview. A changed snapshot invalidates that approval and requires a new preview.

The same schedule accepts `alert_escalation_enabled` and `alert_escalation_minutes` (default: enabled after 1,440 minutes). A snoozed alert is escalated only after its snooze expires. The alerts view includes resolved state, recovery/escalation links, escalation time, and the exact snooze expiration.

Mapping changes made from the editor or suggestion queue are revisioned. `GET /admin/accounting-connections/{provider}/mapping-history` lists before/after values and actors. `POST /admin/accounting-connections/{provider}/mapping-history/{change_id}/rollback` restores the previous value only if the current value still matches that revision; rollback itself creates an audited revision.

### Import bank statements

The integration endpoint accepts a statement ID, bank account ID, one of `csv`, `ofx`, or `bai2`, and the source file content as text. It also stores optional opening and closing balances and statement currency in a durable batch record. CSV expects a header plus a stable transaction ID (`transaction_id`, `fitid`, or `id`), a date, and either a signed `amount` or `debit`/`credit` columns. Common OFX `STMTTRN` fields and BAI2 group header (`02`), account identifier (`03`), and transaction detail (`16`) records are supported. BAI2 detail amounts use the bank's implied currency precision; detail codes 400–699 default to debits. Banks can customize transaction codes with an admin-managed account mapping. The BAI2 record layout is based on the [Goldman Sachs BAI File Guide](https://developer.gs.com/docs/services/transaction-banking/bai-file/).

```bash
curl --request POST http://127.0.0.1:8000/integrations/bank-statements/import \
  --header 'Authorization: Bearer <integration-token>' \
  --header 'Content-Type: application/json' \
  --data @- <<'JSON'
{"statement_id":"OPERATING-2026-10-12","account_id":"OPERATING-1","opening_balance":"12000.00","closing_balance":"11050.00","currency":"USD","format":"csv","content":"transaction_id,date,amount,vendor,reference,currency\nBANK-881,2026-10-12,-950.00,ABC Supplies,INV-10041,USD\n"}
JSON
```

Outgoing debit entries enter the bank review queue without automatic allocation. The reviewer page at `/reviewer/bank-reconciliation` ranks open invoices and existing payment advice and shows reference, supplier, amount, and date evidence. Approvers can confirm one invoice, split an amount across invoices, link matching payment advice, or reject suggestions; each decision is recorded in the payment audit history. Incoming credits are skipped because this queue represents money paid to suppliers. Company, bank account ID, and transaction ID form the transaction identity, so accounts may safely reuse transaction IDs. An exact statement replay is idempotent; reusing a statement ID with changed content or balances returns `409 BANK_STATEMENT_ID_REUSED`, while reusing a transaction ID in the same account with changed details returns `409 BANK_TRANSACTION_ID_REUSED`.

Admins configure bank-specific BAI2 codes by mapping each code to `DEBIT`, `CREDIT`, or `SKIP`:

```bash
curl --request PUT http://127.0.0.1:8000/admin/bank-accounts/OPERATING-1/bai2-codes \
  --header 'Authorization: Bearer <admin-token>' --header 'Content-Type: application/json' \
  --data '{"transaction_codes":{"495":"CREDIT","100":"DEBIT","890":"SKIP"}}'
```

Inspect persisted statement batches and balances at `GET /reviewer/bank-statements`. Browse queued transactions at `GET /reviewer/bank-transactions`; use `/reviewer/bank-transactions/{payment_id}/candidates` for ranked explanations and `/reviewer/bank-transactions/{payment_id}/decision` to record a reviewer decision.

### Credit note approvals and application

Credit notes require `document_type: "CREDIT_NOTE"` and `credit_note_for` containing the original invoice number (or match ID). Their input line amounts are positive; AP adapters reverse the sign when exporting. QuickBooks uses VendorCredit records and Xero uses authorized `ACCPAYCREDIT` credit notes. To apply a credit, the credit note must be approved and both credit and invoice must already be acknowledged by the accounting adapter. An approver can post `{"invoice_match_id":"<invoice-match-id>","amount":"25.00","note":"Approved supplier credit"}` to `POST /reviewer/credit-notes/{credit_match_id}/apply`. The API enforces the original document link, supplier, currency, credit balance, and invoice open balance, then writes a durable provider-sync job. Supply an `Idempotency-Key` header to safely replay the application request. The worker applies queued credits to Xero and QuickBooks with provider idempotency keys, retry backoff, and dead-letter states. Reviewers can inspect each attempt at `/reviewer/credit-notes/{credit_match_id}/applications`; admins can retry pending or dead-lettered jobs at `POST /admin/credit-applications/{sync_id}/retry`. Each application is audited against both documents and reduces the invoice balance used by payment reconciliation.

### Organization SSO (OIDC)

Register `OIDC_REDIRECT_URI` as the identity provider callback (`/auth/oidc/callback`). Configure the issuer discovery URL, client ID, optional client secret, and a random session-signing secret of at least 32 bytes. Reviewer roles are granted only through the JSON group map; unknown groups receive no access. Set `OIDC_COOKIE_SECURE=true` behind HTTPS in production.

```dotenv
OIDC_ISSUER=https://id.example.com
OIDC_CLIENT_ID=invoice-match
OIDC_CLIENT_SECRET=<client-secret>
OIDC_REDIRECT_URI=https://finance.example.com/auth/oidc/callback
OIDC_SESSION_SECRET=<random-secret-at-least-32-bytes>
OIDC_ROLE_CLAIM=groups
OIDC_ROLE_MAP={"finance-reviewers":["reviewer"],"finance-approvers":["reviewer","approver"],"finance-admins":["reviewer","approver","admin"]}
OIDC_COMPANY_CLAIM=company_id
OIDC_COOKIE_SECURE=true
```

The reviewer pages provide a **Sign in with SSO** link. Login uses Authorization Code + PKCE, validates issuer, audience, nonce, expiry, and the RS256 signature against the issuer JWKS, then issues a short-lived HTTP-only SameSite=Lax cookie. The session company claim scopes database reads and writes just like bearer-token company IDs. Set `OIDC_SESSION_TTL_SECONDS` to adjust the default one-hour session lifetime. Existing reviewer bearer tokens remain supported for API clients and local setups.

### Dead-letter review and replay

The operations page lists `PENDING`, `ACKNOWLEDGED`, and `DEAD` exports. Select **Dead letter** to focus failed exports that exhausted automatic retries. **Attempt history** shows retry requests, failures, acknowledgements, mapping blocks, and external-reference changes. Only an admin can replay a pending or dead-lettered export; replay keeps the match ID as the idempotency key and records a new event. A reviewer can inspect history but receives an authorization error if they try to replay. The reviewer API can filter directly with `GET /reviewer/ap-outbox?state=DEAD`, and event history is available at `GET /reviewer/ap-outbox/{match_id}/history`.

Payment systems can send remittances to `POST /integrations/payments/remittances`; the company integration token scopes the payment and external ID. Replays with the same external ID and the same vendor/currency/amount return the existing payment. The matcher allocates a uniquely identified invoice payment, supports a uniquely identifiable short payment, and matches a unique exact sum across a small set of invoices. Ambiguous or inconsistent remittances remain `NEEDS_REVIEW` for the reviewer queue at `GET /reviewer/payments`. A reviewer with the `approver` role can allocate a payment explicitly with `POST /reviewer/payments/{payment_id}/allocate`, supplying invoice match IDs and amounts. Allocations enforce vendor, currency, acknowledgement, remaining-balance, and payment-total boundaries and write payment and invoice audit events. Payment history is available at `/reviewer/payments/{payment_id}/events`.

Example remittance payload:

```json
{
  "external_id": "BANK-2026-00041",
  "vendor": "ABC Supplies",
  "currency": "USD",
  "amount": "950.00",
  "reference": "INV-10041",
  "allocations": [{"invoice_reference": "INV-10041", "amount": "950.00"}]
}
```

Use explicit `allocations` when the bank remittance advice identifies invoice references. References may be the supplier invoice number, match ID, or saved accounting-system reference. If an advice line does not resolve to exactly one outstanding invoice, the payment stays in the review queue rather than guessing.

### Configure company-scoped access

Give every reviewer and integration credential an explicit `company_id` when operating more than one company. For example:

```dotenv
REVIEWER_TOKENS={"acme-reviewer":{"token":"<32+-character-secret>","roles":["reviewer"],"company_id":"acme"},"northwind-admin":{"token":"<different-32+-character-secret>","roles":["reviewer","approver","admin"],"company_id":"northwind"}}
INTEGRATION_TOKENS={"acme-ap":{"token":"<different-32+-character-secret>","company_id":"acme"},"northwind-ap":{"token":"<another-32+-character-secret>","company_id":"northwind"}}
```

Each authenticated request is scoped to the company bound to its bearer token. The scope covers match, exception, audit, capture, procurement, rule, notification, AP outbox, and accounting credential records, including company-local uniqueness for invoice IDs and deduplication keys. Existing installations migrate their records into the `default` company; move them only after separately provisioning credentials for the intended company. The company identifier is an access boundary and should be administered like any other identity setting.

### Run durable background delivery

Run the worker as a separate process to poll AP, notification, and credit application outboxes. The Docker Compose configuration starts it alongside the API and database:

```bash
docker compose up --build
```

For local development, start the API in one terminal and the worker in another:

```bash
invoice-match worker --interval 30 --limit 100
```

Use `--once` for a single polling cycle. The worker processes every company ID found in `REVIEWER_TOKENS` and `INTEGRATION_TOKENS`. `GET /reviewer/health/workers` reports the last successful cycle and marks stale or degraded workers; reviewer authentication is required. `/health` checks database connectivity.

AP and notification retries default to eight attempts, starting at 30 seconds and doubling up to one hour. Set `AP_RETRY_MAX_ATTEMPTS`, `AP_RETRY_INITIAL_SECONDS`, and `AP_RETRY_MAX_SECONDS` or the corresponding `NOTIFICATION_RETRY_*` variables to tune those limits. Exhausted entries move to `DEAD`; an admin can inspect them and request a manual retry from the AP export dashboard. Preserve the match ID or notification dedupe key when retrying so destination adapters can avoid duplicates.

### Export approved invoices to QuickBooks Online

The `quickbooks` adapter creates QuickBooks Online **Bills** from approved invoice payloads. Start in sandbox. Complete Intuit OAuth consent with the QuickBooks Accounting scope and supply the initial refresh token, client credentials, company realm ID, and a Fernet encryption key. The adapter refreshes and rotates OAuth tokens automatically, storing them encrypted in `quickbooks_credentials`; keep the encryption key in the same secret manager as the client secret and never store it in the database or repository.

See Intuit's [OAuth 2.0 guide](https://developer.intuit.com/app/developer/qbo/docs/develop/authentication-and-authorization/oauth-2.0), [Bill API reference](https://developer.intuit.com/app/developer/qbo/docs/api/accounting/all-entities/bill), and [billing implementation guide](https://developer.intuit.com/app/developer/qbo/docs/develop/basic-implementations/basic-billing-implementation) for application setup and provider fields. The connector expects OAuth consent to have been completed before delivery; it stores and refreshes the resulting tokens but does not host the interactive connect/callback flow.

Generate a key with:

```bash
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Map supplier names and invoice SKUs in `.env` to existing QuickBooks Vendor and Product/Service IDs. Tax codes must also map when exported lines carry tax. Freight and document discounts require the corresponding QuickBooks expense account IDs. QuickBooks transactions reference existing vendor, item, tax-code, and account records; the adapter fails clearly when mappings are missing instead of guessing. Configure `QBO_AP_ACCOUNT_ID` when the company has multiple AP accounts.

```dotenv
QBO_ENVIRONMENT=sandbox
QBO_CLIENT_ID=...
QBO_CLIENT_SECRET=...
QBO_REALM_ID=...
QBO_REFRESH_TOKEN=...
QBO_TOKEN_ENCRYPTION_KEY=...
QBO_VENDOR_ID_MAP={"ABC Supplies":"37"}
QBO_ITEM_ID_MAP={"A100":"12"}
QBO_TAX_CODE_MAP={"STANDARD":"TAX"}
QBO_AP_ACCOUNT_ID=33
```

After applying migrations, deliver the normal AP outbox through QuickBooks:

```bash
alembic upgrade head
invoice-match deliver --adapter quickbooks --limit 100
```

The connector queries by supplier invoice number before creating a Bill and stores the invoice-match ID in the QuickBooks private note. A retry for the same match returns the existing Bill instead of creating a duplicate; a Bill with that invoice number belonging to another match is rejected. A stable QBO `requestid` is also sent. Approved credit notes are exported as VendorCredit records using the same mapping and idempotency checks. `match-ap` still needs an inbound-capable adapter for PO and receipt retrieval, and PO-line linking and account-specific tax behavior need explicit provider support before use. Test mappings and tax treatment in the QBO sandbox before enabling production delivery.

### Export approved invoices to Xero

Select `xero` as `AP_DELIVERY_ADAPTER`. Complete Xero OAuth authorization with `offline_access`, the Accounting API scope, and the initial tenant consent before starting delivery. Configure the client credentials, tenant ID, refresh token, and a Fernet key. The adapter rotates refresh tokens and stores them encrypted in `xero_credentials`; keep the encryption key in a secret manager. Xero refresh tokens rotate and are time-limited, so the worker must stay online to refresh before expiration. Xero's API supports `ACCPAY` invoices and `ACCPAYCREDIT` supplier credit notes, OAuth refresh, and `Idempotency-Key`; the adapter checks the document number/reference marker before creation and sends the stable match ID as the POST idempotency key. See the [Xero invoices API](https://developer.xero.com/documentation/api/accounting/invoices), [credit notes API](https://developer.xero.com/documentation/api/accounting/creditnotes/), [OAuth token guide](https://developer.xero.com/documentation/guides/oauth2/token-types/), and [idempotency guide](https://developer.xero.com/documentation/guides/idempotent-requests/idempotency/).

Map each supplier to an existing Xero ContactID and each SKU to an existing ItemCode. Tax codes map to Xero tax types; an optional account code can be configured for expense lines. The adapter does not host the interactive accounting-provider OAuth consent flow. Validate account, tax, rounding, and mapping behavior in a Xero test organisation before enabling production delivery.

```dotenv
AP_DELIVERY_ADAPTER=xero
XERO_CLIENT_ID=...
XERO_CLIENT_SECRET=...
XERO_TENANT_ID=...
XERO_REFRESH_TOKEN=...
XERO_TOKEN_ENCRYPTION_KEY=...
XERO_CONTACT_ID_MAP={"ABC Supplies":"<contact-id>"}
XERO_ITEM_CODE_MAP={"A100":"A100"}
XERO_TAX_TYPE_MAP={"STANDARD":"OUTPUT2"}
```

## API reference

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | API and database readiness check |
| `GET` | `/reviewer/health/workers` | Background worker liveness and recent cycle health (reviewer token required) |
| `GET` | `/reviewer` | Browser-based reviewer queue and decision dashboard |
| `GET` | `/reviewer/captures` | Browser-based capture review inbox |
| `GET` | `/reviewer/operations` | Operations reporting and AP export reconciliation dashboard |
| `GET` | `/reviewer/bank-reconciliation` | Guided bank transaction review and allocation decisions |
| `GET` | `/auth/oidc/login` | Start reviewer OIDC login with PKCE (when OIDC is configured) |
| `GET` | `/auth/oidc/me` | Return signed-in reviewer identity, roles, and company |
| `POST` | `/auth/oidc/logout` | Clear the reviewer OIDC browser session |
| `GET` | `/reviewer/ap-outbox?state=DEAD` | Filter dead-letter AP exports and surface mapping preflight warnings |
| `GET` | `/reviewer/ap-outbox/{match_id}/history` | Inspect AP retry and reconciliation history (reviewer token required) |
| `GET` | `/reviewer/ap-outbox/{match_id}/mapping-check` | Check provider mapping readiness before delivery (reviewer token required) |
| `POST` | `/admin/accounting-connections/{provider}/sync-masters` | Refresh provider references, with an approval ID required for risky diffs (admin token required) |
| `POST` | `/admin/accounting-connections/{provider}/sync-preview` | Preview and request second-admin approval for risky master-data diffs (admin token required) |
| `POST` | `/admin/accounting-connections/{provider}/sync-approvals/{approval_id}/approve` | Approve a risky diff as a different admin (admin token required) |
| `GET` | `/admin/accounting-connections/sync-status` | Review per-provider master-data freshness and sync failures (admin token required) |
| `PUT` | `/admin/accounting-connections/{provider}/sync-schedule` | Configure provider sync enablement and freshness intervals (admin token required) |
| `GET` | `/admin/accounting-connections/{provider}/master-data` | List synchronized accounting references (admin token required) |
| `GET` | `/admin/accounting-connections/{provider}/sync-history` | Inspect sync counts, duration, diff summary, and failures (admin token required) |
| `POST` | `/admin/accounting-connections/{provider}/test-connection` | Validate provider authentication and API access (admin token required) |
| `GET` | `/admin/alerts` | Inspect provider alert delivery history and admin status (admin token required) |
| `POST` | `/admin/alerts/{alert_id}/acknowledge` | Acknowledge a provider alert and add an audit event (admin token required) |
| `POST` | `/admin/alerts/{alert_id}/snooze` | Snooze a provider alert for up to 30 days (admin token required) |
| `GET` | `/admin/period-closes/preview?period_start=...&period_end=...` | Report unresolved period exceptions and pending syncs before close (admin token required) |
| `POST` | `/admin/period-closes` | Sign off and lock a clear date range with a retained report snapshot (admin token required) |
| `GET` | `/admin/period-closes` | List accounting period close sign-offs (admin token required) |
| `GET` | `/admin/period-closes/{close_id}` | Inspect close snapshot and sign-off/reopen event history (admin token required) |
| `POST` | `/admin/period-closes/{close_id}/reopen` | Reopen a locked range with an audited reason (admin token required) |
| `GET` / `PUT` | `/admin/period-close-configuration` | Configure required close tasks and staged approval roles (admin token required) |
| `POST` / `GET` | `/admin/period-close-packages` | Create close packages and list package snapshots (admin token required) |
| `GET` | `/admin/period-close-packages/{package_id}` | Inspect evidence, tasks, staged sign-offs, and close package events (admin token required) |
| `PUT` | `/admin/period-close-packages/{package_id}/tasks/{task_key}` | Complete a close task with supporting evidence references (admin token required) |
| `POST` | `/admin/period-close-packages/{package_id}/signoffs` | Record next distinct-person sign-off; final stage locks the period (approver token required) |
| `POST` | `/admin/supplier-statements/import` / `/import-csv` | Import JSON or CSV supplier statement lines and reconcile against AP records (admin token required) |
| `GET` | `/admin/supplier-statements` / `/{batch_id}` | List statement imports and inspect reconciliation results (admin token required) |
| `GET` | `/reviewer/reports/invoice-aging` | Summarize outstanding balances by vendor and aging bucket (reviewer token required) |
| `POST` | `/reviewer/invoices/{match_id}/dispute` | Open or reopen an invoice dispute with an audit history (approver token required) |
| `GET` | `/reviewer/invoice-disputes?status=OPEN` | List invoice disputes (reviewer token required) |
| `POST` | `/reviewer/invoice-disputes/{dispute_id}/resolve` | Resolve an invoice dispute with a reason (approver token required) |
| `POST` / `GET` | `/admin/payment-runs` | Prepare a due-invoice payment run and inspect holds/cash totals (admin token required) |
| `POST` | `/admin/payment-runs/{run_id}/approve` | Approve a payment run as a different approver (approver token required) |
| `GET` | `/admin/payment-runs/{run_id}/export` | Download approved payment instructions as CSV; does not initiate payment (admin token required) |
| `GET` | `/admin/alert-routes` | List company webhook routes by provider and severity (admin token required) |
| `POST` | `/admin/alert-routes` | Add a provider/severity webhook route (admin token required) |
| `PUT` / `DELETE` | `/admin/alert-routes/{route_id}` | Update or remove a webhook route (admin token required) |
| `GET` | `/admin/accounting-connections/audit-export?start_date=...&end_date=...` | Download date-bounded sync, mapping, connection, and alert records as CSV (admin token required) |
| `GET` | `/admin/accounting-connections/audit-exports` | List previously generated exports with generator, range, filters, and checksum (admin token required) |
| `GET` | `/admin/accounting-connections/audit-exports/{export_id}` | Retrieve a saved audit CSV artifact (admin token required) |
| `GET` | `/admin/accounting-connections/audit-exports/{export_id}/manifest` | Retrieve the saved export manifest (admin token required) |
| `POST` | `/admin/accounting-connections/audit-exports/{export_id}/verify` | Verify the stored CSV, embedded manifest, and checksum (admin token required) |
| `GET` | `/admin/accounting-connections/audit-exports/{export_id}/verifications` | Inspect export verification history (admin token required) |
| `GET` / `PUT` | `/admin/accounting-connections/audit-export-retention` | Read or set saved CSV retention in days (1–3650; admin token required) |
| `POST` | `/admin/accounting-connections/audit-exports/cleanup` | Run cleanup immediately and record each removed artifact (admin token required) |
| `GET` | `/admin/accounting-connections/audit-exports/cleanup-history` | Inspect cleanup actor, time, policy, bytes removed, and preserved checksum (admin token required) |
| `GET` | `/admin/accounting-connections/trends?start_date=...&end_date=...` | Summarize sync, alert response, recurring failure, and mapping activity trends (admin token required) |
| `PUT` | `/admin/accounting-connections/{provider}/trend-alert-settings` | Configure rolling provider anomaly thresholds (admin token required) |
| `GET` | `/admin/accounting-connections/trends/drilldown?...` | Inspect source records behind a trend row (admin token required) |
| `GET` | `/admin/accounting-connections/{provider}/mapping-suggestions` | Get advisory mapping candidates (admin token required) |
| `GET` | `/admin/accounting-connections/{provider}/mapping-coverage` | Report unmapped labels, ambiguous suggestions, and inactive references (admin token required) |
| `POST` | `/admin/accounting-connections/{provider}/mapping-suggestions/review` | Accept or dismiss a candidate and audit the reviewer decision (admin token required) |
| `POST` | `/admin/procurement/sync` | Synchronize POs and receipts from the configured provider (admin token required) |
| `GET` | `/admin/accounting-connections/{provider}/mappings` | Read company accounting mappings (admin token required) |
| `PUT` | `/admin/accounting-connections/{provider}/mappings/{category}` | Replace supplier, item, tax, or currency map (admin token required) |
| `DELETE` | `/admin/accounting-connections/{provider}/mappings/{category}/{source_key}` | Remove one accounting mapping (admin token required) |
| `GET` | `/admin/accounting-connections/{provider}/mapping-history` | Inspect mapping revisions (admin token required) |
| `POST` | `/admin/accounting-connections/{provider}/mapping-history/{change_id}/rollback` | Restore a mapping revision with a conflict guard (admin token required) |
| `GET` | `/integrations/procurement/purchase-orders/{po_number}` | Read a synchronized PO and receipt snapshot (integration token required) |
| `POST` | `/matches` | Match and persist documents (integration token and idempotency key required) |
| `POST` | `/matches/duplicate-check` | Preview exact and likely duplicate invoice candidates without saving (integration token required) |
| `POST` | `/imports/csv` | Parse CSV documents and submit a match (integration token and idempotency key required) |
| `POST` | `/documents/extract` | Capture a raw PDF, email, or text invoice for extraction |
| `GET` | `/documents?status=REVIEW_REQUIRED\|VERIFIED\|ALL` | List captured documents (reviewer token required) |
| `GET` | `/documents/{document_id}` | Retrieve captured fields and confidence (reviewer token required) |
| `GET` | `/documents/{document_id}/source` | Retrieve captured source bytes (reviewer token required) |
| `GET` | `/documents/{document_id}/audit` | Retrieve capture and verification history (reviewer token required) |
| `POST` | `/documents/{document_id}/verify` | Save human-verified invoice fields (approver/admin token required) |
| `POST` | `/documents/{document_id}/match` | Match a verified capture with PO and receipt documents |
| `GET` | `/matches/{match_id}` | Retrieve a stored match result (reviewer bearer token required) |
| `GET` | `/matches/{match_id}/documents` | Retrieve PO, receipt, and invoice inputs for reviewer comparison (reviewer bearer token required) |
| `GET` | `/matches/{match_id}/audit` | Retrieve audit events (reviewer bearer token required) |
| `GET` | `/exceptions?status=OPEN\|CLOSED\|ALL` | List exceptions; defaults to `OPEN` (reviewer bearer token required) |
| `POST` | `/exceptions/{match_id}/approve` | Record an approval vote (approver/admin token required) |
| `POST` | `/exceptions/{match_id}/reject` | Reject an exception (approver/admin token required) |
| `POST` | `/exceptions/bulk-approve` | Atomically approve up to 100 exception IDs (approver/admin token required) |
| `POST` | `/exceptions/bulk-reject` | Atomically reject up to 100 exception IDs (approver/admin token required) |
| `POST` | `/exceptions/escalate-overdue` | Escalate open items past their SLA (approver/admin token required) |
| `GET` | `/notifications/outbox?state=PENDING\|DELIVERED\|DEAD\|ALL` | Inspect webhook delivery state (reviewer token required) |
| `POST` | `/notifications/outbox/{notification_id}/retry` | Requeue a dead-lettered notification (admin token required) |

### Audit export retention and alert routing

Audit CSV files are retained for 365 days by default. Change the company setting with the admin UI or `PUT /admin/accounting-connections/audit-export-retention`, then let the worker clean expired files on its regular cycle or run `POST /admin/accounting-connections/audit-exports/cleanup` immediately. Cleanup removes only the CSV bytes. The export row, manifest, generator, date range, filters, checksum, and a cleanup history entry remain available. Downloads of cleaned files return `410 Gone`; verification records the artifact as unavailable while still checking the preserved metadata.

Webhook routes can be configured for `quickbooks`, `xero`, or `*` and severity `INFO`, `WARNING`, `CRITICAL`, or `ANY`. Matching chooses the most specific provider and severity combination. Failed syncs and escalations are critical; stale syncs and trend anomalies are warnings; other provider notifications are informational. Routes use HTTPS (localhost HTTP is accepted for local development). If no route matches, delivery uses `NOTIFICATION_WEBHOOK_URL`. Acknowledging an escalation notice records who acknowledged it on both the escalation and its original alert.
| `GET` | `/rules/versions` | List immutable rule versions (admin token required) |
| `POST` | `/admin/approval-policies/simulate` | Preview thresholds, reviewer roles, delegation, and separation-of-duties for sample invoices (admin token required) |
| `POST` | `/rules/versions` | Validate and create a draft rule version (admin token required) |
| `POST` | `/rules/versions/{version_id}/activate` | Activate a draft with a different admin identity |
| `GET` | `/rules/versions/{version_id}/audit` | Read the rule version change history (admin token required) |
| `GET` | `/integrations/ap/outbox` | Poll pending AP exports (integration token required) |
| `POST` | `/integrations/ap/outbox/{match_id}/ack` | Acknowledge delivery and optionally record an external reference (integration token required) |
| `GET` | `/reviewer/ap-outbox?state=PENDING\|ACKNOWLEDGED\|ALL` | Inspect AP delivery attempts and references (reviewer token required) |
| `POST` | `/reviewer/ap-outbox/{match_id}/retry` | Retry one pending export through `AP_DELIVERY_ADAPTER` (admin token required) |
| `POST` | `/reviewer/ap-outbox/{match_id}/reconcile` | Save an external reference for an acknowledged export (admin token required) |
| `GET` | `/reviewer/reports/operations` | Match, approval, exception, vendor, and export metrics (reviewer token required) |
| `POST` | `/integrations/bank-statements/import` | Import supported CSV, OFX, or BAI2 bank activity (integration token required) |
| `GET` | `/reviewer/bank-transactions` | List imported outgoing bank transactions (reviewer token required) |
| `GET` | `/reviewer/bank-transactions/{payment_id}/candidates` | List ranked invoice matches with evidence (reviewer token required) |
| `POST` | `/reviewer/bank-transactions/{payment_id}/decision` | Confirm, split, or reject suggested allocations (approver token required) |
| `GET` | `/reviewer/bank-statements` | List statement batches and opening/closing balances (reviewer token required) |
| `PUT` | `/admin/bank-accounts/{account_id}/bai2-codes` | Configure bank-specific BAI2 debit/credit/skip codes (admin token required) |
| `GET` | `/reviewer/credit-notes` | Inspect exported credit balances and application totals (reviewer token required) |
| `POST` | `/reviewer/credit-notes/{credit_match_id}/apply` | Apply approved credit to a linked open invoice (approver token required) |
| `POST` | `/admin/credit-applications/{sync_id}/retry` | Retry a failed provider credit allocation (admin token required) |

Interactive API documentation is available at `/docs` and `/redoc` while the service is running.

## Input format

Each line item requires an SKU and a positive quantity. PO and invoice line items also accept a unit `price`. The full sample documents are [PO](examples/po.json), [receipt](examples/receipt.json), and [invoice](examples/invoice.json).

```json
{
  "po": {
    "number": "PO-10291",
    "vendor": "ABC Supplies",
    "currency": "USD",
    "items": [{"sku": "A100", "qty": 100, "price": 10}]
  },
  "receipt": {
    "items": [{"sku": "A100", "qty": 95}]
  },
  "invoice": {
    "number": "INV-2044",
    "vendor": "ABC Supplies",
    "currency": "USD",
    "items": [{"sku": "A100", "qty": 100, "price": 10}]
  }
}
```

Document fields:

- `po.number` and `po.vendor` identify the PO and supplier.
- `po.items[]` contains `sku`, `qty`, and optionally `price` per unit.
- `receipt.items[]` contains received `sku` and `qty` values. A receipt number is optional.
- `invoice.items[]` contains invoiced `sku`, `qty`, and optionally `price` per unit.
- PO and invoice `currency` default to `USD` and use three-letter currency codes.
- Optional `po.tax_rate` is a fraction: `0.08` means 8%.
- Optional `invoice.tax_amount` is the tax amount stated on the invoice.
- `po.revision` identifies the current approved revision. Revisions above `1` require `change_reason`; the API rejects stale revisions.
- A receipt can use `number` and `items` or a `receipts` list containing multiple receipt documents.
- Invoice `document_type` may be `INVOICE` or `CREDIT_NOTE`. Credit notes require `credit_note_for`, use positive entered amounts/quantities, and export as negative AP values.
- Each line's `unit` defaults to `EA`; configured unit families convert quantities to a shared base before comparison.

Pydantic validates the input and rejects unknown fields. Decimal arithmetic is used for quantities and prices.

## Configure matching rules

The default rules are in [config/rules.yaml](config/rules.yaml):

```yaml
rules:
  quantity_variance:
    tolerance: 2%
  price_variance:
    tolerance: 1%
  tax_variance:
    tolerance: 0.5%
  amount_variance:
    tolerance: 0.5%
  quantity_units:
    EA: {family: count, to_base: 1}
    CASE: {family: count, to_base: 12}
    KG: {family: mass, to_base: 1}
    G: {family: mass, to_base: 0.001}
  currency:
    base_currency: USD
    minor_units:
      USD: 2
      JPY: 0
    rates_to_base:
      USD: 1
      EUR: 1.08
  approval:
    auto_approve_matches: false
    policies:
      - name: high-value-two-step
        min_invoice_total: 10000
        required_role: admin
        approvals_required: 2
        sla_hours: 24
      - name: default
        required_role: approver
        approvals_required: 1
        sla_hours: 72
```

Tolerance is relative to the expected value: `2%` accepts variance up to 2% of expected. A numeric ratio such as `0.02` is also accepted. Currency rates convert one unit of the named currency into units of the base currency; set the base currency rate to `1`. Both document currencies must have rates. `minor_units` controls rounding per currency (defaults to 2). Policies are checked in order and the first matching policy wins; selectors include invoice total, accumulated monetary variance, supplier, and cost center. Monetary selectors use the base currency. `sla_hours` sets an exception's due timestamp.

Quantity unit definitions map each unit to a family and multiplier into that family's base unit. For example, one `CASE` is twelve count units. Different or unconfigured unit families return `UOM_MISMATCH` instead of comparing unlike quantities. Configure families carefully; definitions are shared across the rules file.

Rates are static configuration values supplied by the operator. This application does not fetch exchange rates. Set `INVOICE_MATCH_RULES` to load another YAML file for the API or CLI default; the CLI `--rules` option overrides it.

## Run with Docker Compose

Set reviewer credentials, then start the API and PostgreSQL with a persistent database volume. The Compose startup command applies pending migrations before serving requests.

```bash
cp .env.example .env
# Set unique random reviewer and integration tokens in .env.
docker compose up --build
```

The API is available at `http://localhost:8000`; PostgreSQL is exposed on port `5432`. OpenAPI docs are at `http://localhost:8000/docs`. Stop the services with `Ctrl+C`, or run `docker compose down`. The database volume is retained; remove it with `docker compose down --volumes` if you intentionally want to delete local data.

The Compose file uses development credentials. Change credentials and manage them as deployment secrets before using this setup in a shared or production environment.

## Configuration and storage

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./invoice_match.db` | SQLAlchemy database URL |
| `INVOICE_MATCH_RULES` | `config/rules.yaml` | YAML rules path |
| `INVOICE_MATCH_VENDOR_PROFILES` | `config/vendor_profiles.yaml` | Supplier aliases and extraction profile YAML path |
| `REVIEWER_TOKENS` | unset | JSON map of reviewer names to `{token, roles, company_id}`; `company_id` defaults to `default` |
| `INTEGRATION_TOKENS` | unset | JSON map of integration names to unique bearer tokens or `{token, company_id}` objects |
| `AP_ADAPTER_URL` | unset | Base URL for the generic REST adapter |
| `AP_ADAPTER_TOKEN` | unset | Bearer token for the generic REST adapter |
| `AP_ADAPTER_DIRECTORY` | `./ap-adapter-data` | Filesystem adapter input and export directory |
| `AP_PROCUREMENT_ADAPTER` | `filesystem` | Adapter used by scheduled/API procurement sync: `filesystem` or `http` |
| `AP_DELIVERY_ADAPTER` | `filesystem` | Adapter used for operations-dashboard retries: `filesystem`, `http`, `quickbooks`, or `xero` |
| `INVOICE_MATCH_API_URL` | `http://127.0.0.1:8000` | Invoice Match API base URL used by inbox intake |
| `INVOICE_MATCH_INTEGRATION_TOKEN` | unset | Integration token used by `capture-inbox` |
| `INVOICE_MATCH_CAPTURE_INBOX_DIRECTORY` | `./invoice-inbox` | Host folder mounted as the container's invoice inbox |
| `NOTIFICATION_WEBHOOK_URL` | unset | HTTPS destination for scheduled reviewer notification delivery |
| `INVOICE_MATCH_ADMIN_URL` | `/reviewer/operations` | Operations page link included with master-data sync alerts |
| `NOTIFICATION_WEBHOOK_TOKEN` | unset | Optional bearer credential sent to the notification endpoint |
| `NOTIFICATION_WEBHOOK_SECRET` | unset | Optional HMAC-SHA256 signing secret for webhook requests |
| `QBO_CLIENT_ID` / `QBO_CLIENT_SECRET` | unset | Intuit OAuth application credentials |
| `ACCOUNTING_CONNECTIONS_ENCRYPTION_KEY` | unset | Fernet key required to encrypt company-level accounting connection configuration |
| `QBO_REALM_ID` / `QBO_REFRESH_TOKEN` | unset | QuickBooks company ID and initial OAuth refresh token |
| `QBO_TOKEN_ENCRYPTION_KEY` | unset | Fernet key used to encrypt rotated OAuth tokens at rest |
| `QBO_ENVIRONMENT` | `sandbox` | QuickBooks target environment: `sandbox` or `production` |
| `QBO_VENDOR_ID_MAP` | `{}` | JSON supplier-name to QuickBooks Vendor ID mapping |
| `QBO_ITEM_ID_MAP` | `{}` | JSON SKU to QuickBooks Item ID mapping |
| `QBO_TAX_CODE_MAP` | `{}` | JSON invoice tax-code to QuickBooks TaxCode ID mapping |
| `QBO_CURRENCY_MAP` | `{}` | Optional JSON invoice currency to QuickBooks currency code map |
| `QBO_AP_ACCOUNT_ID` | unset | Explicit accounts-payable account ID for companies with multiple AP accounts |
| `QBO_FREIGHT_ACCOUNT_ID` / `QBO_DISCOUNT_ACCOUNT_ID` | unset | Existing expense account IDs for invoices carrying those amounts |
| `QBO_TIMEOUT_SECONDS` / `QBO_MINOR_VERSION` | `20` / provider default | QuickBooks request timeout and optional API minor version |
| `AP_RETRY_MAX_ATTEMPTS` / `AP_RETRY_INITIAL_SECONDS` / `AP_RETRY_MAX_SECONDS` | `8` / `30` / `3600` | AP worker retry limit and bounded exponential backoff |
| `NOTIFICATION_RETRY_MAX_ATTEMPTS` / `NOTIFICATION_RETRY_INITIAL_SECONDS` / `NOTIFICATION_RETRY_MAX_SECONDS` | `8` / `30` / `3600` | Notification retry limit and bounded exponential backoff |
| `XERO_CLIENT_ID` / `XERO_CLIENT_SECRET` | unset | Xero OAuth application credentials |
| `XERO_TENANT_ID` / `XERO_REFRESH_TOKEN` | unset | Connected Xero organisation and initial refresh token |
| `XERO_TOKEN_ENCRYPTION_KEY` | unset | Fernet key used to encrypt Xero OAuth tokens at rest |
| `XERO_CONTACT_ID_MAP` / `XERO_ITEM_CODE_MAP` / `XERO_TAX_TYPE_MAP` | `{}` | JSON supplier, SKU, and tax mappings for Xero |
| `XERO_CURRENCY_MAP` | `{}` | Optional JSON invoice currency to Xero currency code map |
| `XERO_EXPENSE_ACCOUNT_CODE` | unset | Optional Xero expense account code for invoice lines |
| `DELIVERY_WORKER_NAME` | `invoice-match-worker` | Worker heartbeat identity |

Example PostgreSQL URL:

```bash
export DATABASE_URL='postgresql+psycopg://invoice_match:your-password@localhost:5432/invoice_match'
export REVIEWER_TOKENS='{"finance-manager":{"token":"replace-with-a-random-approver-token-at-least-32-chars","roles":["reviewer","approver"]}}'
export INTEGRATION_TOKENS='{"ap-import":"replace-with-a-random-integration-token-at-least-32-chars"}'
alembic upgrade head
invoice-match serve
```

Schema changes are managed with Alembic. Run `alembic upgrade head` before starting the API; Docker Compose applies pending migrations. Inspect state with `alembic current` and `alembic history`. If upgrading a database created by an earlier release using `create_all`, stop the API, run `alembic stamp 0001_initial` once, then run `alembic upgrade head`. Match inputs and results are in `matches`, review items in `exceptions`, events in `audit_events`, AP delivery state in `ap_outbox`, credit allocation delivery state in `credit_application_outbox`, statement metadata in `bank_statement_batches`, mapping review decisions in `mapping_suggestion_decisions`, mapping revisions in `accounting_mapping_changes`, provider sync schedules and run history in `master_data_sync_schedules` and `master_data_sync_runs`, provider connection checks in `accounting_connection_health`, notification delivery state in `notification_outbox`, encrypted QuickBooks and Xero OAuth tokens in their credential tables, and worker liveness in `worker_heartbeats`. Migration `0007_company_delivery_xero` adds per-company data boundaries and retry scheduling; pre-existing data is assigned to `default`.

## Project layout

```text
config/rules.yaml             Matching tolerances and currency rates
examples/                     Sample PO, receipt, and invoice JSON
src/invoice_match/api.py      Authenticated API, intake, review, and outbox routes
src/invoice_match/ap_export.py AP payload builder for approved matches
src/invoice_match/adapters/    Provider-neutral AP adapter and implementations
src/invoice_match/adapters/quickbooks.py QuickBooks Bill mapping, OAuth refresh, and idempotent export
src/invoice_match/notification_delivery.py Durable reviewer notification outbox and webhook worker
src/invoice_match/csv_import.py Provider-neutral CSV document parser
src/invoice_match/document_capture.py PDF/email extraction and confidence scoring
src/invoice_match/cli.py      Typer CLI
src/invoice_match/database.py SQLAlchemy models and database setup
src/invoice_match/matcher.py  Three-way matching rules
src/invoice_match/parsers.py  JSON document parsers
src/invoice_match/rules.py    YAML rule loading and validation
src/invoice_match/schemas.py  Pydantic request and response schemas
migrations/                   Alembic environment and schema revisions
tests/                        Matching and reviewer workflow tests
```

## Development

Install the package in editable mode and inspect the available commands:

```bash
python -m pip install -e '.[dev]'
pytest
invoice-match --help
```

The automated suite covers matching and financial calculations, cumulative partial invoices, PO revisions, units and credit notes, supplier statement reconciliation, staged period close packages, payment run approvals, invoice aging and dispute history, adapter retries and dead letters, offline QuickBooks/Xero contract fingerprints, company data isolation, PDF/email capture and verification, idempotent submissions, CSV validation, and audit history.

## Security and scope

Reviewer read, audit, queue, and worker-health routes require reviewer tokens; approve and reject routes additionally require the `approver` or `admin` role. Integration submission and AP outbox routes require tokens from `INTEGRATION_TOKENS`; `/health` is public. Store tokens in a secret manager in deployed environments and rotate them when access changes. The example PostgreSQL credentials in Docker Compose are for local development only.

Captured source documents are stored in the application database; apply access controls, encryption, backups, and retention policies appropriate for financial records. OCR depends on local Poppler and Tesseract binaries and remains subject to human review. Vendor profiles are operator-maintained extraction hints, not a general-purpose OCR model. The HTTP adapter defines a generic REST shape rather than a vendor-certified connector. The project does not initiate payments or fetch live exchange rates. Review tolerances, tax assumptions, unit families, and rates against your accounting policy before processing live invoices.

## Inspiration

The README structure follows the practical, task-oriented documentation style used by popular Python projects such as [FastAPI](https://github.com/fastapi/fastapi) and [Typer](https://github.com/fastapi/typer): install, run a working example, then explore the API and configuration.

## License

Distributed under the [MIT License](LICENSE).
