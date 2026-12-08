#!/usr/bin/env python3
"""Seed synthetic training frames into the disposable browser-test database."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "athena_web.settings")
if not os.environ.get("ATHENA_DATA_HOME") or not os.environ.get("ATHENA_SMOKE_PASSWORD"):
    sys.exit("Set a disposable ATHENA_DATA_HOME and ATHENA_SMOKE_PASSWORD first.")

import django

django.setup()
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from projects.models import Site, OperationSource, Operation, OperationSourceRecording, OperationDraft
from projects.operations.examples import add_example

call_command("migrate", verbosity=0)
user = get_user_model().objects.create_superuser("synthetic", password=os.environ["ATHENA_SMOKE_PASSWORD"])
site = Site.objects.create(created_by=user, name="Synthetic site")
source = OperationSource.objects.create(site=site, name="Synthetic camera", kind="recorded_video")
operation = Operation.objects.create(created_by=user, site=site, source=source, name="Synthetic operation")
draft = OperationDraft.objects.create(created_by=user, operation=operation, name="Synthetic draft")
with tempfile.TemporaryDirectory(dir=os.environ["ATHENA_DATA_HOME"]) as folder:
    video = Path(folder) / "synthetic.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=64x48:r=10:d=1", "-pix_fmt", "yuv420p", str(video)], check=True)
    body = video.read_bytes()
key = default_storage.save(f"operation-source-recordings/{source.id}/rec.mp4", ContentFile(body))
recording = OperationSourceRecording.objects.create(source=source, created_by=user, storage_key=key, filename="synthetic.mp4", sha256=hashlib.sha256(body).hexdigest(), size_bytes=len(body), width=64, height=48, duration_seconds=1.0)
positive, _ = add_example(operation=operation, user=user, time_pts=0.4, polarity="positive", selection_kind="miss", recording=recording)
negative, _ = add_example(operation=operation, user=user, time_pts=0.6, polarity="negative", selection_kind="verified_negative", recording=recording)
print(json.dumps({"operation": str(operation.id), "draft": str(draft.id), "positive": str(positive.id), "negative": str(negative.id)}))