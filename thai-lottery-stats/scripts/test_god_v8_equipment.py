import io, json, math, tempfile, unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from scripts import god_v8_equipment as g
H = "machine_id,ball_set_id,draw_date,source_url,announced_at,draw_at,video_url,timestamp_seconds,temperature,humidity\n"
R = "m1,b1,2026-01-01,https://example.test/x,2026-01-01T00:00:00+00:00,2026-01-01T12:00:00Z,https://video.test/v,12.5,20.5,50\n"
class T(unittest.TestCase):
    def run_cli(self, text, outcomes=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "in.csv"; p.write_text(text, encoding="utf-8"); args = [str(p)]
            if outcomes is not None: o = Path(d) / "out.csv"; o.write_text(outcomes, encoding="utf-8"); args += ["--outcomes", str(o)]
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out): code = g.main(args)
            return code, out.getvalue()
    def test_valid_counts(self):
        c, s = self.run_cli(H + R + "m2,b2,2026-01-02,https://example.test/y,2026-01-01T00:00:00Z,2026-01-02T00:00:00Z,,,,\n", "date,prize1\n2026-01-01,001120\n")
        j = json.loads(s)
        self.assertEqual((c, j["equipment"]["m1"]["1"], j["uncertainty"]["draws_without_outcome"]), (0, 2, 1))
        m1 = j["groups"]["machine_id"]["m1"]
        self.assertEqual((m1["n"], m1["positions"]["1"]["n"], m1["positions"]["1"]["counts"]["0"], m1["positions"]["6"]["counts"]["0"]), (1, 1, 1, 1))
        self.assertAlmostEqual(m1["standard_error"], math.sqrt(0.09))
        self.assertIsNone(j["groups"]["machine_id"]["m2"]["standard_error"])
        self.assertEqual(j["groups"]["machine_id"]["m2"]["n"], 0)
        self.assertEqual(j["groups"]["temperature_band"]["20-30"]["n"], 1)
        self.assertEqual(len(j["groups"]["ball_set_id"]["b1"]["positions"]), 6)
    def test_rejects_short_or_bad_numbers(self):
        for prize in ("1120", "0011200", "00112x", "00112 "):
            with self.subTest(prize=prize):
                c, _ = self.run_cli(H + R, "date,prize1\n2026-01-01," + prize + "\n")
                self.assertEqual(c, 2)
    def test_rejects_any_forecast_or_outcome_column(self):
        for col in ("Forecast", "FORECAST_INPUT", "Prediction", "OUTCOME", "Outcome", "RESULT", "prize1"):
            with self.subTest(col=col):
                c, _ = self.run_cli(H.rstrip() + "," + col + "\n" + R.rstrip() + ",1\n")
                self.assertEqual(c, 2)
    def test_bangkok_local_date_must_match(self):
        bad = R.replace("2026-01-01T12:00:00Z", "2026-01-01T18:00:00Z")
        self.assertEqual(self.run_cli(H + bad)[0], 2)
        self.assertEqual(self.run_cli(H + R)[0], 0)
    def test_rejects(self):
        bad = [H + R.replace("https://example.test", "http://x"), H.rstrip() + ",forecast,result\n" + R.rstrip() + ",1,2\n", H + R + R]
        for text in bad:
            with self.subTest(text=text): self.assertEqual(self.run_cli(text)[0], 2)
if __name__ == "__main__": unittest.main()
