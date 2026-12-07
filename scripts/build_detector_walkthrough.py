#!/usr/bin/env python3
"""Build the 16:9 captioned walkthrough video for Athena OS custom detector discovery.

Scenario: Building and facility safety
Sequence: Step 1 -> Step 2 -> Step 3 -> Step 4 (requirements) -> Created Detector HUD
Target duration: 60-90 seconds (16:9 widescreen, on-screen captions, no voiceover).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CaptionBeat:
    start_s: float
    end_s: float
    title: str
    text: str


BUILDING_SAFETY_BEATS: list[CaptionBeat] = [
    CaptionBeat(
        0.0,
        6.0,
        "Overview",
        "Athena OS: Create a custom detector in 4 guided steps before generating its operator HUD.",
    ),
    CaptionBeat(
        6.0,
        18.0,
        "Step 1 · Industry & Role",
        "Step 1: Choose Building & facility safety and define who reviews alerts and work orders.",
    ),
    CaptionBeat(
        18.0,
        31.0,
        "Step 2 · Assets & Evidence",
        "Step 2: Select monitored facility zones, egress doors, PPE compliance, and hazard cues.",
    ),
    CaptionBeat(
        31.0,
        44.0,
        "Step 3 · Capture & Sources",
        "Step 3: Configure camera feeds, sampling cadence, and facility recording retention.",
    ),
    CaptionBeat(
        44.0,
        57.0,
        "Step 4 · Data Flow & HUD Requirements",
        "Step 4: Set the 4 HUD requirements — alerts, human review, escalation targets, and layout.",
    ),
    CaptionBeat(
        57.0,
        74.0,
        "Generated Detector HUD",
        "Result: The custom Building & Facility Safety HUD launches tailored to all 4 requirements.",
    ),
]


def format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def write_srt(beats: list[CaptionBeat], path: Path) -> None:
    lines: list[str] = []
    for idx, beat in enumerate(beats, start=1):
        lines.append(str(idx))
        lines.append(f"{format_srt_timestamp(beat.start_s)} --> {format_srt_timestamp(beat.end_s)}")
        lines.append(f"{beat.title}: {beat.text}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def burn_captions(input_video: Path, srt_path: Path, output_video: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required on PATH to render the captioned walkthrough.")
    style = (
        "FontName=Helvetica Neue,FontSize=20,PrimaryColour=&H00FFFFFF,"
        "BackColour=&HC011161C,BorderStyle=4,Outline=0,Shadow=0,MarginV=34,Alignment=2"
    )
    escaped_srt = str(srt_path).replace(":", "\\:").replace("'", "\\'")
    vf = f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,subtitles='{escaped_srt}':force_style='{style}'"
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(input_video),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output_video),
    ]
    subprocess.run(cmd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("ATHENA_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/walkthrough"))
    parser.add_argument("--srt-only", action="store_true")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    srt_path = args.out_dir / "building_safety_walkthrough.srt"
    write_srt(BUILDING_SAFETY_BEATS, srt_path)
    print(f"Wrote captions to {srt_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
