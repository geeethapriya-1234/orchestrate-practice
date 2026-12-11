# FinPilot — Buy or Wait?

**A local-first financial decision agent with a Streamlit dashboard, 90-day cash-flow forecasting, plan verification, evaluation, and an auditable run workflow.**

This repository is the participant's implementation for the HackerRank Orchestrate September 2026 **Buy or Wait?** practice challenge. Official challenge rules and participant-facing data are sourced from the public organizer repository; FinPilot's implementation is separate and does not copy organizer solution code.

> **Contest status:** the September 2026 event has closed. This project is a reproducible reference and practice implementation; it cannot enter the closed event and does not guarantee a leaderboard result.

## One-time Windows setup

1. Download this project's ZIP and extract it to a normal folder such as `D:\Projects\FinPilot_Professional`.
2. Install Python 3.11+ and Git for Windows. During Python setup, enable **Add Python to PATH**.
3. Double-click **`START_FINPILOT.bat`**.

The launcher automatically:

- Locates an existing complete official challenge dataset on your PC, or clones the public organizer repository if one is not already available.
- Clones your participant repository, `geeethapriya-1234/orchestrate-practice`, to `D:\Projects\orchestrate-practice` when `D:\Projects` exists (otherwise to your user Projects folder).
- Copies the official CSV dataset and PNG evidence, challenge rules, and this FinPilot implementation into one clean repository layout.
- Creates an isolated `.venv`, installs the free Streamlit dashboard dependency, runs the regression tests, processes every request, runs the public-sample benchmark, and creates the code-only `code.zip`.
- Commits and pushes the project to your GitHub repository, then starts the dashboard in a separate window.

The first run needs internet for GitHub access and dependency installation. GitHub may ask you to authenticate before the push. No API keys, paid models, hosted AI calls, or banking connections are used.

## After setup

Open the local repository folder and use:

- `run_windows.bat` — rerun tests, all predictions, public benchmark, validation and `code.zip` generation.
- `launch_dashboard.bat` — launch the dashboard at `http://localhost:8501`.

The generated artifacts are in the repository root:

- `output.csv` — one prediction per request.
- `code.zip` — code-only challenge submission package; dataset and runtime caches are excluded.
- `log.txt` — development notes plus the latest local run command transcript.
- `code/evaluation/evaluation_report.md` — structural checks and output counts.
- `code/evaluation/sample_benchmark.md` — public-sample comparison.
- `code/evaluation/usage_report.md` — actual model/token/cost usage (zero hosted calls for this implementation).

## Repository layout

```text
orchestrate-practice/
├── AGENTS.md                      # official challenge execution/submission rules
├── problem_statement.md           # official problem specification
├── challenge_reference/          # official README reference
├── dataset/
│   ├── *.csv                      # participant-facing challenge data
│   └── media/images/*.png          # local image evidence
├── code/
│   ├── main.py                    # batch prediction entry point
│   ├── finance_agent.py           # local multi-stage decision engine
│   ├── dashboard.py               # Streamlit dashboard
│   ├── package_submission.py      # creates code.zip
│   ├── tests/                     # regression tests
│   └── evaluation/                # generated run reports
├── output.csv
├── code.zip
├── log.txt
├── AI_INTERVIEW_PREP.md
├── ROADMAP.md
├── run_windows.bat
└── launch_dashboard.bat
```

## Decision pipeline

1. **Evidence Agent:** reads ledger records, related messages and image metadata; identifies confirmed income, commitments, cancellations, internal transfers and optional local image OCR.
2. **Forecast Agent:** projects cash flow across the 90-day horizon and converts currencies only using supplied dated exchange-rate data.
3. **Payment Planner:** evaluates full, partial, installment, wait and not-recommended paths using allowed payment options.
4. **Safety Verifier:** simulates balances over the forecast horizon and enforces the user's preferred minimum balance.
5. **Explanation Agent:** returns a structured recommendation with a concise explanation and required output fields.

Core financial decisions use Python's standard library. The dashboard uses free Streamlit. Optional image OCR can be enabled with `requirements-ocr.txt` plus a locally installed Tesseract binary; it is not required to run the pipeline.

## Evaluation notes

The public sample benchmark is useful for diagnosing the agent but is not a substitute for hidden-ground-truth evaluation. Passing unit tests and structural validation does not guarantee prediction accuracy. Review the run-generated reports before relying on a recommendation. Ambiguous or missing evidence should be treated conservatively rather than invented.

## Original public challenge source

https://github.com/interviewstreet/hackerrank-orchestrate-september26
