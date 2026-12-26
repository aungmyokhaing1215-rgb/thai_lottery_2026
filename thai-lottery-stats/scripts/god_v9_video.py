"""Offline OpenCV ball detection/tracking CLI, V9 experimental shadow only."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import cv2
except ImportError:  # optional external dependency
    cv2 = None

BACKEND = "CAP_OPENCV_MJPEG"
NO_CLAIMS = "detection and tracking only; no physical or causal claims"


def aware(dt: datetime) -> datetime:
    if not isinstance(dt, datetime) or dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timezone-aware ISO timestamp required")
    return dt.astimezone(timezone.utc)


def parse_ts(text: str) -> datetime:
    s = text.strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    return aware(datetime.fromisoformat(s))


def local_avi(path) -> Path:
    s = os.fspath(path)
    if "://" in s or s.startswith(("\\\\", "//")):
        raise ValueError("urls and UNC/network paths are not allowed")
    p = Path(s).expanduser().resolve()
    if p.suffix.lower() != ".avi" or not p.is_file():
        raise ValueError("local .avi file required")
    return p


def detect_balls(frame) -> list[tuple[float, float]]:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, 100, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h, w = gray.shape
    out = []
    for c in contours:
        area = cv2.contourArea(c)
        if 12.0 <= area <= 0.08 * w * h:
            (x, y), r = cv2.minEnclosingCircle(c)
            if r >= 2.0:
                out.append((float(x), float(y)))
    out.sort(key=lambda p: (p[1], p[0]))
    return out


def assign(tracks, dets, next_id, gate=50.0, max_missed=2):
    """One-to-one greedy nearest-neighbour assignment inside a distance gate."""
    for tr in tracks.values():
        tr["missed"] += 1
    pairs = []
    for tid, tr in tracks.items():
        tx, ty = tr["pos"]
        for i, (x, y) in enumerate(dets):
            d = math.hypot(tx - x, ty - y)
            if d <= gate:
                pairs.append((d, tid, i))
    pairs.sort()
    used_t, used_d, hit = set(), set(), set()
    for _, tid, i in pairs:
        if tid in used_t or i in used_d:
            continue
        tracks[tid]["pos"] = dets[i]
        tracks[tid]["missed"] = 0
        used_t.add(tid)
        used_d.add(i)
        hit.add(tid)
    for tid in [t for t, v in tracks.items() if v["missed"] > max_missed]:
        del tracks[tid]
    for i, pos in enumerate(dets):
        if i not in used_d:
            tracks[next_id] = {"pos": pos, "missed": 0}
            hit.add(next_id)
            next_id += 1
    return tracks, next_id, [(tid, tracks[tid]["pos"]) for tid in sorted(hit)]


def analyze(video, cutoff, video_start, fps_override=None, gate=50.0, max_missed=2):
    if cv2 is None:
        raise RuntimeError("opencv-python is required")
    src = local_avi(video)
    cutoff, video_start = aware(cutoff), aware(video_start)
    if video_start >= cutoff:
        raise ValueError("video_start must be before cutoff")
    cap = cv2.VideoCapture(str(src), cv2.CAP_OPENCV_MJPEG)
    if not cap.isOpened():
        raise RuntimeError("cannot open local .avi with CAP_OPENCV_MJPEG")
    try:
        fps = float(fps_override if fps_override is not None else cap.get(cv2.CAP_PROP_FPS))
        if not (math.isfinite(fps) and fps > 0):
            raise ValueError("valid fps required")
        tracks, next_id = {}, 1
        seen = kept = idx = 0
        dets_out = []
        while True:
            t = video_start + timedelta(seconds=idx / fps)
            if t >= cutoff:  # exclusive: never decode frames at or after cutoff
                break
            ok, frame = cap.read()
            if not ok:
                break
            seen += 1
            kept += 1
            tracks, next_id, hit = assign(tracks, detect_balls(frame), next_id, gate, max_missed)
            for tid, (x, y) in hit:
                dets_out.append({"frame": idx, "draw_time": t.isoformat(), "ball_id": tid,
                                 "x": round(x, 3), "y": round(y, 3)})
            idx += 1
        return {
            "schema": "god_v9_video/1",
            "experimental": "shadow-only",
            "claims": NO_CLAIMS,
            "provenance": {
                "source": str(src), "backend": BACKEND,
                "cutoff": cutoff.isoformat(), "cutoff_inclusive": False,
                "video_start": video_start.isoformat(), "fps": fps,
                "time_basis": "video_start + frame_index/fps (timezone-aware UTC)",
            },
            "frames_seen": seen,
            "frames_kept": kept,
            "detections": dets_out,
        }
    finally:
        cap.release()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Offline local .avi ball tracking (V9 shadow).")
    ap.add_argument("video")
    ap.add_argument("--cutoff", required=True, help="timezone-aware ISO draw cutoff (exclusive)")
    ap.add_argument("--video-start", required=True, help="timezone-aware ISO UTC time of frame 0")
    ap.add_argument("--fps", type=float)
    ap.add_argument("--gate", type=float, default=50.0)
    ap.add_argument("--max-missed", type=int, default=2)
    a = ap.parse_args(argv)
    result = analyze(a.video, parse_ts(a.cutoff), parse_ts(a.video_start), a.fps, a.gate, a.max_missed)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
