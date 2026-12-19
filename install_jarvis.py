"""Install the merged JARVIS laptop system from this source folder.

This installer does not download a zip, does not change Windows Defender,
and does not enable live trading. If an existing JARVIS_10 folder is present,
it is renamed to a backup folder before the new files are copied.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "laptop"
TARGET = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "JARVIS_10"
SKIP_NAMES = {".venv", "data", "logs", "__pycache__", "STOP.flag"}


def backup_existing() -> Path | None:
    if not TARGET.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"JARVIS_10_backup_{stamp}")
    TARGET.rename(backup)
    print(f"Existing folder backed up to {backup}")
    return backup


def copy_source() -> None:
    if not SOURCE.is_dir():
        raise SystemExit(f"Missing source folder: {SOURCE}")
    TARGET.mkdir(parents=True, exist_ok=True)
    for item in SOURCE.iterdir():
        if item.name in SKIP_NAMES:
            continue
        dest = TARGET / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)
    print(f"Copied laptop files to {TARGET}")


def python_exe() -> str:
    for candidate in (r"C:\Python314\python.exe", r"C:\Python312\python.exe"):
        if Path(candidate).exists():
            return candidate
    return sys.executable


def run(cmd: list[str], cwd: Path) -> None:
    print(">", " ".join(cmd))
    subprocess.check_call(cmd, cwd=str(cwd))


def setup() -> None:
    py = python_exe()
    vpy = TARGET / ".venv" / "Scripts" / "python.exe"
    if not vpy.exists():
        run([py, "-m", "venv", ".venv"], TARGET)
    run([str(vpy), "-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check"], TARGET)
    run([str(vpy), "-m", "pip", "install", "-r", "requirements.txt", "--disable-pip-version-check"], TARGET)
    run([str(vpy), "-m", "unittest", "tests.test_safety", "-v"], TARGET)


def main() -> int:
    print("JARVIS 10.0 source install")
    print(f"Target: {TARGET}")
    backup_existing()
    copy_source()
    setup()
    print("Install finished. Live trading stays locked.")
    print(f"Start: {TARGET}\\.venv\\Scripts\\python.exe jarvis.py --api")
    print("Open: http://127.0.0.1:8765")
    print(f"Token file: {TARGET}\\data\\api_token.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
