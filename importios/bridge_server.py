"""JSON/HTTP + SSE bridge exposing TUPAQ's verified Python USB/audio engine to the Electron + React 19 UI."""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
from urllib.parse import parse_qs, unquote, urlsplit

from .app_files import (
    AUDIO_THUMB_EXTENSIONS,
    IMAGE_THUMB_EXTENSIONS,
    AppFilesError,
    documents_path,
    inspect_app_thumbnails,
    inspect_m4a_codecs,
    normalize_relative,
    parent_relative,
    run_app_action,
)
from .artwork import PREVIEW_BYTES, image_info, preview_image, thumbnail
from .audio import EXTENSIONS, inspect_audio, read_artwork
from .bulk import MAX_SELECTION
from .cancellation import CURRENT as CURRENT_TRANSFER_CONTROL, TransferCancelled, TransferControl
from .devices import DiscoveryError, discover
from .duplicates import duplicate_ids_in_library, matches_phone_library
from .history import recent as recent_history, record as record_history
from .library import LibraryError, catalogue_stamp, format_diagnostics, read_catalogue, read_phone_library
from .library_fields import local_tracks
from .lyrics import embedded_lyrics
from .player import AudioPreviewPlayer
from .preparation import expand
from .recovery import pending_receipt
from .transcode import CONVERTIBLE_EXTENSIONS, convert_to_m4a, find_ffmpeg
from .transfers import TransferError, fetch_preview_audio, run_transfer
from .updates import check_for_updates
from .version import VERSION

MAX_SIZE = 256 * 1024 * 1024
MAX_CONVERT_SOURCE_SIZE = 512 * 1024 * 1024


def _now_hms() -> str:
    return datetime.now().strftime('%H:%M:%S')


def _default_data_dir() -> Path:
    if sys.platform == 'win32':
        base = Path(
            __import__('os').environ.get('LOCALAPPDATA')
            or (Path.home() / 'AppData' / 'Local')
        )
        return base / 'TUPAQ'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'TUPAQ'
    base = Path(__import__('os').environ.get('XDG_DATA_HOME') or (Path.home() / '.local' / 'share'))
    return base / 'TUPAQ'


DEFAULT_SETTINGS = {
    'theme': 'dark',
    'glassMode': 'frosted',
    'glassFrost': 20,
    'glassScene': 'tupaq',
    'language': 'es',
    'reduceMotion': False,
    'reduceTransparency': False,
    'showRightMonitor': True,
    'showLiveLogs': True,
    'libraryPath': str(Path.home() / 'Music'),
    'exportStructure': 'flat',  # 'flat' | 'artist_album'
    'exportIncremental': False,
    'importLyrics': True,
    'metadataPolicy': 'keep',  # 'keep' | 'filename'
    'convertAudio': False,
    'convertCodec': 'alac',  # 'alac' | 'aac'
    'ffmpegPath': '',
    'importArtwork': True,
    'embedArtwork': False,
    'autoRead': True,
    'autoImport': False,
    'refreshAfterTransfer': True,
    'autoCheckUpdates': True,
    'advancedRecovery': False,
}


class EventBus:
    """Thread-safe Server-Sent Events broadcaster."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue] = set()

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=512)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def publish(self, event: str, payload: dict) -> None:
        packet = {'event': event, 'data': payload}
        with self._lock:
            targets = list(self._subscribers)
        for q in targets:
            try:
                q.put_nowait(packet)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(packet)
                except queue.Empty:
                    pass


class BridgeEngine:
    """Stateful orchestrator around TUPAQ's verified Python USB & audio modules."""

    def __init__(self, data_dir: Path | None = None, auto_poll: bool = True, synthetic: bool = False) -> None:
        self.data_dir = Path(data_dir) if data_dir else _default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.backup_root = self.data_dir / 'backups'
        self.settings_file = self.data_dir / 'ui_settings.json'
        self.temp_dir = Path(tempfile.mkdtemp(prefix='tupaq-bridge-'))
        self.bus = EventBus()
        self._lock = threading.RLock()

        self.settings = self._load_settings()
        self.logs: list[dict] = []
        self._log_seq = 0

        # Device & library state
        self.connected = False
        self.connection_token: str | None = None
        self.catalogue_stamp = None
        self.device_name = 'iPhone'
        self.device_details: dict = {}
        self.device_error: str = ''
        self.last_diagnostic: str = ''
        self.diagnostic_result: dict | None = None

        self.library_tracks: list[dict] = []
        self.library_by_id: dict[str, dict] = {}
        self.playlists: list[dict] = []
        self.artwork_cache: dict[str, bytes] = {}
        self.library_loading = False
        self.library_ready = False

        # Import queue state
        self.queue_tracks: dict[str, dict] = {}
        self.queue_order: list[str] = []
        self.queue_errors: list[str] = []
        self.queue_preparing = False
        self.queue_progress = {'done': 0, 'total': 0}

        # App files state
        self.app_list: list[dict] = []
        self.app_current_bundle: str = ''
        self.app_current_path: str = ''
        self.app_entries: list[dict] = []
        self.app_thumb_cache: dict[tuple, bytes] = {}
        self.app_busy = False
        self.app_progress = {'value': 0, 'total': 100, 'label': ''}
        self.app_control: TransferControl | None = None
        self.app_paused = False

        # Active transfer / operation state
        self.transfer_active = False
        self.transfer_mode: str = ''
        self.transfer_phase: int = 0
        self.transfer_progress = {'value': 0, 'total': 100, 'label': '', 'trackId': ''}
        self.transfer_control: TransferControl | None = None
        self.transfer_paused = False
        self._worker_thread: threading.Thread | None = None
        self._art_thread: threading.Thread | None = None
        self._art_stop = threading.Event()
        self._poll_stop = threading.Event()

        # Audio preview player & update info
        self.player = AudioPreviewPlayer()
        self.playing_id: str = ''
        self.update_info: dict = {'update_available': False, 'current': VERSION}

        self.add_log('info', f'TUPAQ v{VERSION} engine initialized · USB & AFC bridge ready.')

        if synthetic:
            self.load_synthetic_demo()
        elif auto_poll:
            t = threading.Thread(target=self._poll_loop, daemon=True)
            t.start()
            if self.settings.get('autoCheckUpdates', True):
                threading.Thread(target=self.check_updates, daemon=True).start()

    # ------------------------------------------------------------------
    # Logging & settings
    # ------------------------------------------------------------------
    def add_log(self, kind: str, text: str) -> dict:
        with self._lock:
            self._log_seq += 1
            entry = {
                'id': self._log_seq,
                'type': kind,  # 'info' | 'success' | 'pending' | 'warning' | 'error'
                'time': _now_hms(),
                'text': str(text),
            }
            self.logs.append(entry)
            if len(self.logs) > 250:
                self.logs = self.logs[-250:]
        self.bus.publish('log', entry)
        return entry

    def _load_settings(self) -> dict:
        merged = dict(DEFAULT_SETTINGS)
        if self.settings_file.is_file():
            try:
                raw = json.loads(self.settings_file.read_text(encoding='utf-8'))
                if isinstance(raw, dict):
                    for k in DEFAULT_SETTINGS:
                        if k in raw:
                            merged[k] = raw[k]
            except Exception:
                pass
        return merged

    def save_settings(self, patch: dict) -> dict:
        with self._lock:
            for k, v in (patch or {}).items():
                if k in DEFAULT_SETTINGS:
                    self.settings[k] = v
            try:
                self.settings_file.write_text(json.dumps(self.settings, indent=2, ensure_ascii=False), encoding='utf-8')
            except OSError:
                pass
            snap = dict(self.settings)
        self.bus.publish('settings', snap)
        return snap

    def reset_settings(self) -> dict:
        with self._lock:
            self.settings = dict(DEFAULT_SETTINGS)
            try:
                self.settings_file.write_text(json.dumps(self.settings, indent=2, ensure_ascii=False), encoding='utf-8')
            except OSError:
                pass
            snap = dict(self.settings)
        self.add_log('info', 'Preferences restored to factory defaults.')
        self.bus.publish('settings', snap)
        return snap

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------
    def _serialize_library_track(self, t: dict) -> dict:
        tid = str(t.get('id', ''))
        return {
            'id': tid,
            'title': t.get('title') or 'Sin título',
            'artist': t.get('artist') or 'Artista desconocido',
            'album': t.get('album') or 'Álbum desconocido',
            'format_label': t.get('format_label') or t.get('format') or 'Audio',
            'duration': t.get('duration') or 0,
            'size': t.get('size') if isinstance(t.get('size'), int) else 0,
            'is_local': bool(t.get('is_local', True)),
            'usb_exists': bool(t.get('usb_exists', bool(t.get('afc_path')))),
            'afc_path': t.get('afc_path') or '',
            'has_artwork': bool(tid in self.artwork_cache or t.get('has_artwork')),
            'artwork_ready': tid in self.artwork_cache,
            'bitrate': t.get('bitrate'),
            'sample_rate': t.get('sample_rate'),
            'track_number': t.get('track_number'),
            'year': t.get('year'),
            'genre': t.get('genre') or '',
        }

    def _serialize_queue_track(self, t: dict) -> dict:
        tid = str(t.get('id', ''))
        dup_phone = matches_phone_library(t, self.library_tracks) if self.library_tracks else False
        return {
            'id': tid,
            'title': t.get('title') or Path(t.get('path', 'Audio')).stem,
            'artist': t.get('artist') or '',
            'album': t.get('album') or '',
            'album_artist': t.get('album_artist') or '',
            'genre': t.get('genre') or '',
            'year': t.get('year') or '',
            'track_number': t.get('track_number') or '',
            'format': t.get('format') or 'M4A',
            'format_label': t.get('format_label') or t.get('format') or 'M4A',
            'duration': t.get('duration') or 0,
            'size': t.get('size') or 0,
            'path': t.get('path') or '',
            'converted_from': t.get('converted_from') or '',
            'has_artwork': bool(t.get('thumbnail') or t.get('has_artwork') or t.get('custom_artwork_path')),
            'in_phone': bool(dup_phone),
            'status': t.get('_queue_status') or 'ready',
        }

    def _serialize_app_entry(self, entry: dict) -> dict:
        mod = entry.get('modified')
        if isinstance(mod, datetime):
            mod_str = mod.strftime('%Y-%m-%d %H:%M')
            mod_ts = mod.timestamp()
        else:
            mod_str = str(mod or '')
            mod_ts = 0.0
        rel = entry.get('relative') or entry.get('name') or ''
        key = (self.app_current_bundle, rel, entry.get('size'))
        has_thumb = bool(entry.get('thumbnail') or key in self.app_thumb_cache)
        ext = Path(entry.get('name') or '').suffix.lower()
        return {
            'name': entry.get('name') or '',
            'relative': rel,
            'kind': entry.get('kind') or 'file',
            'size': entry.get('size'),
            'codec': entry.get('codec') or '',
            'ext': ext,
            'modified': mod_str,
            'modified_ts': mod_ts,
            'has_thumbnail': has_thumb,
        }

    def snapshot(self) -> dict:
        with self._lock:
            dups = list(duplicate_ids_in_library(self.library_tracks)) if self.library_tracks else []
            try:
                has_pending = bool(pending_receipt(self.backup_root))
            except Exception:
                has_pending = False
            ffmpeg_detected = find_ffmpeg(self.settings.get('ffmpegPath') or None)
            return {
                'version': VERSION,
                'platform': sys.platform,
                'settings': dict(self.settings),
                'ffmpegDetected': str(ffmpeg_detected) if ffmpeg_detected else '',
                'device': {
                    'connected': self.connected,
                    'token': self.connection_token or '',
                    'name': self.device_name,
                    'details': dict(self.device_details),
                    'error': self.device_error,
                    'libraryReady': self.library_ready,
                    'libraryLoading': self.library_loading,
                    'lastDiagnostic': self.last_diagnostic,
                    'diagnosticResult': self.diagnostic_result,
                    'hasPendingRecovery': has_pending,
                    'backupPath': str(self.backup_root),
                },
                'library': {
                    'tracks': [self._serialize_library_track(t) for t in self.library_tracks],
                    'playlists': list(self.playlists),
                    'duplicateIds': dups,
                },
                'queue': {
                    'tracks': [
                        self._serialize_queue_track(self.queue_tracks[tid])
                        for tid in self.queue_order
                        if tid in self.queue_tracks
                    ],
                    'errors': list(self.queue_errors[-30:]),
                    'preparing': self.queue_preparing,
                    'progress': dict(self.queue_progress),
                },
                'apps': {
                    'apps': list(self.app_list),
                    'currentBundle': self.app_current_bundle,
                    'currentPath': self.app_current_path,
                    'breadcrumbs': self._app_breadcrumbs(),
                    'entries': [self._serialize_app_entry(e) for e in self.app_entries],
                    'busy': self.app_busy,
                    'paused': self.app_paused,
                    'progress': dict(self.app_progress),
                },
                'transfer': {
                    'active': self.transfer_active,
                    'mode': self.transfer_mode,
                    'phase': self.transfer_phase,
                    'paused': self.transfer_paused,
                    'progress': dict(self.transfer_progress),
                },
                'player': {
                    'playing': bool(self.player.is_playing),
                    'trackId': self.playing_id if bool(self.player.is_playing) else '',
                },
                'updates': dict(self.update_info),
                'history': recent_history(self.backup_root.parent),
                'logs': list(self.logs[-120:]),
            }

    def _app_breadcrumbs(self) -> list[dict]:
        crumbs = [{'label': 'Documentos', 'path': ''}]
        if self.app_current_path:
            acc = []
            for part in self.app_current_path.split('/'):
                if part:
                    acc.append(part)
                    crumbs.append({'label': part, 'path': '/'.join(acc)})
        return crumbs

    def broadcast_state(self) -> None:
        self.bus.publish('state', self.snapshot())

    # ------------------------------------------------------------------
    # Synthetic demo mode (used for headless visual verification & previews)
    # ------------------------------------------------------------------
    def load_synthetic_demo(self) -> None:
        root = Path(__file__).resolve().parents[1]
        fixtures = root / 'tests' / 'fixtures'
        rows = []
        sample_specs = [
            ('Órbita', 'Lina del Sol', 'Horizontes', 'M4A · ALAC'),
            ('7 días', 'Norte', 'Tiempo', 'MP3'),
            ('Luz de madrugada', 'Isla', 'Reflejos', 'M4A · AAC'),
            ('A través del agua', 'Marea', 'Azul', 'WAV'),
            ('Todo vuelve', 'Prisma', 'Colores', 'AIFF'),
            ('Lejos de aquí', 'Atlas', 'Caminos', 'M4A · ALAC'),
            ('El último verano', 'Bruma', 'Recuerdos', 'MP3'),
            ('Silencio', 'Luna', 'Noche', 'M4A · AAC'),
            ('Bajo el cielo', 'Lina del Sol', 'Horizontes', 'M4A · ALAC'),
            ('Viento del sur', 'Norte', 'Tiempo', 'MP3'),
        ]
        palette_pairs = [
            ('#10b981', '#0f172a'),
            ('#0ea5e9', '#1e1b4b'),
            ('#f59e0b', '#451a03'),
            ('#14b8a6', '#042f2e'),
            ('#ec4899', '#3b0764'),
            ('#22c55e', '#052e16'),
            ('#6366f1', '#0f172a'),
            ('#06b6d4', '#083344'),
            ('#84cc16', '#1a2e05'),
            ('#f97316', '#431407'),
        ]
        cover_bytes = b''
        for n, (title, artist, album, fmt) in enumerate(sample_specs):
            ext = {'MP3': '.mp3', 'WAV': '.wav', 'AIFF': '.aif'}.get(fmt, '.m4a')
            tid = str(n + 1)
            c1, c2 = palette_pairs[n % len(palette_pairs)]
            initial = (title[:1] or '♪').upper()
            svg_art = (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
                f'<defs><linearGradient id="g{tid}" x1="0" y1="0" x2="1" y2="1">'
                f'<stop offset="0%" stop-color="{c1}"/><stop offset="100%" stop-color="{c2}"/>'
                f'</linearGradient></defs>'
                f'<rect width="96" height="96" rx="18" fill="url(#g{tid})"/>'
                f'<circle cx="48" cy="48" r="28" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2.2"/>'
                f'<text x="48" y="57" text-anchor="middle" fill="#ffffff" font-family="system-ui,sans-serif" font-size="26" font-weight="700">{initial}</text>'
                f'</svg>'
            ).encode('utf-8')
            if n == 0:
                cover_bytes = svg_art
            rows.append({
                'id': tid,
                'title': title,
                'artist': artist,
                'album': album,
                'format_label': fmt,
                'duration': 185 + n * 19,
                'size': (n + 8) * 1024 * 1024,
                'is_local': True,
                'usb_exists': True,
                'afc_path': f'iTunes_Control/Music/F0{n % 4}/{n:04d}{ext}',
                'has_artwork': True,
            })
            self.artwork_cache[tid] = svg_art

        self.connected = True
        self.connection_token = 'synthetic-iphone-16-pro'
        self.device_name = 'iPhone 16 Pro'
        self.device_details = {
            'name': 'iPhone 16 Pro',
            'model': 'iPhone17,1',
            'version': '26.1',
            'total_bytes': 256 * 10**9,
            'free_bytes': 142 * 10**9,
            '_device_token': 'synthetic-iphone-16-pro',
            'battery': {
                'health_percent': 98.0,
                'cycle_count': 64,
                'charge_percent': 86,
                'max_capacity_mah': 3510,
                'design_capacity_mah': 3582,
                'temperature_c': 27.4,
                'voltage_v': 4.12,
                'is_charging': True,
            },
        }
        self.library_tracks = rows
        self.library_by_id = {r['id']: r for r in rows}
        self.playlists = [
            {'id': 'pl-1', 'name': 'Favoritas Lossless', 'track_ids': ['1', '4', '5', '6', '9']},
            {'id': 'pl-2', 'name': 'Viaje Nocturno', 'track_ids': ['2', '3', '7', '8', '10']},
        ]
        self.library_ready = True
        self.last_diagnostic = format_diagnostics({
            'catalogue': 'iTunesCDB + MediaLibrary.sqlitedb',
            'items_total': 10,
            'music_items': 10,
            'tracks_returned': 10,
            'afc_transport': 'USB 3.0 High-Speed Lockdown',
        })

        for idx, name in enumerate(('sample.mp3', 'covered-aac.m4a', 'sample.wav')):
            fp = fixtures / name
            if fp.is_file():
                tr = inspect_audio(fp, name)
                tr['path'] = str(fp.resolve())
                tr['title'] = ('Amanecer Polar', 'Luz de madrugada (Master)', 'Pulso Acústico')[idx]
                tr['artist'] = ('Kuntur', 'Isla', 'Prisma')[idx]
                tr['album'] = ('Andes Digital', 'Reflejos', 'Colores')[idx]
                raw_cov = read_artwork(fp)
                tr['thumbnail'] = thumbnail(raw_cov, 96) if raw_cov else None
                tid = tr['id']
                self.queue_tracks[tid] = tr
                self.queue_order.append(tid)

        self.app_list = [
            {'bundle_id': 'org.videolan.vlc-ios', 'name': 'VLC for Mobile', 'version': '3.6.0'},
            {'bundle_id': 'com.foobar2000.mobile', 'name': 'foobar2000', 'version': '1.6.2'},
            {'bundle_id': 'com.apple.DocumentsApp', 'name': 'Archivos Locales', 'version': '26.0'},
        ]
        self.app_current_bundle = 'org.videolan.vlc-ios'
        self.app_current_path = ''
        self.app_entries = [
            {'name': 'Películas 4K', 'relative': 'Películas 4K', 'kind': 'dir', 'size': None, 'modified': datetime(2026, 11, 28, 14, 20)},
            {'name': 'Sesiones FLAC', 'relative': 'Sesiones FLAC', 'kind': 'dir', 'size': None, 'modified': datetime(2026, 12, 2, 19, 5)},
            {'name': 'Concierto_Lima.mp4', 'relative': 'Concierto_Lima.mp4', 'kind': 'file', 'size': 428 * 1024**2, 'modified': datetime(2026, 12, 4, 18, 15)},
            {'name': 'Luz de madrugada.m4a', 'relative': 'Luz de madrugada.m4a', 'kind': 'file', 'codec': 'ALAC', 'size': 28 * 1024**2, 'modified': datetime(2026, 12, 8, 21, 40), 'thumbnail': cover_bytes},
            {'name': 'Setlist_2026.pdf', 'relative': 'Setlist_2026.pdf', 'kind': 'file', 'size': 640 * 1024, 'modified': datetime(2026, 12, 9, 10, 12)},
            {'name': 'Portada_Single.png', 'relative': 'Portada_Single.png', 'kind': 'file', 'size': 1420 * 1024, 'modified': datetime(2026, 12, 10, 16, 30), 'thumbnail': cover_bytes},
        ]
        if cover_bytes:
            self.app_thumb_cache[('org.videolan.vlc-ios', 'Luz de madrugada.m4a', 28 * 1024**2)] = cover_bytes
            self.app_thumb_cache[('org.videolan.vlc-ios', 'Portada_Single.png', 1420 * 1024)] = cover_bytes

        self.add_log('success', 'USB Plugged: iPhone 16 Pro connected (iOS 26.1 · Lockdown + AFC active).')
        self.add_log('success', 'MediaLibrary.sqlitedb & iTunesCDB verified (10 tracks · 2 playlists).')
        self.add_log('pending', 'HouseArrest file-sharing ready for 3 installed iOS applications.')

    # ------------------------------------------------------------------
    # USB polling & library loading
    # ------------------------------------------------------------------
    def _poll_loop(self) -> None:
        while not self._poll_stop.is_set():
            try:
                if not self.transfer_active and not self.library_loading and not self.app_busy:
                    self._check_devices_once(auto_trigger=True)
            except Exception:
                pass
            self._poll_stop.wait(3.2)

    def _check_devices_once(self, auto_trigger: bool = False) -> dict:
        try:
            devices = discover(fingerprint=True)
        except DiscoveryError as err:
            was_connected = self.connected
            with self._lock:
                self.connected = False
                self.connection_token = None
                self.device_error = str(err)
                self.library_ready = False
            if was_connected:
                self.add_log('warning', f'USB connection lost: {err}')
                self.broadcast_state()
            return {'connected': False, 'error': str(err)}

        if not devices:
            was_connected = self.connected
            with self._lock:
                self.connected = False
                self.connection_token = None
                self.device_error = ''
                self.library_ready = False
            if was_connected:
                self.add_log('info', 'iPhone disconnected from USB.')
                self.broadcast_state()
            return {'connected': False}

        dev = devices[0]
        token = dev.get('token') or 'usb-iphone'
        is_new = token != self.connection_token or not self.connected
        with self._lock:
            self.connected = True
            self.connection_token = token
            self.device_error = ''

        if is_new:
            self.add_log('success', 'iPhone detected on USB bus. Pairing & Lockdown session ready.')
            self.broadcast_state()
            if not auto_trigger or self.settings.get('autoRead', True):
                self.refresh_library()
        return {'connected': True, 'token': token}

    def refresh_library(self) -> dict:
        with self._lock:
            if self.library_loading or self.transfer_active:
                return {'started': False, 'reason': 'busy'}
            self.library_loading = True
        self.broadcast_state()

        def worker():
            self._art_stop.set()
            self.add_log('pending', 'Reading iPhone Music catalogue over AFC…')
            diagnostics: dict = {}
            info: dict = {}
            playlists: list = []
            try:
                raw_tracks = read_phone_library(diagnostics=diagnostics, device_info=info, playlists_out=playlists) if (hasattr(read_phone_library, '__code__') and 'playlists_out' in read_phone_library.__code__.co_varnames) else read_phone_library(diagnostics=diagnostics, device_info=info)
                tracks = local_tracks(raw_tracks)
                with self._lock:
                    self.connected = True
                    self.device_name = info.get('name') or 'iPhone'
                    if self.connection_token and not info.get('_device_token'):
                        info['_device_token'] = self.connection_token
                    self.device_details = info
                    self.playlists = info.pop('_playlists', None) or playlists or info.get('playlists') or []
                    self.library_tracks = tracks
                    self.library_by_id = {str(t.get('id')): t for t in tracks}
                    self.library_ready = True
                    self.device_error = ''
                    self.last_diagnostic = format_diagnostics(diagnostics)
                self.add_log('success', f'{self.device_name}: {len(tracks)} songs loaded from iPhone catalogue.')
                self.broadcast_state()
                self._start_remote_artwork_loader(tracks)
            except LibraryError as err:
                diag_text = f'TUPAQ {VERSION}\n{err}\nDiagnóstico: {err.diagnostic}'
                with self._lock:
                    self.device_error = str(err)
                    self.last_diagnostic = diag_text
                    self.library_ready = False
                self.add_log('error', f'Catalogue read error: {err}')
                self.broadcast_state()
            except Exception as err:
                with self._lock:
                    self.device_error = str(err)
                    self.library_ready = False
                self.add_log('error', f'Unexpected USB error: {err}')
                self.broadcast_state()
            finally:
                with self._lock:
                    self.library_loading = False
                self.broadcast_state()

        threading.Thread(target=worker, daemon=True).start()
        return {'started': True}

    def _start_remote_artwork_loader(self, tracks: list[dict]) -> None:
        if not tracks:
            return
        self._art_stop = threading.Event()
        stop_event = self._art_stop

        def loader():
            async def run():
                from .remote_artwork import cover_for_track
                from .remote_details import audio_details
                from .transfers import device

                updated_batch = 0
                async with device() as (_, afc):
                    for tr in tracks:
                        if stop_event.is_set() or self.transfer_active:
                            break
                        tid = str(tr.get('id', ''))
                        try:
                            if not tr.get('usb_details_read'):
                                details = await asyncio.wait_for(audio_details(afc, tr), timeout=8)
                                if details:
                                    with self._lock:
                                        tr.update(details)
                                        tr['usb_details_read'] = True
                            if tid not in self.artwork_cache:
                                cov = await asyncio.wait_for(
                                    cover_for_track(afc, tr, stop_event.is_set, thumbnail_size=160),
                                    timeout=8,
                                )
                                if cov:
                                    with self._lock:
                                        self.artwork_cache[tid] = cov
                                        tr['has_artwork'] = True
                                    updated_batch += 1
                                    if updated_batch % 6 == 0:
                                        self.bus.publish('artwork', {'trackId': tid})
                        except Exception:
                            continue
                if updated_batch:
                    self.broadcast_state()

            try:
                asyncio.run(run())
            except Exception:
                pass

        t = threading.Thread(target=loader, daemon=True)
        self._art_thread = t
        t.start()

    # ------------------------------------------------------------------
    # Track artwork & details inspection
    # ------------------------------------------------------------------
    def get_track_artwork_bytes(self, source: str, track_id: str) -> bytes | None:
        with self._lock:
            if source == 'library':
                return self.artwork_cache.get(track_id)
            if source == 'queue':
                tr = self.queue_tracks.get(track_id)
                if not tr:
                    return None
                custom = tr.get('custom_artwork_path')
                if custom and Path(custom).is_file():
                    try:
                        return Path(custom).read_bytes()
                    except OSError:
                        pass
                if tr.get('thumbnail'):
                    return tr['thumbnail']
                if tr.get('path') and Path(tr['path']).is_file():
                    return read_artwork(tr['path'])
        return None

    def get_app_thumbnail_bytes(self, bundle_id: str, relative: str) -> bytes | None:
        with self._lock:
            for e in self.app_entries:
                if (e.get('relative') or e.get('name')) == relative:
                    if e.get('thumbnail'):
                        return e['thumbnail']
                    key = (bundle_id, relative, e.get('size'))
                    if key in self.app_thumb_cache:
                        return self.app_thumb_cache[key]
        return None

    def inspect_track_details(self, source: str, track_id: str) -> dict:
        with self._lock:
            track = (
                dict(self.library_by_id.get(track_id) or {})
                if source == 'library'
                else dict(self.queue_tracks.get(track_id) or {})
            )
        if not track:
            raise ValueError('Canción no encontrada.')

        info = {
            'id': str(track.get('id', '')),
            'source': source,
            'title': track.get('title') or '',
            'artist': track.get('artist') or '',
            'album': track.get('album') or '',
            'album_artist': track.get('album_artist') or '',
            'genre': track.get('genre') or '',
            'year': track.get('year') or '',
            'track_number': track.get('track_number') or '',
            'format_label': track.get('format_label') or track.get('format') or '',
            'duration': track.get('duration') or 0,
            'size': track.get('size') or 0,
            'bitrate': track.get('bitrate'),
            'sample_rate': track.get('sample_rate'),
            'channels': track.get('channels'),
            'bits_per_sample': track.get('bits_per_sample'),
            'path': track.get('path') or track.get('afc_path') or '',
            'lyrics': '',
            'has_lyrics': False,
            'artwork_data_url': '',
            'artwork_dimensions': '',
        }

        if track.get('path') and Path(track['path']).is_file():
            import mutagen

            audio = mutagen.File(track['path'])
            lyr = embedded_lyrics(audio.tags if audio is not None else None) or {}
            info['lyrics'] = lyr.get('lyrics_preview') or lyr.get('lyrics') or ''
            info['has_lyrics'] = bool(lyr.get('has_lyrics') or info['lyrics'])
            raw = self.get_track_artwork_bytes('queue', track_id)
            if raw:
                meta = image_info(raw) or {}
                if meta.get('width') and meta.get('height'):
                    info['artwork_dimensions'] = f"{meta['width']} × {meta['height']} px"
                b64 = base64.b64encode(raw).decode('ascii')
                info['artwork_data_url'] = f'data:image/png;base64,{b64}'
        else:
            raw = self.artwork_cache.get(track_id)
            if not raw and self.connected and self.connection_token != 'synthetic-iphone-16-pro':
                try:
                    async def _fetch():
                        from .remote_artwork import cover_for_track
                        from .transfers import device
                        async with device() as (_, afc):
                            return await asyncio.wait_for(cover_for_track(afc, track, lambda: False, assets=True), timeout=12)

                    res = asyncio.run(_fetch()) or {}
                    if res.get('cover'):
                        raw = res['cover']
                    info['lyrics'] = res.get('lyrics_preview') or ''
                    info['has_lyrics'] = bool(res.get('has_lyrics') or info['lyrics'])
                except Exception:
                    pass
            if raw:
                meta = image_info(raw) or {}
                if meta.get('width') and meta.get('height'):
                    info['artwork_dimensions'] = f"{meta['width']} × {meta['height']} px"
                b64 = base64.b64encode(raw).decode('ascii')
                info['artwork_data_url'] = f'data:image/png;base64,{b64}'
        return info

    # ------------------------------------------------------------------
    # Local import queue preparation & editing
    # ------------------------------------------------------------------
    def add_local_paths_to_queue(self, raw_paths: list[str]) -> dict:
        paths = [Path(p) for p in (raw_paths or []) if p]
        if not paths:
            return {'added': 0}
        with self._lock:
            if self.queue_preparing:
                return {'added': 0, 'busy': True}
            self.queue_preparing = True
            self.queue_progress = {'done': 0, 'total': len(paths), 'label': 'Escaneando archivos seleccionados…'}
            convert_on = bool(self.settings.get('convertAudio', False))
            convert_codec = self.settings.get('convertCodec') or 'alac'
            ffmpeg_path = self.settings.get('ffmpegPath') or ''
        self.broadcast_state()

        def worker():
            added = 0
            try:
                expanded = expand(paths, lambda: False, MAX_SELECTION, include_convertible=convert_on)
            except (OSError, ValueError) as err:
                with self._lock:
                    self.queue_errors.append(str(err))
                    self.queue_preparing = False
                self.add_log('error', f'Queue scan failed: {err}')
                self.broadcast_state()
                return

            total = len(expanded)
            with self._lock:
                self.queue_progress = {'done': 0, 'total': total, 'label': f'Preparando {total} archivo(s)…'}
            self.broadcast_state()

            for idx, p in enumerate(expanded):
                try:
                    src = p
                    converted_from = ''
                    if src.suffix.casefold() in CONVERTIBLE_EXTENSIONS:
                        if not convert_on:
                            raise ValueError('Formato FLAC/OGG requiere activar la conversión automática en Preferencias.')
                        if not 0 < src.stat().st_size <= MAX_CONVERT_SOURCE_SIZE:
                            raise ValueError('El archivo está vacío o supera los 512 MB.')
                        with self._lock:
                            self.queue_progress = {
                                'done': idx,
                                'total': total,
                                'label': f'Convirtiendo {idx + 1} de {total}: {src.name} → {convert_codec.upper()}…',
                            }
                        self.broadcast_state()
                        self.add_log('pending', f'Transcoding {src.name} → {convert_codec.upper()} M4A…')
                        p = convert_to_m4a(
                            src,
                            target_codec=convert_codec,
                            output_dir=self.temp_dir,
                            ffmpeg_path=ffmpeg_path or None,
                        )
                        converted_from = src.name
                    if not 0 < p.stat().st_size <= MAX_SIZE:
                        raise ValueError('El archivo está vacío o supera los 256 MB.')
                    track = inspect_audio(p, p.name)
                    track['path'] = str(p.resolve())
                    if converted_from:
                        track['converted_from'] = converted_from
                    try:
                        raw_art = read_artwork(p)
                        track['thumbnail'] = thumbnail(raw_art, 96) if raw_art and idx < 160 else None
                    except Exception:
                        track['thumbnail'] = None
                    tid = track['id']
                    with self._lock:
                        if tid not in self.queue_tracks:
                            self.queue_order.append(tid)
                            added += 1
                        self.queue_tracks[tid] = track
                        self.queue_progress = {
                            'done': idx + 1,
                            'total': total,
                            'label': f'Preparando {idx + 1} de {total}: {p.name}',
                        }
                except Exception as err:
                    msg = f'{p.name}: {err}'
                    with self._lock:
                        self.queue_errors.append(msg)
                        self.queue_progress = {
                            'done': idx + 1,
                            'total': total,
                            'label': f'Preparando {idx + 1} de {total}: {p.name}',
                        }
                    self.add_log('warning', msg)
                self.broadcast_state()

            with self._lock:
                self.queue_preparing = False
                auto_imp = bool(self.settings.get('autoImport') and self.connected and self.library_ready and added > 0)
            self.add_log('success', f'Prepared {added} song(s) in the import queue.')
            self.broadcast_state()
            if auto_imp:
                self.start_transfer('import', {})

        threading.Thread(target=worker, daemon=True).start()
        return {'started': True}

    def edit_queue_track(self, track_id: str, edits: dict) -> dict:
        with self._lock:
            track = self.queue_tracks.get(track_id)
            if not track:
                raise ValueError('Canción no encontrada en la cola.')
            updated = dict(track)
            overrides = dict(updated.get('metadata_overrides') or {})
            for str_key in ('title', 'artist', 'album', 'album_artist', 'genre'):
                if str_key in edits:
                    val = str(edits[str_key] or '').strip()
                    overrides[str_key] = val
                    if val:
                        updated[str_key] = val
            for int_key, low, high in (('year', 1, 9999), ('track_number', 1, 65535), ('disc_number', 1, 65535)):
                if int_key in edits:
                    raw = str(edits[int_key] or '').strip()
                    if raw.isdigit() and low <= int(raw) <= high:
                        overrides[int_key] = int(raw)
                        updated[int_key] = int(raw)
                    elif not raw:
                        overrides[int_key] = None
            updated['metadata_overrides'] = overrides
            if 'custom_artwork_path' in edits:
                cp = edits.get('custom_artwork_path')
                if cp and Path(cp).is_file():
                    updated['custom_artwork_path'] = str(cp)
                    try:
                        updated['thumbnail'] = thumbnail(Path(cp).read_bytes(), 96)
                    except Exception:
                        pass
                elif cp is None or cp == '':
                    updated.pop('custom_artwork_path', None)
            self.queue_tracks[track_id] = updated
        self.add_log('info', f"Updated metadata for '{updated.get('title')}'.")
        self.broadcast_state()
        return self._serialize_queue_track(updated)

    def remove_queue_tracks(self, track_ids: list[str] | None = None, duplicates_only: bool = False) -> dict:
        with self._lock:
            if duplicates_only:
                seen = set()
                removed = 0
                kept = []
                for tid in self.queue_order:
                    tr = self.queue_tracks.get(tid)
                    if not tr:
                        continue
                    sig = (
                        (tr.get('title') or '').strip().casefold(),
                        (tr.get('artist') or '').strip().casefold(),
                        round(float(tr.get('duration') or 0)),
                    )
                    if sig in seen or matches_phone_library(tr, self.library_tracks):
                        self.queue_tracks.pop(tid, None)
                        removed += 1
                    else:
                        seen.add(sig)
                        kept.append(tid)
                self.queue_order = kept
            elif track_ids is None:
                removed = len(self.queue_tracks)
                self.queue_tracks.clear()
                self.queue_order.clear()
                self.queue_errors.clear()
            else:
                target = set(track_ids)
                removed = 0
                for tid in list(target):
                    if self.queue_tracks.pop(tid, None) is not None:
                        removed += 1
                self.queue_order = [tid for tid in self.queue_order if tid not in target]
        self.broadcast_state()
        return {'removed': removed}

    def export_queue_csv(self, destination_path: str) -> dict:
        out = Path(destination_path)
        with self._lock:
            rows = [self.queue_tracks[tid] for tid in self.queue_order if tid in self.queue_tracks]
        with out.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['Título', 'Artista', 'Álbum', 'Formato', 'Duración (s)', 'Tamaño (bytes)', 'Ruta'])
            for r in rows:
                writer.writerow([
                    r.get('title', ''),
                    r.get('artist', ''),
                    r.get('album', ''),
                    r.get('format_label') or r.get('format', ''),
                    r.get('duration', 0),
                    r.get('size', 0),
                    r.get('path', ''),
                ])
        self.add_log('success', f'Queue CSV exported to {out.name} ({len(rows)} songs).')
        return {'exported': len(rows), 'path': str(out)}

    # ------------------------------------------------------------------
    # Transfers (import, export, export_app, delete, diagnose, resume, repair)
    # ------------------------------------------------------------------
    def start_transfer(self, mode: str, options: dict) -> dict:
        with self._lock:
            if self.transfer_active or self.library_loading or self.app_busy:
                raise RuntimeError('Hay otra operación USB en curso.')
            self._art_stop.set()

            if mode == 'import':
                ids = options.get('trackIds') or list(self.queue_order)
                raw_selected = [self.queue_tracks[tid] for tid in ids if tid in self.queue_tracks]
                if not raw_selected:
                    raise ValueError('No hay canciones preparadas en la cola de importación.')
                selected = [
                    dict(
                        t,
                        metadata_policy=self.settings.get('metadataPolicy', 'keep'),
                        send_artwork=bool(self.settings.get('importArtwork', True)),
                        send_lyrics=bool(self.settings.get('importLyrics', True)),
                        required_device_token=self.device_details.get('_device_token'),
                    )
                    for t in raw_selected
                ]
                destination = self.backup_root
            elif mode in ('export', 'export_app', 'delete', 'diagnose'):
                ids = set(options.get('trackIds') or [])
                source_list = (
                    [t for t in self.library_tracks if str(t.get('id')) in ids]
                    if ids
                    else list(self.library_tracks)
                )
                if not source_list and mode != 'diagnose':
                    raise ValueError('Selecciona al menos una canción de la biblioteca.')
                if mode == 'export':
                    dest_folder = options.get('destination') or self.settings.get('libraryPath')
                    if not dest_folder:
                        raise ValueError('Elige una carpeta de destino para exportar.')
                    embed = bool(self.settings.get('embedArtwork', False))
                    inc = bool(self.settings.get('exportIncremental', False))
                    org = self.settings.get('exportStructure', 'flat')
                    selected = [
                        dict(t, embed_artwork=embed, incremental=inc, export_structure=org)
                        for t in source_list
                    ]
                    destination = Path(dest_folder)
                elif mode == 'export_app':
                    bundle_id = options.get('bundleId')
                    if not bundle_id:
                        raise ValueError('Elige una aplicación de destino en el iPhone.')
                    embed = bool(options.get('embedArtwork', self.settings.get('embedArtwork', False)))
                    selected = [dict(t, embed_artwork=embed) for t in source_list]
                    destination = {
                        'bundle_id': bundle_id,
                        'subfolder': normalize_relative(options.get('subfolder') or '') if options.get('subfolder') else '',
                        'structure': options.get('structure') or self.settings.get('exportStructure', 'flat'),
                        'conflict_policy': options.get('conflictPolicy') or 'skip',
                    }
                elif mode == 'delete':
                    selected = list(source_list)
                    destination = self.backup_root
                else:  # diagnose
                    selected = list(source_list)
                    destination = self.backup_root
            elif mode in ('resume', 'repair'):
                selected = [self.queue_tracks[tid] for tid in self.queue_order if tid in self.queue_tracks]
                destination = self.backup_root
            else:
                raise ValueError(f'Modo de transferencia no válido: {mode}')

            self.transfer_active = True
            self.transfer_mode = mode
            self.transfer_phase = 0
            self.transfer_paused = False
            self.transfer_control = TransferControl()
            self.transfer_progress = {'value': 0, 'total': 100, 'label': 'Preparando transferencia…', 'trackId': ''}

        self.add_log('pending', f'Starting {mode} operation ({len(selected)} item(s))…')
        self.broadcast_state()

        def worker():
            outcome = None
            diag = ''
            try:
                self.backup_root.parent.mkdir(parents=True, exist_ok=True)

                def on_progress(value, total, label, identifier=''):
                    if self.transfer_control:
                        self.transfer_control.checkpoint()
                    phase = self.transfer_phase
                    clean = label.partition(' · ')[2] if str(label).startswith('Lote ') else str(label)
                    if clean.startswith(('Importando:', 'Exportando:', 'Leyendo del iPhone:', 'Copiando a carpeta', 'Enviando metadatos')):
                        phase = 1
                    elif clean.startswith(('Comprobando las canciones', 'Esperando la actualización', 'Importación comprobada', 'Exportada:')):
                        phase = 2
                    with self._lock:
                        self.transfer_phase = phase
                        self.transfer_progress = {
                            'value': int(value),
                            'total': max(1, int(total)),
                            'label': str(label),
                            'trackId': str(identifier or ''),
                        }
                        if identifier and identifier in self.queue_tracks:
                            self.queue_tracks[identifier]['_queue_status'] = 'sending'
                    self.bus.publish('transfer_progress', dict(self.transfer_progress, phase=phase, mode=mode))

                # Synthetic preview device short-circuit so UI actions work even in demo mode
                if self.connection_token == 'synthetic-iphone-16-pro':
                    time.sleep(0.35)
                    on_progress(50, 100, f'Procesando {len(selected)} elemento(s)…')
                    time.sleep(0.35)
                    if mode == 'import':
                        for s in selected:
                            nt = {
                                'id': f"imp-{int(time.time()*1000)}-{s['id'][:6]}",
                                'title': s.get('title') or 'Canción',
                                'artist': s.get('artist') or 'Artista',
                                'album': s.get('album') or 'Álbum',
                                'format_label': s.get('format_label') or s.get('format') or 'M4A',
                                'duration': s.get('duration') or 180,
                                'size': s.get('size') or 0,
                                'is_local': True,
                                'usb_exists': True,
                                'afc_path': 'iTunes_Control/Music/F00/SYNTH.m4a',
                                'has_artwork': bool(s.get('thumbnail')),
                            }
                            if s.get('thumbnail'):
                                self.artwork_cache[nt['id']] = s['thumbnail']
                            self.library_tracks.insert(0, nt)
                            self.library_by_id[nt['id']] = nt
                        outcome = {'imported': len(selected), 'already_imported': 0, 'source_ids': [s['id'] for s in selected]}
                    elif mode == 'delete':
                        rem = {str(s['id']) for s in selected}
                        self.library_tracks = [t for t in self.library_tracks if str(t['id']) not in rem]
                        for rid in rem:
                            self.library_by_id.pop(rid, None)
                        outcome = {'deleted': len(rem), 'item_ids': list(rem)}
                    elif mode == 'diagnose':
                        outcome = {'diagnosed': len(selected), 'files_failed': 0, 'catalogue_ok': True}
                    elif mode == 'export_app':
                        outcome = {'copied_to_app': len(selected), 'bundle_id': destination['bundle_id']}
                    else:
                        outcome = {'exported': len(selected)}
                else:
                    if self._art_thread and self._art_thread.is_alive():
                        self._art_thread.join(timeout=2.5)
                    token = CURRENT_TRANSFER_CONTROL.set(self.transfer_control)
                    try:
                        outcome = run_transfer(mode, selected, destination, on_progress)
                    finally:
                        CURRENT_TRANSFER_CONTROL.reset(token)

                with self._lock:
                    self.transfer_phase = 3
                    if outcome and outcome.get('source_ids'):
                        done_ids = set(outcome['source_ids'])
                        for did in done_ids:
                            self.queue_tracks.pop(did, None)
                        self.queue_order = [tid for tid in self.queue_order if tid not in done_ids]
                    if mode == 'diagnose' and outcome:
                        self.diagnostic_result = outcome
                        self.last_diagnostic = format_diagnostics(outcome)

                try:
                    record_history(self.backup_root.parent, mode, len(selected), outcome or {}, diag)
                except OSError:
                    pass

                summary = self._summarize_transfer(mode, outcome or {})
                self.add_log('success', summary)
                self.bus.publish('toast', {'type': 'success', 'body': summary})

                if (
                    mode in ('import', 'delete', 'resume', 'repair')
                    and self.connection_token != 'synthetic-iphone-16-pro'
                    and self.settings.get('refreshAfterTransfer', True)
                ):
                    with self._lock:
                        self.transfer_active = False
                    self.refresh_library()
                    return
            except TransferCancelled:
                msg = 'Operación cancelada por el usuario.'
                self.add_log('warning', msg)
                self.bus.publish('toast', {'type': 'warning', 'body': msg})
            except TransferError as err:
                diag_code = getattr(err, 'diagnostic', 'transfer:error')
                diag = f'TUPAQ {VERSION}\n{err}\nDiagnóstico: {diag_code}'
                with self._lock:
                    self.last_diagnostic = diag
                self.add_log('error', f'{err} [{diag_code}]')
                self.bus.publish('toast', {'type': 'error', 'body': f'{err} ({diag_code})'})
            except Exception as err:
                diag = f'TUPAQ {VERSION}\n{err}\n{traceback.format_exc(limit=3)}'
                with self._lock:
                    self.last_diagnostic = diag
                self.add_log('error', f'Transfer failed: {err}')
                self.bus.publish('toast', {'type': 'error', 'body': str(err)})
            finally:
                with self._lock:
                    self.transfer_active = False
                    self.transfer_control = None
                    self.transfer_paused = False
                self.broadcast_state()

        threading.Thread(target=worker, daemon=True).start()
        return {'started': True}

    def _summarize_transfer(self, mode: str, res: dict) -> str:
        if 'imported' in res:
            return f"{res.get('imported', 0)} canciones importadas y verificadas en Música."
        if 'deleted' in res:
            return f"{res.get('deleted', 0)} canciones eliminadas del iPhone."
        if 'copied_to_app' in res:
            return f"{res.get('copied_to_app', 0)} canciones enviadas a la app del iPhone."
        if 'exported' in res:
            return f"{res.get('exported', 0)} canciones exportadas a tu equipo."
        if 'diagnosed' in res:
            return f"Diagnóstico completado: {res.get('diagnosed', 0)} audios verificados ({res.get('files_failed', 0)} fallos)."
        return f'Operación {mode} finalizada correctamente.'

    def pause_or_resume_transfer(self) -> dict:
        with self._lock:
            ctrl = self.transfer_control or self.app_control
            is_app = self.transfer_control is None and self.app_control is not None
            if not ctrl:
                return {'paused': False}
            if is_app:
                if self.app_paused:
                    ctrl.pause_requested.clear()
                    self.app_paused = False
                    msg = 'Operación reanudada.'
                else:
                    ctrl.pause_requested.set()
                    self.app_paused = True
                    msg = 'Operación en pausa.'
                paused_state = self.app_paused
            else:
                if self.transfer_paused:
                    ctrl.pause_requested.clear()
                    self.transfer_paused = False
                    msg = 'Transferencia reanudada.'
                else:
                    ctrl.pause_requested.set()
                    self.transfer_paused = True
                    msg = 'Transferencia en pausa.'
                paused_state = self.transfer_paused
        self.add_log('info', msg)
        self.broadcast_state()
        return {'paused': paused_state}

    def cancel_transfer(self) -> dict:
        with self._lock:
            ctrl = self.transfer_control or self.app_control
            immediate = ctrl.request() if ctrl else True
        self.add_log('warning', 'Cancellation requested for active USB operation…')
        return {'cancelling': True, 'immediate': immediate}

    # ------------------------------------------------------------------
    # iOS App Files (HouseArrest /Documents)
    # ------------------------------------------------------------------
    def run_app_files_operation(self, action: str, bundle_id: str = '', relative: str = '', payload: dict | None = None) -> dict:
        payload = payload or {}
        if self.connection_token == 'synthetic-iphone-16-pro':
            return self._synthetic_app_action(action, bundle_id, relative, payload)

        initial_labels = {
            'list_apps': 'Buscando aplicaciones con archivos compartidos…',
            'list_folder': 'Leyendo carpeta de la aplicación…',
            'mkdir': 'Creando carpeta en la aplicación…',
            'rename': 'Renombrando elemento en la aplicación…',
            'delete': 'Eliminando archivos de la aplicación…',
            'upload': 'Copiando archivos al iPhone…',
            'export': 'Exportando archivos desde el iPhone…',
            'stage_music': 'Preparando audios para la cola de Música…',
        }
        ctrl = TransferControl()
        with self._lock:
            if self.app_busy or self.transfer_active:
                raise RuntimeError('Otra operación USB está en curso.')
            self.app_busy = True
            self.app_paused = False
            self.app_control = ctrl
            self.app_progress = {
                'value': 0,
                'total': 100,
                'label': initial_labels.get(action, 'Procesando archivos…'),
            }
        self.broadcast_state()

        last_emit = [0.0]

        def on_app_progress(value, total, label, identifier=''):
            ctrl.checkpoint()
            now = time.monotonic()
            with self._lock:
                prev_label = self.app_progress.get('label')
                self.app_progress = {
                    'value': int(value or 0),
                    'total': max(1, int(total or 100)),
                    'label': str(label or ''),
                }
                snap = dict(self.app_progress)
            if now - last_emit[0] >= 0.08 or snap['value'] >= snap['total'] or label != prev_label:
                last_emit[0] = now
                self.bus.publish('app_progress', snap)

        on_app_progress.control = ctrl

        try:
            if action == 'list_apps':
                res = run_app_action('list_apps') or {}
                apps = res.get('apps') if isinstance(res, dict) else (res or [])
                with self._lock:
                    self.app_list = list(apps)
                    if apps and (not self.app_current_bundle or not any(a.get('bundle_id') == self.app_current_bundle for a in apps)):
                        self.app_current_bundle = apps[0]['bundle_id']
                        self.app_current_path = ''
                self.add_log('info', f'Found {len(apps)} iOS app(s) with File Sharing enabled.')
                if self.app_current_bundle:
                    folder_res = run_app_action('list_folder', self.app_current_bundle, self.app_current_path) or {}
                    entries = folder_res.get('entries') if isinstance(folder_res, dict) else (folder_res or [])
                    with self._lock:
                        self.app_entries = list(entries)
                    self._schedule_app_metadata(self.app_current_bundle, entries)
                return {'apps': apps}

            target_bundle = bundle_id or self.app_current_bundle
            target_rel = normalize_relative(relative) if relative else ''

            if action == 'list_folder':
                folder_res = run_app_action('list_folder', target_bundle, target_rel) or {}
                entries = folder_res.get('entries') if isinstance(folder_res, dict) else (folder_res or [])
                with self._lock:
                    self.app_current_bundle = target_bundle
                    self.app_current_path = target_rel
                    self.app_entries = list(entries)
                self._schedule_app_metadata(target_bundle, entries)
                return {'entries': len(entries)}

            updated_entries = None
            if action == 'mkdir':
                name = payload.get('name') or ''
                res = run_app_action('create_folder', target_bundle, target_rel, name) or {}
                updated_entries = res.get('entries')
                self.add_log('success', f"Created folder '{name}' in {target_bundle}.")
            elif action == 'rename':
                item_rel = payload.get('target') or target_rel
                new_name = payload.get('newName') or ''
                res = run_app_action('rename', target_bundle, target_rel, (item_rel, new_name)) or {}
                updated_entries = res.get('entries')
                self.add_log('success', f"Renamed item to '{new_name}'.")
            elif action == 'delete':
                rels = payload.get('paths') or []
                res = run_app_action('delete', target_bundle, target_rel, rels, progress=on_app_progress) or {}
                updated_entries = res.get('entries')
                self.add_log('success', f"Deleted {len(rels)} item(s) from {target_bundle}.")
                self.bus.publish('toast', {'type': 'success', 'body': f'{len(rels)} elemento(s) eliminados.'})
            elif action == 'upload':
                local_paths = [Path(p) for p in (payload.get('localPaths') or []) if p]
                policy = payload.get('conflictPolicy') or 'skip'
                res = run_app_action('upload', target_bundle, target_rel, {'paths': local_paths, 'conflict_policy': policy}, progress=on_app_progress) or {}
                updated_entries = res.get('entries')
                msg = f"Subidos a {target_bundle}: {res.get('uploaded', len(local_paths))} archivo(s)."
                self.add_log('success', msg)
                self.bus.publish('toast', {'type': 'success', 'body': msg})
            elif action == 'export':
                rels = payload.get('paths') or []
                dest = Path(payload.get('destination') or self.settings.get('libraryPath'))
                policy = payload.get('conflictPolicy') or 'skip'
                res = run_app_action('export', target_bundle, target_rel, {'items': rels, 'destination': dest, 'conflict_policy': policy}, progress=on_app_progress) or {}
                msg = f"Exportados {res.get('exported', len(rels))} elemento(s) a {dest.name}."
                self.add_log('success', msg)
                self.bus.publish('toast', {'type': 'success', 'body': msg})
            elif action == 'stage_music':
                rels = payload.get('paths') or []
                allow_conv = bool(self.settings.get('convertAudio', False))
                res = run_app_action('stage_music', target_bundle, target_rel, {
                    'items': rels,
                    'destination': self.temp_dir,
                    'allow_convert': allow_conv,
                }, progress=on_app_progress) or {}
                staged_files = [str(p) for p in (res.get('staged') or res.get('files') or [])]
                if staged_files:
                    with self._lock:
                        self.app_busy = False
                        self.app_control = None
                        self.app_paused = False
                        self.app_progress = {'value': 0, 'total': 100, 'label': ''}
                    self.add_local_paths_to_queue(staged_files)
                    msg = f'{len(staged_files)} audio(s) enviados a la cola de Música.'
                    self.add_log('success', msg)
                    self.bus.publish('toast', {'type': 'success', 'body': msg})
                    return {'staged': len(staged_files)}
                if res.get('skipped_convertible'):
                    msg = 'Los archivos FLAC/OGG requieren activar la conversión automática en Preferencias.'
                else:
                    msg = 'No se encontraron audios compatibles para enviar a Música.'
                self.add_log('warning', msg)
                self.bus.publish('toast', {'type': 'warning', 'body': msg})
                return {'staged': 0}
            else:
                raise ValueError(f'Acción de archivos no reconocida: {action}')

            if target_bundle:
                if updated_entries is None:
                    folder_res = run_app_action('list_folder', target_bundle, self.app_current_path) or {}
                    updated_entries = folder_res.get('entries') if isinstance(folder_res, dict) else (folder_res or [])
                with self._lock:
                    self.app_entries = list(updated_entries or [])
                self._schedule_app_metadata(target_bundle, self.app_entries)
            return {'ok': True}
        finally:
            with self._lock:
                self.app_busy = False
                self.app_control = None
                self.app_paused = False
                self.app_progress = {'value': 0, 'total': 100, 'label': ''}
            self.broadcast_state()

    def _synthetic_app_action(self, action: str, bundle_id: str, relative: str, payload: dict) -> dict:
        with self._lock:
            if bundle_id:
                self.app_current_bundle = bundle_id
            if action == 'list_folder':
                self.app_current_path = relative or ''
            elif action == 'mkdir' and payload.get('name'):
                nm = payload['name'].strip()
                rel = f"{self.app_current_path}/{nm}".strip('/')
                self.app_entries.insert(0, {'name': nm, 'relative': rel, 'kind': 'dir', 'size': None, 'modified': datetime.now()})
                self.add_log('success', f"Created folder '{nm}'.")
            elif action == 'rename' and payload.get('newName'):
                target = payload.get('target')
                for e in self.app_entries:
                    if e.get('relative') == target or e.get('name') == target:
                        e['name'] = payload['newName']
                        e['relative'] = payload['newName']
                self.add_log('success', f"Renamed to '{payload['newName']}'.")
            elif action == 'delete':
                rem = set(payload.get('paths') or [])
                self.app_entries = [e for e in self.app_entries if e.get('relative') not in rem and e.get('name') not in rem]
                self.add_log('success', f'Deleted {len(rem)} item(s).')
            elif action == 'upload':
                for lp in (payload.get('localPaths') or []):
                    p = Path(lp)
                    if p.exists():
                        sz = p.stat().st_size if p.is_file() else None
                        self.app_entries.append({
                            'name': p.name,
                            'relative': p.name,
                            'kind': 'dir' if p.is_dir() else 'file',
                            'size': sz,
                            'modified': datetime.now(),
                        })
                self.add_log('success', 'Uploaded files into iOS app Documents.')
        self.broadcast_state()
        return {'ok': True}

    def _schedule_app_metadata(self, bundle_id: str, entries: list[dict]) -> None:
        m4as = [
            (e['relative'], e.get('size'))
            for e in entries
            if e.get('kind') == 'file' and str(e.get('name', '')).lower().endswith('.m4a')
        ]
        thumbs = [
            (e['relative'], e.get('size'))
            for e in entries
            if e.get('kind') == 'file'
            and Path(e.get('name', '')).suffix.lower() in (IMAGE_THUMB_EXTENSIONS | AUDIO_THUMB_EXTENSIONS)
            and (bundle_id, e['relative'], e.get('size')) not in self.app_thumb_cache
        ]
        if not m4as and not thumbs:
            return

        def bg():
            try:
                if m4as:
                    def on_codec(batch: dict):
                        with self._lock:
                            for e in self.app_entries:
                                if e.get('relative') in batch:
                                    e['codec'] = batch[e['relative']]
                        self.broadcast_state()

                    asyncio.run(inspect_m4a_codecs(bundle_id, m4as, on_batch=on_codec))
                if thumbs:
                    def on_thumbs(batch: dict):
                        with self._lock:
                            for e in self.app_entries:
                                rel = e.get('relative')
                                if rel in batch and batch[rel]:
                                    key = (bundle_id, rel, e.get('size'))
                                    self.app_thumb_cache[key] = batch[rel]
                                    e['thumbnail'] = batch[rel]
                        self.broadcast_state()

                    asyncio.run(inspect_app_thumbnails(bundle_id, thumbs, on_batch=on_thumbs))
            except Exception:
                pass

        threading.Thread(target=bg, daemon=True).start()

    # ------------------------------------------------------------------
    # Audio preview & updates
    # ------------------------------------------------------------------
    def toggle_preview(self, source: str, track_id: str) -> dict:
        if bool(self.player.is_playing) and self.playing_id == track_id:
            self.player.stop()
            self.playing_id = ''
            self.broadcast_state()
            return {'playing': False}

        self.player.stop()
        if source == 'queue':
            tr = self.queue_tracks.get(track_id)
            if not tr or not tr.get('path'):
                raise ValueError('Audio local no disponible.')
            self.player.play(tr['path'])
            self.playing_id = track_id
            self.broadcast_state()
            return {'playing': True, 'trackId': track_id}

        tr = self.library_by_id.get(track_id)
        if not tr or not tr.get('afc_path'):
            raise ValueError('Esta pista no tiene archivo USB directo en el iPhone.')
        if self.connection_token == 'synthetic-iphone-16-pro':
            raise ValueError('Vista previa de audio USB desactivada en modo demostración.')
        ext = Path(tr['afc_path']).suffix or '.m4a'
        target = self.temp_dir / f'preview-{track_id}{ext}'
        if not target.is_file():
            asyncio.run(fetch_preview_audio(tr['afc_path'], target))
        self.player.play(str(target))
        self.playing_id = track_id
        self.broadcast_state()
        return {'playing': True, 'trackId': track_id}

    def check_updates(self) -> dict:
        try:
            res = check_for_updates(VERSION)
            with self._lock:
                self.update_info = res
            if res.get('update_available'):
                self.add_log('info', f"New TUPAQ release available on GitHub: {res.get('latest')}")
            self.broadcast_state()
            return res
        except Exception as err:
            return {'update_available': False, 'error': str(err), 'current': VERSION}

    def shutdown(self) -> None:
        self._poll_stop.set()
        self._art_stop.set()
        try:
            self.player.stop()
        except Exception:
            pass
        shutil.rmtree(self.temp_dir, ignore_errors=True)


def create_bridge_server(
    port: int = 0,
    token: str | None = None,
    data_dir: Path | None = None,
    auto_poll: bool = True,
    synthetic: bool = False,
    static_dir: Path | None = None,
) -> tuple[ThreadingHTTPServer, BridgeEngine, str]:
    access_token = token or secrets.token_urlsafe(24)
    engine = BridgeEngine(data_dir=data_dir, auto_poll=auto_poll, synthetic=synthetic)
    resolved_static = Path(static_dir).resolve() if static_dir and Path(static_dir).is_dir() else None

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass

        def _cors(self):
            origin = self.headers.get('Origin') or ''
            if origin.startswith(('http://127.0.0.1', 'http://localhost', 'file://')) or not origin:
                self.send_header('Access-Control-Allow-Origin', origin or '*')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Tupaq-Token')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')

        def _authorized(self, parsed) -> bool:
            if not access_token:
                return True
            hdr = self.headers.get('X-Tupaq-Token')
            if hdr == access_token:
                return True
            qs = parse_qs(parsed.query)
            return qs.get('token', [''])[0] == access_token

        def _json(self, status: int, payload: dict):
            raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self._cors()
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def _bytes(self, status: int, raw: bytes, content_type: str):
            self.send_response(status)
            self._cors()
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'private, max-age=300')
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.send_header('Content-Length', '0')
            self.end_headers()

        def do_GET(self):
            parsed = urlsplit(self.path)
            route = parsed.path

            if route.startswith('/api/'):
                if not self._authorized(parsed):
                    return self._json(403, {'error': 'Token local no autorizado.'})

                if route == '/api/health':
                    return self._json(200, {'ok': True, 'version': VERSION})
                if route == '/api/state':
                    return self._json(200, engine.snapshot())
                if route == '/api/events':
                    self.send_response(200)
                    self._cors()
                    self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
                    self.send_header('Cache-Control', 'no-cache')
                    self.send_header('Connection', 'keep-alive')
                    self.end_headers()
                    q = engine.bus.subscribe()
                    try:
                        init = json.dumps(engine.snapshot(), ensure_ascii=False)
                        self.wfile.write(f'event: state\ndata: {init}\n\n'.encode('utf-8'))
                        self.wfile.flush()
                        while True:
                            try:
                                pkt = q.get(timeout=15)
                                data = json.dumps(pkt['data'], ensure_ascii=False)
                                self.wfile.write(f"event: {pkt['event']}\ndata: {data}\n\n".encode('utf-8'))
                                self.wfile.flush()
                            except queue.Empty:
                                self.wfile.write(b': keepalive\n\n')
                                self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        engine.bus.unsubscribe(q)
                    return

                if route.startswith('/api/artwork/'):
                    parts = [unquote(p) for p in route.split('/')[3:]]
                    if len(parts) >= 2:
                        raw = engine.get_track_artwork_bytes(parts[0], parts[1])
                        if raw:
                            ct = 'image/svg+xml' if raw.lstrip().startswith(b'<svg') else ('image/jpeg' if raw.startswith(b'\xff\xd8') else 'image/png')
                            return self._bytes(200, raw, ct)
                    return self._json(404, {'error': 'Sin carátula'})

                if route == '/api/app-thumb':
                    qs = parse_qs(parsed.query)
                    raw = engine.get_app_thumbnail_bytes(qs.get('bundle', [''])[0], qs.get('path', [''])[0])
                    if raw:
                        ct = 'image/svg+xml' if raw.lstrip().startswith(b'<svg') else ('image/jpeg' if raw.startswith(b'\xff\xd8') else 'image/png')
                        return self._bytes(200, raw, ct)
                    return self._json(404, {'error': 'Sin miniatura'})

                return self._json(404, {'error': 'Ruta API no encontrada.'})

            if resolved_static:
                rel = route.lstrip('/') or 'index.html'
                candidate = (resolved_static / rel).resolve()
                if not str(candidate).startswith(str(resolved_static)) or not candidate.is_file():
                    candidate = resolved_static / 'index.html'
                if candidate.is_file():
                    mime = {
                        '.html': 'text/html; charset=utf-8',
                        '.js': 'application/javascript; charset=utf-8',
                        '.css': 'text/css; charset=utf-8',
                        '.svg': 'image/svg+xml',
                        '.png': 'image/png',
                        '.ico': 'image/x-icon',
                        '.json': 'application/json; charset=utf-8',
                    }.get(candidate.suffix.lower(), 'application/octet-stream')
                    data = candidate.read_bytes()
                    if candidate.name == 'index.html':
                        inject = f'<script>window.__TUPAQ_BOOTSTRAP__={{port:{self.server.server_port},token:{json.dumps(access_token)}}};</script>'.encode('utf-8')
                        data = data.replace(b'</head>', inject + b'</head>', 1)
                    return self._bytes(200, data, mime)

            return self._json(404, {'error': 'Recurso no disponible.'})

        def do_POST(self):
            parsed = urlsplit(self.path)
            if not self._authorized(parsed):
                return self._json(403, {'error': 'Token local no autorizado.'})
            length = int(self.headers.get('Content-Length') or '0')
            body = {}
            if length > 0:
                try:
                    body = json.loads(self.rfile.read(length).decode('utf-8'))
                except Exception:
                    return self._json(400, {'error': 'JSON inválido.'})

            route = parsed.path
            try:
                if route == '/api/device/scan':
                    return self._json(200, engine._check_devices_once(auto_trigger=False))
                if route == '/api/library/refresh':
                    return self._json(200, engine.refresh_library())
                if route == '/api/track/details':
                    return self._json(200, engine.inspect_track_details(body.get('source', 'library'), str(body.get('trackId', ''))))
                if route == '/api/player/toggle':
                    return self._json(200, engine.toggle_preview(body.get('source', 'library'), str(body.get('trackId', ''))))
                if route == '/api/queue/add':
                    return self._json(200, engine.add_local_paths_to_queue(body.get('paths') or []))
                if route == '/api/queue/edit':
                    return self._json(200, engine.edit_queue_track(str(body.get('trackId', '')), body.get('edits') or {}))
                if route == '/api/queue/remove':
                    return self._json(200, engine.remove_queue_tracks(body.get('trackIds'), bool(body.get('duplicatesOnly'))))
                if route == '/api/queue/export-csv':
                    return self._json(200, engine.export_queue_csv(str(body.get('path', ''))))
                if route == '/api/transfer/start':
                    return self._json(200, engine.start_transfer(str(body.get('mode', '')), body.get('options') or {}))
                if route == '/api/transfer/pause':
                    return self._json(200, engine.pause_or_resume_transfer())
                if route == '/api/transfer/cancel':
                    return self._json(200, engine.cancel_transfer())
                if route == '/api/apps/action':
                    return self._json(200, engine.run_app_files_operation(
                        str(body.get('action', '')),
                        str(body.get('bundleId', '')),
                        str(body.get('relative', '')),
                        body.get('payload') or {},
                    ))
                if route == '/api/settings/save':
                    return self._json(200, engine.save_settings(body))
                if route == '/api/settings/reset':
                    return self._json(200, engine.reset_settings())
                if route == '/api/updates/check':
                    return self._json(200, engine.check_updates())
                if route == '/api/logs/clear':
                    with engine._lock:
                        engine.logs.clear()
                    engine.add_log('info', 'Live console logs cleared.')
                    engine.broadcast_state()
                    return self._json(200, {'ok': True})
                if route == '/api/shutdown':
                    self._json(200, {'closed': True})
                    threading.Thread(target=lambda: (engine.shutdown(), self.server.shutdown()), daemon=True).start()
                    return
                return self._json(404, {'error': f'Endpoint no encontrado: {route}'})
            except (ValueError, AppFilesError, RuntimeError) as err:
                return self._json(400, {'error': str(err)})
            except Exception as err:
                return self._json(500, {'error': str(err)})

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    return server, engine, access_token


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description='TUPAQ Python USB/AFC Bridge Server')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--token', type=str, default='')
    parser.add_argument('--data-dir', type=Path, default=None)
    parser.add_argument('--static-dir', type=Path, default=None)
    parser.add_argument('--no-poll', action='store_true')
    parser.add_argument('--synthetic', action='store_true')
    parser.add_argument('--smoke-self-test', type=Path, default=None)
    args = parser.parse_args(argv)

    if args.smoke_self_test:
        from . import deletion, diagnostics, metadata_update, reconciliation, recovery, transfers
        from .sync import artwork as sync_artwork, catalogue as sync_catalogue, lyrics as sync_lyrics, protocol as sync_protocol
        _ = (deletion, diagnostics, metadata_update, reconciliation, recovery, transfers, sync_artwork, sync_catalogue, sync_lyrics, sync_protocol)
        server, engine, tok = create_bridge_server(port=0, auto_poll=False, synthetic=True)
        try:
            snap = engine.snapshot()
            assert snap['version'] == VERSION
            assert snap['device']['connected'] is True
            assert len(snap['library']['tracks']) == 10
            assert len(snap['apps']['entries']) >= 5
            args.smoke_self_test.write_text('tupaq-bridge-smoke-passed', encoding='ascii')
        finally:
            engine.shutdown()
            server.server_close()
        return

    server, engine, tok = create_bridge_server(
        port=args.port,
        token=args.token or None,
        data_dir=args.data_dir,
        auto_poll=not args.no_poll,
        synthetic=args.synthetic,
        static_dir=args.static_dir,
    )
    ready_line = json.dumps({'ready': True, 'port': server.server_port, 'token': tok, 'version': VERSION})
    print(f'TUPAQ_BRIDGE_READY {ready_line}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        engine.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
