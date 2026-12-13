"""USB access to shared Documents folders of installed iOS apps via house_arrest."""
import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import uuid

from .cancellation import CURRENT, TransferCancelled, checkpoint
from .library import LibraryError, connection_failure
try:
    from .models import text_key
except ImportError:
    import unicodedata

    def text_key(value):
        return ''.join(c for c in unicodedata.normalize('NFKD', str(value)).casefold() if not unicodedata.combining(c))

DOCUMENTS_ROOT = '/Documents'
CHUNK = 1024 * 1024
WRITE_CHUNK = 256 * 1024
MAX_FILE_BYTES = 128 * 1024**3
HASH_VERIFY_MAX_BYTES = 256 * 1024**2
MAX_ENTRIES = 10_000
MAX_UPLOAD_FILES = 2_000
MAX_FOLDERS = 500
MAX_NAME_BYTES = 255
TEMP_PREFIX = '.tupaq-tmp-'
BUNDLE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$')


class AppFilesError(LibraryError):
    pass


def validate_bundle_id(bundle_id):
    if not isinstance(bundle_id, str) or not BUNDLE_RE.fullmatch(bundle_id) or '..' in bundle_id or bundle_id.endswith('.'):
        raise AppFilesError('El identificador de la aplicación no es válido.', 'app-files:bundle-id')
    return bundle_id


def validate_name(name):
    if not isinstance(name, str) or not name or not name.strip():
        raise AppFilesError('El nombre del archivo o carpeta no es válido.', 'app-files:name')
    if name in ('.', '..') or '/' in name or '\\' in name or any(ord(c) < 32 for c in name):
        raise AppFilesError('El nombre contiene caracteres no permitidos.', 'app-files:name')
    if len(name.encode('utf-8')) > MAX_NAME_BYTES:
        raise AppFilesError('El nombre supera el límite de 255 bytes.', 'app-files:name-length')
    return name


def normalize_relative(relative=''):
    if relative is None or relative == '' or relative == '/':
        return ''
    if not isinstance(relative, str) or '\\' in relative or '\x00' in relative:
        raise AppFilesError('La ruta dentro de la aplicación no es válida.', 'app-files:path')
    parts = [part for part in relative.strip('/').split('/') if part]
    for part in parts:
        validate_name(part)
    return '/'.join(parts)


def documents_path(relative=''):
    clean = normalize_relative(relative)
    return f'{DOCUMENTS_ROOT}/{clean}' if clean else DOCUMENTS_ROOT


def parent_relative(relative=''):
    clean = normalize_relative(relative)
    return clean.rpartition('/')[0] if '/' in clean else ''


def _child_relative(relative, name):
    clean = normalize_relative(relative)
    valid = validate_name(name)
    return f'{clean}/{valid}' if clean else valid


def _not_found_types():
    try:
        from pymobiledevice3.services.afc import AfcFileNotFoundError
        return (FileNotFoundError, AfcFileNotFoundError)
    except Exception:
        return (FileNotFoundError,)


async def _stat_or_none(afc, path):
    try:
        return await afc.stat(path)
    except _not_found_types():
        return None


@asynccontextmanager
async def lockdown_session():
    try:
        from pymobiledevice3 import usbmux
        from pymobiledevice3.lockdown import create_using_usbmux
    except Exception as error:
        raise connection_failure(error, 'modules') from error
    try:
        devices = [d for d in await usbmux.list_devices() if d.is_usb]
    except Exception as error:
        raise connection_failure(error, 'usb') from error
    if len(devices) != 1:
        raise AppFilesError(
            'Conecta un solo iPhone por USB para acceder a los archivos de sus apps.'
            if not devices else 'Se detectó más de un dispositivo Apple. Conecta un solo iPhone para continuar.',
            'app-files:usb-device-count',
        )
    try:
        lockdown = await create_using_usbmux(serial=devices[0].serial, connection_type='USB', autopair=False, label='TUPAQ')
    except Exception as error:
        raise connection_failure(error, 'lockdown') from error
    async with lockdown:
        if not (lockdown.paired and lockdown.session_id):
            raise AppFilesError('No se pudo validar la autorización existente del ordenador.', 'app-files:trust-missing')
        yield lockdown


@asynccontextmanager
async def app_documents_on_lockdown(lockdown, bundle_id):
    valid = validate_bundle_id(bundle_id)
    try:
        from pymobiledevice3.services.house_arrest import HouseArrestService
        from pymobiledevice3.exceptions import AppNotInstalledError
    except Exception as error:
        raise connection_failure(error, 'modules') from error
    try:
        service = await HouseArrestService.create(lockdown, valid, documents_only=True)
    except AppNotInstalledError as error:
        raise AppFilesError('La aplicación seleccionada ya no está instalada en el iPhone.', 'app-files:not-installed') from error
    except Exception as error:
        raise AppFilesError(
            'iOS no permitió abrir la carpeta Documentos de esta aplicación. Solo las apps con intercambio de archivos habilitado permiten acceso por USB.',
            f'app-files:house-arrest:{type(error).__name__}',
        ) from error
    async with service as afc:
        yield afc


@asynccontextmanager
async def app_documents(bundle_id):
    async with lockdown_session() as lockdown:
        async with app_documents_on_lockdown(lockdown, bundle_id) as afc:
            yield afc


async def list_sharing_apps(proxy):
    """Return user apps that explicitly enable UIFileSharingEnabled."""
    apps = await proxy.get_apps(application_type='User')
    if not isinstance(apps, dict):
        return []
    result = []
    for key, info in apps.items():
        if not isinstance(info, dict):
            continue
        if info.get('UIFileSharingEnabled') not in (True, 1):
            continue
        bundle_id = info.get('CFBundleIdentifier') or key
        try:
            bundle_id = validate_bundle_id(bundle_id)
        except AppFilesError:
            continue
        name = info.get('CFBundleDisplayName') or info.get('CFBundleName') or bundle_id
        version = info.get('CFBundleShortVersionString') or info.get('CFBundleVersion') or ''
        result.append({
            'bundle_id': bundle_id,
            'name': str(name),
            'version': str(version) if version is not None else '',
        })
    result.sort(key=lambda item: (text_key(item['name']), item['bundle_id'].casefold()))
    return result


async def list_folder(afc, relative=''):
    """List files and subfolders inside /Documents[/relative]."""
    clean = normalize_relative(relative)
    target = documents_path(clean)
    names = await afc.listdir(target)
    if len(names) > MAX_ENTRIES:
        raise AppFilesError('La carpeta supera el límite de 10.000 elementos visibles.', 'app-files:too-many-entries')
    entries = []
    for name in names:
        checkpoint()
        if not isinstance(name, str) or name in ('.', '..') or name.startswith(TEMP_PREFIX):
            continue
        try:
            validate_name(name)
        except AppFilesError:
            continue
        rel = _child_relative(clean, name)
        info = await _stat_or_none(afc, f'{target}/{name}')
        if not isinstance(info, dict):
            continue
        kind_flag = info.get('st_ifmt')
        kind = 'dir' if kind_flag == 'S_IFDIR' else 'link' if kind_flag == 'S_IFLNK' else 'file'
        size = info.get('st_size') if kind == 'file' and type(info.get('st_size')) is int and info.get('st_size') >= 0 else None
        modified = info.get('st_mtime') if isinstance(info.get('st_mtime'), datetime) else None
        entries.append({'name': name, 'relative': rel, 'kind': kind, 'size': size, 'modified': modified})
    entries.sort(key=lambda item: (0 if item['kind'] == 'dir' else 1, text_key(item['name'])))
    return entries


async def inspect_m4a_codec(afc, relative, expected_size=None):
    """Read only MP4 ftyp + moov atoms over AFC to distinguish ALAC vs AAC in .m4a files."""
    import io
    import struct
    from mutagen.mp4 import MP4

    clean = normalize_relative(relative)
    if not clean or not hasattr(afc, 'fseek'):
        return ''
    remote = documents_path(clean)
    info = await _stat_or_none(afc, remote)
    if not isinstance(info, dict) or info.get('st_ifmt') != 'S_IFREG':
        return ''
    size = info.get('st_size')
    if type(size) is not int or not 12 <= size <= MAX_FILE_BYTES:
        return ''
    if expected_size is not None and size != expected_size:
        return ''
    handle = await afc.fopen(remote, 'r')
    budget = 8 * 1024**2 + 65536
    try:
        async def read(offset, length):
            nonlocal budget
            if offset < 0 or length < 0 or offset + length > size or length > budget:
                raise ValueError('header-bounds')
            budget -= length
            await afc.fseek(handle, offset)
            data = bytearray()
            while len(data) < length:
                block = await afc.fread(handle, min(65536, length - len(data)))
                if not block or len(block) > length - len(data):
                    raise ValueError('header-truncated')
                data.extend(block)
            return bytes(data)

        header = await read(0, min(size, 12))
        if len(header) < 8 or header[4:8] != b'ftyp':
            return ''
        offset = 0
        ftyp = b''
        for _ in range(1024):
            if offset + 8 > size:
                break
            atom = await read(offset, 8)
            length, kind = struct.unpack('>I4s', atom)
            start = 8
            if length == 1:
                length = struct.unpack('>Q', await read(offset + 8, 8))[0]
                start = 16
            elif length == 0:
                length = size - offset
            if not start <= length <= size - offset:
                break
            if kind == b'ftyp' and length <= 4096:
                ftyp = await read(offset, length)
            elif kind == b'moov':
                if ftyp and length <= 8 * 1024**2:
                    audio = MP4(io.BytesIO(ftyp + await read(offset, length)))
                    codec = getattr(audio.info, 'codec', '')
                    if codec == 'alac':
                        return 'ALAC'
                    if codec.startswith('mp4a'):
                        return 'AAC'
                return ''
            offset += length
    except Exception:
        return ''
    finally:
        with suppress(Exception):
            await afc.fclose(handle)
    return ''


async def inspect_m4a_codecs(bundle_id, items, on_batch=None, is_cancelled=None, batch_size=16):
    """Inspect .m4a codecs in /Documents on a single house_arrest session, emitting batches."""
    pending = {}
    results = {}
    async with app_documents(bundle_id) as afc:
        for rel, expected_size in items:
            if is_cancelled and is_cancelled():
                break
            codec = await inspect_m4a_codec(afc, rel, expected_size)
            results[rel] = codec
            pending[rel] = codec
            if len(pending) >= batch_size and on_batch is not None:
                on_batch(dict(pending))
                pending.clear()
    if pending and on_batch is not None and not (is_cancelled and is_cancelled()):
        on_batch(dict(pending))
    return results


IMAGE_THUMB_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tif', '.tiff', '.heic', '.heif'}
AUDIO_THUMB_EXTENSIONS = {'.m4a', '.m4b', '.alac', '.mp3', '.flac', '.aif', '.aiff'}
MAX_IMAGE_THUMB_BYTES = 8 * 1024 * 1024
MAX_AUDIO_THUMB_HEADER_BYTES = 5 * 1024 * 1024


def _decode_app_thumbnail(raw_image: bytes, limit: int = 72) -> bytes:
    if not raw_image:
        return b''
    from .artwork import thumbnail
    return thumbnail(raw_image, limit=limit) or b''


async def inspect_app_thumbnail(afc, relative, expected_size=None, limit=72):
    """Read bounded image bytes or embedded audio metadata over AFC and return scaled PNG thumbnail bytes."""
    import io
    import struct
    from mutagen.flac import FLAC
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4

    clean = normalize_relative(relative)
    if not clean or not hasattr(afc, 'fseek'):
        return b''
    suffix = Path(clean).suffix.lower()
    if suffix not in IMAGE_THUMB_EXTENSIONS and suffix not in AUDIO_THUMB_EXTENSIONS:
        return b''

    remote = documents_path(clean)
    info = await _stat_or_none(afc, remote)
    if not isinstance(info, dict) or info.get('st_ifmt') != 'S_IFREG':
        return b''
    size = info.get('st_size')
    if type(size) is not int or size <= 0 or size > MAX_FILE_BYTES:
        return b''
    if expected_size is not None and size != expected_size:
        return b''
    if suffix in IMAGE_THUMB_EXTENSIONS and size > MAX_IMAGE_THUMB_BYTES:
        return b''

    handle = await afc.fopen(remote, 'r')
    budget = 8 * 1024**2 + 65536
    try:
        async def read(offset, length):
            nonlocal budget
            if offset < 0 or length < 0 or offset + length > size or length > budget:
                raise ValueError('thumb-bounds')
            budget -= length
            await afc.fseek(handle, offset)
            data = bytearray()
            while len(data) < length:
                block = await afc.fread(handle, min(65536, length - len(data)))
                if not block or len(block) > length - len(data):
                    raise ValueError('thumb-truncated')
                data.extend(block)
            return bytes(data)

        if suffix in IMAGE_THUMB_EXTENSIONS:
            return _decode_app_thumbnail(await read(0, size), limit=limit)

        if suffix in ('.m4a', '.m4b', '.alac'):
            if size < 12:
                return b''
            header = await read(0, 12)
            if len(header) < 8 or header[4:8] != b'ftyp':
                return b''
            offset = 0
            ftyp = b''
            for _ in range(1024):
                if offset + 8 > size:
                    break
                atom = await read(offset, 8)
                length, kind = struct.unpack('>I4s', atom)
                start = 8
                if length == 1:
                    length = struct.unpack('>Q', await read(offset + 8, 8))[0]
                    start = 16
                elif length == 0:
                    length = size - offset
                if not start <= length <= size - offset:
                    break
                if kind == b'ftyp' and length <= 4096:
                    ftyp = await read(offset, length)
                elif kind == b'moov':
                    if ftyp and length <= 8 * 1024**2:
                        mp4 = MP4(io.BytesIO(ftyp + await read(offset, length)))
                        covers = (mp4.tags or {}).get('covr') if mp4.tags else None
                        if covers:
                            return _decode_app_thumbnail(bytes(covers[0]), limit=limit)
                    return b''
                offset += length
            return b''

        if suffix == '.mp3':
            if size < 10:
                return b''
            hdr = await read(0, 10)
            if hdr[:3] != b'ID3':
                return b''
            tag_size = ((hdr[6] & 0x7F) << 21) | ((hdr[7] & 0x7F) << 14) | ((hdr[8] & 0x7F) << 7) | (hdr[9] & 0x7F)
            total = min(size, 10 + tag_size)
            if total > MAX_AUDIO_THUMB_HEADER_BYTES:
                return b''
            tags = ID3(io.BytesIO(await read(0, total)))
            pictures = tags.getall('APIC')
            if pictures:
                cover = next((p.data for p in pictures if p.type == 3), pictures[0].data)
                return _decode_app_thumbnail(bytes(cover), limit=limit)
            return b''

        if suffix == '.flac' and size >= 8:
            hdr = await read(0, min(size, MAX_AUDIO_THUMB_HEADER_BYTES))
            if hdr[:4] == b'fLaC':
                flac = FLAC(io.BytesIO(hdr))
                if flac.pictures:
                    cover = next((p.data for p in flac.pictures if p.type == 3), flac.pictures[0].data)
                    return _decode_app_thumbnail(bytes(cover), limit=limit)
            return b''

        if suffix in ('.aif', '.aiff') and size <= MAX_AUDIO_THUMB_HEADER_BYTES:
            import mutagen
            audio = mutagen.File(io.BytesIO(await read(0, size)))
            tags = audio.tags if audio is not None else None
            if tags and hasattr(tags, 'getall'):
                pictures = tags.getall('APIC')
                if pictures:
                    cover = next((p.data for p in pictures if p.type == 3), pictures[0].data)
                    return _decode_app_thumbnail(bytes(cover), limit=limit)
            return b''
    except Exception:
        return b''
    finally:
        with suppress(Exception):
            await afc.fclose(handle)
    return b''


async def inspect_app_thumbnails(bundle_id, items, on_batch=None, is_cancelled=None, batch_size=8, limit=72):
    """Fetch bounded image/cover thumbnails in /Documents over a single house_arrest session."""
    pending = {}
    results = {}
    async with app_documents(bundle_id) as afc:
        for rel, expected_size in items:
            if is_cancelled and is_cancelled():
                break
            thumb = await inspect_app_thumbnail(afc, rel, expected_size, limit=limit)
            results[rel] = thumb
            pending[rel] = thumb
            if len(pending) >= batch_size and on_batch is not None:
                on_batch(dict(pending))
                pending.clear()
    if pending and on_batch is not None and not (is_cancelled and is_cancelled()):
        on_batch(dict(pending))
    return results


async def create_folder(afc, relative, folder_name):
    """Create a new folder inside /Documents[/relative] without overwriting anything."""
    name = validate_name(folder_name.strip() if isinstance(folder_name, str) else '')
    rel = _child_relative(relative, name)
    target = documents_path(rel)
    if await _stat_or_none(afc, target) is not None:
        raise AppFilesError('Ya existe un archivo o carpeta con ese nombre.', 'app-files:exists')
    await afc.makedirs(target)
    created = await _stat_or_none(afc, target)
    if not isinstance(created, dict) or created.get('st_ifmt') != 'S_IFDIR':
        raise AppFilesError('No se pudo verificar la creación de la carpeta en el iPhone.', 'app-files:mkdir-verify')
    return rel


def _collect_local_uploads(local_paths):
    """Collect local files and empty subfolders without following directory symlinks."""
    files = []
    folders = []
    seen_folders = set()
    visited_dirs = 0
    for raw in local_paths:
        checkpoint()
        source = Path(raw)
        if not source.exists():
            raise AppFilesError('Uno de los archivos seleccionados ya no existe.', 'app-files:source-missing')
        name = validate_name(source.name)
        if source.is_file():
            size = source.stat().st_size
            if size > MAX_FILE_BYTES:
                raise AppFilesError('Un archivo supera el límite de 128 GB.', 'app-files:file-size')
            files.append((source, name, size))
        elif source.is_dir() and not source.is_symlink():
            pending = [(source, name)]
            while pending:
                checkpoint()
                current, rel = pending.pop(0)
                visited_dirs += 1
                if visited_dirs > MAX_FOLDERS:
                    raise AppFilesError('La selección supera el límite de 500 carpetas.', 'app-files:too-many-folders')
                if rel not in seen_folders:
                    seen_folders.add(rel)
                    folders.append(rel)
                with os.scandir(current) as it:
                    children = sorted(it, key=lambda entry: entry.name.casefold())
                for entry in children:
                    checkpoint()
                    if entry.is_symlink():
                        continue
                    child_name = validate_name(entry.name)
                    child_rel = f'{rel}/{child_name}'
                    if entry.is_dir(follow_symlinks=False):
                        pending.append((Path(entry.path), child_rel))
                    elif entry.is_file(follow_symlinks=False):
                        size = entry.stat(follow_symlinks=False).st_size
                        if size > MAX_FILE_BYTES:
                            raise AppFilesError('Un archivo supera el límite de 128 GB.', 'app-files:file-size')
                        files.append((Path(entry.path), child_rel, size))
                        if len(files) > MAX_UPLOAD_FILES:
                            raise AppFilesError('La selección supera el límite de 2.000 archivos por envío.', 'app-files:too-many-files')
        else:
            raise AppFilesError('Solo se pueden copiar archivos y carpetas normales.', 'app-files:source-type')
        if len(files) > MAX_UPLOAD_FILES:
            raise AppFilesError('La selección supera el límite de 2.000 archivos por envío.', 'app-files:too-many-files')
    return folders, files


async def _verify_remote_file(afc, remote_path, expected_size, expected_digest):
    info = await _stat_or_none(afc, remote_path)
    if not isinstance(info, dict) or info.get('st_ifmt') != 'S_IFREG' or info.get('st_size') != expected_size:
        raise AppFilesError('El archivo copiado no coincide con el tamaño esperado.', 'app-files:upload-size')
    if expected_size > HASH_VERIFY_MAX_BYTES:
        return
    digest = hashlib.sha256()
    handle = await afc.fopen(remote_path, 'r')
    remaining = expected_size
    try:
        while remaining > 0:
            checkpoint()
            block = await afc.fread(handle, min(CHUNK, remaining))
            if not block or len(block) > remaining:
                raise AppFilesError('La verificación del archivo copiado quedó incompleta.', 'app-files:upload-truncated')
            digest.update(block)
            remaining -= len(block)
    finally:
        await afc.fclose(handle)
    if digest.hexdigest() != expected_digest:
        raise AppFilesError('La comprobación de integridad del archivo copiado falló.', 'app-files:upload-hash')


CONFLICT_POLICIES = ('skip', 'rename', 'replace')


async def _unique_remote_path(afc, remote):
    parent = str(PurePosixPath(remote).parent)
    name = PurePosixPath(remote).name
    stem = PurePosixPath(name).stem
    suffix = PurePosixPath(name).suffix
    for counter in range(2, 10000):
        candidate_name = validate_name(f'{stem} ({counter}){suffix}')
        candidate = f'{parent}/{candidate_name}'
        if await _stat_or_none(afc, candidate) is None:
            return candidate
    raise AppFilesError('Demasiados archivos con el mismo nombre en la carpeta.', 'app-files:name-collisions')


def _unique_local_path(target):
    stem = target.stem
    suffix = target.suffix
    for counter in range(2, 10000):
        candidate = target.with_name(f'{stem} ({counter}){suffix}')
        if not candidate.exists():
            return candidate
    raise AppFilesError('Demasiados archivos con el mismo nombre en la carpeta local.', 'app-files:local-collisions')


async def rename_entry(afc, relative, new_name):
    """Rename a file or folder strictly within its parent directory inside /Documents."""
    clean = normalize_relative(relative)
    if not clean:
        raise AppFilesError('No se puede renombrar la carpeta raíz Documentos.', 'app-files:rename-root')
    validated = validate_name(new_name)
    parent_rel = parent_relative(clean)
    target_rel = f'{parent_rel}/{validated}' if parent_rel else validated
    if target_rel == clean:
        return target_rel
    source_remote = documents_path(clean)
    target_remote = documents_path(target_rel)
    if await _stat_or_none(afc, source_remote) is None:
        raise AppFilesError('El elemento seleccionado ya no existe en el iPhone.', 'app-files:rename-missing')
    if await _stat_or_none(afc, target_remote) is not None:
        raise AppFilesError('Ya existe un archivo o carpeta con ese nombre.', 'app-files:exists')
    await afc.rename(source_remote, target_remote)
    if await _stat_or_none(afc, target_remote) is None:
        raise AppFilesError('No se pudo confirmar el cambio de nombre en el iPhone.', 'app-files:rename-verify')
    return target_rel


async def upload_paths(afc, relative, local_paths, progress=None, conflict_policy='skip'):
    """Upload local files/folders into /Documents[/relative] with SHA-256 verification."""
    policy = conflict_policy if conflict_policy in CONFLICT_POLICIES else 'skip'
    clean = normalize_relative(relative)
    parent = documents_path(clean)
    parent_stat = await _stat_or_none(afc, parent)
    if not isinstance(parent_stat, dict) or parent_stat.get('st_ifmt') != 'S_IFDIR':
        raise AppFilesError('La carpeta de destino ya no existe en la aplicación.', 'app-files:dest-missing')
    folders, files = _collect_local_uploads(local_paths)
    if not folders and not files:
        return {'uploaded': 0, 'skipped': 0, 'folders_created': 0, 'cancelled': False}
    folders_created = 0
    for folder_rel in folders:
        checkpoint()
        remote_dir = documents_path(f'{clean}/{folder_rel}' if clean else folder_rel)
        existing = await _stat_or_none(afc, remote_dir)
        if existing is None:
            await afc.makedirs(remote_dir)
            folders_created += 1
        elif existing.get('st_ifmt') != 'S_IFDIR':
            raise AppFilesError('Ya existe un archivo con el mismo nombre que una carpeta a subir.', 'app-files:dir-collision')

    total_bytes = sum(max(1, size) for _, _, size in files) or 1
    done_bytes = 0
    uploaded = 0
    skipped = 0
    for index, (source, rel_sub, size) in enumerate(files):
        try:
            checkpoint()
        except TransferCancelled:
            return {'uploaded': uploaded, 'skipped': skipped, 'folders_created': folders_created, 'cancelled': True}
        remote_rel = f'{clean}/{rel_sub}' if clean else rel_sub
        remote = documents_path(remote_rel)
        existing_info = await _stat_or_none(afc, remote)
        if existing_info is not None:
            if policy == 'skip':
                skipped += 1
                done_bytes += max(1, size)
                if progress:
                    progress(min(100, round(done_bytes * 100 / total_bytes)), 100, f'Omitido (ya existe): {source.name}')
                continue
            elif policy == 'rename':
                remote = await _unique_remote_path(afc, remote)
            elif policy == 'replace':
                if existing_info.get('st_ifmt') == 'S_IFDIR':
                    raise AppFilesError('No se puede reemplazar una carpeta con un archivo.', 'app-files:dir-collision')
        remote_parent = str(PurePosixPath(remote).parent)
        tmp = f'{remote_parent}/{TEMP_PREFIX}{uuid.uuid4().hex}'
        local_hash = hashlib.sha256()
        if progress:
            progress(min(99, round(done_bytes * 100 / total_bytes)), 100, f'Copiando {index + 1} de {len(files)}: {source.name}')
        try:
            handle = await afc.fopen(tmp, 'w')
            write_failed = False
            try:
                with source.open('rb') as stream:
                    while True:
                        checkpoint()
                        block = stream.read(WRITE_CHUNK)
                        if not block:
                            break
                        await afc.fwrite(handle, block)
                        local_hash.update(block)
                        done_bytes += len(block)
                        if progress:
                            progress(min(99, round(done_bytes * 100 / total_bytes)), 100, f'Copiando {index + 1} de {len(files)}: {source.name}')
            except BaseException:
                write_failed = True
                raise
            finally:
                if write_failed:
                    with suppress(Exception):
                        await afc.fclose(handle)
                else:
                    await afc.fclose(handle)
            if size == 0:
                done_bytes += 1
            await _verify_remote_file(afc, tmp, size, local_hash.hexdigest())
            current_existing = await _stat_or_none(afc, remote)
            if current_existing is not None:
                if policy == 'replace' and current_existing.get('st_ifmt') != 'S_IFDIR':
                    await afc.rm_single(remote)
                elif policy == 'rename':
                    remote = await _unique_remote_path(afc, remote)
                else:
                    with suppress(Exception):
                        await afc.rm_single(tmp, force=True)
                    skipped += 1
                    continue
            await afc.rename(tmp, remote)
            uploaded += 1
        except TransferCancelled:
            with suppress(Exception):
                await afc.rm_single(tmp, force=True)
            return {'uploaded': uploaded, 'skipped': skipped, 'folders_created': folders_created, 'cancelled': True}
        except Exception:
            with suppress(Exception):
                await afc.rm_single(tmp, force=True)
            raise
    if progress:
        progress(100, 100, 'Copia completada.')
    return {'uploaded': uploaded, 'skipped': skipped, 'folders_created': folders_created, 'cancelled': False}


async def _collect_remote_exports(afc, relative_paths):
    """Expand selected remote files/folders without following symlinks."""
    files = []
    folders = []
    visited_dirs = 0
    for raw in relative_paths:
        checkpoint()
        rel = normalize_relative(raw)
        if not rel:
            raise AppFilesError('Selecciona un archivo o carpeta concreto para exportar.', 'app-files:export-root')
        remote = documents_path(rel)
        info = await _stat_or_none(afc, remote)
        if not isinstance(info, dict):
            raise AppFilesError('Uno de los elementos seleccionados ya no existe en el iPhone.', 'app-files:export-missing')
        kind = info.get('st_ifmt')
        top_name = rel.rsplit('/', 1)[-1]
        if kind == 'S_IFREG':
            size = info.get('st_size')
            if type(size) is not int or not 0 <= size <= MAX_FILE_BYTES:
                raise AppFilesError('El archivo supera el tamaño admitido para exportar.', 'app-files:file-size')
            files.append((remote, Path(top_name), size))
        elif kind == 'S_IFDIR':
            pending = [(remote, Path(top_name))]
            while pending:
                checkpoint()
                cur_remote, cur_local = pending.pop(0)
                visited_dirs += 1
                if visited_dirs > MAX_FOLDERS:
                    raise AppFilesError('La exportación supera el límite de 500 carpetas.', 'app-files:too-many-folders')
                folders.append(cur_local)
                for name in await afc.listdir(cur_remote):
                    checkpoint()
                    if not isinstance(name, str) or name in ('.', '..') or name.startswith(TEMP_PREFIX):
                        continue
                    validate_name(name)
                    child_remote = f'{cur_remote}/{name}'
                    child_info = await _stat_or_none(afc, child_remote)
                    if not isinstance(child_info, dict):
                        continue
                    child_kind = child_info.get('st_ifmt')
                    if child_kind == 'S_IFDIR':
                        pending.append((child_remote, cur_local / name))
                    elif child_kind == 'S_IFREG':
                        size = child_info.get('st_size')
                        if type(size) is not int or not 0 <= size <= MAX_FILE_BYTES:
                            raise AppFilesError('Un archivo supera el tamaño admitido para exportar.', 'app-files:file-size')
                        files.append((child_remote, cur_local / name, size))
                        if len(files) > MAX_UPLOAD_FILES:
                            raise AppFilesError('La exportación supera el límite de 2.000 archivos.', 'app-files:too-many-files')
        # Symlinks are skipped safely rather than followed.
    return folders, files


async def export_entries(afc, relative_paths, destination_folder, progress=None, conflict_policy='skip'):
    """Export selected remote files/folders to destination_folder honoring conflict_policy."""
    policy = conflict_policy if conflict_policy in CONFLICT_POLICIES else 'skip'
    destination = Path(destination_folder).resolve()
    if not destination.is_dir():
        raise AppFilesError('La carpeta de destino en el ordenador no existe.', 'app-files:local-dest')
    folders, files = await _collect_remote_exports(afc, relative_paths)
    for folder_rel in folders:
        target_dir = (destination / folder_rel).resolve()
        if destination not in target_dir.parents:
            raise AppFilesError('Ruta local de destino no válida.', 'app-files:local-path')
        target_dir.mkdir(parents=True, exist_ok=True)
    total_bytes = sum(max(1, size) for _, _, size in files) or 1
    done_bytes = 0
    exported = 0
    skipped = 0
    with tempfile.TemporaryDirectory(prefix='.tupaq-app-export-', dir=destination) as temp_dir:
        temp_root = Path(temp_dir)
        for index, (remote, local_rel, size) in enumerate(files):
            try:
                checkpoint()
            except TransferCancelled:
                return {'exported': exported, 'skipped': skipped, 'cancelled': True}
            target = (destination / local_rel).resolve()
            if destination not in target.parents:
                raise AppFilesError('Ruta local de destino no válida.', 'app-files:local-path')
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if policy == 'skip':
                    skipped += 1
                    done_bytes += max(1, size)
                    if progress:
                        progress(min(100, round(done_bytes * 100 / total_bytes)), 100, f'Omitido (ya existe): {local_rel.name}')
                    continue
                elif policy == 'rename':
                    target = _unique_local_path(target)
                elif policy == 'replace' and target.is_dir():
                    raise AppFilesError('No se puede reemplazar una carpeta local con un archivo.', 'app-files:local-path')
            staged = temp_root / f'item-{index}'
            if progress:
                progress(min(99, round(done_bytes * 100 / total_bytes)), 100, f'Exportando {index + 1} de {len(files)}: {local_rel.name}')
            handle = await afc.fopen(remote, 'r')
            remaining = size
            try:
                with staged.open('wb') as output:
                    while remaining > 0:
                        checkpoint()
                        block = await afc.fread(handle, min(CHUNK, remaining))
                        if not block or len(block) > remaining:
                            raise AppFilesError('La lectura del archivo desde el iPhone quedó incompleta.', 'app-files:export-truncated')
                        output.write(block)
                        remaining -= len(block)
                        done_bytes += len(block)
                        if progress:
                            progress(min(99, round(done_bytes * 100 / total_bytes)), 100, f'Exportando {index + 1} de {len(files)}: {local_rel.name}')
            except TransferCancelled:
                return {'exported': exported, 'skipped': skipped, 'cancelled': True}
            finally:
                await afc.fclose(handle)
            if size == 0:
                done_bytes += 1
            if staged.stat().st_size != size:
                raise AppFilesError('El archivo exportado no coincide con el tamaño original.', 'app-files:export-size')
            if target.exists():
                if policy == 'replace' and not target.is_dir():
                    os.replace(str(staged), str(target))
                    exported += 1
                    continue
                elif policy == 'rename':
                    target = _unique_local_path(target)
                else:
                    skipped += 1
                    continue
            shutil.move(str(staged), str(target))
            exported += 1
    if progress:
        progress(100, 100, 'Exportación completada.')
    return {'exported': exported, 'skipped': skipped, 'cancelled': False}


async def delete_entries(afc, relative_paths, progress=None):
    """Delete selected files or folders strictly inside /Documents."""
    targets = []
    for raw in relative_paths:
        rel = normalize_relative(raw)
        if not rel:
            raise AppFilesError('No se puede eliminar la carpeta raíz Documentos.', 'app-files:delete-root')
        targets.append((rel, documents_path(rel)))
    if not targets:
        return {'deleted': 0, 'cancelled': False}
    deleted = 0
    for index, (rel, remote) in enumerate(targets):
        try:
            checkpoint()
        except TransferCancelled:
            return {'deleted': deleted, 'cancelled': True}
        name = rel.rsplit('/', 1)[-1]
        if progress:
            progress(round(index * 100 / len(targets)), 100, f'Eliminando {index + 1} de {len(targets)}: {name}')
        info = await _stat_or_none(afc, remote)
        if info is None:
            continue
        if info.get('st_ifmt') == 'S_IFDIR':
            await afc.rm(remote)
        else:
            await afc.rm_single(remote)
        if await _stat_or_none(afc, remote) is not None:
            raise AppFilesError('No se pudo confirmar la eliminación del elemento en el iPhone.', 'app-files:delete-verify')
        deleted += 1
    if progress:
        progress(100, 100, 'Eliminación completada.')
    return {'deleted': deleted, 'cancelled': False}


async def ensure_remote_dir(afc, relative=''):
    """Ensure /Documents[/relative] exists as a directory, creating missing parents."""
    clean = normalize_relative(relative)
    current = DOCUMENTS_ROOT
    root_info = await _stat_or_none(afc, current)
    if not isinstance(root_info, dict) or root_info.get('st_ifmt') != 'S_IFDIR':
        raise AppFilesError('La carpeta Documentos de la aplicación no está disponible.', 'app-files:dest-missing')
    if not clean:
        return current
    for part in clean.split('/'):
        checkpoint()
        current = f'{current}/{part}'
        info = await _stat_or_none(afc, current)
        if info is None:
            await afc.makedirs(current)
        elif info.get('st_ifmt') != 'S_IFDIR':
            raise AppFilesError('Ya existe un archivo con el mismo nombre que la carpeta de destino.', 'app-files:dir-collision')
    return current


async def upload_local_file_to_app(afc, local_file, remote_rel, conflict_policy='skip', byte_progress=None):
    """Upload one local file into /Documents/<remote_rel> with SHA-256 verification."""
    policy = conflict_policy if conflict_policy in CONFLICT_POLICIES else 'skip'
    source = Path(local_file)
    size = source.stat().st_size
    if size > MAX_FILE_BYTES:
        raise AppFilesError('Un archivo supera el límite de 128 GB.', 'app-files:file-size')
    clean = normalize_relative(remote_rel)
    if not clean:
        raise AppFilesError('La ruta de destino dentro de la aplicación no es válida.', 'app-files:path')
    parent_rel = parent_relative(clean)
    await ensure_remote_dir(afc, parent_rel)
    remote = documents_path(clean)
    existing_info = await _stat_or_none(afc, remote)
    if existing_info is not None:
        if policy == 'skip':
            return 'skipped', remote
        elif policy == 'rename':
            remote = await _unique_remote_path(afc, remote)
        elif policy == 'replace':
            if existing_info.get('st_ifmt') == 'S_IFDIR':
                raise AppFilesError('No se puede reemplazar una carpeta con un archivo.', 'app-files:dir-collision')
    remote_parent = str(PurePosixPath(remote).parent)
    tmp = f'{remote_parent}/{TEMP_PREFIX}{uuid.uuid4().hex}'
    local_hash = hashlib.sha256()
    done = 0
    try:
        handle = await afc.fopen(tmp, 'w')
        write_failed = False
        try:
            with source.open('rb') as stream:
                while True:
                    checkpoint()
                    block = stream.read(WRITE_CHUNK)
                    if not block:
                        break
                    await afc.fwrite(handle, block)
                    local_hash.update(block)
                    done += len(block)
                    if byte_progress:
                        byte_progress(done, max(1, size))
        except BaseException:
            write_failed = True
            raise
        finally:
            if write_failed:
                with suppress(Exception):
                    await afc.fclose(handle)
            else:
                await afc.fclose(handle)
        await _verify_remote_file(afc, tmp, size, local_hash.hexdigest())
        current_existing = await _stat_or_none(afc, remote)
        if current_existing is not None:
            if policy == 'replace' and current_existing.get('st_ifmt') != 'S_IFDIR':
                await afc.rm_single(remote)
            elif policy == 'rename':
                remote = await _unique_remote_path(afc, remote)
            else:
                with suppress(Exception):
                    await afc.rm_single(tmp, force=True)
                return 'skipped', remote
        await afc.rename(tmp, remote)
        return 'uploaded', remote
    except BaseException:
        with suppress(Exception):
            await afc.rm_single(tmp, force=True)
        raise


async def stage_audio_for_import(afc, relative_paths, destination_folder, allow_convert=False, progress=None):
    """Download supported audio files from /Documents into a local staging folder for the Import queue."""
    from .audio import EXTENSIONS
    from .transcode import CONVERTIBLE_EXTENSIONS
    destination = Path(destination_folder).resolve()
    if not destination.is_dir():
        raise AppFilesError('La carpeta temporal de preparación no existe.', 'app-files:local-dest')
    _, all_files = await _collect_remote_exports(afc, relative_paths)
    supported = set(EXTENSIONS) | (set(CONVERTIBLE_EXTENSIONS) if allow_convert else set())
    audio_files = []
    skipped_non_audio = 0
    skipped_convertible = 0
    for remote, local_rel, size in all_files:
        suffix = local_rel.suffix.casefold()
        if suffix in supported:
            audio_files.append((remote, local_rel, size))
        elif suffix in CONVERTIBLE_EXTENSIONS:
            skipped_convertible += 1
        else:
            skipped_non_audio += 1
    if not audio_files:
        return {
            'staged': [],
            'skipped_non_audio': skipped_non_audio,
            'skipped_convertible': skipped_convertible,
            'cancelled': False,
        }
    total_bytes = sum(max(1, size) for _, _, size in audio_files) or 1
    done_bytes = 0
    staged_paths = []
    with tempfile.TemporaryDirectory(prefix='.tupaq-stage-', dir=destination) as temp_dir:
        temp_root = Path(temp_dir)
        for index, (remote, local_rel, size) in enumerate(audio_files):
            try:
                checkpoint()
            except TransferCancelled:
                return {
                    'staged': staged_paths,
                    'skipped_non_audio': skipped_non_audio,
                    'skipped_convertible': skipped_convertible,
                    'cancelled': True,
                }
            target = (destination / local_rel.name).resolve()
            if target.parent != destination:
                raise AppFilesError('Ruta local de preparación no válida.', 'app-files:local-path')
            if target.exists():
                target = _unique_local_path(target)
            staged = temp_root / f'audio-{index}'
            if progress:
                progress(min(99, round(done_bytes * 100 / total_bytes)), 100, f'Preparando audio {index + 1} de {len(audio_files)}: {local_rel.name}')
            handle = await afc.fopen(remote, 'r')
            remaining = size
            try:
                with staged.open('wb') as output:
                    while remaining > 0:
                        checkpoint()
                        block = await afc.fread(handle, min(CHUNK, remaining))
                        if not block or len(block) > remaining:
                            raise AppFilesError('La lectura del archivo desde el iPhone quedó incompleta.', 'app-files:export-truncated')
                        output.write(block)
                        remaining -= len(block)
                        done_bytes += len(block)
                        if progress:
                            progress(min(99, round(done_bytes * 100 / total_bytes)), 100, f'Preparando audio {index + 1} de {len(audio_files)}: {local_rel.name}')
            except TransferCancelled:
                return {
                    'staged': staged_paths,
                    'skipped_non_audio': skipped_non_audio,
                    'skipped_convertible': skipped_convertible,
                    'cancelled': True,
                }
            finally:
                await afc.fclose(handle)
            if size == 0:
                done_bytes += 1
            if staged.stat().st_size != size:
                raise AppFilesError('El archivo copiado no coincide con el tamaño original.', 'app-files:export-size')
            shutil.move(str(staged), str(target))
            staged_paths.append(str(target))
    if progress:
        progress(100, 100, 'Audios preparados para importar.')
    return {
        'staged': staged_paths,
        'skipped_non_audio': skipped_non_audio,
        'skipped_convertible': skipped_convertible,
        'cancelled': False,
    }


async def _run_action_async(action, bundle_id=None, relative='', payload=None, progress=None):
    if action == 'list_apps':
        from pymobiledevice3.services.installation_proxy import InstallationProxyService
        async with lockdown_session() as lockdown:
            async with InstallationProxyService(lockdown) as proxy:
                return {'action': 'list_apps', 'apps': await list_sharing_apps(proxy)}
    async with app_documents(bundle_id) as afc:
        if action == 'list_folder':
            entries = await list_folder(afc, relative)
            return {'action': 'list_folder', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), 'entries': entries}
        if action == 'create_folder':
            created = await create_folder(afc, relative, payload)
            entries = await list_folder(afc, relative)
            return {'action': 'create_folder', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), 'created': created, 'entries': entries}
        if action == 'rename':
            item_rel, new_name = payload
            renamed = await rename_entry(afc, item_rel, new_name)
            entries = await list_folder(afc, relative)
            return {'action': 'rename', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), 'renamed': renamed, 'entries': entries}
        if action == 'upload':
            if isinstance(payload, dict):
                paths, policy = payload.get('paths') or [], payload.get('conflict_policy', 'skip')
            else:
                paths, policy = payload or [], 'skip'
            summary = await upload_paths(afc, relative, paths, progress=progress, conflict_policy=policy)
            entries = None if summary.get('cancelled') else await list_folder(afc, relative)
            return {'action': 'upload', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), 'entries': entries, **summary}
        if action == 'export':
            if isinstance(payload, dict):
                items, destination, policy = payload.get('items') or [], payload.get('destination'), payload.get('conflict_policy', 'skip')
            else:
                items, destination = payload
                policy = 'skip'
            summary = await export_entries(afc, items, destination, progress=progress, conflict_policy=policy)
            return {'action': 'export', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), **summary}
        if action == 'stage_music':
            items = payload.get('items') or []
            destination = payload.get('destination')
            allow_convert = bool(payload.get('allow_convert'))
            summary = await stage_audio_for_import(afc, items, destination, allow_convert=allow_convert, progress=progress)
            return {'action': 'stage_music', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), **summary}
        if action == 'delete':
            summary = await delete_entries(afc, payload or [], progress=progress)
            entries = None if summary.get('cancelled') else await list_folder(afc, relative)
            return {'action': 'delete', 'bundle_id': bundle_id, 'relative': normalize_relative(relative), 'entries': entries, **summary}
    raise AppFilesError('Acción de archivos de aplicación no reconocida.', 'app-files:action')


def run_app_action(action, bundle_id=None, relative='', payload=None, progress=None):
    token = CURRENT.set(getattr(progress, 'control', None))
    try:
        return asyncio.run(_run_action_async(action, bundle_id, relative, payload, progress))
    except AppFilesError:
        raise
    except LibraryError as error:
        raise AppFilesError(str(error), error.diagnostic) from error
    except TransferCancelled:
        return {'action': action, 'cancelled': True}
    except Exception as error:
        raise AppFilesError(
            'No se pudo completar la operación en los archivos de la aplicación.',
            f'app-files:{action}:{type(error).__name__}',
        ) from error
    finally:
        CURRENT.reset(token)
