"""Build the hybrid Electron 30 + React 19 + embedded Python USB/AFC engine desktop distribution."""

from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def checked_run(command, **options):
    options.pop('check', None)
    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        **options,
    )
    print(result.stdout, end='', flush=True)
    if result.returncode:
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            message = (
                result.stdout[-3500:]
                .replace('%', '%25')
                .replace('\r', '%0D')
                .replace('\n', '%0A')
            )
            print('::error title=Error al empaquetar::' + message, flush=True)
        raise subprocess.CalledProcessError(result.returncode, command)


def verify_build_image(image):
    """Retry only macOS's transient resource error; never skip image verification."""
    for attempt in range(3):
        result = subprocess.run(
            ['hdiutil', 'verify', str(image)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if result.returncode == 0:
            return
        if 'resource temporarily unavailable' not in result.stdout.lower() or attempt == 2:
            print(result.stdout, end='', flush=True)
            raise subprocess.CalledProcessError(result.returncode, result.args, output=result.stdout)
        time.sleep(0.5 * (attempt + 1))


def detach_build_image(mountpoint):
    """Release only this build's read-only image, allowing transient indexer reads."""
    mountpoint = Path(mountpoint).resolve()
    if mountpoint != (ROOT / 'dist' / 'mounted-dmg').resolve():
        raise ValueError('Not the build image mountpoint')
    for attempt in range(3):
        result = subprocess.run(
            ['hdiutil', 'detach', str(mountpoint)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if result.returncode == 0:
            return
        if 'resource busy' not in result.stdout.lower():
            raise subprocess.CalledProcessError(result.returncode, result.args, output=result.stdout)
        if attempt < 2:
            time.sleep(0.5 * (attempt + 1))
    checked_run(['hdiutil', 'detach', '-force', str(mountpoint)], check=True)


def _npm_cmd():
    return 'npm.cmd' if platform.system() == 'Windows' else 'npm'


def _npx_cmd():
    return 'npx.cmd' if platform.system() == 'Windows' else 'npx'


def build_python_engine():
    """Freeze TUPAQ's pure-Python USB/AFC/SQLite engine into dist-engine/tupaq-engine(.exe)."""
    dist_engine = ROOT / 'dist-engine'
    shutil.rmtree(dist_engine, ignore_errors=True)
    dist_engine.mkdir(parents=True, exist_ok=True)

    sep = ';' if platform.system() == 'Windows' else ':'
    command = [
        sys.executable,
        '-m',
        'PyInstaller',
        '--noconfirm',
        '--clean',
        '--name',
        'tupaq-engine',
        '--onedir',
        '--console',
        '--distpath',
        str(dist_engine),
        '--add-data',
        f'third_party{sep}third_party',
        '--add-data',
        f'importios/assets/tupaq.png{sep}importios/assets',
        '--hidden-import',
        'pymobiledevice3.services.house_arrest',
        '--hidden-import',
        'pymobiledevice3.services.installation_proxy',
        '--hidden-import',
        'pymobiledevice3.services.diagnostics',
        '--hidden-import',
        'certifi',
        '--collect-data',
        'certifi',
        '--collect-submodules',
        'mutagen',
        '--exclude-module',
        'tkinter',
        '--exclude-module',
        'PySide6',
        '--exclude-module',
        'shiboken6',
    ]
    checked_run(command + ['bridge_entry.py'], cwd=ROOT)
    exe_name = 'tupaq-engine.exe' if platform.system() == 'Windows' else 'tupaq-engine'
    engine_bin = dist_engine / 'tupaq-engine' / exe_name
    with tempfile.TemporaryDirectory(prefix='tupaq-engine-smoke-') as tmp_dir:
        report = Path(tmp_dir) / 'engine-smoke.txt'
        checked_run([str(engine_bin), '--smoke-self-test', str(report)], cwd=ROOT)
        if not report.is_file() or report.read_text(encoding='ascii') != 'tupaq-bridge-smoke-passed':
            raise RuntimeError('Frozen tupaq-engine self-test failed')


def build_electron_bundle():
    """Compile the React 19 + Tailwind CSS v4 frontend and package Electron 30 into dist/."""
    system = platform.system()
    dist_dir = ROOT / 'dist'
    dist_electron = ROOT / 'dist-electron'
    shutil.rmtree(dist_electron, ignore_errors=True)
    dist_dir.mkdir(parents=True, exist_ok=True)

    if not (ROOT / 'node_modules').is_dir():
        checked_run([_npm_cmd(), 'install', '--no-audit', '--no-fund'], cwd=ROOT)

    checked_run([_npm_cmd(), 'run', 'build:web'], cwd=ROOT)

    env = os.environ.copy()
    env['CSC_IDENTITY_AUTO_DISCOVERY'] = 'false'

    if system == 'Windows':
        checked_run([_npx_cmd(), 'electron-builder', '--win', 'nsis', '--x64', '--publish', 'never'], cwd=ROOT, env=env)
        built_exe = dist_electron / 'TUPAQ.exe'
        if not built_exe.is_file():
            candidates = list(dist_electron.glob('*.exe'))
            if not candidates:
                raise RuntimeError('electron-builder did not produce TUPAQ.exe')
            built_exe = candidates[0]
        target_exe = dist_dir / 'TUPAQ.exe'
        shutil.copy2(built_exe, target_exe)
    elif system == 'Darwin':
        arch_flag = '--arm64' if platform.machine() == 'arm64' else '--x64'
        checked_run([_npx_cmd(), 'electron-builder', '--mac', 'dir', arch_flag, '--publish', 'never'], cwd=ROOT, env=env)
        app_candidates = list(dist_electron.glob('mac*/TUPAQ.app'))
        if not app_candidates:
            raise RuntimeError('electron-builder did not produce TUPAQ.app')
        target_app = dist_dir / 'TUPAQ.app'
        shutil.rmtree(target_app, ignore_errors=True)
        checked_run(['ditto', str(app_candidates[0]), str(target_app)])

        # Ensure exact brand icon bytes match importios/assets/tupaq.icns for smoke verification
        info_plist = target_app / 'Contents' / 'Info.plist'
        import plistlib

        info = plistlib.loads(info_plist.read_bytes())
        icon_name = info.get('CFBundleIconFile', 'icon.icns')
        if not icon_name.endswith('.icns'):
            icon_name += '.icns'
        shutil.copy2(ROOT / 'importios' / 'assets' / 'tupaq.icns', target_app / 'Contents' / 'Resources' / icon_name)

        # Re-sign after modifying Resources/icon.icns so CodeResources seal remains valid for macOS Gatekeeper
        checked_run(['codesign', '--force', '--deep', '--sign', '-', '--timestamp=none', str(target_app)])
        checked_run(['codesign', '--verify', '--deep', '--strict', str(target_app)])

        destination = dist_dir / f'TUPAQ-macOS-{platform.machine()}.dmg'
        with tempfile.TemporaryDirectory(prefix='importios-dmg-') as temporary:
            stage = Path(temporary)
            checked_run(['ditto', str(target_app), str(stage / 'TUPAQ.app')])
            (stage / 'Applications').symlink_to('/Applications')
            checked_run([
                'hdiutil',
                'create',
                '-volname',
                'TUPAQ',
                '-srcfolder',
                str(stage),
                '-ov',
                '-format',
                'UDZO',
                str(destination),
            ])
        verify_build_image(destination)
        (dist_dir / 'mounted-dmg').mkdir(exist_ok=True)
        checked_run([
            'hdiutil',
            'attach',
            '-readonly',
            '-nobrowse',
            '-mountpoint',
            str(dist_dir / 'mounted-dmg'),
            str(destination),
        ])
        try:
            checked_run(
                [
                    sys.executable,
                    'scripts/smoke_desktop.py',
                    str(dist_dir / 'mounted-dmg' / 'TUPAQ.app' / 'Contents' / 'MacOS' / 'TUPAQ'),
                ],
                cwd=ROOT,
            )
        finally:
            detach_build_image(dist_dir / 'mounted-dmg')
    else:
        checked_run([_npx_cmd(), 'electron-builder', '--linux', 'dir', '--publish', 'never'], cwd=ROOT, env=env)


def main():
    build_python_engine()
    build_electron_bundle()


if __name__ == '__main__':
    main()
