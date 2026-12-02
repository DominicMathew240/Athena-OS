# SPDX-License-Identifier: Apache-2.0
"""Reference third-party adapter: wraps an Ultralytics YOLO model behind
the Athena `ModelAdapter` interface.

Ultralytics/YOLO is an independent, third-party project unaffiliated with
Athena. This adapter exists to prove `ModelAdapter` works for community
models without any Athena-specific code inside the model itself — the
adapter is the entire integration surface.

LICENSING WARNING: `ultralytics` is licensed AGPL-3.0 (or under a separate
paid Ultralytics Enterprise license). This file is Apache-2.0 and links
nothing copyleft by itself, but installing and running it *with*
`ultralytics` makes your deployment subject to AGPL-3.0, including the
section 13 network-use clause for hosted services. Get legal advice before
using it in a closed or commercial service. See docs/LICENSE_AUDIT.md.

`ultralytics` is an optional dependency of this example, not of
`athena-sdk`. Importing this module is safe even without it installed;
instantiating `YOLOAdapter` raises a clear `ImportError` if it is missing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from athena_sdk.contracts import AssetStateFinding, Modality, Observation, Severity
from athena_sdk.interfaces.adapter import ModelAdapter
from athena_sdk.interfaces.capability import (
    AdapterCapabilities,
    AdapterInterfaceVersion,
)

try:
    from ultralytics import YOLO
except ImportError:  # pragma: no cover - exercised via optional-dependency skip
    YOLO = None  # type: ignore[assignment,misc]


class YOLOAdapter(ModelAdapter):
    """`ModelAdapter` wrapper around an Ultralytics YOLO detector.

    `model_spec` is anything `ultralytics.YOLO(...)` accepts: a `.pt`
    weights path/name, or a `.yaml` architecture definition. `.yaml` specs
    build an untrained model from ultralytics' bundled architecture configs
    with no network fetch — useful for interface-conformance testing
    without downloading weights. Swap in a pretrained `.pt` for real
    detection.

    LICENSING WARNING: `ultralytics` (and pretrained Ultralytics YOLO weights)
    is licensed under AGPL-3.0 unless you hold a separate paid Ultralytics
    Enterprise license. Installing and running `ultralytics` inside a hosted,
    networked, or combined service can subject the combined service to AGPL-3.0
    copyleft obligations (including section 13 network-use source disclosure).
    Obtain legal review before enabling it in closed or commercial services;
    see `docs/LICENSE_AUDIT.md` §4.
    """

    ADAPTER_NAME = "yolo-ultralytics"

    def __init__(
        self,
        model_spec: str,
        *,
        adapter_version: str = "0.1.0",
        confidence_threshold: float = 0.25,
    ) -> None:
        if YOLO is None:
            raise ImportError(
                "The 'ultralytics' package is required to use YOLOAdapter "
                "(optional install: `pip install ultralytics`). WARNING: ultralytics is "
                "licensed AGPL-3.0 (unless covered by a paid Ultralytics Enterprise "
                "license); installing and running it in a hosted or combined service may "
                "expose the combined service to AGPL-3.0 section 13 source-disclosure "
                "obligations. Obtain legal clearance first — see docs/LICENSE_AUDIT.md §4."
            )
        self._model = YOLO(model_spec)
        self._adapter_version = adapter_version
        self._confidence_threshold = confidence_threshold

    @property
    def capabilities(self) -> AdapterCapabilities:
        names: dict[int, str] = getattr(self._model, "names", None) or {}
        return AdapterCapabilities(
            interface_version=AdapterInterfaceVersion.V1,
            adapter_name=self.ADAPTER_NAME,
            adapter_version=self._adapter_version,
            task_type="detection",
            modalities=[Modality.RGB_IMAGE],
            supports_batch=True,
            labels=list(names.values()),
        )

    def predict(self, observations: list[Observation]) -> list[AssetStateFinding]:
        if not observations:
            return []

        sources = [obs.source_uri for obs in observations]
        results: list[Any] = self._model.predict(sources, verbose=False)

        findings: list[AssetStateFinding] = []
        for observation, result in zip(observations, results):
            boxes = result.boxes
            if boxes is None or len(boxes) == 0:
                findings.append(self._no_detection_finding(observation))
                continue

            kept_any = False
            for i in range(len(boxes)):
                confidence = float(boxes.conf[i].item())
                if confidence < self._confidence_threshold:
                    continue
                kept_any = True
                cls_id = int(boxes.cls[i].item())
                label = result.names.get(cls_id, str(cls_id))
                findings.append(
                    AssetStateFinding(
                        finding_id=f"{observation.observation_id}-box-{i}",
                        asset_id=observation.metadata.get("asset_id", "unknown"),
                        observation_ids=[observation.observation_id],
                        model_id=self.ADAPTER_NAME,
                        label=label,
                        confidence=confidence,
                        severity=Severity.UNKNOWN,
                        is_unknown_state=False,
                        created_at=datetime.now(timezone.utc),
                        metadata={"bbox_xyxy": boxes.xyxy[i].tolist()},
                    )
                )

            if not kept_any:
                # Every box for this observation was below threshold.
                findings.append(self._no_detection_finding(observation))

        return findings

    def _no_detection_finding(self, observation: Observation) -> AssetStateFinding:
        return AssetStateFinding(
            finding_id=f"{observation.observation_id}-no-detection",
            asset_id=observation.metadata.get("asset_id", "unknown"),
            observation_ids=[observation.observation_id],
            model_id=self.ADAPTER_NAME,
            label="no_detection",
            confidence=None,
            severity=Severity.UNKNOWN,
            is_unknown_state=True,
            created_at=datetime.now(timezone.utc),
        )

    def health(self) -> bool:
        return self._model is not None


__all__ = ["YOLOAdapter"]
