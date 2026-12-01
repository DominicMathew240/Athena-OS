"""Recording- and session-aware dataset splits for operation learning examples (T35).

Groups verified learning examples by ``recording_sha256`` (default) or
``(recording_sha256, session)`` before delegating split assignment to
:mod:`projects.datasets.splits`. Examples from the same source group always land
in the same split so ``train``, ``val``, and ``test`` never share frames from one
recording/session, and augmentation is applied strictly post-split on ``train``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from typing import Any

from projects.datasets import splits as datasets_splits
from projects.models import Operation, OperationLearningExample
from projects.operations import examples as learning_examples

SCHEMA = "t35.learning_splits.v1"
GROUPING_RECORDING = "by_recording"
GROUPING_RECORDING_SESSION = "by_recording_session"
VALID_GROUPINGS = (GROUPING_RECORDING, GROUPING_RECORDING_SESSION)
AUGMENTATION_POLICY = "post_split_train_only"
SPLIT_NAMES = datasets_splits.SPLIT_NAMES


class SplitError(ValueError):
    """Raised when a split request or training partition violates policy."""


def source_group_key(example: OperationLearningExample, grouping: str) -> str:
    """Return the leakage-boundary key for one example under ``grouping``."""
    recording_key = example.recording_sha256 or str(example.recording_id or example.id)
    if grouping == GROUPING_RECORDING:
        return f"recording:{recording_key}"
    if grouping == GROUPING_RECORDING_SESSION:
        session_val = example.event.session if (example.event_id and example.event is not None) else 0
        return f"recording:{recording_key}|session:{int(session_val)}"
    raise SplitError("Grouping must be by_recording or by_recording_session.")


def _canonical_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _shared_group_count(group_sets: dict[str, set[str]]) -> int:
    shared = (
        (group_sets["train"] & group_sets["val"])
        | (group_sets["train"] & group_sets["test"])
        | (group_sets["val"] & group_sets["test"])
    )
    return len(shared)


def build_split_manifest(
    *,
    operation: Operation,
    grouping: str = GROUPING_RECORDING,
    split_config: datasets_splits.SplitConfig | None = None,
    include_items: bool = True,
) -> dict[str, Any]:
    """Partition verified examples for ``operation`` into leak-free train/val/test splits."""
    if grouping not in VALID_GROUPINGS:
        raise SplitError("Grouping must be by_recording or by_recording_session.")
    config = split_config or datasets_splits.SplitConfig.default()

    verified_rows = list(
        OperationLearningExample.objects.filter(
            operation=operation,
            status=OperationLearningExample.STATUS_VERIFIED,
        )
        .select_related("execution", "recording", "event", "site")
        .order_by("recording_sha256", "time_pts", "id")
    )
    row_groups = [(row, source_group_key(row, grouping)) for row in verified_rows]
    distinct_groups = list(dict.fromkeys(group_key for _, group_key in row_groups))
    group_to_split = datasets_splits.assign_splits(distinct_groups, config)

    split_rows: dict[str, list[tuple[OperationLearningExample, str]]] = {name: [] for name in SPLIT_NAMES}
    group_sets: dict[str, set[str]] = {name: set() for name in SPLIT_NAMES}
    assignment_records: list[list[str]] = []

    for row, group_key in row_groups:
        target = group_to_split[group_key]
        split_rows[target].append((row, group_key))
        group_sets[target].add(group_key)
        assignment_records.append([str(row.id), row.content_sha256, group_key, target])

    shared_groups = _shared_group_count(group_sets)
    if shared_groups:
        raise SplitError("Cross-split group leakage detected.")

    splits_payload: dict[str, dict[str, Any]] = {}
    for name in SPLIT_NAMES:
        entries = split_rows[name]
        serialized_items: list[dict[str, Any]] = []
        pos_count = 0
        neg_count = 0
        for row, group_key in entries:
            if row.polarity == OperationLearningExample.POLARITY_POSITIVE:
                pos_count += 1
            else:
                neg_count += 1
            if include_items:
                item = learning_examples.serialize_example(row)
                item["split"] = name
                item["source_group_key"] = group_key
                serialized_items.append(item)
        bucket: dict[str, Any] = {
            "count": len(entries),
            "group_count": len(group_sets[name]),
            "positive_count": pos_count,
            "negative_count": neg_count,
            "group_keys": sorted(group_sets[name]),
        }
        if include_items:
            bucket["items"] = serialized_items
        splits_payload[name] = bucket

    manifest_core = {
        "operation_id": str(operation.id),
        "grouping": grouping,
        "split_algorithm": datasets_splits.ALGORITHM,
        "split_config": config.as_dict(),
        "augmentation_policy": AUGMENTATION_POLICY,
        "assignments": assignment_records,
    }
    counts = learning_examples.queue_summary(operation)
    notes = (
        datasets_splits.shortfall_notes(
            len(distinct_groups),
            config,
            nouns={"noun": "source group", "plural": "source groups"},
        )
        if verified_rows
        else ["No accepted examples yet — verify captured examples or add a verified negative first."]
    )

    return {
        "schema": SCHEMA,
        "operation_id": str(operation.id),
        "grouping": grouping,
        "split_algorithm": datasets_splits.ALGORITHM,
        "split_config": config.as_dict(),
        "manifest_sha256": _canonical_sha256(manifest_core),
        "verified_total": len(verified_rows),
        "unique_groups": len(distinct_groups),
        "excluded_counts": {
            "candidate": counts["candidate"],
            "rejected": counts["rejected"],
        },
        "leakage_check": {
            "disjoint_source_groups": True,
            "shared_groups_across_splits": shared_groups,
            "unique_groups": len(distinct_groups),
        },
        "augmentation_policy": {
            "mode": AUGMENTATION_POLICY,
            "train_augmented": True,
            "val_augmented": False,
            "test_augmented": False,
            "note": "Augmentation is applied strictly after group splitting, to the training split only.",
        },
        "notes": notes,
        "splits": splits_payload,
    }


def build_training_partition(
    manifest: dict[str, Any],
    *,
    augmenter: Callable[[dict[str, Any]], Iterable[dict[str, Any]]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Materialize post-split train/val/test partitions, augmenting ``train`` only."""
    policy = manifest.get("augmentation_policy") or {}
    if policy.get("mode") != AUGMENTATION_POLICY:
        raise SplitError("Manifest augmentation policy must be post_split_train_only.")
    leakage = manifest.get("leakage_check") or {}
    if not leakage.get("disjoint_source_groups") or int(leakage.get("shared_groups_across_splits") or 0) != 0:
        raise SplitError("Cannot build training partitions from a manifest without verified disjoint groups.")

    splits = manifest.get("splits") or {}
    partition: dict[str, list[dict[str, Any]]] = {}
    for name in SPLIT_NAMES:
        bucket = splits.get(name) or {}
        if "items" not in bucket:
            raise SplitError("Split manifest must include items to build training partitions.")
        base_items = [{**item, "split": name, "is_augmented": False} for item in bucket["items"]]
        if name == "train" and augmenter is not None:
            augmented: list[dict[str, Any]] = []
            for base in base_items:
                augmented.append(base)
                for extra in augmenter(dict(base)):
                    augmented.append(
                        {
                            **dict(extra),
                            "split": "train",
                            "source_group_key": base.get("source_group_key", ""),
                            "is_augmented": True,
                        }
                    )
            partition[name] = augmented
        else:
            partition[name] = base_items
    return partition
