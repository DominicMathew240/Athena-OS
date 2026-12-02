"""Immutable T37 detector dataset materialization from verified source-bound frames."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from projects.models import Operation, OperationLearningExample, OperationTrainingFrame
from projects.operations.training_frames import TrainingFrameError, image_bytes

SCHEMA = "t37.operation_detection_dataset.v1"
SPLITS = ("train", "val", "test")


class DatasetMaterializationError(ValueError):
    """The reviewed source records cannot form a checksum-verified detector dataset."""


@dataclass(frozen=True)
class DatasetArtifact:
    storage_key: str
    sha256: str
    manifest_sha256: str
    manifest: dict


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _split_examples(split_manifest: dict) -> list[tuple[str, str]]:
    if not isinstance(split_manifest, dict) or not isinstance(split_manifest.get("splits"), dict):
        raise DatasetMaterializationError("The frozen split manifest is missing its split assignments.")
    assigned = []
    seen = set()
    for split in SPLITS:
        bucket = split_manifest["splits"].get(split)
        if not isinstance(bucket, dict) or not isinstance(bucket.get("items"), list):
            raise DatasetMaterializationError(f"The frozen {split} split is incomplete.")
        for item in bucket["items"]:
            example_id = item.get("id") if isinstance(item, dict) else None
            if not example_id or example_id in seen:
                raise DatasetMaterializationError("The split manifest has a missing or duplicate example identity.")
            seen.add(example_id)
            assigned.append((split, str(example_id)))
    return assigned


def _zipinfo(path: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = 0o600 << 16
    return info


def materialize_training_dataset(*, operation: Operation, split_manifest: dict) -> DatasetArtifact:
    """Create a deterministic private archive of split images and normalized detector targets."""
    assignments = _split_examples(split_manifest)
    if not assignments:
        raise DatasetMaterializationError("No verified examples are assigned to the frozen dataset.")
    content_entries: list[tuple[str, bytes]] = []
    samples = []
    labels = set()
    for split, example_id in assignments:
        try:
            example = OperationLearningExample.objects.select_related("recording").get(
                id=example_id, operation=operation, status=OperationLearningExample.STATUS_VERIFIED
            )
            frame = OperationTrainingFrame.objects.get(
                example=example,
                operation=operation,
                status=OperationTrainingFrame.STATUS_VERIFIED,
            )
        except (OperationLearningExample.DoesNotExist, OperationTrainingFrame.DoesNotExist) as error:
            raise DatasetMaterializationError("Every selected example needs a verified extracted frame.") from error
        if (
            frame.recording_id != example.recording_id
            or frame.recording_sha256 != example.recording_sha256
            or frame.session != example.session
        ):
            raise DatasetMaterializationError("The verified frame no longer matches its preserved recording/session identity.")
        boxes = list(frame.boxes.order_by("label", "y", "x", "id").values("label", "x", "y", "width", "height"))
        if not boxes and not (frame.verified_empty and example.polarity == OperationLearningExample.POLARITY_NEGATIVE):
            raise DatasetMaterializationError("A box-free frame must be explicitly reviewed as an empty negative.")
        if boxes and frame.verified_empty:
            raise DatasetMaterializationError("A frame with boxes cannot be frozen as reviewed empty.")
        try:
            body = image_bytes(frame)
        except TrainingFrameError as error:
            raise DatasetMaterializationError(str(error)) from error
        if _sha256(body) != frame.frame_sha256:
            raise DatasetMaterializationError("The extracted frame checksum changed before materialization.")
        image_path = f"images/{split}/{example.id}.png"
        content_entries.append((image_path, body))
        for box in boxes:
            labels.add(box["label"])
        samples.append({
            "example_id": str(example.id),
            "frame_id": str(frame.id),
            "recording_id": str(frame.recording_id),
            "recording_sha256": frame.recording_sha256,
            "time_pts": frame.time_pts,
            "session": frame.session,
            "source_group_key": f"recording:{frame.recording_sha256}|session:{frame.session}",
            "split": split,
            "image_path": image_path,
            "frame_sha256": frame.frame_sha256,
            "width": frame.width,
            "height": frame.height,
            "polarity": example.polarity,
            "verified_empty": frame.verified_empty,
            "boxes": boxes,
        })

    if not any(sample["split"] == "train" and sample["boxes"] for sample in samples):
        raise DatasetMaterializationError("The Training split needs at least one verified labeled frame.")
    manifest = {
        "schema": SCHEMA,
        "operation_id": str(operation.id),
        "grouping": split_manifest.get("grouping"),
        "split_manifest_sha256": split_manifest.get("manifest_sha256", ""),
        "labels": sorted(labels),
        "samples": samples,
    }
    manifest_sha256 = _sha256(_canonical(manifest))
    manifest["manifest_sha256"] = manifest_sha256
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", allowZip64=True) as archive:
        archive.writestr(_zipinfo("manifest.json"), _canonical(manifest))
        for path, body in sorted(content_entries):
            if PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts:
                raise DatasetMaterializationError("Unsafe generated path in the dataset.")
            archive.writestr(_zipinfo(path), body)
    archive_bytes = buffer.getvalue()
    digest = _sha256(archive_bytes)
    key = default_storage.save(
        f"operation-training-datasets/{operation.id}/{digest}.zip", ContentFile(archive_bytes)
    )
    return DatasetArtifact(key, digest, manifest_sha256, manifest)


def verify_materialized_dataset(storage_key: str, expected_sha256: str) -> dict:
    """Read back and validate archive, manifest and every image against its frozen checksum."""
    digest = hashlib.sha256()
    chunks = []
    try:
        with default_storage.open(storage_key, "rb") as stored:
            for chunk in iter(lambda: stored.read(1024 * 1024), b""):
                digest.update(chunk)
                chunks.append(chunk)
    except (OSError, ValueError) as error:
        raise DatasetMaterializationError("The frozen training archive is missing or unreadable.") from error
    if digest.hexdigest() != expected_sha256:
        raise DatasetMaterializationError("The frozen training archive checksum does not match its recorded digest.")
    try:
        with zipfile.ZipFile(io.BytesIO(b"".join(chunks)), "r") as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or any(PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts for name in names):
                raise DatasetMaterializationError("The frozen training archive contains unsafe paths.")
            manifest = json.loads(archive.read("manifest.json"))
            claimed_manifest = manifest.pop("manifest_sha256")
            if _sha256(_canonical(manifest)) != claimed_manifest:
                raise DatasetMaterializationError("The frozen training manifest checksum does not match.")
            expected_files = {"manifest.json"}
            for sample in manifest["samples"]:
                path = sample["image_path"]
                expected_files.add(path)
                if _sha256(archive.read(path)) != sample["frame_sha256"]:
                    raise DatasetMaterializationError("A frozen training image checksum does not match its manifest.")
            if set(names) != expected_files:
                raise DatasetMaterializationError("The frozen training archive file list differs from its manifest.")
            manifest["manifest_sha256"] = claimed_manifest
            return manifest
    except (KeyError, ValueError, zipfile.BadZipFile, json.JSONDecodeError) as error:
        if isinstance(error, DatasetMaterializationError):
            raise
        raise DatasetMaterializationError("The frozen training archive is incomplete or invalid.") from error


def export_backend_dataset(*, storage_key: str, expected_sha256: str, destination) -> tuple[dict, list[str]]:
    """Verify the frozen archive and export its reviewed targets to torchvision's YOLO reader."""
    from pathlib import Path

    manifest = verify_materialized_dataset(storage_key, expected_sha256)
    root = Path(destination).resolve()
    root.mkdir(parents=True, exist_ok=True)
    labels = manifest["labels"]
    label_ids = {label: index for index, label in enumerate(labels)}
    digest = hashlib.sha256()
    chunks = []
    with default_storage.open(storage_key, "rb") as stored:
        for chunk in iter(lambda: stored.read(1024 * 1024), b""):
            digest.update(chunk)
            chunks.append(chunk)
    if digest.hexdigest() != expected_sha256:
        raise DatasetMaterializationError("The frozen training archive changed before backend export.")
    with zipfile.ZipFile(io.BytesIO(b"".join(chunks)), "r") as archive:
        (root / "classes.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")
        for sample in manifest["samples"]:
            split = sample["split"]
            if split not in SPLITS:
                raise DatasetMaterializationError("The frozen sample has an unknown split.")
            image_path = PurePosixPath(sample["image_path"])
            if image_path.is_absolute() or ".." in image_path.parts:
                raise DatasetMaterializationError("The frozen sample image path is unsafe.")
            image_dest = root / "images" / split / f"{sample['example_id']}.png"
            labels_dest = root / "labels" / split / f"{sample['example_id']}.txt"
            image_dest.parent.mkdir(parents=True, exist_ok=True)
            labels_dest.parent.mkdir(parents=True, exist_ok=True)
            body = archive.read(sample["image_path"])
            if _sha256(body) != sample["frame_sha256"]:
                raise DatasetMaterializationError("The frozen image checksum failed during backend export.")
            image_dest.write_bytes(body)
            rows = []
            for box in sample["boxes"]:
                cx = box["x"] + box["width"] / 2
                cy = box["y"] + box["height"] / 2
                rows.append(f"{label_ids[box['label']]} {cx:.9f} {cy:.9f} {box['width']:.9f} {box['height']:.9f}")
            labels_dest.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="ascii")
    return manifest, labels
