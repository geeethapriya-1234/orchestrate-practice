# FinPilot — Buy or Wait? (submission code)

This folder is the runnable source archive for the HackerRank Orchestrate September 2026 `Buy or Wait?` challenge.

## Run

From the official repository root (the folder that contains `dataset/`):

```bash
python code/main.py --benchmark
python -m unittest discover -s code/tests -v
python code/package_submission.py --root .
```

The first command writes `output.csv`, `code/evaluation/evaluation_report.md`, `code/evaluation/usage_report.md`, and `code/evaluation/sample_benchmark.md`. The packager creates `code.zip` from this `code/` directory and excludes Python caches.

For the Streamlit dashboard:

```bash
python -m pip install -r code/requirements.txt
streamlit run code/dashboard.py
```

## Runtime constraints

- Core decisions use the Python standard library.
- No API key, hosted LLM, paid model, bank connection, or live FX service is used.
- Optional image OCR uses local Tesseract through Pillow and pytesseract.
- The engine reads the original CSVs and linked PNG evidence from `dataset/`.

## Pipeline

1. EvidenceAgent: resolve amounts, apply directly linked lifecycle facts, parse a narrow set of confirmed payroll, invoice, transfer and expense-change messages, and optionally OCR linked images.
2. ForecastAgent: build 90-day cash flows, infer recurring series from settled history, apply confirmed dated inflows and supplied FX rates.
3. PaymentPlannerAgent: compare full payment, permitted partial payment and exact supplied installment options while respecting user preferences and completion deadlines.
4. SafetyVerifier: simulate every date with debits before same-day credits and verify the minimum balance after every debit and payment.
5. OrchestratorAgent: select a plan, produce an explanation and fail closed when an input row cannot be evaluated.

## Important

The public sample benchmark is a sanity check only. Structural validation does not prove hidden-ground-truth accuracy. Review `evaluation/evaluation_report.md` and `evaluation/sample_benchmark.md` after running on the official dataset. `evaluation/usage_report.md` is refreshed by the full prediction run.
