from __future__ import annotations

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "venv", "node_modules"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".tmp"}
EXCLUDED_NAMES = {".env", ".DS_Store"}


def create_archive(root: Path) -> Path:
    root = root.resolve()
    code_dir = root / "code"
    if not code_dir.is_dir():
        raise FileNotFoundError(f"Expected code/ directory under {root}")
    output = root / "code.zip"
    temporary = root / "code.zip.tmp"
    included = 0
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=8) as archive:
            for path in sorted(code_dir.rglob("*")):
                if not path.is_file():
                    continue
                relative = path.relative_to(code_dir)
                if any(part in EXCLUDED_DIRS for part in relative.parts):
                    continue
                if path.suffix.lower() in EXCLUDED_SUFFIXES or path.name in EXCLUDED_NAMES:
                    continue
                archive.write(path, (Path("code") / relative).as_posix())
                included += 1
        temporary.replace(output)
    finally:
        if temporary.exists():
            temporary.unlink()
    print(f"Created {output} with {included} files; dataset and runtime caches are excluded.")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the HackerRank code.zip submission archive")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="Repository root containing code/ and dataset/")
    args = parser.parse_args()
    create_archive(args.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
