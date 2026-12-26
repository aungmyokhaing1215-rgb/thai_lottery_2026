# Agent skills for thai_3up_importer

## Project context

- Build and maintain a Python desktop application using PySide6 and MySQL Connector/Python.
- Keep database access in `db/repository.py`, archive parsing in `services/archive_extractor.py`, and UI/background work in `ui/`.
- Use `.env.example` for configuration documentation. Never commit `.env` credentials or other secrets.

## Implementation practices

- Use parameterized `%s` placeholders for all SQL values. SQL identifiers cannot be parameterized; validate and quote them before dynamic DDL.
- Keep MySQL connections and cursors scoped to an operation and close them on both success and failure. Roll back failed writes and surface errors.
- Keep archive parsing pure and testable without MySQL. Preserve leading zeroes in six-digit First Prize values and three-digit 3UP values.
- Keep import work off the UI thread, report progress, and retain cooperative cancellation.
- Keep benchmark database reads and walk-forward evaluation off the UI thread. Use run IDs/cancellation guards so stale results cannot replace newer parameter runs.
- Keep benchmark audit rows prior-only: construct ranks and previews from state before adding the evaluated draw, and preserve the strict `draw_date < target_date` boundary.
- Keep coverage scanning descriptive rather than authoritative: flag long date gaps and suspicious dates, but account for Thai GLO holiday shifts and never label an estimated standard 1st/16th slot as a confirmed missing draw.
- Keep sub-period drift evaluation chronological and prior-only. Reuse the walk-forward scoring state/metrics, mark periods with too few held-out draws `insufficient_data`, and do not change existing benchmark math or CLI defaults.
- Run coverage and drift calculations in the existing benchmark worker; preserve the UI thread, run-ID stale-result guard, dark-blue theme, and high-contrast table selection.
- Treat lottery benchmark metrics as historical experiments, not predictions. Keep the disclaimer, random-baseline comparison, multiple-comparisons caveat, and reproducible raw report visible in the UI.
- Treat PartialMatch@2 positional and unordered-multiset rates as baseline comparisons only; keep them labeled as not predictive and compare them with the approximate uniform reference.
- Keep MRR as a descriptive comparison metric alongside Hit@K, log-loss, and Brier, with its uniform reference explicit.
- Label the Watchlist Ranker Probability as uncalibrated softmax over all 1,000 codes from the raw ranker score, never as a prediction or win probability.
- Keep the `logistic_ml` ranker (online L2-regularized factorized multinomial logistic regression with three scikit-learn digit-position models over prior-only global, rolling, transition and calendar digit features) strictly walk-forward: build features only from history before the target draw, score the target before updating the model, and update only after the draw has been evaluated. Batch delayed updates may only use already-scored draws. It is an experimental baseline comparison, not a prediction claim or gambling advice.
- Keep the `random_forest`, `xgboost`, and `catboost` rankers in `models/` as digit-position models over the same prior-only features. Strictly prior-only: periodic retraining and blockwise scoring may use only draws before each scored target (the 150-row training cap may only take the most recent prior rows); never train on the target or future draws. Preserve leading zeros by scoring through the 1000-entry digit table, not by integer collapse.
- Keep `MODEL_NAMES`, `ranker_top_k()`, `build_next_draw_watchlist()`, comparison/report output, and the watchlist tabs/copy/CSV exports in sync with all six rankers (heuristic, statistical_ml, logistic_ml, random_forest, xgboost, catboost) plus the uniform reference. The `catboost` ranker uses native CatBoost when installed and otherwise falls back to scikit-learn HistGradientBoosting, with the reason text labeling the fallback; keep the `catboost` key stable in both cases.
- Keep tree/boosting training configurations lightweight (small trees, capped recent training rows, periodic retraining) so walk-forward and watchlist runs remain responsive in the background worker; add unit tests for prior-only behavior, zero-padded top codes, and all-watchlist-table row counts when changing them.
- Never judge a model from a single draw or a small sample. Require at least `MIN_BENCHMARK_OBSERVATIONS` (30) held-out chronological draws before issuing any nominal above/below/inconclusive verdict; below that, show `INSUFFICIENT DRAWS` in the UI/report/analyst payload and state that no model verdict can be made yet.
- Keep `logistic_ml` as the only scikit-learn-backed ranker; do not change the existing `heuristic` or `statistical_ml` math, CLI defaults, or remove the uniform reference when extending it.
- Keep feature ablation in `services/feature_ablation.py` on the same chronological outer folds with strict prior-only feature building; compare baseline vs each new group vs all-new against the uniform reference, and never change production feature defaults based on ablation without out-of-sample validation.
- Fit probability calibration temperatures only on out-of-sample prior validation draws before the latest target (never on the target or future draws); store per-model temperatures/entropy on `NextDrawWatchlist`, keep ranking unchanged, and keep the uncalibrated/not-a-prediction caveat visible.
- Keep block-bootstrap/sign-flip diagnostics and drift-stability summaries exploratory and clearly labeled (not multiple-comparison corrected); expose them in report/diagnostics without turning them into a prediction claim.
- Keep the Watchlist Diagnostics view (consensus/overlap, calibrated Top-K mass vs uniform `K × 0.10%`, entropy vs `ln(1000)`, latest per-model benchmark table, and conclusion badge) in sync with the active Top-K and latest run, including `INSUFFICIENT DRAWS` gating when held-out draws < 30.
- Keep the next-draw watchlist tabs (Heuristic, Statistical ML, Logistic ML, Random Forest, XGBoost, CatBoost) and their copy/CSV exports in sync with the rankers.
- Keep the Ollama analyst layer local-only (stdlib HTTP to `OLLAMA_BASE_URL`, default `http://127.0.0.1:11434`), send only the compact benchmark summary JSON, and never include `.env`, database credentials, or raw archive contents.
- The analyst must always fall back to the deterministic Burmese summary when Ollama is unreachable, no suitable completion model is installed (`OLLAMA_MODEL` override allowed), the request fails, or the response is empty or lacks Burmese text. Surface the warning in the UI.
- Keep the analyst prompt and fallback explicit that the output is historical exploratory commentary only, not a prediction, not a win probability, not gambling advice, and that nominal p-values are uncorrected for multiple comparisons; do not recommend lottery numbers.
- Retain each benchmark parameter set and its report for the current session so selecting a prior run restores its comparison, audit, and report views.
- Preserve existing UI-facing repository methods when adding or renaming APIs; update direct callers together.
- Keep exported 3UP data limited to `draw_date`, `first_prize_6d`, and `prize_3up`.
- Seed legacy estimated-date CSV rows only through `LotteryRepository.import_legacy_csv()` / `python -m db.seed_legacy_3up`: validate dates strictly `<= 2006-12-16`, six/three digit codes and non-empty `source_ref`, use `INSERT IGNORE` (never upsert), and log/report total/valid/inserted/ignored/duplicates/invalid/skipped counts.
- Load all stored DB rows by default for benchmark, drift, watchlist, ranker_top_k, coverage, and feature-ablation reads (including legacy rows); automatically include newly imported draws such as the next draw after 2027-01-01 (1390 as of the current 1389 stored rows). Keep `source_ref`/`include_legacy` filters available for explicit subsets; rows without `source_ref` are treated as verified. Never hardcode the row count or the latest draw date.

## Validation

- Use the project's configured Python environment.
- Run all unit tests with `python -m unittest discover -s tests`.
- Run `python -m compileall services db ui tests` after Python changes.
- Database behavior should be unit-tested with a mocked connector; do not require production credentials for tests.
- Test benchmark audit rankings against a strictly prior-only reference and verify parameter-run selection, filtering, and stale-worker suppression.
- Test coverage estimates against ordinary 1st/16th schedules and holiday-shift examples; test drift periods for strict prior-only behavior and insufficient-data labeling.
