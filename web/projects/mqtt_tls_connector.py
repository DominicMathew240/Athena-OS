"""MQTT over TLS connector stub — planning only.

This module defines the first integration target shape for MQTT/MQTTS without
opening broker sessions, accepting secrets, or implying live connectivity.
"""

from __future__ import annotations

from typing import Any

CONNECTOR_ID = "mqtt_tls"
CONNECTOR_NAME = "MQTT over TLS"
STATUS = "stub_not_connected"
DISCLAIMER = (
    "Planning stub only. Does not connect to brokers, open sockets, "
    "or accept or store credentials."
)

# Fields that would matter once a real connector exists — never collected here.
PLANNED_CONFIG_FIELDS = (
    "broker_host",
    "port",
    "topic",
    "client_id",
    "use_tls",
)

# Explicitly refused — callers must not send these to this stub.
REFUSED_SECRET_FIELDS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "credential",
        "credentials",
        "api_key",
        "apikey",
        "authorization",
        "username",
        "user",
        "cert",
        "certificate",
        "private_key",
        "key",
        "ca",
        "ca_cert",
    }
)


def describe() -> dict[str, Any]:
    """Public, non-secret description of the stub connector."""
    return {
        "id": CONNECTOR_ID,
        "name": CONNECTOR_NAME,
        "transport": "mqtts",
        "status": "planned",
        "connected": False,
        "live": False,
        "accepts_credentials": False,
        "implementation": STATUS,
        "disclaimer": DISCLAIMER,
        "planned_config_fields": list(PLANNED_CONFIG_FIELDS),
        "refuses_secret_fields": sorted(REFUSED_SECRET_FIELDS),
        "provenance": "stub",
    }


def _contains_secrets(payload: Any) -> bool:
    if payload is None:
        return False
    if isinstance(payload, dict):
        for key, value in payload.items():
            if not isinstance(key, str):
                continue
            lowered = key.lower().strip()
            if lowered in REFUSED_SECRET_FIELDS or any(
                part in lowered for part in ("password", "secret", "token", "credential", "private_key")
            ):
                return True
            if _contains_secrets(value):
                return True
        return False
    if isinstance(payload, list):
        return any(_contains_secrets(item) for item in payload)
    return False


def attempt_connect(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Refuse every connect attempt. Never opens a session or stores secrets."""
    config = config or {}
    if _contains_secrets(config):
        return {
            "ok": False,
            "error": "credentials_not_accepted",
            "message": "MQTT TLS stub does not accept credentials or secret fields.",
            "connected": False,
            "live": False,
            "status": STATUS,
            "provenance": "stub",
            "disclaimer": DISCLAIMER,
        }
    return {
        "ok": False,
        "error": "not_implemented",
        "message": (
            "MQTT over TLS is a planning stub only; no broker session is opened "
            "and no live feed is started."
        ),
        "connected": False,
        "live": False,
        "status": STATUS,
        "provenance": "stub",
        "disclaimer": DISCLAIMER,
        "requested_config_keys": sorted(str(k) for k in config.keys())[:20],
    }
