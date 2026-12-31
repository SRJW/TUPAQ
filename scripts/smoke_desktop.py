"""Smoke-verify the packaged Electron 30 + embedded Python USB/AFC desktop binary."""

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def verify_brand_icon(executable: Path) -> None:
    assets = ROOT / 'importios' / 'assets'
    if sys.platform == 'win32':
        if not executable.is_file() or executable.stat().st_size < 1024 * 1024:
            raise RuntimeError('Packaged Windows executable is missing or unexpectedly small')
    elif sys.platform == 'darwin':
        contents = executable.parents[1]
        info = plistlib.loads((contents / 'Info.plist').read_bytes())
        name = info.get('CFBundleIconFile', '')
        if not name:
            raise RuntimeError('The Mac bundle has no icon reference')
        if not name.endswith('.icns'):
            name += '.icns'
        if (contents / 'Resources' / name).read_bytes() != (assets / 'tupaq.icns').read_bytes():
            raise RuntimeError('The Mac bundle does not contain the approved brand icon')


def main() -> None:
    executable = Path(sys.argv[1]).resolve()
    verify_brand_icon(executable)
    with tempfile.TemporaryDirectory(prefix='importios-smoke-') as temporary:
        report = Path(temporary) / 'result.txt'
        cmd = [
            str(executable),
            '--no-sandbox',
            '--disable-gpu',
            '--synthetic',
            '--smoke-report',
            str(report),
        ]
        if sys.platform.startswith('linux') and not os.environ.get('DISPLAY') and shutil.which('xvfb-run'):
            cmd = ['xvfb-run', '-a'] + cmd

        env = os.environ.copy()
        env['TUPAQ_SYNTHETIC'] = '1'
        res = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, flush=True)
            err_file = Path(f'{report}.err.txt')
            if err_file.is_file():
                print('--- SMOKE ERROR LOG ---', flush=True)
                print(err_file.read_text(encoding='utf-8', errors='replace'), flush=True)
            raise subprocess.CalledProcessError(res.returncode, cmd, output=res.stdout)
        if not report.exists() or report.read_text(encoding='ascii') != 'native-ui-smoke-passed':
            raise RuntimeError('The packaged Electron + Python desktop UI did not complete its smoke checks')
    print(
        'Hybrid desktop package passed: TUPAQ brand icon, Electron 30 Chromium UI, embedded Python USB/AFC bridge, '
        'Spanish/English live switching, Liquid Glass settings, library/queue/app-files hydration.'
    )


if __name__ == '__main__':
    main()
