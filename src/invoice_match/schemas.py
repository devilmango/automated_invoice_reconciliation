from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LineItem(StrictModel):
    sku: str = Field(min_length=1)
    qty: Decimal = Field(gt=0)
    unit: str = Field(default="EA", min_length=1, max_length=24)
    price: Decimal | None = Field(default=None, ge=0)
    discount_rate: Decimal = Field(default=Decimal(0), ge=0, le=1)
    tax_code: str | None = None
    tax_rate: Decimal | None = Field(default=None, ge=0, le=1)
    tax_amount: Decimal | None = Field(default=None, ge=0)
    description: str | None = None


class PurchaseOrder(StrictModel):
    number: str = Field(min_length=1)
    revision: int = Field(default=1, ge=1)
    change_reason: str | None = None
    vendor: str = Field(min_length=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    items: list[LineItem] = Field(min_length=1)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=1)
    cost_center: str | None = None
    freight_amount: Decimal = Field(default=Decimal(0), ge=0)
    discount_amount: Decimal = Field(default=Decimal(0), ge=0)

    @model_validator(mode="after")
    def validate_revision(self):
        if self.revision > 1 and not self.change_reason:
            raise ValueError("change_reason is required for PO revisions after revision 1")
        return self


class ReceiptDocument(StrictModel):
    number: str | None = None
    items: list[LineItem] = Field(min_length=1)


class GoodsReceipt(StrictModel):
    number: str | None = None
    items: list[LineItem] = Field(default_factory=list)
    receipts: list[ReceiptDocument] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_receipt_lines(self):
        if not self.items and not self.receipts:
            raise ValueError("receipt requires items or one or more receipts")
        return self

    def all_items(self) -> list[LineItem]:
        return [*self.items, *(line for receipt in self.receipts for line in receipt.items)]


class SupplierInvoice(StrictModel):
    number: str | None = None
    vendor: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    early_payment_discount_rate: Decimal = Field(default=Decimal(0), ge=0, le=1)
    early_payment_discount_due_date: date | None = None
    document_type: Literal["INVOICE", "CREDIT_NOTE"] = "INVOICE"
    credit_note_for: str | None = None
    currency: str = Field(default="USD", min_length=3, max_length=3)
    items: list[LineItem] = Field(min_length=1)
    tax_amount: Decimal | None = Field(default=None, ge=0)
    freight_amount: Decimal = Field(default=Decimal(0), ge=0)
    discount_amount: Decimal = Field(default=Decimal(0), ge=0)
    total_amount: Decimal | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_credit_note(self):
        if self.document_type == "CREDIT_NOTE" and not self.credit_note_for:
            raise ValueError("credit_note_for is required for a credit note")
        return self


class MatchRequest(StrictModel):
    po: PurchaseOrder
    receipt: GoodsReceipt
    invoice: SupplierInvoice


class MatchStatus(StrEnum):
    MATCHED = "MATCHED"
    EXCEPTION = "EXCEPTION"


class Discrepancy(StrictModel):
    reason: str
    sku: str | None = None
    expected: Decimal | str | None = None
    invoiced: Decimal | str | None = None
    variance: Decimal | str | None = None
    message: str


class PurchaseOrderLineBalance(StrictModel):
    sku: str
    ordered_qty: Decimal
    received_qty: Decimal
    cumulatively_invoiced_qty: Decimal
    remaining_to_receive_qty: Decimal
    remaining_invoiceable_qty: Decimal


class MatchResult(StrictModel):
    match_id: str | None = None
    status: MatchStatus
    reason: str | None = None
    expected: Decimal | str | None = None
    invoiced: Decimal | str | None = None
    variance: Decimal | str | None = None
    po_number: str
    po_revision: int = 1
    invoice_number: str | None = None
    vendor: str
    base_currency: str
    invoice_total: Decimal = Decimal(0)
    discrepancies: list[Discrepancy] = Field(default_factory=list)
    duplicate_candidates: list[dict] = Field(default_factory=list)
    po_line_balances: list[PurchaseOrderLineBalance] = Field(default_factory=list)
    approval_status: Literal["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED"] = "PENDING"
    approval_policy: str = "default"
    required_role: str = "approver"
    escalation_role: str = "admin"
    approvals_required: int = 1
    approvals_received: int = 0
    assigned_to: str | None = None
    delegates: list[str] = Field(default_factory=list)
    due_at: datetime | None = None
    rule_version_id: str | None = None
    rule_digest: str | None = None


class ApprovalDecision(StrictModel):
    comment: str | None = None


class BulkApprovalDecision(ApprovalDecision):
    match_ids: list[str] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_match_ids(self):
        if len(set(self.match_ids)) != len(self.match_ids):
            raise ValueError("match_ids must be unique")
        return self


class RuleVersionCreate(StrictModel):
    content: str = Field(min_length=1, max_length=100_000)


class ApprovalPolicySimulationSample(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    documents: MatchRequest
    submitted_by: str = Field(min_length=1, max_length=255)
    reviewers: dict[str, list[Literal["reviewer", "approver", "admin"]]] = Field(default_factory=dict)


class ApprovalPolicySimulationRequest(StrictModel):
    content: str = Field(min_length=1, max_length=100_000)
    samples: list[ApprovalPolicySimulationSample] = Field(min_length=1, max_length=100)


class AccountingPeriodCloseRequest(StrictModel):
    period_start: date
    period_end: date
    signoff_note: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def valid_period(self):
        if self.period_end < self.period_start:
            raise ValueError("period_end must be on or after period_start")
        if (self.period_end - self.period_start).days > 366:
            raise ValueError("period close ranges cannot exceed 367 days")
        return self


class AccountingPeriodReopenRequest(StrictModel):
    note: str = Field(min_length=1, max_length=2000)


class PeriodCloseTaskTemplate(StrictModel):
    key: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=160)
    required: bool = True


class PeriodCloseSignoffStage(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    role: Literal["approver", "admin"]


class PeriodCloseConfigurationUpdate(StrictModel):
    tasks: list[PeriodCloseTaskTemplate] = Field(default_factory=list, max_length=50)
    signoff_stages: list[PeriodCloseSignoffStage] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def unique_keys(self):
        keys = [task.key for task in self.tasks]
        if len(keys) != len(set(keys)):
            raise ValueError("Close task keys must be unique")
        stage_names = [stage.name.casefold() for stage in self.signoff_stages]
        if len(stage_names) != len(set(stage_names)):
            raise ValueError("Close sign-off stage names must be unique")
        if (self.tasks or self.signoff_stages) and not self.signoff_stages:
            raise ValueError("At least one staged sign-off is required when close tasks are configured")
        return self


class PeriodClosePackageRequest(StrictModel):
    period_start: date
    period_end: date

    @model_validator(mode="after")
    def valid_range(self):
        if self.period_end < self.period_start or (self.period_end - self.period_start).days > 366:
            raise ValueError("Choose an ordered period no longer than 367 days")
        return self


class PeriodCloseTaskEvidence(StrictModel):
    completed: bool
    evidence: list[dict] = Field(default_factory=list, max_length=100)
    note: str | None = Field(default=None, max_length=2000)


class SupplierStatementLine(StrictModel):
    line_type: Literal["INVOICE", "CREDIT", "PAYMENT"]
    transaction_date: date | None = None
    invoice_number: str | None = Field(default=None, max_length=160)
    reference: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    amount: Decimal = Field(max_digits=18, decimal_places=4)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class SupplierStatementImportRequest(StrictModel):
    vendor: str = Field(min_length=1, max_length=255)
    statement_date: date
    currency: str = Field(default="USD", min_length=3, max_length=3)
    opening_balance: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    closing_balance: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    source_filename: str | None = Field(default=None, max_length=255)
    lines: list[SupplierStatementLine] = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def normalize_fields(self):
        self.currency = self.currency.upper()
        for line in self.lines:
            if line.currency:
                line.currency = line.currency.upper()
            elif not line.currency:
                line.currency = self.currency
            if line.currency != self.currency:
                raise ValueError("Statement lines must use the statement currency")
        return self


class InvoiceDisputeCreate(StrictModel):
    reason: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=2000)


class InvoiceDisputeResolve(StrictModel):
    resolution: str = Field(min_length=1, max_length=2000)


class PaymentRunCreate(StrictModel):
    payment_date: date
    invoice_match_ids: list[str] | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def unique_invoice_ids(self):
        if self.invoice_match_ids is not None and len(set(self.invoice_match_ids)) != len(self.invoice_match_ids):
            raise ValueError("Invoice match IDs must be unique")
        return self


class RuleVersionResult(StrictModel):
    id: str
    version: int
    digest: str
    status: Literal["DRAFT", "ACTIVE", "RETIRED"]
    created_by: str
    created_at: str
    activated_by: str | None = None
    activated_at: str | None = None
    snapshot: dict


class RuleVersionAuditEntry(StrictModel):
    id: int
    rule_version_id: str
    event_type: str
    actor: str
    details: dict
    created_at: str


class NotificationOutboxItem(StrictModel):
    id: str
    match_id: str | None
    provider: str | None = None
    dedupe_key: str
    event_type: str
    channel: str
    state: Literal["PENDING", "DELIVERED", "DEAD"]
    attempt_count: int
    next_attempt_at: datetime | None
    last_error: str | None
    provider_reference: str | None
    payload: dict
    created_at: datetime
    delivered_at: datetime | None
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None
    snoozed_until: datetime | None = None
    snoozed_by: str | None = None


class AlertSnoozeRequest(StrictModel):
    snoozed_until: datetime

    @model_validator(mode="after")
    def validate_snooze_window(self):
        now = datetime.now(timezone.utc)
        value = self.snoozed_until
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        if value <= now or value > now + timedelta(days=30):
            raise ValueError("snoozed_until must be in the future and no more than 30 days away")
        return self


class AuditExportRetentionUpdate(StrictModel):
    retention_days: int = Field(ge=1, le=3650)


class AdminAlertRouteUpsert(StrictModel):
    provider: str = Field(default="*", min_length=1, max_length=24)
    severity: Literal["ANY", "INFO", "WARNING", "CRITICAL"] = "ANY"
    endpoint_url: str = Field(min_length=1, max_length=2048)
    enabled: bool = True


class ExceptionQueueItem(StrictModel):
    match_id: str
    status: MatchStatus
    approval_status: str
    po_number: str
    invoice_number: str | None
    vendor: str
    reason: str
    created_at: str
    approval_policy: str
    required_role: str
    approvals_received: int
    approvals_required: int
    assigned_to: str | None
    due_at: str | None
    escalated: bool = False
    escalated_to: str | None = None


class AuditEntry(StrictModel):
    id: int
    match_id: str
    event_type: str
    actor: str
    details: dict
    created_at: str


class CsvMatchRequest(StrictModel):
    po_csv: str = Field(min_length=1)
    receipt_csv: str = Field(min_length=1)
    invoice_csv: str = Field(min_length=1)


class APExportLine(StrictModel):
    sku: str
    description: str | None = None
    quantity: Decimal
    unit_price: Decimal
    discount_rate: Decimal
    tax_code: str | None = None
    tax_rate: Decimal | None = None
    line_net: Decimal
    line_tax: Decimal


class APExportPayload(StrictModel):
    match_id: str
    purchase_order_number: str
    purchase_order_revision: int = 1
    supplier_invoice_number: str
    document_type: Literal["INVOICE", "CREDIT_NOTE"] = "INVOICE"
    credit_note_for: str | None = None
    supplier: str
    currency: str
    cost_center: str | None
    subtotal: Decimal
    freight_amount: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    lines: list[APExportLine]
    approval_status: str


class APOutboxItem(StrictModel):
    match_id: str
    state: Literal["PENDING", "ACKNOWLEDGED", "DEAD"]
    created_at: str
    acknowledged_at: str | None = None
    payload: APExportPayload
    attempt_count: int = 0
    next_attempt_at: str | None = None
    last_error: str | None = None
    external_reference: str | None = None
    accounting_status: str = "UNKNOWN"
    accounting_status_detail: dict = Field(default_factory=dict)
    accounting_status_checked_at: str | None = None


class ReviewerAPOutboxItem(StrictModel):
    match_id: str
    state: Literal["PENDING", "ACKNOWLEDGED", "DEAD"]
    vendor: str
    invoice_number: str | None = None
    currency: str
    total_amount: Decimal
    created_at: str
    acknowledged_at: str | None = None
    attempt_count: int
    next_attempt_at: str | None = None
    last_error: str | None = None
    external_reference: str | None = None
    accounting_status: str = "UNKNOWN"
    accounting_status_detail: dict = Field(default_factory=dict)
    accounting_status_checked_at: str | None = None
    accounting_status_attempt_count: int = 0
    accounting_status_next_retry_at: str | None = None
    accounting_status_error: str | None = None
    mapping_issues: list[dict] = Field(default_factory=list)


class APExportAcknowledgement(StrictModel):
    external_reference: str | None = Field(default=None, max_length=255)


class APReferenceReconciliation(StrictModel):
    external_reference: str = Field(min_length=1, max_length=255)
    note: str | None = Field(default=None, max_length=2000)


class VerifyCapturedInvoice(StrictModel):
    invoice: SupplierInvoice


class CapturedMatchRequest(StrictModel):
    po: PurchaseOrder
    receipt: GoodsReceipt


class CapturedDocumentResult(StrictModel):
    document_id: str
    filename: str
    content_type: str
    source_sha256: str
    status: Literal["REVIEW_REQUIRED", "VERIFIED"]
    extracted_fields: dict
    confidence: dict[str, float]
    extraction_notes: list[str]
    reviewed_invoice: SupplierInvoice | None = None
    created_by: str
    created_at: datetime
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class DocumentCaptureAuditEntry(StrictModel):
    id: int
    document_id: str
    event_type: str
    actor: str
    details: dict
    created_at: datetime


class AccountingConnectionUpsert(StrictModel):
    configuration: dict
    enabled: bool = True


class AccountingMappingUpdate(StrictModel):
    mappings: dict[str, str]

    @model_validator(mode="after")
    def validate_mapping_entries(self):
        if any(not key.strip() or not value.strip() for key, value in self.mappings.items()):
            raise ValueError("Mapping source keys and provider identifiers cannot be blank")
        return self


class MappingSuggestionDecision(StrictModel):
    category: Literal["supplier", "item", "tax"]
    source_label: str = Field(min_length=1, max_length=255)
    suggested_source_id: str = Field(min_length=1, max_length=160)
    decision: Literal["ACCEPT", "DISMISS"]


class MasterDataSyncScheduleUpdate(StrictModel):
    enabled: bool
    interval_minutes: int = Field(ge=5, le=525600)
    stale_after_minutes: int = Field(ge=5, le=525600)
    connection_check_enabled: bool = True
    connection_check_interval_minutes: int = Field(default=60, ge=5, le=525600)
    max_deactivations: int = Field(default=10, ge=0, le=1000000)
    max_diff_records: int = Field(default=100, ge=0, le=1000000)
    alert_escalation_enabled: bool = True
    alert_escalation_minutes: int = Field(default=1440, ge=5, le=525600)


class MasterDataTrendAlertSettingsUpdate(StrictModel):
    enabled: bool = False
    window_hours: int = Field(default=24, ge=1, le=720)
    sync_failure_threshold: int = Field(default=3, ge=1, le=100000)
    alert_response_threshold_minutes: int = Field(default=120, ge=1, le=525600)
    alert_response_min_samples: int = Field(default=3, ge=1, le=100000)
    mapping_change_threshold: int = Field(default=20, ge=1, le=100000)
    cooldown_minutes: int = Field(default=1440, ge=5, le=525600)


class PaymentAdviceAllocation(StrictModel):
    invoice_reference: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0)


class RemittancePaymentCreate(StrictModel):
    external_id: str = Field(min_length=1, max_length=160)
    vendor: str = Field(min_length=1, max_length=255)
    currency: str = Field(min_length=3, max_length=3)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    reference: str | None = Field(default=None, max_length=255)
    payment_date: datetime | None = None
    allocations: list[PaymentAdviceAllocation] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_payment_allocations(self):
        self.currency = self.currency.upper()
        if self.allocations and sum((allocation.amount for allocation in self.allocations), Decimal(0)) > self.amount:
            raise ValueError("Allocation total cannot exceed payment amount")
        references = [allocation.invoice_reference.casefold() for allocation in self.allocations or []]
        if len(references) != len(set(references)):
            raise ValueError("Each invoice reference may appear once in payment allocations")
        return self


class ManualPaymentAllocation(StrictModel):
    match_id: str = Field(min_length=1, max_length=36)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=4)


class ManualPaymentAllocationRequest(StrictModel):
    allocations: list[ManualPaymentAllocation] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_match_ids(self):
        if len({item.match_id for item in self.allocations}) != len(self.allocations):
            raise ValueError("Each invoice may appear once in an allocation request")
        return self


class BankStatementImport(StrictModel):
    statement_id: str = Field(min_length=1, max_length=160)
    account_id: str = Field(default="default", min_length=1, max_length=160)
    format: Literal["csv", "ofx", "bai2"]
    content: str = Field(min_length=1, max_length=5_000_000)
    opening_balance: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    closing_balance: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @model_validator(mode="after")
    def normalize_statement_fields(self):
        self.account_id = self.account_id.strip()
        if not self.account_id:
            raise ValueError("Bank account ID cannot be empty")
        if self.currency:
            self.currency = self.currency.upper()
        return self


class Bai2TransactionCodeUpdate(StrictModel):
    transaction_codes: dict[str, Literal["DEBIT", "CREDIT", "SKIP"]] = Field(max_length=500)

    @model_validator(mode="after")
    def validate_codes(self):
        normalized = {}
        for code, direction in self.transaction_codes.items():
            value = code.strip()
            if not value.isdigit() or len(value) > 3:
                raise ValueError("BAI2 transaction codes must be one to three digits")
            normalized[str(int(value))] = direction
        self.transaction_codes = normalized
        return self


class BankReconciliationDecision(StrictModel):
    action: Literal["confirm", "split", "reject", "link_payment"]
    allocations: list[ManualPaymentAllocation] = Field(default_factory=list, max_length=100)
    payment_match_id: str | None = Field(default=None, max_length=36)

    @model_validator(mode="after")
    def validate_decision(self):
        if self.action == "reject" and (self.allocations or self.payment_match_id):
            raise ValueError("Rejected decisions cannot include allocations")
        if self.action == "confirm" and (len(self.allocations) != 1 or self.payment_match_id):
            raise ValueError("Confirm requires exactly one invoice allocation")
        if self.action == "split" and len(self.allocations) < 2:
            raise ValueError("Split requires at least two invoice allocations")
        if self.action == "link_payment" and (not self.payment_match_id or self.allocations):
            raise ValueError("Link payment requires a payment_match_id and no invoice allocations")
        if self.action != "link_payment" and self.payment_match_id:
            raise ValueError("payment_match_id is only valid for a link_payment decision")
        if len({item.match_id for item in self.allocations}) != len(self.allocations):
            raise ValueError("Each invoice may appear once in an allocation request")
        return self


class CreditNoteApplication(StrictModel):
    invoice_match_id: str = Field(min_length=1, max_length=36)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    note: str | None = Field(default=None, max_length=1000)
