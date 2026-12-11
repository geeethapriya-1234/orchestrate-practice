from __future__ import annotations
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
def find_project_root() -> Path:
    """Find the repository root by its dataset marker, independent of cwd."""
    candidates = [HERE.parent, Path.cwd(), *HERE.parents]
    for candidate in candidates:
        if (candidate / "dataset" / "requests.csv").is_file():
            return candidate.resolve()
    return HERE.parent.resolve()


ROOT = find_project_root()
sys.path.insert(0, str(HERE))
from finance_agent import run_pipeline, evaluate_samples


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the local Buy or Wait? financial decision agent")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root containing dataset/")
    parser.add_argument("--output", type=Path, default=None, help="Optional output CSV path")
    parser.add_argument("--benchmark", action="store_true", help="Also compare decisions against sample_requests.csv")
    args = parser.parse_args()
    root = args.root.resolve()
    print("BUY OR WAIT? | LOCAL FINANCIAL DECISION AGENT")
    print("No API keys • No paid models • No live banking/FX calls")
    try:
        rows, errors = run_pipeline(root, args.output.resolve() if args.output else None)
    except Exception as exc:
        print(f"\nCannot start: {exc}", file=sys.stderr)
        print("Check that you are running this inside the cloned official repository and that dataset/ contains all required CSV files.", file=sys.stderr)
        return 2
    out = args.output.resolve() if args.output else root / "output.csv"
    print(f"\nOutput: {out}")
    print(f"Predictions: {len(rows)}")
    if args.benchmark:
        print("Public sample benchmark:", evaluate_samples(root))
    if errors:
        print(f"\nValidation found {len(errors)} issue(s):")
        for issue in errors[:25]:
            print(" -", issue)
        return 1
    print("\nAll structural validation checks passed.")
    print("Note: structural validation is not a guarantee of hidden-ground-truth accuracy.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
