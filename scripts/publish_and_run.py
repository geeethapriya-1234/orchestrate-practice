from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_PACKAGE = Path(__file__).resolve().parents[1]
OFFICIAL_REPO_URL = "https://github.com/interviewstreet/hackerrank-orchestrate-september26.git"
USER_REPO_URL = "https://github.com/geeethapriya-1234/orchestrate-practice.git"
REQUIRED_DATA_FILES = (
    "requests.csv",
    "financial_profiles.csv",
    "financial_events.csv",
    "exchange_rates.csv",
    "request_payment_options.csv",
    "messages.csv",
    "images.csv",
    "output.csv",
    "sample_requests.csv",
)


def say(message: str = "") -> None:
    print(message, flush=True)


def run_command(command: list[str], cwd: Path, log_path: Path, *, check: bool = True) -> int:
    say("\n> " + subprocess.list2cmdline(command))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log:
        log.write("\n> " + subprocess.list2cmdline(command) + "\n")
        process = subprocess.Popen(
            command,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        assert process.stdout is not None
        for line in process.stdout:
            print(line, end="", flush=True)
            log.write(line)
        result = process.wait()
        log.write(f"\n[exit code: {result}]\n")
    if check and result != 0:
        raise RuntimeError(f"Command failed with exit code {result}: {subprocess.list2cmdline(command)}")
    return result


def valid_dataset(dataset_dir: Path) -> bool:
    return dataset_dir.is_dir() and all((dataset_dir / name).is_file() for name in REQUIRED_DATA_FILES)


def walk_for_dataset(base: Path, max_depth: int = 9) -> Path | None:
    if not base.exists() or not base.is_dir():
        return None
    try:
        base_resolved = base.resolve()
    except OSError:
        base_resolved = base
    for current, dirs, _files in os.walk(base_resolved):
        current_path = Path(current)
        try:
            depth = len(current_path.relative_to(base_resolved).parts)
        except ValueError:
            depth = max_depth + 1
        dirs[:] = [d for d in dirs if d.lower() not in {".git", ".venv", "venv", "node_modules", "__pycache__", "$recycle.bin", "windows"}]
        if depth > max_depth:
            dirs[:] = []
            continue
        if current_path.name.lower() == "dataset" and valid_dataset(current_path):
            return current_path
    return None


def find_existing_dataset() -> Path | None:
    home = Path.home()
    candidates = [
        PROJECT_PACKAGE,
        PROJECT_PACKAGE.parent,
        home / "Downloads",
        home / "Documents",
        home / "Desktop",
        Path("D:/Projects"),
    ]
    seen: set[str] = set()
    for base in candidates:
        try:
            key = str(base.resolve()).lower()
        except OSError:
            key = str(base).lower()
        if key in seen:
            continue
        seen.add(key)
        found = walk_for_dataset(base)
        if found:
            return found
    return None


def find_or_download_official_repo(log_path: Path) -> tuple[Path, Path]:
    existing = find_existing_dataset()
    if existing:
        say(f"Found your existing official dataset: {existing}")
        return existing, existing.parent

    cache_root = Path.home() / "FinPilot" / "official-challenge-source"
    clone_dir = cache_root / "hackerrank-orchestrate-september26"
    cache_root.mkdir(parents=True, exist_ok=True)
    if clone_dir.exists() and not (clone_dir / ".git").is_dir():
        backup = clone_dir.with_name(clone_dir.name + "_old")
        if backup.exists():
            shutil.rmtree(backup)
        clone_dir.rename(backup)
    if not (clone_dir / ".git").is_dir():
        say("No existing complete dataset was found. Downloading the official public challenge materials once...")
        run_command(["git", "clone", "--depth", "1", OFFICIAL_REPO_URL, str(clone_dir)], cache_root, log_path)
    dataset_dir = clone_dir / "dataset"
    if not valid_dataset(dataset_dir):
        missing = [name for name in REQUIRED_DATA_FILES if not (dataset_dir / name).is_file()]
        raise FileNotFoundError("Official repository clone is incomplete. Missing: " + ", ".join(missing))
    return dataset_dir, clone_dir


def destination_path() -> Path:
    preferred = Path("D:/Projects/orchestrate-practice")
    fallback = Path.home() / "Projects" / "orchestrate-practice"
    if preferred.parent.exists():
        return preferred
    fallback.parent.mkdir(parents=True, exist_ok=True)
    return fallback


def ensure_user_repo(log_path: Path) -> Path:
    destination = destination_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and (destination / ".git").is_dir():
        remote = subprocess.run(
            ["git", "-C", str(destination), "remote", "get-url", "origin"],
            capture_output=True, text=True,
        )
        if remote.returncode == 0 and "geeethapriya-1234/orchestrate-practice" not in remote.stdout.lower():
            raise RuntimeError(f"The existing folder {destination} is connected to a different Git remote. Nothing was overwritten.")
        say(f"Using existing Git clone: {destination}")
        run_command(["git", "pull", "--ff-only", "origin", "main"], destination, log_path, check=False)
        return destination

    if destination.exists() and any(destination.iterdir()):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        destination = destination.with_name(destination.name + "_backup_" + stamp)
        say(f"A non-Git folder already existed. It will be preserved; cloning beside it at {destination}")
    say(f"Cloning your GitHub repository into: {destination}")
    run_command(["git", "clone", USER_REPO_URL, str(destination)], destination.parent, log_path)
    return destination


def copy_tree(source: Path, target: Path) -> None:
    if not source.is_dir():
        raise FileNotFoundError(f"Required project folder is missing: {source}")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".venv", "venv"),
    )


def assemble_project(repo_dir: Path, dataset_dir: Path, official_repo_dir: Path) -> None:
    say("Assembling a clean professional repository structure...")
    copy_tree(PROJECT_PACKAGE / "code", repo_dir / "code")
    copy_tree(dataset_dir, repo_dir / "dataset")

    for name in ("README.md", "AI_INTERVIEW_PREP.md", "ROADMAP.md", "requirements.txt", "requirements-ocr.txt", "run_windows.bat", "launch_dashboard.bat", "START_FINPILOT.bat", ".gitignore", "log.txt"):
        source = PROJECT_PACKAGE / name
        if source.is_file():
            shutil.copy2(source, repo_dir / name)

    reference_dir = repo_dir / "challenge_reference"
    reference_dir.mkdir(exist_ok=True)
    for name, target_name in (("AGENTS.md", "AGENTS.md"), ("problem_statement.md", "problem_statement.md"), ("README.md", "ORGANIZER_README.md")):
        source = official_repo_dir / name
        if source.is_file():
            shutil.copy2(source, reference_dir / target_name)
            if name in {"AGENTS.md", "problem_statement.md"}:
                shutil.copy2(source, repo_dir / name)
    shutil.copy2(PROJECT_PACKAGE / "README.md", repo_dir / "README.md")

    (repo_dir / ".streamlit").mkdir(exist_ok=True)
    shutil.copy2(PROJECT_PACKAGE / ".streamlit" / "config.toml", repo_dir / ".streamlit" / "config.toml")
    scripts_dir = repo_dir / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    shutil.copy2(PROJECT_PACKAGE / "scripts" / "publish_and_run.py", scripts_dir / "publish_and_run.py")
    # Keep the concise development transcript shipped with the package. The
    # actual local command/test output is appended after the pipeline completes.
    if not (repo_dir / "log.txt").exists():
        (repo_dir / "log.txt").write_text("# FinPilot build log\n", encoding="utf-8")


def create_virtualenv(repo_dir: Path, log_path: Path) -> Path:
    venv_dir = repo_dir / ".venv"
    python_exe = venv_dir / "Scripts" / "python.exe"
    if not python_exe.exists():
        say("Creating an isolated Python environment...")
        run_command([sys.executable, "-m", "venv", str(venv_dir)], repo_dir, log_path)
    say("Installing free project dependencies (Streamlit dashboard)...")
    run_command([str(python_exe), "-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt"], repo_dir, log_path)
    return python_exe


def git_publish(repo_dir: Path, log_path: Path) -> None:
    say("Preparing Git commit...")
    # Set a repository-local author identity only when Git has none configured.
    configured_name = subprocess.run(["git", "-C", str(repo_dir), "config", "user.name"], capture_output=True, text=True)
    configured_email = subprocess.run(["git", "-C", str(repo_dir), "config", "user.email"], capture_output=True, text=True)
    if configured_name.returncode != 0 or not configured_name.stdout.strip():
        run_command(["git", "-C", str(repo_dir), "config", "user.name", "geeethapriya-1234"], repo_dir, log_path)
    if configured_email.returncode != 0 or not configured_email.stdout.strip():
        run_command(["git", "-C", str(repo_dir), "config", "user.email", "226466992+geeethapriya-1234@users.noreply.github.com"], repo_dir, log_path)
    run_command(["git", "-C", str(repo_dir), "add", "-A"], repo_dir, log_path)
    diff = subprocess.run(["git", "-C", str(repo_dir), "diff", "--cached", "--quiet"])
    if diff.returncode == 1:
        run_command(["git", "-C", str(repo_dir), "commit", "-m", "Add FinPilot financial decision agent and official challenge dataset"], repo_dir, log_path)
    elif diff.returncode != 0:
        raise RuntimeError("Git could not inspect staged changes.")
    else:
        say("No new changes to commit.")
    run_command(["git", "-C", str(repo_dir), "push", "-u", "origin", "main"], repo_dir, log_path)


def launch_dashboard(repo_dir: Path, python_exe: Path) -> None:
    command = [str(python_exe), "-m", "streamlit", "run", "code/dashboard.py"]
    say("Starting the dashboard in a separate Command Prompt window...")
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(command, cwd=str(repo_dir), creationflags=flags)
    time.sleep(2)
    say("Dashboard URL: http://localhost:8501")


def main() -> int:
    if os.name != "nt":
        say("This one-click publisher is designed for Windows. You can still run the Python pipeline manually.")
        return 2
    log_path = PROJECT_PACKAGE / "publish_run.log"
    log_path.write_text("FinPilot publisher started.\n", encoding="utf-8")
    say("=" * 66)
    say("FINPILOT | PROFESSIONAL PROJECT SETUP + PUBLISH + RUN")
    say("GitHub destination: geeethapriya-1234/orchestrate-practice")
    say("No paid tools • No API keys • Local Python decision engine")
    say("=" * 66)
    say(f"Package folder: {PROJECT_PACKAGE}")

    try:
        if not (PROJECT_PACKAGE / "code" / "main.py").is_file():
            raise FileNotFoundError(f"The project ZIP is incomplete: {PROJECT_PACKAGE / 'code' / 'main.py'}")
        for executable in ("git",):
            if shutil.which(executable) is None:
                raise RuntimeError(f"{executable} was not found. Install Git for Windows, reopen Command Prompt, and retry.")
        say(f"Python: {sys.version.split()[0]}")
        dataset_dir, official_repo_dir = find_or_download_official_repo(log_path)
        repo_dir = ensure_user_repo(log_path)
        assemble_project(repo_dir, dataset_dir, official_repo_dir)
        python_exe = create_virtualenv(repo_dir, log_path)

        say("Running automated regression tests...")
        run_command([str(python_exe), "-m", "unittest", "discover", "-s", "code/tests", "-v"], repo_dir, log_path)
        say("Generating predictions for every official request and public-sample evaluation...")
        run_command([str(python_exe), "code/main.py", "--benchmark"], repo_dir, log_path)
        say("Building the code-only HackerRank archive...")
        run_command([str(python_exe), "code/package_submission.py", "--root", "."], repo_dir, log_path)

        with (repo_dir / "log.txt").open("a", encoding="utf-8") as transcript:
            transcript.write("\n\n## Actual local setup, tests, predictions and packaging run\n\n")
            transcript.write(f"Timestamp: {datetime.now().astimezone().isoformat(timespec='seconds')}\n\n")
            transcript.write((log_path).read_text(encoding="utf-8", errors="replace"))

        git_publish(repo_dir, log_path)
        launch_dashboard(repo_dir, python_exe)

        say("\n" + "=" * 66)
        say("SUCCESS — FinPilot is ready on this PC and pushed to GitHub.")
        say(f"Local project: {repo_dir}")
        say("GitHub: https://github.com/geeethapriya-1234/orchestrate-practice")
        say(f"Predictions: {repo_dir / 'output.csv'}")
        say(f"Submission archive: {repo_dir / 'code.zip'}")
        say(f"Dashboard: http://localhost:8501")
        say(f"Log: {log_path}")
        say("=" * 66)
        return 0
    except Exception as exc:
        say("\nSETUP STOPPED — no success is being claimed.")
        say(f"Reason: {exc}")
        say(f"Log: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
