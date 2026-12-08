#!/usr/bin/env python3
"""Build the 16:9 captioned walkthrough video for Challenge 02: Safer Urban Mobility & Incident Detection.

Scenario: A stalled vehicle blocks a lane at a building-entrance junction.
Sequence: Step 1 (Detect) → Step 2 (Verify) → Step 3 (Guard) → Step 4 (Coordinate) → Generated HUD
Target duration: 75–90 seconds (16:9 widescreen, on-screen captions, no voiceover).

Usage:
    python scripts/build_challenge_vehicles_walkthrough.py
    python scripts/build_challenge_vehicles_walkthrough.py --srt-only
    python scripts/build_challenge_vehicles_walkthrough.py --base-url http://127.0.0.1:8000 --out-dir artifacts/walkthrough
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


# Caption sequence: 4 workflow steps + overview + generated HUD
VEHICLE_MOBILITY_BEATS: list[CaptionBeat] = [
    CaptionBeat(
        0.0,
        7.0,
        "Overview",
        "Athena OS Challenge 02: Safer Urban Mobility — detect unsafe vehicle behaviour and deliver "
        "location-specific alerts using AI and 5G edge snapshots.",
    ),
    CaptionBeat(
        7.0,
        20.0,
        "Step 1 · Detect the Safety Issue",
        "Step 1: A stalled vehicle obstructs a critical lane. Speed drops from 31 km/h to 9 km/h "
        "with six queued vehicles on the north approach.",
    ),
    CaptionBeat(
        20.0,
        33.0,
        "Step 2 · Verify Evidence",
        "Step 2: A 5G edge snapshot, timestamped telemetry, and speed trace confirm the obstruction. "
        "The operator checks evidence before raising an alert.",
    ),
    CaptionBeat(
        33.0,
        46.0,
        "Step 3 · Guard Against False Alarms",
        "Step 3: Compare consecutive signal cycles and dwell duration so routine drop-offs and "
        "red-light waits do not trigger false incident alarms.",
    ),
    CaptionBeat(
        46.0,
        59.0,
        "Step 4 · Coordinate Response",
        "Step 4: Raise a location-specific alert with urgency level. Divert north approach to east "
        "access; keep pedestrian crossings and emergency access clear.",
    ),
    CaptionBeat(
        59.0,
        78.0,
        "Generated Incident Detection HUD",
        "Result: The incident detection HUD launches — site map with alert pins, speed gauges, "
        "queue indicators, evidence panel, and incident timeline.",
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
    vf = (
        f"scale=1920:1080:force_original_aspect_ratio=decrease,"
        f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2,"
        f"subtitles='{escaped_srt}':force_style='{style}'"
    )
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
    parser.add_argument(
        "--base-url",
        default=os.environ.get("ATHENA_BASE_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/walkthrough"))
    parser.add_argument("--srt-only", action="store_true")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    srt_path = args.out_dir / "vehicle_mobility_walkthrough.srt"
    write_srt(VEHICLE_MOBILITY_BEATS, srt_path)
    print(f"Wrote captions to {srt_path}")

    if not args.srt_only:
        # Try to capture the page and build a video if a browser screenshot source exists
        raw_video = args.out_dir / "vehicle_mobility_raw.mp4"
        captioned_video = args.out_dir / "vehicle_mobility_walkthrough.mp4"

        # Use Playwright capture if available, otherwise just write the SRT
        capture_script = Path(__file__).parent / "capture_challenge_walkthrough.mjs"
        if capture_script.exists():
            import sys

            cmd = [
                sys.executable,
                "-m",
                "http.server",
                "0",
            ]  # placeholder — actual capture handled by the .mjs script
            print(f"Capture script found at {capture_script}. Run it with --base-url {args.base_url}")
        else:
            print("No capture script found. SRT captions written — use with your video editor.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
