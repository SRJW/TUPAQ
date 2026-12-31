"""Publish each tested platform independently so other runners cannot block it."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    package = Path(sys.argv[1]).resolve()
    if not package.is_file():
        raise RuntimeError('Verified package is missing')
    tag = os.environ['GITHUB_REF_NAME']
    repo = os.environ['GITHUB_REPOSITORY']
    view = ['gh', 'release', 'view', tag, '--repo', repo]
    if subprocess.run(view, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        with tempfile.TemporaryDirectory() as directory:
            notes = Path(directory) / 'notes.md'
            notes.write_text('''TUPAQ 0.4.0-alpha.4: **Nueva arquitectura nativa en Rust (`rust-glass` GPU Liquid Glass + `symphonia`/`lofty`/`cpal`) sobre el motor USB/AFC Python verificado de TUPAQ**.

- **Interfaz Chromium idéntica en Windows 11 y macOS:** barra de título frameless integrada, tipografía `Segoe UI Variable Text / Display` + `Cascadia Mono / SF Mono`, tarjetas flotantes con bordes especulares y transiciones fluidas.
- **Preferencias estilo DriverHub (2 columnas + Liquid Glass interactivo):** selector segmentado `Theme` (`Light` / `Dark` / `System`), escenario `Liquid Glass` (`Clear` / `Frosted` / `Off`) con vista previa refractiva en vivo y control deslizante `Frost` (`0px – 28px`), e interruptores animados (`CleanSwitch`).
- **Quick Search global (`Ctrl+K` / `Cmd+K`):** paleta rápida para saltar a cualquier canción del iPhone, archivo de app, pestaña o acción.
- **Live iPhone Monitor + Live Transfer & USB Logs + Toasts flotantes:** barra lateral derecha con telemetría USB Lockdown/AFC, salud de batería y almacenamiento libre en tiempo real, más consola técnica inferior con botón `Copiar logs`.
- **Motor Python 100 % conservado y empaquetado adentro:** biblioteca iTunesCDB/SQLite, importación verificada, exportación, conversión FFmpeg, miniaturas en *Archivos de apps* y **315 pruebas automatizadas**.

MP3, WAV, M4A (AAC/ALAC) y AIFF nativos para Música (más conversión opcional de FLAC/OGG/Opus/WMA vía `ffmpeg`); cualquier formato dentro de `/Documents` de apps compatibles. Windows necesita el servicio/controlador USB de Apple. Paquetes sin firma ni notarización.
''', encoding='utf-8')
            created = subprocess.run([
                'gh', 'release', 'create', tag, '--repo', repo, '--title',
                'TUPAQ ' + tag, '--notes-file', str(notes), '--prerelease', '--verify-tag',
            ])
            if created.returncode:
                subprocess.run(view, check=True)
    subprocess.run(['gh', 'release', 'upload', tag, str(package), '--repo', repo, '--clobber'], check=True)


if __name__ == '__main__':
    main()
