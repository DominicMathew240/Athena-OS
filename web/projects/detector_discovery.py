"""Versioned, planning-only detector discovery contract and industry suggestions."""
from __future__ import annotations

import json
from copy import deepcopy

SCHEMA_VERSION = "1.0"
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_ITEMS = 40
MAX_DEPTH = 8
MAX_STRING = 4000
STATUSES = {"available", "needs_configuration", "planned", "unsupported", "unknown"}
PACKS = {
    "building_operations": {"label": "Building operations", "suggestions": [{"asset": "switchgear", "evidence": "radiometric thermal or RGB review", "status": "planned"}]},
    "solar": {"label": "Solar", "suggestions": [{"asset": "PV module", "evidence": "RGB/thermal inspection with weather context", "status": "planned"}]},
    "agriculture": {"label": "Agriculture", "suggestions": [{"asset": "crop or irrigation equipment", "evidence": "field imagery and capture context", "status": "planned"}]},
    "manufacturing": {"label": "Manufacturing", "suggestions": [{"asset": "conveyor or product", "evidence": "human-reviewed visual inspection", "status": "planned"}]},
    "oil_and_gas": {"label": "Oil and gas", "suggestions": [{"asset": "pump or pipe", "evidence": "site-qualified inspection evidence", "status": "planned"}]},
    "custom": {"label": "Custom", "suggestions": []},
}
_TOP_KEYS = {"schema_version", "pack", "persona", "assets", "sources", "processing", "outputs", "review", "extensions"}
_SECRET_KEYS = {"password", "credential", "credentials", "token", "secret", "authorization", "api_key", "apikey"}


def _check_tree(value, depth=0):
    if depth > MAX_DEPTH:
        raise ValueError("Payload nesting is too deep.")
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or len(key) > 100 or key.lower() in _SECRET_KEYS:
                raise ValueError("Unknown or sensitive field in discovery payload.")
            _check_tree(child, depth + 1)
    elif isinstance(value, list):
        if len(value) > MAX_ITEMS:
            raise ValueError("Too many items in discovery payload.")
        for child in value:
            _check_tree(child, depth + 1)
    elif isinstance(value, str) and len(value) > MAX_STRING:
        raise ValueError("Text field is too long.")
    elif value is not None and not isinstance(value, (str, int, float, bool)):
        raise ValueError("Unsupported value in discovery payload.")


def validate_discovery_payload(payload, *, final=False):
    """Validate and copy an untrusted draft; draft mode deliberately accepts unknowns/blank fields."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be an object.")
    if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError("Payload exceeds the 64 KB limit.")
    _check_tree(payload)
    unknown = set(payload) - _TOP_KEYS
    if unknown:
        raise ValueError("Unknown top-level field.")
    result = deepcopy(payload)
    if result.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ValueError("Unsupported schema version.")
    result["schema_version"] = SCHEMA_VERSION
    pack = result.get("pack", {"id": "custom", "version": "1"})
    if not isinstance(pack, dict) or pack.get("id", "custom") not in PACKS or str(pack.get("version", "1")) != "1":
        raise ValueError("Unknown pack or pack version.")
    result["pack"] = {"id": pack.get("id", "custom"), "version": "1"}
    for key in ("assets", "sources", "processing", "outputs"):
        value = result.setdefault(key, [])
        if not isinstance(value, list):
            raise ValueError(f"{key} must be a list.")
    persona = result.setdefault("persona", {})
    if not isinstance(persona, dict) or set(persona) - {"role", "industry", "decision_goal", "kpi", "urgency", "reviewer"}:
        raise ValueError("Invalid persona fields.")
    for key in ("role", "industry", "decision_goal", "urgency", "reviewer"):
        persona.setdefault(key, "")
    if not isinstance(persona.get("kpi"), (dict, type(None))):
        raise ValueError("KPI must be an object or unknown.")
    for key in ("assets", "sources", "outputs"):
        for item in result[key]:
            if not isinstance(item, dict):
                raise ValueError(f"Each {key[:-1]} must be an object.")
            status = item.get("capability_status")
            if status is not None and status not in STATUSES:
                raise ValueError("Invalid capability status.")
    if final:
        if not persona["decision_goal"].strip() or not result["assets"]:
            raise ValueError("Finalization requires a decision goal and at least one asset.")
        asset_ids = {item.get("id") for item in result["assets"]}
        if None in asset_ids or len(asset_ids) != len(result["assets"]):
            raise ValueError("Assets need unique stable IDs.")
        for source in result["sources"]:
            if any(asset_id not in asset_ids for asset_id in source.get("asset_ids", [])):
                raise ValueError("Source references an unknown asset.")
        review = result.get("review")
        if not isinstance(review, dict) or review.get("confirmed_by_user") is not True:
            raise ValueError("The user must confirm the reviewed specification.")
    return result
