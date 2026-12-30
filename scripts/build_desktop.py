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


def _makensis_cmd():
    found = shutil.which('makensis')
    if found:
        return found
    default = Path(r'C:\Program Files (x86)\NSIS\makensis.exe')
    if default.is_file():
        return str(default)
    raise RuntimeError('NSIS (makensis.exe) not found on Windows runner')


def build_rust_bundle():
    """Compile the Rust rust-glass desktop app and package it with dist-engine/ into dist/."""
    system = platform.system()
    dist_dir = ROOT / 'dist'
    dist_dir.mkdir(parents=True, exist_ok=True)

    checked_run(['cargo', 'build', '--release', '-p', 'tupaq-app'], cwd=ROOT)

    if system == 'Windows':
        unpacked = ROOT / 'dist-rust' / 'win-unpacked'
        shutil.rmtree(unpacked, ignore_errors=True)
        unpacked.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / 'target' / 'release' / 'tupaq.exe', unpacked / 'TUPAQ.exe')
        shutil.copytree(ROOT / 'dist-engine', unpacked / 'engine')
        shutil.copy2(ROOT / 'importios' / 'assets' / 'tupaq.ico', unpacked / 'tupaq.ico')

        nsi_script = f'''!include "MUI2.nsh"
Name "TUPAQ"
OutFile "{(dist_dir / 'TUPAQ.exe').as_posix()}"
InstallDir "$LOCALAPPDATA\\Programs\\TUPAQ"
RequestExecutionLevel user
ShowInstDetails nevershow
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section "Install"
  SetOutPath "$INSTDIR"
  File /r "{unpacked.as_posix()}\\*.*"
  CreateDirectory "$SMPROGRAMS\\TUPAQ"
  CreateShortcut "$SMPROGRAMS\\TUPAQ\\TUPAQ.lnk" "$INSTDIR\\TUPAQ.exe" "" "$INSTDIR\\tupaq.ico"
  CreateShortcut "$DESKTOP\\TUPAQ.lnk" "$INSTDIR\\TUPAQ.exe" "" "$INSTDIR\\tupaq.ico"
  Exec '"$INSTDIR\\TUPAQ.exe"'
SectionEnd
'''
        with tempfile.TemporaryDirectory(prefix='tupaq-nsis-') as tmp:
            nsi_path = Path(tmp) / 'installer.nsi'
            nsi_path.write_text(nsi_script, encoding='utf-8')
            checked_run([_makensis_cmd(), str(nsi_path)], cwd=ROOT)
    elif system == 'Darwin':
        import plistlib

        target_app = dist_dir / 'TUPAQ.app'
        shutil.rmtree(target_app, ignore_errors=True)
        macos_dir = target_app / 'Contents' / 'MacOS'
        res_dir = target_app / 'Contents' / 'Resources'
        macos_dir.mkdir(parents=True, exist_ok=True)
        res_dir.mkdir(parents=True, exist_ok=True)

        bin_dst = macos_dir / 'TUPAQ'
        shutil.copy2(ROOT / 'target' / 'release' / 'tupaq', bin_dst)
        bin_dst.chmod(0o755)
        shutil.copy2(ROOT / 'importios' / 'assets' / 'tupaq.icns', res_dir / 'tupaq.icns')
        shutil.copytree(ROOT / 'dist-engine', res_dir / 'engine')

        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from importios.version import VERSION
        plist = {
            'CFBundleDevelopmentRegion': 'es',
            'CFBundleExecutable': 'TUPAQ',
            'CFBundleIconFile': 'tupaq.icns',
            'CFBundleIdentifier': 'io.importios.desktop',
            'CFBundleInfoDictionaryVersion': '6.0',
            'CFBundleName': 'TUPAQ',
            'CFBundlePackageType': 'APPL',
            'CFBundleShortVersionString': VERSION,
            'CFBundleVersion': VERSION,
            'NSHighResolutionCapable': True,
        }
        (target_app / 'Contents' / 'Info.plist').write_bytes(plistlib.dumps(plist))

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
        unpacked = dist_dir / 'linux-unpacked'
        shutil.rmtree(unpacked, ignore_errors=True)
        unpacked.mkdir(parents=True, exist_ok=True)
        bin_dst = unpacked / 'tupaq'
        shutil.copy2(ROOT / 'target' / 'release' / 'tupaq', bin_dst)
        bin_dst.chmod(0o755)
        shutil.copytree(ROOT / 'dist-engine', unpacked / 'engine')


def main():
    build_python_engine()
    build_rust_bundle()


if __name__ == '__main__':
    main()
