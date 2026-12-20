"""Build a single Windows x64 desktop executable from the application sources."""

import sys
import subprocess
from pathlib import Path

if __name__ == "__main__":
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        sys.exit("请在 Windows 上使用 64 位 Python 进行打包")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--noconsole",
            "--noupx",
            "--name",
            "SteamPY-Price-Detector",
            "--add-data",
            "static:static",
            "--add-data",
            f"{Path(sys.base_prefix) / 'LICENSE.txt'}:.",
            "--icon",
            "icon.ico",
            "desktop.py",
        ],
        cwd=Path(__file__).resolve().parent,
        check=True,
    )
