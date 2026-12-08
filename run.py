"""AR Ageing Report Generator - run this file (F5 in VS Code, or `python run.py`).

On the first run, if the required packages are missing, a private virtual
environment (.venv) is created in this folder and they are installed there.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def ensure_dependencies() -> None:
    try:
        import openpyxl  # noqa: F401
        import pandas  # noqa: F401
        return
    except ImportError:
        pass

    venv = ROOT / ".venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if Path(sys.prefix).resolve() == venv.resolve() and os.environ.get("AR_BOOTSTRAPPED"):
        sys.exit("Packages could not be loaded. Delete the .venv folder and run again.")

    print("First run: installing required packages (needs internet, about a minute)...")
    try:
        if not python.exists():
            subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
        subprocess.check_call([str(python), "-m", "pip", "install", "-q",
                               "-r", str(ROOT / "requirements.txt")])
    except subprocess.CalledProcessError:
        sys.exit("Installation failed. Check your internet connection, then run:\n"
                 "  pip install -r requirements.txt")
    env = dict(os.environ, AR_BOOTSTRAPPED="1")
    sys.exit(subprocess.call([str(python), str(Path(__file__).resolve()), *sys.argv[1:]], env=env))


if __name__ == "__main__":
    ensure_dependencies()
    from src.main import main
    main(ROOT)
