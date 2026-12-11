# FinPilot Build and Run Roadmap

## One-time build on Windows

| Step | Action | Expected result |
|---|---|---|
| 1 | Install Python 3.11+ and Git for Windows | `python --version` and `git --version` work |
| 2 | Extract the project ZIP | `START_FINPILOT.bat` is beside `code/` and `scripts/` |
| 3 | Run `START_FINPILOT.bat` | Finds/downloads official data, assembles your repo, creates `.venv` |
| 4 | Automated tests | All tests pass or the script stops and shows the error |
| 5 | Run `code/main.py --benchmark` | Creates predictions and structural evaluation reports |
| 6 | Build `code.zip` | Creates the code-only submission package |
| 7 | Git push | Publishes the project to `geeethapriya-1234/orchestrate-practice` |
| 8 | Dashboard launch | Opens `http://localhost:8501` |

## Repeat after changing code

1. Edit code inside your local `orchestrate-practice` clone.
2. Run `run_windows.bat`.
3. Inspect `output.csv` and the three evaluation reports.
4. Commit and push intentional changes with Git.

## Accuracy improvement priorities

1. Inspect every public-sample mismatch and classify the cause: event parsing, recurring-series inference, effective date, FX conversion, or payment-plan constraints.
2. Add one regression test per resolved edge case.
3. Keep message extraction conservative; do not turn unconfirmed income into guaranteed funds.
4. Verify daily balances, not just end-of-month balance.
5. Check the generated public benchmark after each change and retain a baseline report.

## Submission file checklist

- `code.zip` — only the `code/` source and tests; excludes `dataset/`, virtual environments and caches.
- `output.csv` — generated from every row in `dataset/requests.csv`.
- `log.txt` — development notes and actual build/test/prediction command output.

The September 2026 contest is closed. This roadmap is for reproducibility and future practice, not a claim of eligibility or leaderboard performance.
