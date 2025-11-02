#!/usr/bin/env python3
from __future__ import annotations

"""
FFmpeg double-stream frame extraction smoke test (non-invasive).

Goal
- Validate we can extract two resized frame streams (clip/face) directly via FFmpeg
  without loading all frames into Python memory.
- Measure elapsed time, output counts, average file size, and basic readability.

What it does
- Runs FFmpeg filter_complex to: decode once -> split -> scale to clip_px and face_px -> write JPEGs
- Writes into a timestamped directory under .artifacts/memorization/ffmpeg_frames_test
- Validates a few frames can be opened by PIL

Requires
- ffmpeg binary in PATH (shutil.which("ffmpeg") should resolve)

Usage
  python scripts/experiments/test_ffmpeg_frames.py \
      --video "/path/to/video.mp4" \
      --fps 0.5 \
      --clip-px 256 \
      --face-px 640

It prints a summary and exits with code 0 on success.
"""

import argparse
import os
import sys
import time
import glob
import shutil
import subprocess
from typing import Tuple


def _which(bin_name: str) -> str | None:
    from shutil import which
    return which(bin_name)


def _ts_dir(base: str) -> str:
    import datetime as _dt
    ts = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(base, f"run_{ts}")


def run_ffmpeg_double(video: str, fps: float, clip_px: int, face_px: int, out_base: str) -> Tuple[str, str, float]:
    clip_dir = os.path.join(out_base, "clip")
    face_dir = os.path.join(out_base, "face")
    os.makedirs(clip_dir, exist_ok=True)
    os.makedirs(face_dir, exist_ok=True)

    # Compose filter_complex for two parallel scaled outputs from a single decode
    # [0:v]fps=fps,split=2[s1][s2];[s1]scale=clip_px:-1[out1];[s2]scale=face_px:-1[out2]
    filter_complex = (
        f"[0:v]fps={fps},split=2[s1][s2];"
        f"[s1]scale={clip_px}:-1:flags=bilinear[out1];"
        f"[s2]scale={face_px}:-1:flags=bilinear[out2]"
    )

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", video,
        "-filter_complex", filter_complex,
        "-map", "[out1]", os.path.join(clip_dir, "%06d.jpg"),
        "-map", "[out2]", os.path.join(face_dir, "%06d.jpg"),
    ]

    t0 = time.perf_counter()
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    dt = time.perf_counter() - t0
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.decode('utf-8', errors='ignore')[:500]}")
    return clip_dir, face_dir, dt


def validate_outputs(clip_dir: str, face_dir: str) -> Tuple[int, int, int, int]:
    clip_files = sorted(glob.glob(os.path.join(clip_dir, "*.jpg")))
    face_files = sorted(glob.glob(os.path.join(face_dir, "*.jpg")))
    if not clip_files or not face_files:
        raise RuntimeError("no frames written in one or both directories")
    # counts should match; warn otherwise but do not fail hard
    if len(clip_files) != len(face_files):
        print(f"⚠️ frame count mismatch: clip={len(clip_files)} face={len(face_files)}")
    # quick read first & last
    from PIL import Image  # type: ignore
    for p in (clip_files[0], clip_files[-1], face_files[0], face_files[-1]):
        with Image.open(p) as im:
            im.verify()
    # approximate total sizes
    clip_bytes = sum(os.path.getsize(p) for p in clip_files)
    face_bytes = sum(os.path.getsize(p) for p in face_files)
    return len(clip_files), len(face_files), clip_bytes, face_bytes


def main() -> None:
    ap = argparse.ArgumentParser(description="FFmpeg frame extraction double-stream test")
    ap.add_argument("--video", required=True, help="Path to input video")
    ap.add_argument("--fps", type=float, default=0.5)
    ap.add_argument("--clip-px", type=int, default=256)
    ap.add_argument("--face-px", type=int, default=640)
    ap.add_argument("--out-base", default=os.path.join(".artifacts", "memorization", "ffmpeg_frames_test"))
    args = ap.parse_args()

    if not os.path.exists(args.video):
        print(f"❌ video not found: {args.video}")
        sys.exit(1)
    if not _which("ffmpeg"):
        print("❌ ffmpeg not found in PATH. Please install ffmpeg (e.g., brew install ffmpeg on macOS).")
        sys.exit(2)

    out_dir = _ts_dir(args.out_base)
    os.makedirs(out_dir, exist_ok=True)
    print(f"🔧 Output dir: {out_dir}")
    print(f"🎥 Video: {args.video}")
    print(f"⚙️  FPS={args.fps}  clip_px={args.clip_px}  face_px={args.face_px}")

    try:
        clip_dir, face_dir, dt = run_ffmpeg_double(args.video, args.fps, args.clip_px, args.face_px, out_dir)
        c_cnt, f_cnt, c_bytes, f_bytes = validate_outputs(clip_dir, face_dir)
        def _fmt_mb(n: int) -> str:
            return f"{n/1024.0/1024.0:.2f} MB"
        print("\n✅ FFmpeg extraction success")
        print(f"   ⏱️ Elapsed: {dt*1000:.2f} ms")
        print(f"   📂 Clip: {c_cnt} files, total {_fmt_mb(c_bytes)}")
        print(f"   📂 Face: {f_cnt} files, total {_fmt_mb(f_bytes)}")
        if c_cnt != f_cnt:
            print("   ⚠️ counts differ (acceptable but unexpected); check logs")
        print("\n🎯 This output can replace in-memory Base64 frames: use paths instead.")
        print("   Next step (if you approve): wire this into step_slice, replacing Base64→PIL→JPEG loop.")
        sys.exit(0)
    except Exception as e:
        print(f"❌ FFmpeg test failed: {e}")
        sys.exit(3)


if __name__ == "__main__":
    main()

