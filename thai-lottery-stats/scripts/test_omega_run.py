import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import omega_run


def proc(payload, code=0, stderr=""):
    out = payload if isinstance(payload, str) else json.dumps(payload)
    return types.SimpleNamespace(returncode=code, stdout=out, stderr=stderr)


DREAM = {"worlds": 10, "groups": {"A": {"n": 5, "mean_gain": 1.5, "control_gain": 0.5}}}


class TestOmegaRun(unittest.TestCase):
    def test_offline_dream_only(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return proc(DREAM)

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(omega_run.subprocess, "run", side_effect=fake_run), \
                patch.dict(sys.modules, {"omega_council": types.ModuleType("omega_council")}):
            rc = omega_run.run(["--mode", "quick", "--worlds", "10"], project=tmp)
            self.assertEqual(rc, 0)
            out = Path(tmp) / "astra_runtime" / "omega" / "quick_10"
            self.assertEqual(json.loads((out / "dream.json").read_text()), DREAM)
            self.assertFalse((out / "council.json").exists())
            self.assertFalse((out / "lab.json").exists())
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][2:5], ["omega_dream", "--db", str(out / "dream.sqlite")])
            self.assertEqual(calls[0][5:], ["--worlds", "10"])

    def test_online_whitelists_context_and_writes_outputs(self):
        seen = {}
        calls = []
        dream = {"worlds": 10, "groups": {"A": {"n": 5, "mean_gain": 1.5,
                  "control_gain": 0.5, "secret": "drop"}}}

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[2] == "omega_dream":
                return proc(dream)
            self.assertEqual(cmd[2], "omega_lab")
            return proc({"ok": True})

        mod = types.ModuleType("omega_council")

        def fake_council(db, context, mode):
            seen.update(db=db, context=context, mode=mode)
            return {"roles": ["dreamer"], "rounds": 2, "completed": True,
                    "calls": 3, "tokens": 99, "hypotheses": ["h1"]}

        mod.run = fake_council
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(omega_run.subprocess, "run", side_effect=fake_run), \
                patch.dict(sys.modules, {"omega_council": mod}):
            rc = omega_run.run(["--mode", "deep", "--worlds", "10", "--online"], project=tmp)
            out = Path(tmp) / "astra_runtime" / "omega" / "deep_10"
            self.assertEqual(rc, 0)
            self.assertEqual(seen["db"], str(out / "council.sqlite"))
            self.assertEqual(seen["mode"], "deep")
            self.assertEqual(seen["context"], {"worlds": 10, "groups": {
                "A": {"n": 5, "mean_gain": 1.5, "control_gain": 0.5}}})
            self.assertEqual([c[2] for c in calls], ["omega_dream", "omega_lab"])
            self.assertEqual(calls[1][3:5], ["--db", str(out / "lab.sqlite")])
            self.assertIn("--council", calls[1])
            self.assertIn(str(out / "council.json"), calls[1])
            self.assertEqual(json.loads((out / "council.json").read_text())["hypotheses"], ["h1"])
            self.assertEqual(json.loads((out / "lab.json").read_text()), {"ok": True})

    def test_dashboard_publish_only_for_omega_100000000(self):
        mod = types.ModuleType("omega_council")
        mod.run = lambda db, context, mode: {"roles": ["dreamer"], "rounds": 1,
                                             "completed": True, "calls": 1,
                                             "tokens": 1, "hypotheses": ["h1"]}

        def fake_run(cmd, **kwargs):
            if cmd[2] == "omega_dream":
                worlds = int(cmd[cmd.index("--worlds") + 1])
                return proc({"worlds": worlds, "groups": DREAM["groups"]})
            return proc({"ok": True})

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(omega_run.subprocess, "run", side_effect=fake_run), \
                patch.dict(sys.modules, {"omega_council": mod}):
            parent = Path(tmp) / "astra_runtime" / "omega"
            rc = omega_run.run(["--mode", "omega", "--worlds", "10", "--online"], project=tmp)
            self.assertEqual(rc, 0)
            for name in ("dream.json", "council.json", "lab.json"):
                self.assertFalse((parent / name).exists())
            rc = omega_run.run(["--mode", "omega", "--worlds", "100000000", "--online"], project=tmp)
            self.assertEqual(rc, 0)
            out = parent / "omega_100000000"
            for name in ("dream.json", "council.json", "lab.json"):
                self.assertEqual(json.loads((parent / name).read_text()),
                                 json.loads((out / name).read_text()))

    def test_incomplete_council_exits_for_resume(self):
        calls = []
        mod = types.ModuleType("omega_council")
        mod.run = lambda db, context, mode: {"roles": [], "rounds": 1, "completed": False,
                                            "calls": 1, "tokens": 3, "hypotheses": []}

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return proc(DREAM)

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(omega_run.subprocess, "run", side_effect=fake_run), \
                patch.dict(sys.modules, {"omega_council": mod}):
            rc = omega_run.run(["--mode", "omega", "--worlds", "10", "--online"], project=tmp)
            out = Path(tmp) / "astra_runtime" / "omega" / "omega_10"
            self.assertEqual(rc, 3)
            self.assertTrue((out / "council.json").exists())
            self.assertFalse((out / "lab.json").exists())
            self.assertEqual([c[2] for c in calls], ["omega_dream"])

    def test_rejects_nonfinite_dream_and_locks(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return proc('{"worlds": 10, "groups": {"A": {"n": 1, "mean_gain": NaN, "control_gain": 0}}}')

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(omega_run.subprocess, "run", side_effect=fake_run):
            rc = omega_run.run(["--mode", "quick", "--worlds", "10"], project=tmp)
            out = Path(tmp) / "astra_runtime" / "omega" / "quick_10"
            self.assertEqual(rc, 1)
            self.assertFalse((out / "dream.json").exists())
            with open(out / ".lock", "a") as held:
                self.assertTrue(omega_run._lock(held))
                self.assertEqual(omega_run.run(["--mode", "quick", "--worlds", "10"], project=tmp), 75)
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
