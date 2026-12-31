#!/usr/bin/env python3
"""Build the standalone Windows executable: dist/dsh/dsh.exe."""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    pyinstaller = Path(sys.executable).parent / "Scripts" / "pyinstaller.exe"
    if not pyinstaller.is_file():
        pyinstaller = shutil.which("pyinstaller")
    if not pyinstaller:
        print("PyInstaller not found. Install: pip install pyinstaller", file=sys.stderr)
        sys.exit(1)
    cmd = [
        str(pyinstaller), "--noconfirm", "--onedir", "--name", "dsh",
        "--add-data", f"{HERE / 'skills'};skills",
        "--distpath", str(HERE / "dist"),
        "--workpath", str(HERE / "build_tmp"),
        "--specpath", str(HERE / "build_tmp"),
        str(HERE / "dsh.py"),
    ]
    subprocess.run(cmd, cwd=str(HERE), check=True)
    print("Built:", HERE / "dist" / "dsh" / "dsh.exe")


if __name__ == "__main__":
    main()
