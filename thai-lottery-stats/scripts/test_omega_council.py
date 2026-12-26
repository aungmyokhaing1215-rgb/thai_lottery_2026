import copy
import json
import tempfile
import unittest
from pathlib import Path

import omega_council as c

def valid():
    return {
        "content": json.dumps({"vote": "reject", "reason": "no edge", "lag": 2, "offset": 0}),
        "usage": {"total_tokens": 3},
    }

def _r(obj):
    return {"content": json.dumps(obj), "usage": {"total_tokens": 3}}

def _u(usage):
    return {"content": json.dumps(BASE), "usage": usage}

BASE = {"vote": "reject", "reason": "no edge", "lag": 2, "offset": 0}
DELETE = object()

def _m(**kw):
    obj = dict(BASE)
    for key, value in kw.items():
        if value is DELETE:
            obj.pop(key, None)
        else:
            obj[key] = value
    return _r(obj)

BAD = [
    ("missing-content", {"usage": {"total_tokens": 3}}),
    ("non-json", {"content": "{", "usage": {"total_tokens": 3}}),
    ("non-object", _r([])),
    ("missing-vote", _m(vote=DELETE)),
    ("bad-vote", _m(vote="maybe")),
    ("missing-reason", _m(reason=DELETE)),
    ("empty-reason", _m(reason="")),
    ("missing-lag", _m(lag=DELETE)),
    ("bad-lag", _m(lag=None)),
    ("missing-offset", _m(offset=DELETE)),
    ("bad-offset", _m(offset="0")),
]

USAGE_BAD = [
    ("missing-usage", {"content": json.dumps(BASE)}),
    ("missing-tokens", _u({})),
    ("bad-tokens", _u({"total_tokens": -1})),
]

class Fake:
    def __init__(self, bad=None):
        self.bad = bad
        self.calls = 0
        self.good = 0

    def __call__(self, prompt, **kwargs):
        self.calls += 1
        if self.bad is not None:
            return copy.deepcopy(self.bad)
        self.good += 1
        return valid()

class TestOmegaCouncil(unittest.TestCase):
    def test_omega_accounting_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "omega")
            fake = Fake()
            r = c.run(path, {}, mode="omega", call=fake)
            self.assertIs(r["completed"], True)
            self.assertEqual(
                (r["roles"], r["rounds"], r["calls"], r["tokens"]),
                (20, 10, 200, 600),
            )
            self.assertEqual(fake.calls, 200)
            before = fake.calls
            again = c.run(path, {}, mode="omega", call=fake)
            self.assertIs(again["completed"], True)
            self.assertEqual(fake.calls, before)

    def test_vote_validation_invalid(self):
        for name, bad in BAD:
            with self.subTest(name=name):
                self.assertIsNone(c._vote(bad))

    def test_usage_validation_invalid(self):
        for name, resp in USAGE_BAD:
            with self.subTest(name=name):
                self.assertEqual(c._total(resp), 0)

    def test_invalid_fail_closed_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "omega")
            fake = Fake(BAD[0][1])
            r = c.run(path, {}, mode="omega", call=fake)
            self.assertIsNot(r.get("completed"), True)
            self.assertGreater(fake.calls, 0)
            self.assertEqual(fake.good, 0)
            fake.bad = None
            r = c.run(path, {}, mode="omega", call=fake)
            self.assertIs(r.get("completed"), True)
            self.assertEqual(fake.good, 200)

if __name__ == "__main__":
    unittest.main()
