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
            notes.write_text('''TUPAQ 0.3.0-preview.48: **Rediseño visual completo estilo macOS Tahoe 26** con **Liquid Glass nativo** (`NSGlassEffectContainerView` + `NSGlassEffectView`) en macOS y **Mica + Desktop Acrylic** (`DwmSetWindowAttribute`) en Windows 11.

- **Liquid Glass oficial solo en zonas funcionales (macOS 26+):** usa `NSGlassEffectContainerView` (`spacing: 8`) y `NSGlassEffectView` en la barra lateral (`cornerRadius: 16`) y en la cápsula flotante de herramientas (`cornerRadius: 15`, `effectIsInteractive: true`), con respaldo en `NSVisualEffectView` para versiones anteriores de macOS. El contenido musical se mantiene limpio y legible sin cristales encima de la tabla.
- **Materiales nativos equivalentes en Windows 11:** ventana principal sobre **Mica** (`DWMSBT_MAINWINDOW`) con esquinas redondeadas nativas (`DWMWCP_ROUND`) y menús/desplegables transitorios sobre **Desktop Acrylic** (`DWMSBT_TRANSIENTWINDOW`).
- **Sistema de diseño unificado Tahoe 26:** modos Claro (`#FFFFFF` / `#007AFF`) y Oscuro (`#1E1E20` / `#0A84FF`), controles alineados, tipografía nativa (`SF Pro` en macOS / `Segoe UI Variable` en Windows 11), iconos unificados (**SF Symbols** en macOS y vectores geométricos `1.55 px`), opciones reales de accesibilidad (*Reducir transparencia* y *Reducir movimiento*) y tabla sin bordes de rejilla.
- Conserva todas las funciones de `v0.3.0-preview.46` y anteriores (casillas por fila + «Seleccionar todo», filtros `M4A · AAC` / `M4A · ALAC`, archivos de apps hasta 128 GB, diagnósticos reales y gestión USB).
- Verificado con **310 pruebas automatizadas** (1 omitida dependiente de entorno) y revisión visual comparativa en Claro y Oscuro; la comprobación con cristal vivo de escritorio y dispositivo USB físico queda lista para probar en Mac y Windows 11.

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
