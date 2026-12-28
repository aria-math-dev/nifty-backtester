"""Run the offline research checks from a checkout with a compiled portfolio executable."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([sys.executable, "-m", *args], cwd=ROOT, check=True)


def main():
    if not (ROOT / "build" / "portfolio").is_file():
        raise SystemExit("Build the C++ simulator in build/ first. Its integration tests must run.")
    run("ruff", "check", "--select", "E9,F63,F7,F82", "research", "scripts/build_research.py",
        "bench/portfolio.py", "scripts/check_research.py")
    run("coverage", "run", "--branch", "--source=research", "-m", "unittest", "discover",
        "-s", "research/tests", "-t", ".")
    run("coverage", "report", "--omit=research/tests/*", "--show-missing", "--fail-under=70")


if __name__ == "__main__":
    main()
