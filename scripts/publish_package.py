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
            notes.write_text('''TUPAQ 0.3.0-preview.51: **Refinamiento visual Tahoe 26 (Windows 11 Mica y macOS Liquid Glass) estilo Finder y Apple Music**.

- **Sidebar integrada de borde a borde (`0 px`) con selección azul del sistema:** se elimina el margen exterior que convertía la barra lateral en una tarjeta flotante gris, adoptando un divisor sutil de `1 px`, selección translúcida azul (`rgba(0,122,255,0.14)` claro / `rgba(10,132,255,0.22)` oscuro), indicador `›` discreto en el pie USB, `NSGlassEffectView` a pantalla completa detrás de los semáforos en macOS 26 y **Mica + `DWMWA_USE_HOSTBACKDROPBRUSH` / `DWMWA_CAPTION_COLOR`** en Windows 11.
- **Controles ligeros y jerarquía Tahoe 26 sin cajas grises anidadas:** se elimina el recuadro gris alrededor de los controles de *Archivos de apps* y la barra pesada de `Documentos`, sustituyendo los botones grises planos por superficies claras elevadas (`#FFFFFF` con borde sutil en Claro / `rgba(255,255,255,0.085)` en Oscuro), CTA principal azul y botón `Eliminar` suavemente tintado en rojo.
- **Validado con 310 pruebas automatizadas** (1 omitida dependiente de entorno) y comparación visual directa en Claro y Oscuro.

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
