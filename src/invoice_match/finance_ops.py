from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import (
    APOutboxRecord,
    CreditNoteApplicationRecord,
    InvoiceDisputeRecord,
    MatchRecord,
    PaymentAllocationRecord,
    PaymentRunLineRecord,
    RemittancePaymentRecord,
    SupplierStatementBatchRecord,
    SupplierStatementLineRecord,
)

CENT = Decimal("0.01")


def normalized(value: str | None) -> str:
    return " ".join(str(value or "").casefold().split())


def invoice_document(match: MatchRecord) -> dict:
    return (match.input_data or {}).get("invoice", {})


def invoice_amount(session: Session, match: MatchRecord) -> Decimal:
    outbox = session.get(APOutboxRecord, match.id)
    if outbox:
        return abs(Decimal(str(outbox.payload.get("total_amount") or 0)))
    result = (match.result_data or {}).get("invoice_total")
    if result is not None:
        return abs(Decimal(str(result)))
    invoice = invoice_document(match)
    return abs(Decimal(str(invoice.get("total_amount") or 0)))


def applied_credit(session: Session, match_id: str) -> Decimal:
    value = session.scalar(select(func.sum(CreditNoteApplicationRecord.amount)).where(
        CreditNoteApplicationRecord.invoice_match_id == match_id))
    return Decimal(str(value or 0))


def allocated_payment(session: Session, match_id: str) -> Decimal:
    value = session.scalar(select(func.sum(PaymentAllocationRecord.amount)).where(
        PaymentAllocationRecord.match_id == match_id))
    return Decimal(str(value or 0))


def outstanding_amount(session: Session, match: MatchRecord) -> Decimal:
    return max(Decimal(0), invoice_amount(session, match) - allocated_payment(session, match.id)
               - applied_credit(session, match.id))


def reconcile_statement_batch(session: Session, batch: SupplierStatementBatchRecord) -> dict:
    matches = session.scalars(select(MatchRecord).where(MatchRecord.vendor_key == batch.vendor_key)).all()
    by_invoice: dict[str, list[MatchRecord]] = {}
    for match in matches:
        by_invoice.setdefault(normalized(match.invoice_number), []).append(match)
    lines = session.scalars(select(SupplierStatementLineRecord).where(
        SupplierStatementLineRecord.batch_id == batch.id).order_by(SupplierStatementLineRecord.line_number)).all()
    buckets = {"MATCHED": 0, "MISSING_INVOICE": 0, "AMOUNT_DIFFERENCE": 0,
               "UNAPPLIED_CREDIT": 0, "PAYMENT_NOT_RECORDED": 0, "CURRENCY_MISMATCH": 0}
    debit_credits_total = Decimal(0)
    line_detail = []
    for line in lines:
        line.details = {}
        line.matched_match_id = None
        local_amount = None
        candidates = by_invoice.get(normalized(line.invoice_number), []) if line.invoice_number else []
        expected_type = "INVOICE" if line.line_type == "INVOICE" else "CREDIT_NOTE"
        if line.line_type in {"INVOICE", "CREDIT"}:
            match = next((candidate for candidate in candidates
                          if invoice_document(candidate).get("document_type", "INVOICE") == expected_type), None)
            if match is None:
                line.reconciliation_status = "MISSING_INVOICE" if line.line_type == "INVOICE" else "UNAPPLIED_CREDIT"
                line.details = {"reason": "No matching Invoice Match document was found"}
            else:
                line.matched_match_id = match.id
                local_currency = str((session.get(APOutboxRecord, match.id).payload.get("currency")
                                      if session.get(APOutboxRecord, match.id) else batch.currency)).upper()
                if local_currency != line.currency.upper():
                    line.reconciliation_status = "CURRENCY_MISMATCH"
                    line.details = {"local_currency": local_currency, "statement_currency": line.currency}
                else:
                    local_amount = invoice_amount(session, match)
                    statement_amount = abs(Decimal(str(line.amount)))
                    difference = statement_amount - local_amount
                    if abs(difference) > CENT:
                        line.reconciliation_status = "AMOUNT_DIFFERENCE"
                        line.details = {"local_amount": str(local_amount), "statement_amount": str(statement_amount),
                                        "difference": str(difference)}
                    elif line.line_type == "CREDIT":
                        applied = session.scalar(select(func.sum(CreditNoteApplicationRecord.amount)).where(
                            CreditNoteApplicationRecord.credit_match_id == match.id))
                        unapplied = max(Decimal(0), local_amount - Decimal(str(applied or 0)))
                        line.reconciliation_status = "UNAPPLIED_CREDIT" if unapplied > CENT else "MATCHED"
                        line.details = {"credit_match_id": match.id, "applied_amount": str(applied or 0),
                                        "unapplied_amount": str(unapplied)}
                    else:
                        line.reconciliation_status = "MATCHED"
                        line.details = {"local_amount": str(local_amount)}
        else:
            payments = session.scalars(select(RemittancePaymentRecord).order_by(
                RemittancePaymentRecord.created_at)).all()
            payment = next((row for row in payments if
                normalized(row.vendor) == normalized(batch.vendor)
                and row.currency.upper() == line.currency.upper()
                and abs(Decimal(str(row.amount)) - abs(Decimal(str(line.amount)))) <= CENT
                and (not line.transaction_date or not row.payment_date
                     or row.payment_date.date() == line.transaction_date)
                and (not line.reference or not row.reference
                     or normalized(row.reference) == normalized(line.reference))), None)
            if payment is None:
                line.reconciliation_status = "PAYMENT_NOT_RECORDED"
                line.details = {"reason": "No recorded remittance payment matched this statement line"}
            else:
                line.reconciliation_status = "MATCHED"
                line.details = {"payment_id": payment.id, "external_id": payment.external_id,
                               "recorded_amount": str(payment.amount)}
        if line.line_type == "INVOICE":
            debit_credits_total += abs(Decimal(str(line.amount)))
        else:
            debit_credits_total -= abs(Decimal(str(line.amount)))
        buckets[line.reconciliation_status] = buckets.get(line.reconciliation_status, 0) + 1
        line_detail.append({"line_number": line.line_number, "invoice_number": line.invoice_number,
            "line_type": line.line_type, "amount": str(line.amount),
            "status": line.reconciliation_status, "matched_match_id": line.matched_match_id,
            "details": line.details})
    balance_difference = None
    if batch.closing_balance is not None and batch.opening_balance is not None:
        expected_closing = Decimal(str(batch.opening_balance)) + debit_credits_total
        balance_difference = Decimal(str(batch.closing_balance)) - expected_closing
    batch.summary = {
        "line_count": len(lines), "counts": buckets,
        "statement_activity_net": str(debit_credits_total),
        "expected_closing_balance": (str(Decimal(str(batch.opening_balance)) + debit_credits_total)
                                      if batch.opening_balance is not None else None),
        "reported_closing_balance": str(batch.closing_balance) if batch.closing_balance is not None else None,
        "balance_difference": str(balance_difference) if balance_difference is not None else None,
        "balance_status": "BALANCE_DIFFERENCE" if balance_difference is not None and abs(balance_difference) > CENT else "BALANCED",
        "lines": line_detail,
    }
    batch.status = "RECONCILED" if all(value == 0 for key, value in buckets.items() if key != "MATCHED") and batch.summary["balance_status"] == "BALANCED" else "REVIEW_REQUIRED"
    return batch.summary


def parse_statement_csv(content: str) -> dict:
    reader = csv.DictReader(io.StringIO(content))
    required = {"line_type", "amount"}
    if not reader.fieldnames or not required.issubset({name.strip().lower() for name in reader.fieldnames}):
        raise ValueError("CSV requires line_type and amount columns")
    normalized_headers = {name.strip().lower(): name for name in reader.fieldnames}
    lines = []
    for number, row in enumerate(reader, start=1):
        item = {key: (row.get(original) or "").strip() for key, original in normalized_headers.items()}
        lines.append({"line_type": item.get("line_type", "").upper(),
            "transaction_date": item.get("transaction_date") or None,
            "invoice_number": item.get("invoice_number") or None,
            "reference": item.get("reference") or None,
            "description": item.get("description") or None,
            "amount": item.get("amount"), "currency": item.get("currency") or None})
    return {"lines": lines}


def invoice_due_date(match: MatchRecord, net_days: int = 30) -> date:
    invoice = invoice_document(match)
    raw_due = invoice.get("due_date")
    if raw_due:
        try:
            return date.fromisoformat(str(raw_due)[:10])
        except ValueError:
            pass
    raw_invoice = invoice.get("invoice_date")
    try:
        base_date = date.fromisoformat(str(raw_invoice)[:10]) if raw_invoice else match.created_at.date()
    except ValueError:
        base_date = match.created_at.date()
    return base_date + timedelta(days=net_days)


def aging_summary(session: Session, as_of: date, net_days: int = 30) -> dict:
    matches = session.scalars(select(MatchRecord)).all()
    vendors: dict[tuple[str, str], dict] = {}
    for match in matches:
        invoice = invoice_document(match)
        if invoice.get("document_type", "INVOICE") != "INVOICE":
            continue
        balance = outstanding_amount(session, match)
        if balance <= CENT:
            continue
        outbox = session.get(APOutboxRecord, match.id)
        currency = str(outbox.payload.get("currency") if outbox else invoice.get("currency", "USD")).upper()
        due = invoice_due_date(match, net_days)
        age = (as_of - due).days
        bucket = "not_yet_due" if age < 0 else "0_30" if age <= 30 else "31_60" if age <= 60 else "61_90" if age <= 90 else "over_90"
        key = (match.vendor, currency)
        row = vendors.setdefault(key, {"vendor": match.vendor, "currency": currency,
            "invoice_count": 0, "open_balance": Decimal(0), "not_yet_due": Decimal(0),
            "0_30": Decimal(0), "31_60": Decimal(0), "61_90": Decimal(0), "over_90": Decimal(0),
            "overdue_invoice_count": 0, "open_disputes": 0})
        row["invoice_count"] += 1
        row["open_balance"] += balance
        row[bucket] += balance
        if age >= 0:
            row["overdue_invoice_count"] += 1
        dispute = session.scalar(select(InvoiceDisputeRecord).where(
            InvoiceDisputeRecord.match_id == match.id, InvoiceDisputeRecord.status == "OPEN"))
        if dispute:
            row["open_disputes"] += 1
    return {"as_of": as_of.isoformat(), "default_net_days": net_days,
        "vendors": [{key: str(value) if isinstance(value, Decimal) else value for key, value in row.items()}
                    for row in sorted(vendors.values(), key=lambda value: (-value["open_balance"], value["vendor"].casefold()))]}


def payment_run_totals(session: Session, run_id: str) -> dict:
    lines = session.scalars(select(PaymentRunLineRecord).where(PaymentRunLineRecord.run_id == run_id)).all()
    totals: dict[str, dict] = {}
    for line in lines:
        row = totals.setdefault(line.currency, {"currency": line.currency, "cash_required": Decimal(0),
            "discount_available": Decimal(0), "held_amount": Decimal(0), "eligible_count": 0, "held_count": 0})
        if line.hold_reason:
            row["held_amount"] += Decimal(str(line.outstanding_amount))
            row["held_count"] += 1
        else:
            row["cash_required"] += Decimal(str(line.proposed_amount))
            row["discount_available"] += Decimal(str(line.discount_amount))
            row["eligible_count"] += 1
    return {currency: {key: str(value) if isinstance(value, Decimal) else value for key, value in row.items()}
            for currency, row in totals.items()}
