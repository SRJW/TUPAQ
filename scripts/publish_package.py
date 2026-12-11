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
            notes.write_text('''TUPAQ 0.3.0-preview.49: **Segunda iteración visual macOS Tahoe 26** — integración real de barra de título, Liquid Glass oficial en zonas funcionales, profundidad de 5 capas y controles refinados.

- **Barra lateral a altura completa integrada bajo los semáforos:** `Qt::NoTitleBarBackgroundHint` desde la creación de la ventana, barra de estado movida al panel de contenido derecho y `NSGlassEffectView` con `tintColor` adaptativo Claro/Oscuro (sin velos plateados ni selectores privados inestables).
- **Cristal real en la barra de herramientas flotante:** `Atmosphere` ahora recorta de forma transparente tanto la barra lateral como las cápsulas de herramientas (`toolbar_glass` y `toolbar_utility_glass`) para que el `NSGlassEffectView` nativo (macOS) y **Mica** (Windows 11) se vean realmente detrás de la barra superior.
- **Composición en 5 niveles de profundidad y controles Tahoe:** banda superior diferenciada de la superficie de contenido, píldoras `#searchField` / `#segmentBar` / `QComboBox` con radios y bordes refinados, etiquetas de formato más sutiles y vista vacía limpia sin recuadro artificial.
- Conserva intactas todas las funciones, columnas y la distribución general, verificado con **310 pruebas automatizadas** (1 omitida dependiente de entorno).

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
