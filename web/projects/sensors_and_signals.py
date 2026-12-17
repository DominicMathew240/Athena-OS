"""P2 Real sensor ingestion (Master Task G01) and signal window conversion (Master Task G02).

Never replaces a broken or stale real feed with synthetic readings. Demo data stays explicitly
labelled whenever no real source is configured.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import ipaddress
import math
import secrets
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Any
from urllib.parse import urlparse

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import permissions
from .models import SensorFeed, SensorReading
from .training.lifecycle import LifecycleError


def _parse_ts(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt_timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=dt_timezone.utc)
    except Exception:  # noqa: BLE001
        raise LifecycleError("recorded_at must be a valid ISO-8601 timestamp.", 400) from None


def validate_restricted_poll_url(url: str) -> str:
    """G01: Restricted HTTPS polling — require HTTPS and block loopback/private/link-local SSRF targets."""
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise LifecycleError("Polling endpoint must use https:// with a valid hostname.", 400)
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "169.254.169.254") or host.endswith(".local"):
        raise LifecycleError("Polling endpoint cannot target local or link-local metadata addresses.", 400)
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast:
            raise LifecycleError("Polling endpoint cannot target private or loopback IP addresses.", 400)
    except ValueError:
        pass
    return parsed.geturl()


def create_sensor_feed(
    user,
    *,
    name: str,
    source_id: str,
    protocol: str = SensorFeed.PROTO_HTTPS_PUSH,
    expected_unit: str = "celsius",
    freshness_seconds: int = 300,
    retention_days: int = 30,
    endpoint_url: str = "",
) -> tuple[SensorFeed, str]:
    """Create a technician-managed sensor feed. Returns (feed, one_time_push_token).

    Only the SHA-256 hash of the push token is stored in the database.
    """
    if not permissions.can(user, permissions.TRAIN):
        raise LifecycleError("Technician/Trainer role is required to configure sensor feeds.", 403)
    if protocol not in (SensorFeed.PROTO_HTTPS_PUSH, SensorFeed.PROTO_MQTT_TLS, SensorFeed.PROTO_HTTPS_POLL):
        raise LifecycleError("Unsupported sensor protocol.", 400)
    if protocol == SensorFeed.PROTO_HTTPS_POLL:
        endpoint_url = validate_restricted_poll_url(endpoint_url)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    try:
        feed = SensorFeed.objects.create(
            name=str(name or "").strip()[:120] or source_id,
            source_id=str(source_id or "").strip()[:120],
            protocol=protocol,
            expected_unit=str(expected_unit or "unit").strip()[:32],
            freshness_seconds=max(10, int(freshness_seconds)),
            retention_days=max(1, int(retention_days)),
            token_sha256=token_hash,
            endpoint_url=endpoint_url,
            created_by=user if getattr(user, "is_authenticated", False) else None,
        )
    except IntegrityError:
        raise LifecycleError(f"A sensor feed with source_id {source_id!r} already exists.", 409) from None
    return feed, raw_token


def ingest_https_push(
    source_id: str,
    *,
    bearer_token: str,
    event_id: str,
    value: Any,
    unit: str,
    recorded_at: Any,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """G01: Authenticated HTTPS push ingest with constant-time token check, unit validation, and deduplication."""
    feed = SensorFeed.objects.filter(source_id=source_id, active=True).first()
    if feed is None:
        raise LifecycleError("Unknown or inactive sensor feed.", 404)
    provided_hash = hashlib.sha256(str(bearer_token or "").encode()).hexdigest()
    if not feed.token_sha256 or not hmac.compare_digest(provided_hash, feed.token_sha256):
        raise LifecycleError("Invalid sensor credentials.", 401)

    ev_id = str(event_id or "").strip()[:128]
    if not ev_id:
        raise LifecycleError("event_id is required for duplicate protection.", 400)
    if str(unit or "").strip() != feed.expected_unit:
        raise LifecycleError(
            f"Unit mismatch: expected {feed.expected_unit!r}, received {unit!r}.",
            400,
        )
    try:
        num_val = float(value)
        if not math.isfinite(num_val):
            raise ValueError
    except (TypeError, ValueError):
        raise LifecycleError("value must be a finite number.", 400) from None

    rec_at = _parse_ts(recorded_at)
    try:
        with transaction.atomic():
            reading = SensorReading.objects.create(
                feed=feed,
                event_id=ev_id,
                recorded_at=rec_at,
                value=num_val,
                unit=feed.expected_unit,
                metadata=metadata if isinstance(metadata, dict) else {},
            )
        created = True
    except IntegrityError:
        reading = SensorReading.objects.get(feed=feed, event_id=ev_id)
        created = False

    if feed.last_reading_at is None or rec_at > feed.last_reading_at:
        feed.last_reading_at = rec_at
        feed.save(update_fields=("last_reading_at",))

    return {
        "reading_id": str(reading.id),
        "source_id": feed.source_id,
        "event_id": reading.event_id,
        "created": created,
        "duplicate": not created,
        "provenance": "live_sensor",
    }


def feed_health_status(feed: SensorFeed | None, *, now: datetime | None = None) -> dict[str, Any]:
    """G01: Honest feed health. Never substitutes synthetic data when a real feed is broken/stale."""
    if feed is None:
        return {
            "configured": False,
            "state": "no_source",
            "demo_data": True,
            "message": "Demo data only — no live sensor source is configured.",
        }
    now_dt = now or timezone.now()
    if feed.last_reading_at is None:
        return {
            "configured": True,
            "source_id": feed.source_id,
            "state": "disconnected",
            "demo_data": False,
            "message": "Real feed configured, but no readings have arrived yet. Do not substitute synthetic data.",
        }
    age = (now_dt - feed.last_reading_at).total_seconds()
    if age > feed.freshness_seconds:
        return {
            "configured": True,
            "source_id": feed.source_id,
            "state": "stale",
            "age_seconds": round(age, 1),
            "demo_data": False,
            "message": f"Feed is stale ({int(age)}s since last reading; limit {feed.freshness_seconds}s). Synthetic readings are never substituted.",
        }
    return {
        "configured": True,
        "source_id": feed.source_id,
        "state": "live",
        "age_seconds": round(age, 1),
        "demo_data": False,
        "message": "Live sensor readings are arriving normally.",
    }


def prune_expired_readings(feed: SensorFeed, *, now: datetime | None = None) -> int:
    cutoff = (now or timezone.now()) - timedelta(days=feed.retention_days)
    deleted, _ = feed.readings.filter(recorded_at__lt=cutoff).delete()
    return deleted


# -- G02: Signals (Turn Reviewed Sensor Sessions into Labelled Wide-CSV Time Windows) --------


def build_signal_windows(
    readings: list[dict[str, Any]],
    *,
    source_id: str,
    window_size: int = 4,
    step_size: int = 2,
    max_gap_seconds: float = 60.0,
) -> dict[str, Any]:
    """G02: Convert ordered sensor readings into wide-CSV labelled windows.

    - Tracks gaps exceeding max_gap_seconds and refuses to span windows across gaps.
    - Groups overlapping windows into the same overlap_group so they stay in the same split.
    - Splits chronologically (earlier sessions -> train, later session -> test) for event-level evaluation.
    """
    if window_size < 2 or step_size < 1:
        raise LifecycleError("window_size must be >= 2 and step_size >= 1.", 400)
    if len(readings) < window_size:
        raise LifecycleError(f"Need at least {window_size} readings to form one window.", 400)

    ordered = sorted(readings, key=lambda r: _parse_ts(r["recorded_at"]))
    segments: list[list[dict[str, Any]]] = [[ordered[0]]]
    gaps_detected = 0
    for prev, curr in zip(ordered, ordered[1:]):
        gap = (_parse_ts(curr["recorded_at"]) - _parse_ts(prev["recorded_at"])).total_seconds()
        if gap > max_gap_seconds:
            gaps_detected += 1
            segments.append([curr])
        else:
            segments[-1].append(curr)

    windows: list[dict[str, Any]] = []
    out_buf = io.StringIO()
    writer = csv.writer(out_buf)
    header = ["series", *[f"t{i}" for i in range(window_size)], "label"]
    writer.writerow(header)

    for seg_idx, seg in enumerate(segments):
        if len(seg) < window_size:
            continue
        overlap_group = f"{source_id}-seg-{seg_idx}"
        for start in range(0, len(seg) - window_size + 1, step_size):
            chunk = seg[start : start + window_size]
            labels = [str(r.get("label") or "normal") for r in chunk]
            # Event-level label: if any non-normal label occurs in the window, mark that fault/event
            non_normal = [l for l in labels if l.lower() != "normal"]
            win_label = non_normal[0] if non_normal else labels[0]
            series_id = f"{source_id}_s{seg_idx}_w{start}"
            vals = [float(r["value"]) for r in chunk]
            writer.writerow([series_id, *vals, win_label])
            windows.append(
                {
                    "series": series_id,
                    "source_id": source_id,
                    "overlap_group": overlap_group,
                    "start_at": _parse_ts(chunk[0]["recorded_at"]).isoformat(),
                    "end_at": _parse_ts(chunk[-1]["recorded_at"]).isoformat(),
                    "label": win_label,
                    "values": vals,
                }
            )

    # Chronological split by overlap_group so overlapping windows NEVER cross train/test!
    unique_groups = list(dict.fromkeys(w["overlap_group"] for w in windows))
    if len(unique_groups) >= 2:
        test_groups = {unique_groups[-1]}
    else:
        test_groups = set()
    for w in windows:
        w["split"] = "test" if w["overlap_group"] in test_groups else "train"

    return {
        "source_id": source_id,
        "window_size": window_size,
        "step_size": step_size,
        "gaps_detected": gaps_detected,
        "window_count": len(windows),
        "overlap_groups": unique_groups,
        "windows": windows,
        "wide_csv": out_buf.getvalue(),
    }
