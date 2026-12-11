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
            notes = Path(directory)/'notes.md'
            notes.write_text('''TUPAQ 0.3.0-preview.53: **Nuevo estilo visual: tarjetas flotantes, acento esmeralda y superficies sólidas idénticas en Windows y macOS**.

- **Miniaturas en *Archivos de apps*:** vista previa en miniatura (`28 × 28 px` con esquinas redondeadas) para imágenes (`.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.gif`, `.tiff`, `.heic`, hasta 8 MB) y carátulas incrustadas de audio (`.m4a`/`.alac`, `.mp3`, `.flac`, `.aiff`) mediante lectura acotada por USB (`house_arrest` / AFC) sin descargar archivos completos ni interferir con la detección de códecs o transferencias.
- **Tipografía SF Pro opcional en Windows (sin redistribuir archivos):** si el usuario tiene instalada localmente `SF Pro` (`SF Pro Text` / `SF Pro Display`) en Windows, TUPAQ la prioriza automáticamente para máxima coherencia estética con macOS Tahoe 26, manteniendo `Segoe UI Variable Text` como respaldo predeterminado.
- **Refinamiento visual Tahoe 26 completo** y validado con **312 pruebas automatizadas**.

MP3, WAV, M4A (AAC/ALAC) y AIFF nativos para Música (más conversión opcional de FLAC/OGG/Opus/WMA vía `ffmpeg`); cualquier formato dentro de `/Documents` de apps compatibles. Windows necesita el servicio/controlador USB de Apple. Paquetes sin firma ni notarización. No se distribuyen fuentes ni DLL de Apple o 3uTools.
''', encoding='utf-8')
            created = subprocess.run(['gh','release','create',tag,'--repo',repo,'--title',
                'TUPAQ '+tag,'--notes-file',str(notes),'--prerelease','--verify-tag'])
            # Another successful platform can create the release concurrently.
            if created.returncode:
                subprocess.run(view, check=True)
    subprocess.run(['gh','release','upload',tag,str(package),'--repo',repo,'--clobber'], check=True)


if __name__ == '__main__':
    main()
