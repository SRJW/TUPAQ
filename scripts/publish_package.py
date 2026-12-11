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
            notes.write_text('''TUPAQ 0.3.0-preview.50: **Adaptación fiel a Finder y Apple Music en macOS Tahoe 26** (y Windows 11 Mica/Acrylic coherente).

- **Marco nativo intacto y semáforos integrados en la sidebar:** se elimina `NoTitleBarBackgroundHint` y el borrado del respaldo de `NSWindow` (`setOpaque: True` con fondo `#262627` / `#FFFFFF`), conservando las esquinas redondeadas nativas de Tahoe 26 y extendiendo la vista `NSGlassEffectView` de la sidebar detrás de los semáforos con `tintColor` oscuro/claro equilibrado (sin velos plateados ni nubes detrás del texto).
- **Estilo exacto de Finder y Apple Music:** lienzo continuo `#262627` (oscuro) / `#FFFFFF` (claro) sin recuadro artificial en el contenido, cápsula activa translúcida `#454546` (`rgba(255,255,255,0.14)`) con iconos en azul del sistema (`#0A84FF` / `#007AFF`) y grupos flotantes de barra superior con cristal especular en todas las páginas.
- Verificado con **310 pruebas automatizadas** (1 omitida dependiente de entorno) y comparación directa frente a capturas reales de Finder y Apple Music en macOS Tahoe 26.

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
