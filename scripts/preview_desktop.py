"""Render real Electron 30 + Chromium + React 19 UI screenshots with synthetic iPhone data."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def _electron_bin() -> Path:
    name = 'electron.cmd' if sys.platform == 'win32' else 'electron'
    return ROOT / 'node_modules' / '.bin' / name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)

    npm_cmd = 'npm.cmd' if sys.platform == 'win32' else 'npm'
    if not (ROOT / 'web-dist' / 'index.html').is_file():
        subprocess.run([npm_cmd, 'run', 'build:web'], cwd=ROOT, check=True)

    electron = _electron_bin()
    cmd = [
        str(electron),
        str(ROOT),
        '--no-sandbox',
        '--disable-gpu',
        '--synthetic',
        '--preview-output',
        str(out),
    ]
    if sys.platform.startswith('linux') and not os.environ.get('DISPLAY') and shutil.which('xvfb-run'):
        cmd = ['xvfb-run', '-a'] + cmd

    env = os.environ.copy()
    env['TUPAQ_SYNTHETIC'] = '1'
    env['TUPAQ_PYTHON'] = sys.executable
    subprocess.run(cmd, cwd=ROOT, env=env, check=True, timeout=180)


if __name__ == '__main__':
    main()
