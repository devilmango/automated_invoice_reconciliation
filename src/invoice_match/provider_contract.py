from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Any


PROVIDER_PROFILES = {
    "quickbooks": {
        "operation": "CompanyInfo",
        "required_paths": ["CompanyInfo.Id", "CompanyInfo.CompanyName", "CompanyInfo.Country"],
    },
    "xero": {
        "operation": "Organisation",
        "required_paths": ["Organisations.OrganisationID", "Organisations.Name", "Organisations.CountryCode"],
    },
}


def response_schema(value: Any) -> Any:
    """Describe JSON structure while excluding all provider data values."""
    if isinstance(value, dict):
        return {key: response_schema(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return {"array_of": response_schema(value[0]) if value else "empty"}
    if value is None:
        return "null"
    return type(value).__name__


def contract_fingerprint(provider: str, payload: dict, *, api_version: str | None = None) -> dict:
    profile = PROVIDER_PROFILES.get(provider)
    if profile is None:
        raise ValueError("Provider must be quickbooks or xero")
    missing = []
    for path in profile["required_paths"]:
        current: Any = payload
        for part in path.split("."):
            if isinstance(current, list):
                current = current[0] if current else None
            if not isinstance(current, dict) or part not in current:
                missing.append(path)
                break
            current = current[part]
    schema = response_schema(payload)
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"))
    digest = sha256(canonical.encode()).hexdigest()
    return {"provider": provider, "operation": profile["operation"],
            "api_version": api_version,
            "schema_sha256": digest, "contract_version": digest[:16],
            "schema": schema, "missing_required_paths": missing,
            "compatible": not missing}


def compare_contract_baseline(current: dict, baseline_path: Path) -> dict:
    if not baseline_path.exists():
        return {"baseline_status": "MISSING", "baseline_version": None, "drift": None}
    try:
        payload = json.loads(baseline_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read provider contract baseline: {exc}") from exc
    prior = payload.get(current["provider"], {}).get(current["operation"], {})
    if not prior:
        return {"baseline_status": "MISSING", "baseline_version": None, "drift": None}
    drift = prior.get("schema_sha256") != current["schema_sha256"]
    if prior.get("api_version") != current.get("api_version"):
        drift = True
    return {"baseline_status": "COMPARED", "baseline_version": prior.get("contract_version"),
            "baseline_api_version": prior.get("api_version"), "drift": drift}


def update_contract_baseline(current: dict, baseline_path: Path) -> None:
    if baseline_path.exists():
        try:
            payload = json.loads(baseline_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Cannot read provider contract baseline: {exc}") from exc
    else:
        payload = {}
    payload.setdefault(current["provider"], {})[current["operation"]] = {
        "schema_sha256": current["schema_sha256"], "contract_version": current["contract_version"],
        "api_version": current.get("api_version")}
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
