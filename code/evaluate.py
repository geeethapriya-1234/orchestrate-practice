from __future__ import annotations
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from finance_agent import evaluate_samples

if __name__ == "__main__":
    result = evaluate_samples(ROOT)
    print(result)
