# thai_3up_importer project structure

```text
thai_3up_importer/
├── app.py                         # Desktop application entry point
├── config.py                      # MySQL settings from environment variables / .env
├── .env.example                   # Example local database configuration
├── requirements.txt               # Runtime dependencies; pandas is optional
├── README.md                      # Local setup, MySQL setup, run and test instructions
├── project_Structure.md           # Module overview
├── agent.skills.md                # Project-specific implementation guidance
├── db/
│   ├── __init__.py
│   ├── schema.sql                 # Table and index definitions
│   ├── repository.py              # Safe connection/setup, batched upserts, legacy INSERT IGNORE import, filters, analytics and CSV/JSON export
│   ├── seed_legacy_3up.py         # CLI seeder for legacy 1969-2006 estimated-date rows
│   └── thai_lottery_3up_1969_2006.csv  # Legacy estimated-date source CSV (source_ref = calendar_1969_2006_estimated_date)
├── services/
│   ├── __init__.py
│   ├── archive_extractor.py       # Pure First Prize parser, date normalization and structured archive summary
│   └── ml_benchmark.py            # Experimental walk-forward benchmark, audit helpers, desk-research watchlist and CLI
└── ui/
    ├── __init__.py
    ├── workers.py                 # QThread archive import, MySQL connection-test and benchmark/watchlist workers
    ├── benchmark_tab.py           # Walk-forward benchmark, audit, run-history and desk-research watchlist views
    └── main_window.py             # Dark-blue PySide6 tabbed interface, import filters, KPIs and exports
```

## Data flow

1. Select a local `vicha-w/thai-lotto-archive` clone or raw CSV, JSON, JSONL, or TXT file.
2. The pure parser extracts only First Prize values, normalizes Gregorian/Buddhist Era dates, retains leading zeroes, derives 3UP, and returns parsed/skipped counts, warnings, and records.
3. The repository upserts records by `draw_date` into MySQL. The UI displays progress, query results, summary KPIs and filter controls, and can export 3UP records to CSV or JSON.

For local installation, MySQL initialization, application launch and tests, follow [README.md](README.md).
