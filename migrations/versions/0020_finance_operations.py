"""Add supplier statements, close packages, payment runs, and invoice disputes.

Revision ID: 0020_finance_operations
Revises: 0019_accounting_period_close
"""
from alembic import op
import sqlalchemy as sa

revision = "0020_finance_operations"
down_revision = "0019_accounting_period_close"
branch_labels = None
depends_on = None


def scoped(name, **kwargs):
    return sa.Column(name, sa.String(100), nullable=False, server_default="default", **kwargs)


def upgrade() -> None:
    op.create_table(
        "accounting_period_close_config",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("tasks", sa.JSON(), nullable=False), sa.Column("signoff_stages", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.String(255), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_accounting_period_close_config_company_id", "accounting_period_close_config", ["company_id"])
    op.create_table(
        "accounting_period_close_packages",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("period_start", sa.Date(), nullable=False), sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("tasks_snapshot", sa.JSON(), nullable=False),
        sa.Column("signoff_stages_snapshot", sa.JSON(), nullable=False), sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("signoffs", sa.JSON(), nullable=False), sa.Column("report_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_accounting_period_close_packages_company_id", "accounting_period_close_packages", ["company_id"])
    op.create_index("ix_accounting_period_close_packages_period_start", "accounting_period_close_packages", ["period_start"])
    op.create_index("ix_accounting_period_close_packages_period_end", "accounting_period_close_packages", ["period_end"])
    op.create_index("ix_accounting_period_close_packages_status", "accounting_period_close_packages", ["status"])
    op.create_index("uq_accounting_period_close_package", "accounting_period_close_packages",
                    ["company_id", "period_start", "period_end"], unique=True)
    op.create_table(
        "accounting_period_close_package_events",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("package_id", sa.String(36), sa.ForeignKey("accounting_period_close_packages.id"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False), sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "package_id", "event_type"):
        op.create_index(f"ix_accounting_period_close_package_events_{col}", "accounting_period_close_package_events", [col])

    op.create_table(
        "supplier_statement_batches",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("vendor", sa.String(255), nullable=False), sa.Column("vendor_key", sa.String(255), nullable=False),
        sa.Column("statement_date", sa.Date(), nullable=False), sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("opening_balance", sa.Numeric(18, 4), nullable=True), sa.Column("closing_balance", sa.Numeric(18, 4), nullable=True),
        sa.Column("source_filename", sa.String(255), nullable=True), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("imported_by", sa.String(255), nullable=False), sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "vendor_key", "statement_date", "status"):
        op.create_index(f"ix_supplier_statement_batches_{col}", "supplier_statement_batches", [col])
    op.create_index("ix_supplier_statement_company_vendor_date", "supplier_statement_batches", ["company_id", "vendor_key", "statement_date"])
    op.create_table(
        "supplier_statement_lines",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("supplier_statement_batches.id"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False), sa.Column("line_type", sa.String(16), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=True), sa.Column("invoice_number", sa.String(160), nullable=True),
        sa.Column("reference", sa.String(255), nullable=True), sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False), sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("reconciliation_status", sa.String(32), nullable=False),
        sa.Column("matched_match_id", sa.String(36), sa.ForeignKey("matches.id"), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    for col in ("company_id", "batch_id", "line_type", "invoice_number", "reconciliation_status", "matched_match_id"):
        op.create_index(f"ix_supplier_statement_lines_{col}", "supplier_statement_lines", [col])
    op.create_table(
        "supplier_statement_events",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("supplier_statement_batches.id"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False), sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "batch_id", "event_type"):
        op.create_index(f"ix_supplier_statement_events_{col}", "supplier_statement_events", [col])

    op.create_table(
        "invoice_disputes",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("match_id", sa.String(36), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("reason", sa.String(120), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False), sa.Column("opened_by", sa.String(255), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False), sa.Column("resolved_by", sa.String(255), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True), sa.Column("resolution", sa.String(2000), nullable=True),
    )
    for col in ("company_id", "match_id", "status"):
        op.create_index(f"ix_invoice_disputes_{col}", "invoice_disputes", [col])
    op.create_index("uq_invoice_dispute_per_match", "invoice_disputes", ["company_id", "match_id"], unique=True)
    op.create_table(
        "invoice_dispute_events",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("dispute_id", sa.String(36), sa.ForeignKey("invoice_disputes.id"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False), sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "dispute_id", "event_type"):
        op.create_index(f"ix_invoice_dispute_events_{col}", "invoice_dispute_events", [col])

    op.create_table(
        "payment_runs",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("payment_date", sa.Date(), nullable=False), sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False), sa.Column("approved_by", sa.String(255), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True), sa.Column("export_sha256", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "payment_date", "status"):
        op.create_index(f"ix_payment_runs_{col}", "payment_runs", [col])
    op.create_table(
        "payment_run_lines",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("payment_runs.id"), nullable=False),
        sa.Column("match_id", sa.String(36), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True), sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("outstanding_amount", sa.Numeric(18, 4), nullable=False), sa.Column("discount_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("proposed_amount", sa.Numeric(18, 4), nullable=False), sa.Column("hold_reason", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "run_id", "match_id"):
        op.create_index(f"ix_payment_run_lines_{col}", "payment_run_lines", [col])
    op.create_index("uq_payment_run_match", "payment_run_lines", ["company_id", "run_id", "match_id"], unique=True)
    op.create_table(
        "payment_run_events",
        sa.Column("id", sa.String(36), primary_key=True), scoped("company_id"),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("payment_runs.id"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False), sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("company_id", "run_id", "event_type"):
        op.create_index(f"ix_payment_run_events_{col}", "payment_run_events", [col])


def downgrade() -> None:
    for table, cols in [
        ("payment_run_events", ["event_type", "run_id", "company_id"]),
        ("payment_run_lines", ["match_id", "run_id", "company_id"]),
        ("payment_runs", ["status", "payment_date", "company_id"]),
        ("invoice_dispute_events", ["event_type", "dispute_id", "company_id"]),
        ("invoice_disputes", ["status", "match_id", "company_id"]),
        ("supplier_statement_events", ["event_type", "batch_id", "company_id"]),
        ("supplier_statement_lines", ["matched_match_id", "reconciliation_status", "invoice_number", "line_type", "batch_id", "company_id"]),
        ("supplier_statement_batches", ["status", "statement_date", "vendor_key", "company_id"]),
        ("accounting_period_close_package_events", ["event_type", "package_id", "company_id"]),
        ("accounting_period_close_packages", ["status", "period_end", "period_start", "company_id"]),
        ("accounting_period_close_config", ["company_id"]),
    ]:
        for col in cols:
            op.drop_index(f"ix_{table}_{col}", table_name=table)
    op.drop_index("uq_payment_run_match", table_name="payment_run_lines")
    op.drop_index("uq_invoice_dispute_per_match", table_name="invoice_disputes")
    op.drop_index("ix_supplier_statement_company_vendor_date", table_name="supplier_statement_batches")
    op.drop_index("uq_accounting_period_close_package", table_name="accounting_period_close_packages")
    for table in ("payment_run_events", "payment_run_lines", "payment_runs", "invoice_dispute_events", "invoice_disputes",
                  "supplier_statement_events", "supplier_statement_lines", "supplier_statement_batches",
                  "accounting_period_close_package_events", "accounting_period_close_packages", "accounting_period_close_config"):
        op.drop_table(table)
