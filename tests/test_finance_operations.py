from __future__ import annotations

import json
from pathlib import Path
from decimal import Decimal


def invoice_request(number: str, *, due_date="2026-11-01", discount_due="2026-11-15", quantity=2):
    request = json.loads((Path(__file__).parent.parent / "examples" / "match-request.json").read_text())
    request["po"]["number"] = f"PO-{number}"
    request["po"]["items"][0].update(qty=quantity, price=100)
    request["receipt"]["number"] = f"GR-{number}"
    request["receipt"]["items"][0]["qty"] = quantity
    request["invoice"].update(number=number, invoice_date="2026-10-01", due_date=due_date,
        early_payment_discount_rate="0.02", early_payment_discount_due_date=discount_due)
    request["invoice"]["items"][0].update(qty=quantity, price=100)
    return request


def submit(client, number, **options):
    return client.post("/matches", json=invoice_request(number, **options),
        headers={"Authorization": "Bearer test-integration-secret-token-for-unit-tests-0001",
                  "Idempotency-Key": f"finance-{number}"})


def acknowledge(client, match_id):
    return client.post(f"/integrations/ap/outbox/{match_id}/ack", json={"external_reference": f"bill-{match_id}"},
        headers={"Authorization": "Bearer test-integration-secret-token-for-unit-tests-0001"})


def test_supplier_statement_reconciles_invoices_credits_payments_and_balance(client, admin_headers,
                                                                              integration_headers):
    match = submit(client, "INV-STMT-1")
    assert match.status_code == 201
    payment = client.post("/integrations/payments/remittances", json={
        "external_id": "PAY-STMT-44", "vendor": "ABC Supplies", "currency": "USD",
        "amount": "3.00", "reference": "PAY-44", "payment_date": "2026-10-10T00:00:00Z",
    }, headers=integration_headers)
    assert payment.status_code == 201

    response = client.post("/admin/supplier-statements/import", headers=admin_headers, json={
        "vendor": "ABC Supplies", "statement_date": "2026-10-31", "currency": "USD",
        "opening_balance": "100", "closing_balance": "297", "source_filename": "october.csv",
        "lines": [
            {"line_type": "INVOICE", "invoice_number": "INV-STMT-1", "amount": "200"},
            {"line_type": "INVOICE", "invoice_number": "INV-NOT-IMPORTED", "amount": "5"},
            {"line_type": "CREDIT", "invoice_number": "CN-NOT-APPLIED", "amount": "10"},
            {"line_type": "PAYMENT", "reference": "PAY-44", "transaction_date": "2026-10-10", "amount": "3"},
        ],
    })
    assert response.status_code == 201, response.text
    result = response.json()
    statuses = [line["reconciliation_status"] for line in result["lines"]]
    assert statuses == ["MATCHED", "MISSING_INVOICE", "UNAPPLIED_CREDIT", "MATCHED"]
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["summary"]["balance_status"] == "BALANCE_DIFFERENCE"
    assert result["summary"]["balance_difference"] == "5.0000"
    assert result["summary"]["counts"]["PAYMENT_NOT_RECORDED"] == 0


def test_csv_supplier_statement_import_validates_and_reconciles(client, admin_headers):
    response = client.post("/admin/supplier-statements/import-csv?vendor=ABC%20Supplies&statement_date=2026-10-31&currency=USD",
        content="line_type,invoice_number,amount\nINVOICE,INV-MISSING,20.00\n",
        headers={**admin_headers, "Content-Type": "text/csv", "X-Filename": "statement.csv"})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["source_filename"] == "statement.csv"
    assert result["lines"][0]["reconciliation_status"] == "MISSING_INVOICE"


def test_close_package_requires_evidence_and_distinct_staged_signoffs(client, admin_headers,
                                                                       reviewer_headers, second_admin_headers):
    config = client.put("/admin/period-close-configuration", headers=admin_headers, json={
        "tasks": [{"key": "statement_review", "name": "Review supplier statements", "required": True}],
        "signoff_stages": [{"name": "Finance review", "role": "approver"},
                           {"name": "Controller sign-off", "role": "admin"}],
    })
    assert config.status_code == 200, config.text
    package_response = client.post("/admin/period-close-packages", headers=admin_headers, json={
        "period_start": "2026-10-01", "period_end": "2026-10-31",
    })
    assert package_response.status_code == 201, package_response.text
    package_id = package_response.json()["id"]

    incomplete = client.post(f"/admin/period-close-packages/{package_id}/signoffs", headers=reviewer_headers)
    assert incomplete.status_code == 409
    task = client.put(f"/admin/period-close-packages/{package_id}/tasks/statement_review",
        headers=admin_headers, json={"completed": True, "evidence": [
            {"label": "Statement reconciliation", "reference": "statement-batch:oct-2026", "notes": "Reviewed"}],
        "note": "All statement lines classified"})
    assert task.status_code == 200, task.text

    first = client.post(f"/admin/period-close-packages/{package_id}/signoffs", headers=reviewer_headers)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "OPEN"
    same_actor = client.post(f"/admin/period-close-packages/{package_id}/signoffs", headers=reviewer_headers)
    assert same_actor.status_code == 403
    final = client.post(f"/admin/period-close-packages/{package_id}/signoffs", headers=second_admin_headers)
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "CLOSED"
    assert len(final.json()["signoffs"]) == 2
    assert final.json()["report_snapshot"]["ready_to_close"] is True

    direct_close = client.post("/admin/period-closes", headers=admin_headers, json={
        "period_start": "2026-10-01", "period_end": "2026-10-31", "signoff_note": "bypass check",
    })
    assert direct_close.status_code == 409
    assert direct_close.json()["detail"]["code"] == "PERIOD_CLOSE_PACKAGE_REQUIRED"


def test_payment_run_ages_disputes_discount_and_exports_only_after_second_person_approval(
    client, admin_headers, reviewer_headers, integration_headers,
):
    first = submit(client, "INV-PAY-1")
    second = submit(client, "INV-PAY-2", quantity=3)
    assert first.status_code == second.status_code == 201
    first_id, second_id = first.json()["match_id"], second.json()["match_id"]
    assert acknowledge(client, first_id).status_code == 200
    assert acknowledge(client, second_id).status_code == 200

    dispute = client.post(f"/reviewer/invoices/{second_id}/dispute", headers=reviewer_headers,
        json={"reason": "DAMAGED_GOODS", "description": "Two units arrived damaged"})
    assert dispute.status_code == 201, dispute.text

    aging = client.get("/reviewer/reports/invoice-aging?as_of=2026-12-03", headers=reviewer_headers)
    assert aging.status_code == 200
    vendor = aging.json()["vendors"][0]
    assert Decimal(vendor["open_balance"]) == Decimal("500")
    assert Decimal(vendor["31_60"]) == Decimal("500")
    assert vendor["open_disputes"] == 1

    prepared = client.post("/admin/payment-runs", headers=admin_headers, json={"payment_date": "2026-11-10"})
    assert prepared.status_code == 201, prepared.text
    run = prepared.json()
    assert run["cash_requirements"]["USD"]["eligible_count"] == 1
    assert run["cash_requirements"]["USD"]["held_count"] == 1
    eligible = next(row for row in run["lines"] if row["hold_reason"] is None)
    held = next(row for row in run["lines"] if row["hold_reason"])
    assert eligible["discount_amount"] == "4.0000"
    assert eligible["proposed_amount"] == "196.0000"
    assert held["hold_reason"] == "OPEN_DISPUTE"

    self_approval = client.post(f"/admin/payment-runs/{run['id']}/approve", headers=admin_headers)
    assert self_approval.status_code == 403
    approved = client.post(f"/admin/payment-runs/{run['id']}/approve", headers=reviewer_headers)
    assert approved.status_code == 200, approved.text

    late_dispute = client.post(f"/reviewer/invoices/{first_id}/dispute", headers=admin_headers,
        json={"reason": "PRICE_QUERY", "description": "Supplier price is under review"})
    assert late_dispute.status_code == 201
    stale_export = client.get(f"/admin/payment-runs/{run['id']}/export", headers=admin_headers)
    assert stale_export.status_code == 409
    assert stale_export.json()["detail"]["code"] == "PAYMENT_RUN_REAPPROVAL_REQUIRED"
    resolution = client.post(f"/reviewer/invoice-disputes/{late_dispute.json()['id']}/resolve",
        headers=admin_headers, json={"resolution": "Pricing confirmed"})
    assert resolution.status_code == 200
    approved_again = client.post(f"/admin/payment-runs/{run['id']}/approve", headers=reviewer_headers)
    assert approved_again.status_code == 200
    exported = client.get(f"/admin/payment-runs/{run['id']}/export", headers=admin_headers)
    assert exported.status_code == 200
    assert exported.headers["X-Payment-Initiated"] == "false"
    assert b"INV-PAY-1" in exported.content
    assert b"INV-PAY-2" not in exported.content

    resolved = client.post(f"/reviewer/invoice-disputes/{dispute.json()['id']}/resolve",
        headers=reviewer_headers, json={"resolution": "Supplier issued replacement units"})
    assert resolved.status_code == 200
    history = client.get(f"/reviewer/invoices/{second_id}/dispute", headers=reviewer_headers)
    assert [row["event_type"] for row in history.json()["history"]] == ["DISPUTE_OPENED", "DISPUTE_RESOLVED"]
