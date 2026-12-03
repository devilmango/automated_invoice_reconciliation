from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]
_TEST_DIRECTORY = tempfile.TemporaryDirectory(prefix="invoice-match-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TEST_DIRECTORY.name) / 'test.db'}"
os.environ["INVOICE_MATCH_RULES"] = str(ROOT / "config" / "rules.yaml")
os.environ["REVIEWER_TOKENS"] = json.dumps({
    "finance-reviewer": {
        "token": "test-reviewer-secret-token-for-unit-tests-0001",
        "roles": ["reviewer"],
    },
    "finance-manager": {
        "token": "test-reviewer-secret-token-for-unit-tests-0002",
        "roles": ["reviewer", "approver"],
    },
    "cfo": {
        "token": "test-reviewer-secret-token-for-unit-tests-0003",
        "roles": ["reviewer", "approver", "admin"],
    },
    "controller": {
        "token": "test-reviewer-secret-token-for-unit-tests-0004",
        "roles": ["reviewer", "approver", "admin"],
    },
})
os.environ["INTEGRATION_TOKENS"] = json.dumps({
    "ap-import": "test-integration-secret-token-for-unit-tests-0001",
})

from invoice_match.database import engine  # noqa: E402
from invoice_match.api import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def apply_database_migrations():
    config = Config(str(ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    yield
    _TEST_DIRECTORY.cleanup()


@pytest.fixture(autouse=True)
def clear_database(apply_database_migrations):
    with engine.begin() as connection:
        connection.exec_driver_sql("DELETE FROM payment_run_events")
        connection.exec_driver_sql("DELETE FROM payment_run_lines")
        connection.exec_driver_sql("DELETE FROM payment_runs")
        connection.exec_driver_sql("DELETE FROM invoice_dispute_events")
        connection.exec_driver_sql("DELETE FROM invoice_disputes")
        connection.exec_driver_sql("DELETE FROM supplier_statement_events")
        connection.exec_driver_sql("DELETE FROM supplier_statement_lines")
        connection.exec_driver_sql("DELETE FROM supplier_statement_batches")
        connection.exec_driver_sql("DELETE FROM accounting_period_close_package_events")
        connection.exec_driver_sql("DELETE FROM accounting_period_close_packages")
        connection.exec_driver_sql("DELETE FROM accounting_period_close_config")
        connection.exec_driver_sql("DELETE FROM accounting_period_close_events")
        connection.exec_driver_sql("DELETE FROM accounting_period_closes")
        connection.exec_driver_sql("DELETE FROM credit_application_outbox")
        connection.exec_driver_sql("DELETE FROM payment_reconciliation_events")
        connection.exec_driver_sql("DELETE FROM payment_allocations")
        connection.exec_driver_sql("DELETE FROM remittance_payments")
        connection.exec_driver_sql("DELETE FROM bank_statement_batches")
        connection.exec_driver_sql("DELETE FROM bank_account_configurations")
        connection.exec_driver_sql("DELETE FROM credit_note_applications")
        connection.exec_driver_sql("DELETE FROM mapping_suggestion_decisions")
        connection.exec_driver_sql("DELETE FROM master_data_sync_schedules")
        connection.exec_driver_sql("DELETE FROM master_data_sync_runs")
        connection.exec_driver_sql("DELETE FROM accounting_connection_health")
        connection.exec_driver_sql("DELETE FROM accounting_mapping_changes")
        connection.exec_driver_sql("DELETE FROM accounting_master_data")
        connection.exec_driver_sql("DELETE FROM accounting_connection_events")
        connection.exec_driver_sql("DELETE FROM accounting_connections")
        connection.exec_driver_sql("DELETE FROM document_capture_events")
        connection.exec_driver_sql("DELETE FROM notification_outbox")
        connection.exec_driver_sql("DELETE FROM accounting_audit_export_cleanups")
        connection.exec_driver_sql("DELETE FROM accounting_audit_export_verifications")
        connection.exec_driver_sql("DELETE FROM accounting_audit_exports")
        connection.exec_driver_sql("DELETE FROM accounting_audit_export_retention")
        connection.exec_driver_sql("DELETE FROM admin_alert_routes")
        connection.exec_driver_sql("DELETE FROM quickbooks_credentials")
        connection.exec_driver_sql("DELETE FROM xero_credentials")
        connection.exec_driver_sql("DELETE FROM worker_heartbeats")
        connection.exec_driver_sql("DELETE FROM rule_version_events")
        connection.exec_driver_sql("DELETE FROM rule_versions")
        connection.exec_driver_sql("DELETE FROM captured_documents")
        connection.exec_driver_sql("DELETE FROM procurement_records")
        connection.exec_driver_sql("DELETE FROM procurement_sync_state")
        connection.exec_driver_sql("DELETE FROM ap_outbox")
        connection.exec_driver_sql("DELETE FROM audit_events")
        connection.exec_driver_sql("DELETE FROM exceptions")
        connection.exec_driver_sql("DELETE FROM matches")


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def reviewer_headers():
    return {"Authorization": "Bearer test-reviewer-secret-token-for-unit-tests-0002"}


@pytest.fixture
def viewer_headers():
    return {"Authorization": "Bearer test-reviewer-secret-token-for-unit-tests-0001"}


@pytest.fixture
def admin_headers():
    return {"Authorization": "Bearer test-reviewer-secret-token-for-unit-tests-0003"}


@pytest.fixture
def integration_headers():
    return {"Authorization": "Bearer test-integration-secret-token-for-unit-tests-0001"}


@pytest.fixture
def second_admin_headers():
    return {"Authorization": "Bearer test-reviewer-secret-token-for-unit-tests-0004"}
