"""Synthetic tests for the OMEGA council debate snapshot view."""
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

import omega_status


ROLES = [
    "frequentist_statistician",
    "bayesian_statistician",
    "experimental_designer",
    "multiple_testing_analyst",
    "power_and_effect_analyst",
    "ml_theorist",
    "sequence_modeler",
    "feature_and_signal_engineer",
    "calibration_specialist",
    "leakage_auditor",
    "pattern_miner",
    "time_series_analyst",
    "regime_detector",
    "anomaly_hunter",
    "null_hypothesis_critic",
    "p_hacking_critic",
    "selection_bias_critic",
    "replication_judge",
    "evidence_synthesizer",
    "exploratory_verdict_judge",
]


class LiveDebateTests(unittest.TestCase):
    def setUp(self):
        self._root_patch = tempfile.TemporaryDirectory()
        self.addCleanup(self._root_patch.cleanup)
        self.root = Path(self._root_patch.name)
        self.original_root = omega_status.ROOT
        omega_status.ROOT = self.root
        self.addCleanup(setattr, omega_status, "ROOT", self.original_root)

        fake = types.ModuleType("omega_council")
        fake.ROLES = tuple(ROLES)
        self.previous_module = sys.modules.get("omega_council")
        sys.modules["omega_council"] = fake
        self.addCleanup(self._restore_module)

        self.db_path = (
            self.root
            / "astra_runtime"
            / "omega"
            / "omega_100000000"
            / "council.sqlite"
        )

    def _restore_module(self):
        if self.previous_module is None:
            sys.modules.pop("omega_council", None)
        else:
            sys.modules["omega_council"] = self.previous_module

    def _make_db(self):
        self.db_path.parent.mkdir(parents=True)
        connection = sqlite3.connect(self.db_path)
        connection.execute(
            "CREATE TABLE omega_usage (context TEXT, calls INTEGER, tokens INTEGER)"
        )
        connection.execute(
            "CREATE TABLE omega_votes (context TEXT, round INTEGER, role TEXT, vote TEXT)"
        )
        return connection

    def _add_usage(self, connection, context, calls=7, tokens=11):
        connection.execute(
            "INSERT INTO omega_usage (context,calls,tokens) VALUES (?,?,?)",
            (context, calls, tokens),
        )

    def _add_votes(self, connection, context, round_number, roles, vote="support"):
        connection.executemany(
            "INSERT INTO omega_votes (context,round,role,vote) VALUES (?,?,?,?)",
            [(context, round_number, role, vote) for role in roles],
        )

    def test_missing_tables_are_graceful(self):
        self.db_path.parent.mkdir(parents=True)
        sqlite3.connect(self.db_path).close()
        result = omega_status.snapshot()
        self.assertEqual(result["council"]["completed"], False)
        self.assertNotIn("debate", result["council"])

    def test_invalid_rows_are_ignored(self):
        connection = self._make_db()
        self.addCleanup(connection.close)
        self._add_usage(connection, "ctx-a")
        rows = [
            ("ctx-a", 1, ROLES[0], "support"),
            ("ctx-a", 1, ROLES[1], "reject"),
            ("ctx-a", 1, ROLES[2], "abstain"),
            ("ctx-a", 1, ROLES[3], "maybe"),
            ("ctx-a", 1, ROLES[4], None),
            ("ctx-a", 1, ROLES[5], "SUPPORT"),
            ("ctx-a", 1, "intruder", "support"),
            ("ctx-a", 1, None, "support"),
            ("ctx-a", 0, ROLES[6], "support"),
            ("ctx-a", 11, ROLES[7], "support"),
            ("ctx-a", "oops", ROLES[8], "support"),
            ("ctx-a", None, ROLES[9], "support"),
            ("ctx-a", 2, ROLES[0], "reject"),
        ]
        connection.executemany(
            "INSERT INTO omega_votes (context,round,role,vote) VALUES (?,?,?,?)", rows
        )
        connection.commit()
        result = omega_status.snapshot()
        debate = result["council"]["debate"]
        self.assertEqual(len(debate), 10)
        self.assertEqual([item["round"] for item in debate], list(range(1, 11)))
        self.assertEqual(
            debate[0]["votes"],
            {
                ROLES[0]: "support",
                ROLES[1]: "reject",
                ROLES[2]: "abstain",
            },
        )
        self.assertEqual(debate[1]["votes"], {ROLES[0]: "reject"})
        self.assertEqual(debate[2]["votes"], {})
        self.assertEqual(result["council"]["roles"], 3)
        self.assertEqual(result["council"]["rounds"], 0)
        self.assertEqual(result["council"]["completed"], False)
        for item in debate:
            self.assertEqual(set(item), {"round", "votes"})
            for vote in item["votes"].values():
                self.assertIn(vote, ("support", "reject", "abstain"))
        self.assertNotIn("ctx-a", str(result))

    def test_incomplete_debate_marks_missing_votes_as_waiting(self):
        connection = self._make_db()
        self.addCleanup(connection.close)
        self._add_usage(connection, "ctx-a")
        self._add_votes(connection, "ctx-a", 1, ROLES[:4])
        self._add_votes(connection, "ctx-a", 2, ROLES[:2], "reject")
        self._add_votes(connection, "ctx-a", 3, ROLES[:1], "abstain")
        connection.commit()
        result = omega_status.snapshot()
        debate = result["council"]["debate"]
        self.assertEqual(len(debate), 10)
        self.assertEqual(set(debate[0]["votes"]), set(ROLES[:4]))
        self.assertEqual(set(debate[1]["votes"]), set(ROLES[:2]))
        self.assertEqual(set(debate[2]["votes"]), set(ROLES[:1]))
        self.assertEqual(debate[3]["votes"], {})
        self.assertEqual(result["council"]["roles"], 4)
        self.assertEqual(result["council"]["rounds"], 0)
        self.assertEqual(result["council"]["completed"], False)

    def test_only_latest_context_is_exposed(self):
        connection = self._make_db()
        self.addCleanup(connection.close)
        self._add_usage(connection, "ctx-old")
        self._add_usage(connection, "ctx-new")
        self._add_votes(connection, "ctx-old", 1, ROLES[:20], "support")
        self._add_votes(connection, "ctx-new", 1, ROLES[:2], "abstain")
        connection.commit()
        result = omega_status.snapshot()
        debate = result["council"]["debate"]
        self.assertEqual(debate[0]["votes"], {ROLES[0]: "abstain", ROLES[1]: "abstain"})
        self.assertEqual(result["council"]["roles"], 2)
        self.assertEqual(result["council"]["rounds"], 0)
        self.assertEqual(result["council"]["completed"], False)
        self.assertNotIn("ctx-old", str(result))
        self.assertNotIn("ctx-new", str(result))

    def test_full_debate_is_completed(self):
        connection = self._make_db()
        self.addCleanup(connection.close)
        self._add_usage(connection, "ctx-full")
        choices = ("support", "reject", "abstain")
        for round_number in range(1, 11):
            for index, role in enumerate(ROLES):
                connection.execute(
                    "INSERT INTO omega_votes (context,round,role,vote) VALUES (?,?,?,?)",
                    ("ctx-full", round_number, role, choices[index % 3]),
                )
        connection.commit()
        result = omega_status.snapshot()
        debate = result["council"]["debate"]
        self.assertEqual(len(debate), 10)
        for round_number, item in enumerate(debate, 1):
            self.assertEqual(item["round"], round_number)
            self.assertEqual(item["votes"], {
                role: choices[index % 3] for index, role in enumerate(ROLES)
            })
        self.assertEqual(result["council"]["roles"], 20)
        self.assertEqual(result["council"]["rounds"], 10)
        self.assertEqual(result["council"]["completed"], True)
        self.assertEqual(result["council"]["calls"], 7)
        self.assertEqual(result["council"]["tokens"], 11)


if __name__ == "__main__":
    unittest.main()
