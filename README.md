# Thai 3UP Importer

A PySide6 desktop application for importing First Prize results from a local
[`vicha-w/thai-lotto-archive`](https://github.com/vicha-w/thai-lotto-archive)
clone into MySQL. The app derives 3UP from the last three digits of the
six-digit First Prize and preserves leading zeroes.

## Requirements

- Python 3.10 or newer
- MySQL Server 8.0 or newer (or a compatible MySQL server)
- A local archive clone, or supported archive data files (`.csv`, `.json`,
  `.jsonl`, or `.txt`)

## Local setup (Windows PowerShell)

Run these commands from the project directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set the connection values for your MySQL server:

```dotenv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your-local-mysql-password
MYSQL_DATABASE=thai_lottery
MYSQL_CONNECT_TIMEOUT=10
```

Keep `.env` private and do not commit real credentials.

### Create the database and table

The **Test MySQL** button verifies connectivity; it does not create database
objects. Create the database and apply the project schema once before importing.
If the MySQL command-line client is on `PATH`, run:

```powershell
mysql -h 127.0.0.1 -P 3306 -u root -p -e "CREATE DATABASE IF NOT EXISTS thai_lottery;"
Get-Content .\db\schema.sql -Raw | mysql -h 127.0.0.1 -P 3306 -u root -p thai_lottery
```

Enter the MySQL password when prompted. Alternatively, create a database named
`thai_lottery` and run [`db/schema.sql`](db/schema.sql) in MySQL Workbench. If
you chose a different database name, make `.env` and the schema command agree.

## Run the application

```powershell
python app.py
```

1. Click **Test MySQL** to verify connectivity, or **Setup database** to opt in to
   creating the configured database and table. Setup creates `MYSQL_DATABASE` and
   applies [`db/schema.sql`](db/schema.sql); confirm the badge reports MySQL ready.
2. Choose the root folder of the archive clone, or select a supported data file.
3. Click **Extract & Import 3UP**. Scanning, parsing and batched upserts run in
   a background thread; progress and warnings appear in the log panel.
4. Filter results by draw year or 3UP. Use **Export CSV** or **Export JSON** to
   save `draw_date`, `first_prize_6d`, and `prize_3up`.

The importer reads the archive's per-draw TXT files (`FIRST` line, date in the
filename), as well as compatible CSV, JSON, JSONL and TXT input. It normalizes
ISO and Thai dates, converts Buddhist Era years to Gregorian years, skips
malformed rows and duplicate draw dates in the import batch, and upserts by
`draw_date`.

Legacy estimated-date rows (`1969-01-01` through `2006-12-16`,
`source_ref = calendar_1969_2006_estimated_date`) are seeded separately and
never overwrite verified rows:

```powershell
python -m db.seed_legacy_3up db\thai_lottery_3up_1969_2006.csv
```

The seeder validates dates strictly `<= 2006-12-16`, six-digit First Prize,
three-digit 3UP and non-empty `source_ref`, uses `INSERT IGNORE`, is idempotent
on re-import, and reports total/valid/inserted/ignored/duplicates/invalid/skipped
counts. Database queries can filter by `source_ref`. Benchmark, drift,
watchlist, coverage and feature-ablation layers load **all stored DB rows by
default** (currently both verified and legacy sources) and automatically pick
up newly imported draws; pass `source_ref=DEFAULT_SOURCE_REF` (or a specific
source/CLI `--source-ref`) only when a subset is explicitly wanted.

## Experimental benchmark

An optional historical benchmark compares a uniform random reference with a
heuristic ranker (prior 3UP frequency, lagged/rolling digit statistics, draw
month, and day-of-month), a smoothed empirical lag-1/digit-class model, an
experimental online L2-regularized factorized multinomial logistic regression
ranker (scikit-learn; three digit-position models over prior-only global,
rolling, transition, and calendar features), and three digit-position
tree/boosting rankers under `models/`: Random Forest (scikit-learn), XGBoost,
and CatBoost. The CatBoost ranker uses native CatBoost when its wheel is
installed; otherwise it falls back to scikit-learn HistGradientBoosting and
labels that fallback in the watchlist reason. Tree/boosting models retrain
periodically on strictly prior draws (at most the most recent 150 prior
feature rows per position) and score held-out draws in blocks using only the
model trained before each block. It uses an expanding-window walk-forward
evaluation: every tested draw is scored using only earlier draws, and learned
models are updated only after the draw has been scored. It is an experiment,
not a prediction feature or gambling advice, and a historical result does not
imply future performance. A model is never judged from a single draw or a very
small sample: at least 30 held-out draws are required before any nominal
above/below/inconclusive verdict is shown; fewer draws display
`INSUFFICIENT DRAWS` and the report/analyst state that no model verdict can be
made yet.

Exploratory diagnostics include block-bootstrap Hit@10 confidence checks and
block sign-flip log-loss improvement tests (in the raw report and the
**Watchlist Diagnostics** view), plus drift-stability min/max/range summaries
across evaluated 5-year periods. Feature ablation lives in
`python -m services.feature_ablation` (or `run_feature_ablation()`): it compares
the baseline digit-position logistic feature set against adding
`exp_recency`, `prev_digits`, and `digit_gap` on the same chronological outer
folds. Watchlist probabilities are temperature-scaled using only validation
draws before the latest target when at least 30 validation draws exist; the
Watchlist Diagnostics view compares Top-K probability mass with the uniform
`K × 0.10%` reference alongside per-model entropy (uniform `ln(1000) ≈ 6.908`)
and a top-K consensus/overlap table. All of these remain exploratory and do
not establish predictive edge.

After setting up the database, run:

```powershell
python -m services.ml_benchmark
```

By default, the first 100 chronological draws are initial history and every
later draw is evaluated at K=10, 25, 50, and 100. `--min-history` and
`--rolling-window` can adjust those settings. The report includes Hit@K,
log-loss, multiclass Brier score, MRR (mean reciprocal rank with a uniform
reference of about 0.0075), and an approximate binomial sanity check;
nominal p-values are not corrected for multiple comparisons. Nominal
deviations are labeled above chance (uncorrected) or below chance (no edge) so
a below-chance result is not mistaken for predictive value.

The report also includes PartialMatch@2 baseline rates for each ranker at K=10,
25, 50, and 100: the share of draws where any Top-K code shares at least two
digits with the actual 3UP, measured both positionally (same digit position)
and as unordered multiset overlap. Approximate uniform-random reference rates
are shown alongside them. These partial-match figures are baseline comparisons
only, not prediction claims or gambling advice; the **Actual vs. Ranker Audit**
tab shows the per-draw maxima for the selected Audit K.

Use `--drift-years 5` (the default) to append chronological sub-period metrics
for Hit@10, log-loss, and Brier score; periods with too few held-out draws are
marked `insufficient_data`. Use `--check-coverage` for a concise date-coverage
summary. Coverage gaps and estimated missing standard 1st/16th slots are review
signals only: Thai GLO holiday shifts (including dates around Dec 30, Jan 1,
May 2, and Dec 17) can make a long interval legitimate, and estimated slots
are not proof of missing imports.

The same benchmark is available in the desktop app's **Walk-Forward Benchmark**
tab. Its database fetch and evaluation run in a background thread; the tab
displays the comparison, parameter-run history, and prior-only actual-vs-ranker
audit tables, plus the raw report. Select a saved parameter run to restore its
views, filter the audit by date or 3UP, inspect a draw's prior-only Top-10
context, and export the report as `.txt` or visible audit rows as CSV. Optional
auto-run is off by default and debounced when enabled. The **Comparison**
view shows Hit@K, PartialMatch@2 positional and unordered multiset rates,
log-loss, Brier, and MRR with uniform reference rows. The **Next-Draw
Watchlist** view shows separate heuristic, statistical-ML, logistic-ML,
Random Forest, XGBoost, and CatBoost desk-research rankings from the full
stored history, with a tentative standard draw date, copy, and CSV export.
Top-K selection (10/25/50) applies to every ranker tab. Its Ranker
Probability column is softmax over all 1,000
codes from the raw ranker score; it is uncalibrated and must not be read as a
win probability or prediction. Its warning remains explicit: this is historical
ranking only, not a prediction or gambling advice; verify the official GLO
schedule.
The **Coverage & Gaps** and **Sub-Period Drift** views use the same fetched
chronological rows and are computed in the benchmark worker. Coverage findings
are advisory; drift metrics score each held-out draw using only strictly earlier
draws and identify periods with insufficient evaluation data.

The **Analyst (Ollama)** view is an optional local-only layer that sends a
compact benchmark summary JSON to `http://127.0.0.1:11434` and asks the local
Ollama model for a concise Burmese explanation. Set `OLLAMA_MODEL` to choose a
chat-capable local model (auto-selection skips OCR/vision and sub-0.5B models)
and `OLLAMA_BASE_URL` to override the endpoint. The response is accepted only
if it contains Burmese text; otherwise, when Ollama is unreachable or no
suitable model is installed, a deterministic Burmese summary is shown with an
explicit warning. No database credentials or raw archive contents are sent,
and the analyst output is exploratory commentary only, not a prediction or
gambling advice.

## Tests

Run the offline unit tests (the repository tests use a mocked MySQL connector):

```powershell
python -m unittest discover -s tests -v
```

Optional syntax/bytecode check:

```powershell
python -m compileall config.py db services ui tests
```

## Project layout

See [`project_Structure.md`](project_Structure.md) for the module map. Runtime
dependencies are listed in [`requirements.txt`](requirements.txt); pandas is
not needed for the current CSV/JSON/TXT importer.

## Troubleshooting

- **MySQL unavailable:** confirm the server is running, the host and port are
  reachable, and the credentials in `.env` are correct.
- **Database/table not found:** create `thai_lottery` and apply `db/schema.sql`
  using the setup steps above.
- **No records found:** choose the archive root or a supported data file, and
  confirm the data includes a date and a First Prize value.
- **Import/export errors:** inspect the progress log or the displayed error;
  database and filesystem errors are surfaced instead of silently ignored.
