# FinPilot — Buy or Wait?

A local-first financial affordability decision agent built for the HackerRank Orchestrate September 2026 "Buy or Wait?" practice challenge.

**This repository is the participant's project repository.** The challenge rules and public dataset are mirrored from the official HackerRank organization repository; FinPilot is the separate participant implementation.

## Repository contents

- `dataset/` — official participant-facing CSVs and PNG evidence.
- `problem_statement.md`, `AGENTS.md` — official challenge specification and run/submission rules.
- `code/` — FinPilot implementation, tests, evaluation, and dashboard.
- `output.csv` — generated predictions after running the pipeline.
- `code.zip` — code-only submission archive (no dataset or runtime caches).
- `AI_INTERVIEW_PREP.md`, `ROADMAP.md` — interview preparation and build roadmap.

## Run on Windows

1. Install Python 3.11+ and Git for Windows.
2. Clone this repository:
   ```bat
   git clone https://github.com/geeethapriya-1234/orchestrate-practice.git
   cd orchestrate-practice
   ```
3. Run the pipeline:
   ```bat
   run_windows.bat
   ```
4. Start the dashboard:
   ```bat
   launch_dashboard.bat
   ```

The project uses local deterministic Python logic. No API keys, paid services, hosted model calls, or live banking connections are required.

## Prediction schema

`request_id, amount_safe_to_pay, affordability_status, recommended_payment_method, payment_plan, earliest_date_for_full_payment, spending_changes_needed, decision_explanation`

## Evaluation

The pipeline includes regression tests, structural output validation, and a public-sample comparison. Passing these checks does not guarantee hidden-set accuracy or a leaderboard result. Inspect `code/evaluation/` after each run.

## Original challenge source

Official public challenge materials: https://github.com/interviewstreet/hackerrank-orchestrate-september26

The September 2026 event is complete. This repository is a reproducible practice/reference project, not an active contest entry.
