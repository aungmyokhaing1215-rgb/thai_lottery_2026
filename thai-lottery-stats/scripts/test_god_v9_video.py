"""Offline synthetic moving-balls tests for V9 video tracking."""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import god_v9_video as v

try:
    import numpy as np
except ImportError:
    np = None


class TestValidation(unittest.TestCase):
    def test_timezone_required(self):
        with self.assertRaises(ValueError):
            v.parse_ts("2026-01-01T00:00:00")

    def test_local_avi_only(self):
        with self.assertRaises(ValueError):
            v.local_avi("https://example.com/balls.avi")
        with self.assertRaises(ValueError):
            v.local_avi("//server/share/balls.avi")
        with self.assertRaises(ValueError):
            v.local_avi("\\\\server\\share\\balls.avi")
        with self.assertRaises(ValueError):
            v.local_avi("balls.mp4")


@unittest.skipIf(v.cv2 is None or np is None, "opencv-python/numpy not installed")
class TestSyntheticBalls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clip = Path(self.tmp.name) / "balls.avi"
        w = v.cv2.VideoWriter(str(self.clip), v.cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (160, 120))
        self.assertTrue(w.isOpened())
        for f in range(10):
            img = np.zeros((120, 160, 3), np.uint8)
            v.cv2.circle(img, (20 + 5 * f, 30), 6, (255, 255, 255), -1)
            v.cv2.circle(img, (130 - 5 * f, 90), 6, (255, 255, 255), -1)
            w.write(img)
        w.release()

    def test_tracks_ids_and_exclusive_cutoff(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        cutoff = start + timedelta(seconds=3 / 10)
        res = v.analyze(self.clip, cutoff, start, fps_override=10)
        self.assertEqual(res["frames_kept"], 3)
        self.assertEqual(res["provenance"]["cutoff_inclusive"], False)
        self.assertEqual(res["provenance"]["backend"], "CAP_OPENCV_MJPEG")
        self.assertIn("video_start", res["provenance"])
        self.assertTrue(res["provenance"]["source"].endswith(".avi"))
        self.assertIn("no physical or causal claims", res["claims"])
        by_frame, xs = {}, {1: [], 2: []}
        for d in res["detections"]:
            by_frame.setdefault(d["frame"], set()).add(d["ball_id"])
            xs[d["ball_id"]].append(d["x"])
        self.assertEqual(set(by_frame), {0, 1, 2})
        self.assertTrue(all(ids == {1, 2} for ids in by_frame.values()))
        for vals in xs.values():
            steps = [b - a for a, b in zip(vals, vals[1:])]
            self.assertTrue(all(s > 4 for s in steps) or all(s < -4 for s in steps))
        last = max(datetime.fromisoformat(d["draw_time"]) for d in res["detections"])
        self.assertLess(last, cutoff)

    def test_rejects_video_start_at_or_after_cutoff(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            v.analyze(self.clip, start, start, fps_override=10)
        with self.assertRaises(ValueError):
            v.analyze(self.clip, start, start + timedelta(seconds=1), fps_override=10)


if __name__ == "__main__":
    unittest.main()
