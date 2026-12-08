"""T37 extraction, annotation and human-review contract for operation detector frames."""

from __future__ import annotations

import hashlib
import math
import re
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone
from PIL import Image

from projects.models import (
    OperationLearningExample,
    OperationTrainingBox,
    OperationTrainingFrame,
)
from projects.operations import examples as learning_examples
from projects.source_time import SourceTimeError, build_timeline

MAX_BOXES_PER_FRAME = 500
_LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,99}$")


class TrainingFrameError(ValueError):
    """Plain-language refusal for T37 frame or annotation operations."""


def _stored_bytes(storage_key: str, expected_sha256: str) -> bytes:
    digest = hashlib.sha256()
    chunks = []
    try:
        with default_storage.open(storage_key, "rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                chunks.append(chunk)
    except (OSError, ValueError) as error:
        raise TrainingFrameError("The source frame is unavailable in private storage.") from error
    body = b"".join(chunks)
    if digest.hexdigest() != expected_sha256:
        raise TrainingFrameError("The stored frame changed after extraction; extract it again from the source.")
    return body


def serialize_frame(frame: OperationTrainingFrame) -> dict:
    return {
        "id": str(frame.id),
        "example_id": str(frame.example_id),
        "operation_id": str(frame.operation_id),
        "recording_id": str(frame.recording_id),
        "recording_sha256": frame.recording_sha256,
        "time_pts": frame.time_pts,
        "session": frame.session,
        "frame_sha256": frame.frame_sha256,
        "width": frame.width,
        "height": frame.height,
        "status": frame.status,
        "verified_empty": frame.verified_empty,
        "verified_by": str(frame.verified_by_id) if frame.verified_by_id else None,
        "verified_at": frame.verified_at.isoformat() if frame.verified_at else None,
        "image_url": f"/api/operation-training-frames/{frame.id}/image",
        "boxes": [
            {"label": box.label, "x": box.x, "y": box.y, "width": box.width, "height": box.height}
            for box in frame.boxes.all()
        ],
    }


def _extract_png(recording, frame_index: int, pts: float) -> tuple[bytes, int, int]:
    scratch = Path(settings.DATA_HOME) / "operation-training-frames"
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="extract-", dir=scratch) as work:
        source = Path(work) / "source.mp4"
        target = Path(work) / "frame.png"
        digest = hashlib.sha256()
        try:
            with default_storage.open(recording.storage_key, "rb") as stored, source.open("wb") as copied:
                for chunk in iter(lambda: stored.read(1024 * 1024), b""):
                    digest.update(chunk)
                    copied.write(chunk)
        except (OSError, ValueError) as error:
            raise TrainingFrameError("The source recording could not be read from private storage.") from error
        if digest.hexdigest() != recording.sha256:
            raise TrainingFrameError("The source recording changed since import; re-import it before annotation.")
        try:
            result = subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-f", "mov",
                 "-enable_drefs", "0", "-use_absolute_path", "0", "-ss", f"{pts:.6f}", "-i", str(source),
                 "-frames:v", "1", "-f", "image2", "-y", str(target)],
                capture_output=True,
                timeout=30,
            )
        except FileNotFoundError as error:
            raise TrainingFrameError("Frame extraction is unavailable; install ffmpeg on the worker.") from error
        except subprocess.TimeoutExpired as error:
            raise TrainingFrameError("The selected source frame could not be decoded in time.") from error
        if result.returncode != 0 or not target.is_file() or not target.stat().st_size:
            raise TrainingFrameError("No decodable frame was found at that timestamp.")
        body = target.read_bytes()
        try:
            with Image.open(target) as image:
                image.verify()
            with Image.open(target) as image:
                width, height = image.size
        except OSError as error:
            raise TrainingFrameError("The selected source frame is not a valid image.") from error
        if width != recording.width or height != recording.height:
            raise TrainingFrameError("The decoded frame dimensions differ from the imported source recording.")
        return body, width, height


@transaction.atomic
def extract_for_example(*, operation, example: OperationLearningExample, user) -> tuple[OperationTrainingFrame, bool]:
    if example.operation_id != operation.id:
        raise TrainingFrameError("Choose an example from this operation.")
    recording = example.recording
    if recording is None or recording.source_id != operation.source_id:
        raise TrainingFrameError("This example has no authorized source recording to extract a frame from.")
    if example.recording_sha256 != recording.sha256:
        raise TrainingFrameError("The example and source recording digests do not match; recapture the example.")
    try:
        timeline = build_timeline(recording)
    except SourceTimeError as error:
        raise TrainingFrameError(str(error)) from error
    if not timeline.frames:
        raise TrainingFrameError("The source recording has no decodable frames.")
    candidate = min(timeline.frames, key=lambda item: (abs(item.pts - example.time_pts), item.index))
    tolerance = max(candidate.duration / 2, 0.05)
    if abs(candidate.pts - example.time_pts) > tolerance:
        raise TrainingFrameError("No source frame is close enough to this example timestamp.")

    existing = OperationTrainingFrame.objects.filter(example=example).first()
    if existing is not None:
        _stored_bytes(existing.storage_key, existing.frame_sha256)
        return existing, False

    body, width, height = _extract_png(recording, candidate.index, candidate.pts)
    frame_sha256 = hashlib.sha256(body).hexdigest()
    storage_key = default_storage.save(
        f"operation-training-frames/{operation.id}/{frame_sha256}.png", ContentFile(body)
    )
    try:
        frame = OperationTrainingFrame.objects.create(
            operation=operation,
            example=example,
            recording=recording,
            recording_sha256=recording.sha256,
            time_pts=candidate.pts,
            session=candidate.session,
            storage_key=storage_key,
            frame_sha256=frame_sha256,
            width=width,
            height=height,
            created_by=user,
        )
    except IntegrityError:
        default_storage.delete(storage_key)
        frame = OperationTrainingFrame.objects.get(example=example)
        _stored_bytes(frame.storage_key, frame.frame_sha256)
        return frame, False
    example.session = candidate.session
    example.save(update_fields=["session"])
    return frame, True


def _normalized_boxes(payload) -> list[dict]:
    if not isinstance(payload, list) or len(payload) > MAX_BOXES_PER_FRAME:
        raise TrainingFrameError(f"Provide a list of at most {MAX_BOXES_PER_FRAME} boxes.")
    normalized = []
    for box in payload:
        if not isinstance(box, dict) or set(box) != {"label", "x", "y", "width", "height"}:
            raise TrainingFrameError("Each box needs exactly label, x, y, width, and height.")
        label = box["label"]
        if not isinstance(label, str) or not _LABEL.fullmatch(label):
            raise TrainingFrameError("Labels must start with a letter or number and use at most 100 safe characters.")
        values = {}
        for key in ("x", "y", "width", "height"):
            value = box[key]
            if isinstance(value, bool):
                raise TrainingFrameError("Box coordinates must be numbers between 0 and 1.")
            try:
                value = float(value)
            except (TypeError, ValueError) as error:
                raise TrainingFrameError("Box coordinates must be numbers between 0 and 1.") from error
            if not math.isfinite(value):
                raise TrainingFrameError("Box coordinates must be finite numbers.")
            values[key] = value
        x, y, width, height = (values[key] for key in ("x", "y", "width", "height"))
        if not (0 <= x < 1 and 0 <= y < 1 and width > 0 and height > 0 and x + width <= 1 and y + height <= 1):
            raise TrainingFrameError("Each box must have non-zero area and fit inside the frame.")
        normalized.append({"label": label, **values})
    return normalized


@transaction.atomic
def replace_boxes(*, frame: OperationTrainingFrame, user, boxes) -> OperationTrainingFrame:
    normalized = _normalized_boxes(boxes)
    frame.boxes.all().delete()
    OperationTrainingBox.objects.bulk_create(
        [OperationTrainingBox(frame=frame, created_by=user, **box) for box in normalized]
    )
    frame.status = OperationTrainingFrame.STATUS_CANDIDATE
    frame.verified_empty = False
    frame.verified_by = None
    frame.verified_at = None
    frame.save(update_fields=["status", "verified_empty", "verified_by", "verified_at"])
    example = frame.example
    if example.status != OperationLearningExample.STATUS_CANDIDATE:
        learning_examples.set_example_status(example=example, user=user, status=OperationLearningExample.STATUS_CANDIDATE)
    return frame


@transaction.atomic
def review_frame(*, frame: OperationTrainingFrame, user, status: str, verified_empty: bool = False) -> OperationTrainingFrame:
    if status not in (OperationTrainingFrame.STATUS_VERIFIED, OperationTrainingFrame.STATUS_REJECTED):
        raise TrainingFrameError("Frame review must be verified or rejected.")
    box_count = frame.boxes.count()
    if status == OperationTrainingFrame.STATUS_VERIFIED:
        if verified_empty and box_count:
            raise TrainingFrameError("Remove all boxes before marking this frame as reviewed empty.")
        if not verified_empty and box_count == 0:
            raise TrainingFrameError("A frame with no boxes is not training data; explicitly confirm it is empty.")
    frame.status = status
    frame.verified_empty = bool(verified_empty) if status == OperationTrainingFrame.STATUS_VERIFIED else False
    frame.verified_by = user
    frame.verified_at = timezone.now()
    frame.save(update_fields=["status", "verified_empty", "verified_by", "verified_at"])
    example_status = (
        OperationLearningExample.STATUS_VERIFIED
        if status == OperationTrainingFrame.STATUS_VERIFIED
        else OperationLearningExample.STATUS_REJECTED
    )
    learning_examples.set_example_status(example=frame.example, user=user, status=example_status)
    return frame


def image_bytes(frame: OperationTrainingFrame) -> bytes:
    return _stored_bytes(frame.storage_key, frame.frame_sha256)
