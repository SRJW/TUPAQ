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
            notes.write_text('''TUPAQ 0.3.0-preview.47: **Liquid Glass nativo** (macOS 26/27 `NSGlassEffectView` y Windows 11 DWM Acrylic) con diseño estilo macOS 27.

- **Liquid Glass oficial y nativo del sistema operativo:** en **macOS 26 / 27** usa las APIs oficiales de AppKit (`NSGlassEffectView`, `NSWindowStyleMaskFullSizeContentView` y `titlebarAppearsTransparent`), con respaldo en `NSVisualEffectView` para versiones anteriores de macOS y **Desktop Acrylic** real vía `DwmSetWindowAttribute` (`DWMSBT_TRANSIENTWINDOW`) en **Windows 11**, dejando transparentes los paneles Qt (`WA_TranslucentBackground`) para desenfocar en tiempo real el fondo de escritorio y ventanas detrás de TUPAQ.
- **Arquitectura flotante estilo macOS 27:** barra lateral flotante redondeada (con espacio para los semáforos de macOS dentro de la isla de cristal), cápsula flotante inferior, botones e insignias de cristal especular en paleta azul del sistema (`#0A84FF` / `#007AFF`) y tinte sutil reactivo a la carátula seleccionada.
- Conserva todas las novedades de `v0.3.0-preview.46` (casillas de selección en *Archivos de apps* + inspección/filtros `M4A · AAC` y `M4A · ALAC`), `v0.3.0-preview.45` (tema nativo **Apple Music**) y anteriores.
- Verificado con 311 pruebas automatizadas y pruebas unitarias específicas de los puentes nativos AppKit/DWM sin dispositivo físico; la prueba visual con cristal vivo de escritorio y USB físico queda pendiente en tu Mac / PC.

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
