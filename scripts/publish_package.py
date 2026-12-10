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
            notes.write_text('''TUPAQ 0.3.0-preview.46: nuevo tema **Liquid Glass** y mejoras en **Archivos de apps** (casillas de selección + filtros M4A AAC / ALAC).

- **Nuevo estilo visual «Liquid Glass» (Claro, Oscuro y Sistema):** disponible en *Preferencias → Apariencia → Estilo visual* junto a **TUPAQ** y **Apple Music**. Incorpora superficies traslúcidas con bordes especulares luminosos, fondo atmosférico que reacciona y difumina sutilmente la carátula de la canción seleccionada, controles en píldora y barra inferior flotante tipo cápsula (compatible de forma uniforme en Windows 11 y macOS).
- **Casillas de selección en *Archivos de apps*:** cada archivo o carpeta muestra ahora su propia casilla junto al nombre, más la casilla **Seleccionar todo** en el pie para marcar o desmarcar todos los elementos visibles antes de exportar, eliminar o enviar a Música.
- **Filtro e inspección `M4A · AAC` y `M4A · ALAC` en *Archivos de apps*:** lee únicamente las cabeceras MP4 (`ftyp`/`moov`) por USB sin descargar el audio completo para distinguir en la columna **Tipo** entre `Archivo M4A · AAC` y `Archivo M4A · ALAC`, y añade filtros dedicados (`M4A`, `M4A · AAC`, `M4A · ALAC`) en el desplegable de formato.
- Conserva todas las novedades de `v0.3.0-preview.45` (tema nativo **Apple Music**), `v0.3.0-preview.44` (archivos de hasta 128 GB en *Archivos de apps*) y anteriores.
- Verificado con 308 pruebas automatizadas y renderizado visual en ambos temas sin dispositivo físico; la prueba con un iPhone real conectado por USB queda pendiente en el equipo del usuario.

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
