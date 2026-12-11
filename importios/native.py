"""Native desktop interface for local preparation and USB audio transfers."""
import argparse
import csv
import json
from contextlib import closing
import plistlib
from pathlib import Path
import re
import shutil
import sys
import sqlite3
import tempfile
import time
import asyncio
import threading

from PySide6.QtCore import Qt, QThread, Signal, QSize, QStandardPaths, QLockFile, QUrl, QTimer, QSettings, QPoint, QItemSelectionModel
from PySide6.QtGui import QImage,QFontMetrics,QIcon, QPixmap, QDesktopServices, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication,QFileDialog,QInputDialog,QMainWindow,QMessageBox,QAbstractItemView,QDialog,QVBoxLayout,QScrollArea,QLabel,QPlainTextEdit

from .i18n import tr, set_language, language, LANGUAGES, QMessageBox
from .audio import inspect_audio, read_artwork
from .artwork import thumbnail, image_info, preview_image, PREVIEW_BYTES
from .devices import discover, DiscoveryError
from .sync.signing import FixedHostSession
from .library import read_phone_library, read_catalogue, LibraryError, format_diagnostics
from .models import LibraryModel, SortableItem, SORT_ROLE, byte_label, duration_label
from .version import VERSION
from .transfers import run_transfer, TransferError
from .app_files import run_app_action, AppFilesError, documents_path, parent_relative
from .player import AudioPreviewPlayer

from .bulk import MAX_SELECTION

MAX_SIZE = 256 * 1024 * 1024
MAX_CONVERT_SOURCE_SIZE = 512 * 1024 * 1024


class Reader(QThread):
    track = Signal(dict)
    problem = Signal(str)
    progress = Signal(int, int)

    def __init__(self, paths, parent=None, limit=MAX_SELECTION, convert_audio=False, convert_codec='alac', ffmpeg_path='', temp_dir=None):
        super().__init__(parent)
        self.paths = paths;self.limit=limit
        self.convert_audio = bool(convert_audio)
        self.convert_codec = convert_codec or 'alac'
        self.ffmpeg_path = ffmpeg_path or ''
        self.temp_dir = temp_dir
        self.credits=threading.Semaphore(64)
        self.problem_count=0

    def run(self):
        try:
            from .preparation import expand
            self.paths=expand(self.paths,self.isInterruptionRequested,self.limit,include_convertible=self.convert_audio)
        except (OSError,ValueError) as error:
            self.problem_count=1;self.problem.emit(str(error));return
        from .transcode import CONVERTIBLE_EXTENSIONS, convert_to_m4a
        self.progress.emit(0,len(self.paths))
        last_progress=0.
        for index, path in enumerate(self.paths):
            if self.isInterruptionRequested():
                break
            try:
                source_path = path
                converted_from = None
                if source_path.suffix.casefold() in CONVERTIBLE_EXTENSIONS:
                    if not self.convert_audio:
                        raise ValueError('Formato no admitido directamente por Música. Activa la conversión automática en Preferencias.')
                    if not 0 < source_path.stat().st_size <= MAX_CONVERT_SOURCE_SIZE:
                        raise ValueError('El archivo está vacío o supera los 512 MB.')
                    path = convert_to_m4a(
                        source_path,
                        target_codec=self.convert_codec,
                        output_dir=self.temp_dir,
                        ffmpeg_path=self.ffmpeg_path or None,
                    )
                    converted_from = source_path.name
                if not 0 < path.stat().st_size <= MAX_SIZE:
                    raise ValueError('El archivo está vacío o supera los 256 MB.')
                track = inspect_audio(path, path.name)
                track['path'] = str(path.resolve())
                if converted_from:
                    track['converted_from'] = converted_from
                try:
                    track['thumbnail'] = thumbnail(read_artwork(path),64) if index<96 else None
                except (OSError, ValueError):
                    track['thumbnail'] = None
                while not self.credits.acquire(timeout=.1):
                    if self.isInterruptionRequested():return
                if self.isInterruptionRequested():self.credits.release();return
                self.track.emit(track)
            except (OSError, ValueError) as error:
                self.problem_count+=1
                if self.problem_count<=100:self.problem.emit(f'{path.name}: {error}')
            now=time.monotonic()
            if now-last_progress>=.1 or index+1==len(self.paths):
                self.progress.emit(index+1,len(self.paths));last_progress=now
        if self.problem_count>100:self.problem.emit(f'{self.problem_count-100} archivos adicionales no se pudieron preparar.')


class UpdateWorker(QThread):
    result = Signal(dict)
    problem = Signal(str)

    def run(self):
        try:
            from .updates import check_for_updates
            self.result.emit(check_for_updates(VERSION))
        except Exception as error:
            self.problem.emit(str(error))


class PreviewAudioWorker(QThread):
    ready = Signal(str)
    problem = Signal(str)

    def __init__(self, afc_path, target_path, parent=None):
        super().__init__(parent)
        self.afc_path = afc_path
        self.target_path = Path(target_path)

    def run(self):
        try:
            from .transfers import fetch_preview_audio
            asyncio.run(fetch_preview_audio(self.afc_path, self.target_path))
            self.ready.emit(str(self.target_path))
        except Exception:
            self.target_path.unlink(missing_ok=True)
            self.problem.emit('No se pudo preparar la vista previa de audio desde el iPhone.')


class DeviceReader(QThread):
    result = Signal(list)
    problem = Signal(str)

    def __init__(self,parent=None,stamp=None,token=None):
        super().__init__(parent);self.stamp=stamp;self.token=token

    def run(self):
        try:
            devices=discover(fingerprint=True)
            if self.stamp is not None and len(devices)==1 and devices[0].get('token')==self.token:
                async def probe():
                    from .transfers import device
                    from .library import catalogue_stamp
                    async with device() as (_,afc):return await asyncio.wait_for(catalogue_stamp(afc),timeout=5)
                try:devices[0]['catalogue_stamp']=asyncio.run(probe())
                except Exception:pass # Keep the last valid view when an optional probe fails.
            self.result.emit(devices)
        except DiscoveryError as error:
            self.problem.emit(str(error))


class LibraryReader(QThread):
    result = Signal(list, str)
    problem = Signal(str)
    name = Signal(str)
    info = Signal(dict)

    def run(self):
        try:
            diagnostics = {}
            info = {}
            tracks = read_phone_library(diagnostics=diagnostics,device_info=info)
            self.name.emit(info.get('name','iPhone'));self.info.emit(info)
            self.result.emit(tracks, format_diagnostics(diagnostics))
        except LibraryError as error:
            self.problem.emit(f'TUPAQ {VERSION}\n{error}\nDiagnóstico: {error.diagnostic}')


class ArtworkReader(QThread):
    image = Signal(int,str,bytes)
    details = Signal(int,str,dict)
    preview = Signal(int,dict)

    def __init__(self, tracks, epoch, parent=None):
        super().__init__(parent)
        self.tracks,self.epoch = tracks,epoch
        self.loop = self.task = None

    def stop(self):
        self.requestInterruption()
        if self.loop is not None and self.task is not None:
            try:
                self.loop.call_soon_threadsafe(self.task.cancel)
            except RuntimeError:
                pass

    def run(self):
        async def work():
            if self.tracks and self.tracks[0].get('_preview') is not None:
                track=self.tracks[0]
                if track.get('path'):
                    import mutagen
                    from .lyrics import embedded_lyrics
                    audio=mutagen.File(track['path'])
                    result=embedded_lyrics(audio.tags if audio is not None else None)
                    custom_cover = track.get('custom_artwork_path')
                    data = None
                    if custom_cover and Path(custom_cover).is_file():
                        try:
                            raw = Path(custom_cover).read_bytes()
                            if len(raw) <= PREVIEW_BYTES:
                                data = raw
                        except OSError:
                            data = None
                    if data is None:
                        data=read_artwork(track['path'],limit=PREVIEW_BYTES)
                    if data and image_info(data):result.update(cover=data,cover_source='embedded',**image_info(data))
                else:
                    from .transfers import device
                    from .remote_artwork import cover_for_track
                    self.loop=asyncio.get_running_loop();self.task=asyncio.current_task()
                    async with device() as (_,afc):
                        result=await asyncio.wait_for(cover_for_track(afc,track,self.isInterruptionRequested,assets=True),timeout=20)
                if not self.isInterruptionRequested():
                    result=result or {'preview_unavailable':True};result['image']=preview_image(result.get('cover'))
                    self.preview.emit(track['_preview'],result)
                return
            from .transfers import device
            from .remote_artwork import cover_for_track
            from .remote_details import audio_details
            self.loop = asyncio.get_running_loop()
            self.task = asyncio.current_task()
            async with device() as (_,afc):
                for track in self.tracks:
                    if self.isInterruptionRequested():
                        break
                    try:
                        if not track.get('usb_details_read'):
                            try:
                                details = await asyncio.wait_for(audio_details(afc,track),timeout=10)
                                if details:self.details.emit(self.epoch,track['id'],details)
                            except Exception:
                                pass
                        result = await asyncio.wait_for(cover_for_track(afc,track,self.isInterruptionRequested,thumbnail_size=224),timeout=10)
                        if result and not self.isInterruptionRequested():
                            self.image.emit(self.epoch,track['id'],result)
                    except Exception:
                        continue
        try:
            asyncio.run(work())
        except (Exception,asyncio.CancelledError):
            if self.tracks and self.tracks[0].get('_preview') is not None and not self.isInterruptionRequested():
                self.preview.emit(self.tracks[0]['_preview'],{'preview_unavailable':True})
        finally:
            self.loop = self.task = None


class TransferWorker(QThread):
    result = Signal(dict)
    problem = Signal(str)
    progress = Signal(int,int,str,str)

    def __init__(self, mode, selected, destination, lock_path, parent=None):
        super().__init__(parent)
        self.mode, self.selected, self.destination, self.lock_path = mode, selected, destination, lock_path
        from .cancellation import TransferControl
        self.control=TransferControl()

    def cancel(self):return self.control.request()

    def run(self):
        lock = QLockFile(str(self.lock_path))
        if not lock.tryLock(0):
            self.problem.emit('Hay otra transferencia de TUPAQ en curso.\nDiagnóstico: transfer:busy')
            return
        try:
            def report(value,total,label,identifier=''):
                self.progress.emit(value,total,label,identifier)
            report.control=self.control
            self.result.emit(run_transfer(self.mode,self.selected,self.destination,report))
        except TransferError as error:
            self.problem.emit(f'TUPAQ {VERSION}\n{error}\nDiagnóstico: {error.diagnostic}')
        finally:
            lock.unlock()


class AppFilesWorker(QThread):
    result = Signal(dict)
    problem = Signal(str)
    progress = Signal(int, int, str)

    def __init__(self, action, bundle_id=None, relative='', payload=None, parent=None):
        super().__init__(parent)
        self.action = action
        self.bundle_id = bundle_id
        self.relative = relative
        self.payload = payload
        from .cancellation import TransferControl
        self.control = TransferControl()

    def cancel(self):
        return self.control.request()

    def run(self):
        try:
            def report(value, total, label):
                self.progress.emit(value, total, label)
            report.control = self.control
            self.result.emit(run_app_action(self.action, self.bundle_id, self.relative, self.payload, report))
        except AppFilesError as error:
            self.problem.emit(f'TUPAQ {VERSION}\n{error}\nDiagnóstico: {error.diagnostic}')


class AppCodecWorker(QThread):
    batch = Signal(int, str, dict)

    def __init__(self, bundle_id, items, epoch, parent=None):
        super().__init__(parent)
        self.bundle_id = bundle_id
        self.items = list(items)
        self.epoch = epoch
        self.loop = self.task = None

    def stop(self):
        self.requestInterruption()
        if self.loop is not None and self.task is not None:
            try:
                self.loop.call_soon_threadsafe(self.task.cancel)
            except RuntimeError:
                pass

    def run(self):
        async def work():
            from .app_files import inspect_m4a_codecs
            self.loop = asyncio.get_running_loop()
            self.task = asyncio.current_task()
            await inspect_m4a_codecs(
                self.bundle_id,
                self.items,
                on_batch=lambda mapping: self.batch.emit(self.epoch, self.bundle_id, mapping),
                is_cancelled=self.isInterruptionRequested,
            )

        try:
            asyncio.run(work())
        except (Exception, asyncio.CancelledError):
            pass
        finally:
            self.loop = self.task = None


class AppThumbnailWorker(QThread):
    batch = Signal(int, str, dict)

    def __init__(self, bundle_id, items, epoch, parent=None):
        super().__init__(parent)
        self.bundle_id = bundle_id
        self.items = list(items)
        self.epoch = epoch
        self.loop = self.task = None

    def stop(self):
        self.requestInterruption()
        if self.loop is not None and self.task is not None:
            try:
                self.loop.call_soon_threadsafe(self.task.cancel)
            except RuntimeError:
                pass

    def run(self):
        async def work():
            from .app_files import inspect_app_thumbnails
            self.loop = asyncio.get_running_loop()
            self.task = asyncio.current_task()
            await inspect_app_thumbnails(
                self.bundle_id,
                self.items,
                on_batch=lambda mapping: self.batch.emit(self.epoch, self.bundle_id, mapping),
                is_cancelled=self.isInterruptionRequested,
            )

        try:
            asyncio.run(work())
        except (Exception, asyncio.CancelledError):
            pass
        finally:
            self.loop = self.task = None


def csv_value(value):
    text = str(value if value is not None else '')
    return "'"+text if re.match(r'^\s*[=+@-]', text) else text


class Window(QMainWindow):
    def __init__(self, auto_connect=True):
        super().__init__()
        self.setWindowTitle(f'TUPAQ {VERSION}')
        screen=QApplication.primaryScreen()
        area=screen.availableGeometry() if screen else None
        self.setMinimumSize(1080,680)
        self.resize(min(1500,area.width()-48) if area else 1500,min(880,area.height()-70) if area else 880)
        self.setAcceptDrops(True)
        self.tracks = {};self.queue_status={}
        self.worker = None
        self.device_worker = None
        self.library_worker = None
        self.transfer_worker = None
        self.app_worker = None
        self.app_codec_worker = None
        self.after_app_codec = None
        self.app_thumb_worker = None
        self.after_app_thumb = None
        self.update_worker = None
        self.latest_release = None
        self.playlists = []
        self.current_view_mode = 0
        self.audio_player = AudioPreviewPlayer()
        self.preview_audio_worker = None
        self.preview_temp_dir = None
        self.converted_temp_dir = None
        self.app_import_temp_dir = None
        self.app_list = []
        self.app_list_token = None
        self.app_entries = []
        self.app_checked = set()
        self.app_codec_cache = {}
        self.app_codec_epoch = 0
        self.app_thumb_cache = {}
        self.app_thumb_epoch = 0
        self._updating_app_table = False
        self.app_current_bundle = None
        self.app_current_path = ''
        self.app_pending_refresh = False
        self.pending_ios_copy = False
        self.pending_staged_paths = None
        self.transfer_outcome = None
        self.transfer_diagnostic = ''
        self.progress_track_id = None
        self.backup_root = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))/'catalogue-backups'
        self.background_enabled = auto_connect
        self.thumbnail_worker = None
        self.after_artwork = None
        self.preview_pending=None;self.preview_key=None;self.preview_result={};self.preview_generation=0;self.closing=False
        self.connection_token = None
        self.usb_connected=False
        self.connection_generation=0
        self.library_ready = False
        self.phone_tracks = []
        self.retry_library_at = 0
        self.library_epoch = 0
        self.artwork_attempted = set()
        self.duplicates = 0;self.preparation_count_before=0
        self.activity_message=''
        self.device_details={};self.diagnostic_result=None;self.auto_target_token=None;self.transfer_phase=0;self.last_stamp_probe=0.
        saved_language=QSettings().value('language','es') if auto_connect else 'es'
        set_language(saved_language)
        from .typography import configure
        app=QApplication.instance()
        if app.style().objectName().lower()!='fusion':app.setStyle('Fusion')
        configure(app)
        self.setFont(app.font())
        from .motion import MotionController
        reduced=QSettings().value('reduce_motion',False,type=bool) if auto_connect else False
        self.motion=MotionController(self,enabled=not reduced)
        from .interface import build, apply_theme
        build(self)
        self.language_choice.setCurrentIndex(self.language_choice.findData(language()))
        self.language_choice.currentIndexChanged.connect(self.change_language)
        QShortcut(QKeySequence.StandardKey.Find,self,activated=self.focus_search)
        QShortcut(QKeySequence.StandardKey.Open,self,activated=self.choose_files)
        QShortcut(QKeySequence(Qt.Key.Key_F2),self,activated=self.shortcut_rename_app)
        self.persist_settings = auto_connect
        if self.persist_settings:
            settings = QSettings()
            choice=int(settings.value('appearance',2))
            if settings.value('design_version','')!='teal-system-25':settings.setValue('glass_mood',3)
            settings.setValue('design_version','teal-system-25')
            settings.setValue('appearance',choice)
            self.theme_choice.setCurrentIndex(choice)
            self.mood_choice.blockSignals(True);self.mood_choice.setCurrentIndex(int(settings.value('glass_mood',3)));self.mood_choice.blockSignals(False)
            self.auto_read.setChecked(settings.value('automatic_library',True,type=bool))
        settings=QSettings()
        music_folder=QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MusicLocation) or str(Path.home())
        self.library_path.setText(str(settings.value('library_path',music_folder)) if auto_connect else music_folder)
        for control,key,default in [(self.use_accent,'use_accent',True),(self.reduce_transparency,'reduce_transparency',False),
                                   (self.import_artwork,'send_artwork',True),(self.import_lyrics,'send_lyrics',True),(self.embed_artwork,'embed_export_artwork',False),
                                   (self.auto_import,'auto_import',False),(self.refresh_after_transfer,'refresh_after_transfer',True),
                                   (self.export_incremental,'export_incremental',False),(self.convert_audio,'convert_audio',False),
                                   (self.auto_check_updates,'auto_check_updates',True)]:
            control.blockSignals(True);control.setChecked(settings.value(key,default,type=bool) if auto_connect else default);control.blockSignals(False)
        saved_style=settings.value('visual_style','tupaq') if auto_connect else 'tupaq'
        self.style_choice.blockSignals(True);self.style_choice.setCurrentIndex({'apple_music':1,'liquid_glass':2}.get(saved_style,0));self.style_choice.blockSignals(False)
        self.metadata_choice.blockSignals(True);self.metadata_choice.setCurrentIndex(1 if auto_connect and settings.value('metadata_policy','keep')=='filename' else 0);self.metadata_choice.blockSignals(False)
        self.export_structure.blockSignals(True);self.export_structure.setCurrentIndex(1 if auto_connect and settings.value('export_structure','flat')=='artist_album' else 0);self.export_structure.blockSignals(False)
        self.convert_codec.blockSignals(True);self.convert_codec.setCurrentIndex(1 if auto_connect and settings.value('convert_codec','alac')=='aac' else 0);self.convert_codec.blockSignals(False)
        self.ffmpeg_path.blockSignals(True);self.ffmpeg_path.setText(str(settings.value('ffmpeg_path','')) if auto_connect else '');self.ffmpeg_path.blockSignals(False)
        self.theme_choice.currentIndexChanged.connect(self.change_theme)
        self.auto_read.toggled.connect(self.change_auto_read)
        QApplication.styleHints().colorSchemeChanged.connect(self.system_theme_changed)
        apply_theme(self)
        self.device_timer = QTimer(self)
        self.device_timer.setInterval(5000)
        self.device_timer.timeout.connect(self.poll_device)
        self.artwork_timer = QTimer(self)
        self.artwork_timer.setSingleShot(True)
        self.artwork_timer.setInterval(180)
        self.artwork_timer.timeout.connect(self.fetch_visible_artwork)
        self.preview_audio_timer = QTimer(self)
        self.preview_audio_timer.setInterval(500)
        self.preview_audio_timer.timeout.connect(self.poll_audio_preview)
        self.library_table.verticalScrollBar().valueChanged.connect(self.schedule_artwork)
        self.refresh_workspace()
        self.nav_buttons[0].setChecked(True)
        self.change_theme()
        self.library_empty.refresh()
        if self.background_enabled and self.auto_read.isChecked():
            self.device_timer.start()
            QTimer.singleShot(150,self.poll_device)
        self.update_timer = QTimer(self)
        self.update_timer.setSingleShot(True)
        self.update_timer.setInterval(1500)
        self.update_timer.timeout.connect(lambda: self.check_updates(automatic=True))
        if self.background_enabled and self.auto_check_updates.isChecked():
            self.update_timer.start()
        self.rebuild_app_breadcrumbs()
        self.update_buttons()

    def update_buttons(self):
        busy = self.worker is not None or self.transfer_worker is not None or self.after_artwork is not None
        self.choose.setEnabled(not busy)
        self.clear.setEnabled(not busy and bool(self.tracks))
        self.export.setEnabled(not busy and bool(self.tracks))
        selected_queue = self.table.selectionModel().selectedRows()
        self.remove.setEnabled(not busy and bool(selected_queue))
        if hasattr(self,'edit_metadata'):
            self.edit_metadata.setEnabled(not busy and len(selected_queue) == 1)
        if hasattr(self,'remove_duplicates'):
            has_dups = any(t.get('in_phone') for t in self.tracks.values())
            self.remove_duplicates.setVisible(has_dups)
            self.remove_duplicates.setEnabled(not busy and has_dups)
        phone_busy = busy or self.library_worker is not None or self.device_worker is not None or self.app_worker is not None or self.after_artwork is not None or self.after_app_codec is not None or self.after_app_thumb is not None
        self.device_button.setEnabled(not phone_busy)
        self.library_button.setEnabled(not phone_busy)
        self.import_phone.setEnabled(not phone_busy and bool(self.tracks))
        selected=self.marked_tracks()
        exportable=self.exportable_tracks()
        self.export_phone.setEnabled(not phone_busy and bool(exportable) and all(t.get('afc_path') for t in exportable[:100]))
        self.delete_phone.setEnabled(not phone_busy and bool(selected))
        self.verify_import.setEnabled(not phone_busy and self.backup_root.exists())
        self.resume_import.setEnabled(not phone_busy and self.backup_root.exists())
        self.repair_metadata.setEnabled(not phone_busy and self.backup_root.exists())
        self.open_backup.setEnabled(self.backup_root.exists())
        self.queue_toggle.hide()
        self.queue_toggle.setText(tr(f'Cola ({len(self.tracks)})'))
        self.queue_panel.show()
        self.queue_panel.setMinimumHeight(160)
        self.import_choose.setEnabled(not busy);self.folder_choose.setEnabled(not busy);self.import_submit.setEnabled(self.import_phone.isEnabled())
        wanted_choose = '' if self.tracks else 'primary'
        if self.import_choose.objectName() != wanted_choose:
            self.import_choose.setObjectName(wanted_choose)
            self.import_choose.style().unpolish(self.import_choose);self.import_choose.style().polish(self.import_choose)
            colors = getattr(self, 'colors', None)
            if colors:
                from .visuals import line_icon
                self.import_choose.setIcon(line_icon('file', colors['primaryText'] if wanted_choose == 'primary' else colors['text'], 17))
        size=sum(t.get('size',0) for t in self.tracks.values() if isinstance(t.get('size'),int))
        self.queue_summary.setText(tr(f'{len(self.tracks)} canciones · {byte_label(size)}'))
        self.diagnostic_refresh.setEnabled(not phone_busy);self.diagnostic_run.setEnabled(not phone_busy and (self.usb_connected or bool(self.phone_tracks)))
        self.diagnostic_run.setText(tr('Comprobar selección' if selected else 'Comprobar lectura de audios'))
        if hasattr(self,'apps_refresh'):
            has_app=bool(self.app_current_bundle)
            selected_app=self.selected_app_entries()
            self.apps_refresh.setEnabled(not phone_busy)
            self.app_selector.setEnabled(not phone_busy and bool(self.app_list))
            self.app_up.setEnabled(not phone_busy and has_app and bool(self.app_current_path))
            self.app_add_files.setEnabled(not phone_busy and has_app)
            self.app_add_folder.setEnabled(not phone_busy and has_app)
            self.app_new_folder.setEnabled(not phone_busy and has_app)
            if hasattr(self,'app_rename'):
                self.app_rename.setEnabled(not phone_busy and has_app and len(selected_app) == 1)
            if hasattr(self,'app_send_music'):
                self.app_send_music.setEnabled(not phone_busy and has_app and bool(selected_app))
            self.app_export.setEnabled(not phone_busy and has_app and bool(selected_app))
            self.app_delete.setEnabled(not phone_busy and has_app and bool(selected_app))
            visible_rows = self.app_table.rowCount()
            if hasattr(self,'app_select_all'):
                self.app_select_all.setEnabled(not phone_busy and has_app and visible_rows > 0)
            if self.app_entries:
                if visible_rows != len(self.app_entries):
                    if selected_app:
                        self.app_entries_count.setText(tr(f'{visible_rows} de {len(self.app_entries)} elementos · {len(selected_app)} seleccionados'))
                    else:
                        self.app_entries_count.setText(tr(f'{visible_rows} de {len(self.app_entries)} elementos'))
                elif selected_app:
                    self.app_entries_count.setText(tr(f'{len(self.app_entries)} elementos · {len(selected_app)} seleccionados'))
                else:
                    self.app_entries_count.setText(tr(f'{len(self.app_entries)} elementos'))
            else:
                self.app_entries_count.setText('')
        self.update_diagnostics()

    def update_context_status(self):
        if (self.worker is not None or self.transfer_worker is not None or self.app_worker is not None
                or self.library_worker is not None or self.activity_message):
            return
        page = self.pages.currentIndex()
        if page == 0:
            from .library_fields import local_tracks
            local = local_tracks(self.phone_tracks)
            if self.phone_tracks:
                self.status.setText(tr(f'{len(local)} canciones en el iPhone · {len(self.tracks)} para importar'))
            else:
                self.status.setText(tr('Conecta tu iPhone por USB o añade canciones para importar.'))
        elif page == 2:
            self.status.setText(tr(f'{len(self.tracks)} canciones en la cola de importación.') if self.tracks else tr('Sin canciones para importar.'))
        elif page == 4:
            if self.app_entries:
                self.status.setText(tr(f'{len(self.app_entries)} elementos en la carpeta.'))
            else:
                self.status.setText(tr('Explora y gestiona los archivos compartidos de tus apps por USB.'))
        elif page == 3:
            self.status.setText(tr('iPhone conectado por USB · Solo lectura.' if self.usb_connected else 'Sin conexión USB · Conecta tu iPhone para comprobar el estado.'))
        elif page == 1:
            self.status.setText(tr('Los cambios de apariencia, idioma y sincronización se aplican al instante.'))

    def navigate(self, number):
        if number not in (0,1,2,3,4):return
        self.nav_buttons[number].setChecked(True)
        from .visuals import line_icon
        colors=getattr(self,'colors',{'accent':'#0a84ff'})
        accent=colors.get('accent','#0a84ff')
        for nav in self.nav_buttons:nav.setIcon(line_icon(nav.property('iconKind'),accent,16))
        self.motion.navigate(self.pages,number)
        self.update_buttons()
        self.update_context_status()
        self.schedule_artwork()
        self.library_empty.refresh()
        from .interface import sync_glass_surfaces
        sync_glass_surfaces(self)
        if number != 4 and self.app_codec_worker is not None:
            self.app_codec_worker.stop()
        if number != 4 and self.app_thumb_worker is not None:
            self.app_thumb_worker.stop()
        if (number==4 and self.background_enabled and (self.usb_connected or self.connection_token is not None)
                and self.app_list_token!=self.connection_token
                and self.app_worker is None and self.transfer_worker is None and self.library_worker is None and self.device_worker is None and self.after_artwork is None):
            self.load_apps()
        elif number == 4:
            self.schedule_app_codecs()
            self.schedule_app_thumbnails()

    def focus_search(self):
        if self.pages.currentIndex() == 4 and hasattr(self, 'app_search'):
            self.app_search.setFocus()
            return
        self.navigate(0);self.search.setFocus()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'drop_veil') and self.drop_veil.isVisible():self.drop_veil.reveal()
        if hasattr(self,'transfer_actions'):
            from .interface import layout_transfer_actions, sync_glass_surfaces
            layout_transfer_actions(self)
            sync_glass_surfaces(self)
        elif hasattr(self,'scene'):
            from .interface import sync_glass_surfaces
            sync_glass_surfaces(self)

    def change_language(self, *ignored):
        code=self.language_choice.currentData()
        set_language(code,self)
        self.library_model.headerDataChanged.emit(Qt.Orientation.Horizontal,0,5)
        for table in (self.table,self.app_table):
            sorting=table.isSortingEnabled();table.setSortingEnabled(False)
            try:
                for row in range(table.rowCount()):
                    for column in range(table.columnCount()):
                        item=table.item(row,column)
                        if item is not None and hasattr(item,'retranslate'):item.retranslate()
            finally:table.setSortingEnabled(sorting)
        if hasattr(self,'preview_track'):self.request_preview(self.preview_track)
        self.refresh_playlist_filter()
        self.refresh_collection_grid()
        self.refresh_app_format_filter()
        self.rebuild_app_breadcrumbs()
        self.library_empty.refresh()
        from .interface import fit_controls,set_column_metrics
        fit_controls(self);set_column_metrics(self);self.update_diagnostics()
        if self.persist_settings:QSettings().setValue('language',language())

    def refresh_workspace(self):
        self.update_buttons()
        self.schedule_artwork()

    def clear_filters(self):
        for control in (self.search,self.format_filter,self.content_filter,self.playlist_filter):control.blockSignals(True)
        self.search.clear();self.format_filter.setCurrentIndex(0);self.content_filter.setCurrentIndex(0);self.playlist_filter.setCurrentIndex(0)
        for control in (self.search,self.format_filter,self.content_filter,self.playlist_filter):control.blockSignals(False)
        self.filter_library()

    def active_format_filter(self):
        return self.format_filter.currentText() if self.format_filter.currentIndex() else None

    def active_playlist(self):
        if not hasattr(self, 'playlist_filter'):
            return None
        pid = self.playlist_filter.currentData()
        if not pid:
            return None
        return next((pl for pl in self.playlists if pl['id'] == pid), None)

    def refresh_playlist_filter(self):
        if not hasattr(self, 'playlist_filter'):
            return
        previous = self.playlist_filter.currentData()
        self.playlist_filter.blockSignals(True)
        self.playlist_filter.clear()
        self.playlist_filter.addItem(str(tr('Todas las playlists')), '')
        for pl in self.playlists:
            self.playlist_filter.addItem(f"{pl['name']} ({len(pl['track_ids'])})", pl['id'])
        if previous:
            idx = self.playlist_filter.findData(previous)
            if idx >= 0:
                self.playlist_filter.setCurrentIndex(idx)
        self.playlist_filter.setVisible(bool(self.playlists))
        self.playlist_filter.blockSignals(False)

    def exportable_tracks(self):
        selected = self.marked_tracks()
        fmt = self.active_format_filter()
        if fmt:
            from .search import matches_format, suffix_matches_format
            selected = [t for t in selected if matches_format(t, fmt) and suffix_matches_format(t.get('afc_path'), fmt)]
        return selected

    def update_select_all_label(self):
        has_search = bool(self.search.text().strip())
        has_content = bool(self.content_filter.currentIndex())
        has_playlist = self.active_playlist() is not None
        fmt = self.active_format_filter()
        if has_search or has_content or has_playlist:
            self.select_visible.setText(tr('Seleccionar resultados'))
        elif fmt:
            self.select_visible.setText(tr(f'Seleccionar todos los {fmt}'))
        else:
            self.select_visible.setText(tr('Seleccionar todo'))

    def track_matches_filters(self, track):
        from .search import matches, matches_format
        pl = self.active_playlist()
        if pl is not None and track.get('id') not in set(pl['track_ids']):
            return False
        if self.format_filter.currentIndex() and not matches_format(track, self.format_filter.currentText()):
            return False
        if self.content_filter.currentIndex() == 1 and not (track.get('has_artwork') or track.get('artwork_paths')):
            return False
        if self.content_filter.currentIndex() == 2:
            from .lyrics import state
            if not state(track):
                return False
        if self.content_filter.currentIndex() == 3:
            from .library_fields import local_tracks
            from .duplicates import duplicate_ids_in_library
            if track.get('id') not in duplicate_ids_in_library(local_tracks(self.phone_tracks)):
                return False
        text = self.search.text().strip().casefold()
        if text and not matches(track, text):
            return False
        return True

    def change_library_view_mode(self, mode_index):
        self.current_view_mode = mode_index if mode_index in (0, 1, 2) else 0
        if hasattr(self, 'library_views'):
            self.library_views.setCurrentIndex(0 if self.current_view_mode == 0 else 1)
        self.refresh_collection_grid()

    def refresh_collection_grid(self):
        if self.current_view_mode == 0 or not hasattr(self, 'collection_grid'):
            return
        mode = 'albums' if self.current_view_mode == 1 else 'artists'
        self.collection_grid.populate(
            self.library_model.tracks,
            self.library_model.checked,
            self.library_model.icons,
            getattr(self, 'default_music_icon', None),
            mode=mode,
        )

    def toggle_collection_group(self, track_ids, checked):
        if checked:
            self.library_model.checked.update(track_ids)
        else:
            self.library_model.checked.difference_update(track_ids)
        if self.library_model.rowCount():
            self.library_model.dataChanged.emit(
                self.library_model.index(0, 0),
                self.library_model.index(self.library_model.rowCount() - 1, 0),
                [Qt.ItemDataRole.CheckStateRole],
            )
        self.library_model.checkedChanged.emit()

    def open_collection_group(self, mode, label):
        if hasattr(self, 'view_mode_buttons') and self.view_mode_buttons:
            self.view_mode_buttons[0].setChecked(True)
        self.change_library_view_mode(0)
        if label not in ('Sin álbum', 'Sin artista'):
            self.search.setText(label)

    def filter_library(self, *ignored):
        from .library_fields import local_tracks
        self.library_epoch += 1
        self.artwork_attempted.clear()
        if self.thumbnail_worker is not None and not (self.thumbnail_worker.tracks and self.thumbnail_worker.tracks[0].get('_preview') is not None):
            self.thumbnail_worker.stop()
        local = local_tracks(self.phone_tracks)
        known = any('is_local' in track for track in self.phone_tracks)
        displayed=local
        pl = self.active_playlist()
        if pl is not None:
            order = {tid: idx for idx, tid in enumerate(pl['track_ids'])}
            displayed = sorted([t for t in displayed if t['id'] in order], key=lambda t: order[t['id']])
        text=self.search.text().strip().casefold()
        from .search import matches, matches_format
        if self.format_filter.currentIndex():
            selected_format = self.format_filter.currentText()
            displayed=[t for t in displayed if matches_format(t, selected_format)]
        if self.content_filter.currentIndex()==1:displayed=[t for t in displayed if t.get('has_artwork') or t.get('artwork_paths')]
        elif self.content_filter.currentIndex()==2:
            from .lyrics import state
            displayed=[t for t in displayed if state(t)]
        elif self.content_filter.currentIndex()==3:
            from .duplicates import duplicate_ids_in_library
            dup_ids = duplicate_ids_in_library(local)
            displayed=[t for t in displayed if t['id'] in dup_ids]
        if text:
            displayed=[track for track in displayed if matches(track,text)]
        view=self.library_table
        selected={self.library_model.tracks[i.row()]['id'] for i in view.selectionModel().selectedRows()}
        current=view.currentIndex();current_id=self.library_model.tracks[current.row()]['id'] if current.isValid() else None
        scroll=view.verticalScrollBar().value()
        first=view.indexAt(QPoint(4,4))
        top_id=self.library_model.tracks[first.row()]['id'] if first.isValid() else None
        view.setUpdatesEnabled(False)
        self.library_model.replace(displayed,preserve_icons=bool(self.phone_tracks))
        self.library_empty.refresh()
        selection=view.selectionModel()
        for identifier in selected:
            row=self.library_model.rows.get(identifier)
            if row is not None:selection.select(self.library_model.index(row,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
        if current_id in self.library_model.rows:
            selection.setCurrentIndex(self.library_model.index(self.library_model.rows[current_id],0),QItemSelectionModel.SelectionFlag.NoUpdate)
        if top_id in self.library_model.rows:
            view.scrollTo(self.library_model.index(self.library_model.rows[top_id],0),QAbstractItemView.ScrollHint.PositionAtTop)
        else:view.verticalScrollBar().setValue(scroll)
        view.setUpdatesEnabled(True);view.viewport().update()
        title = 'En el iPhone'
        self.library_heading.setText(tr(f'{title} · {len(displayed)}'))
        if self.worker is None and self.transfer_worker is None and not self.activity_message:
            self.status.setText(tr(f"{len(local)} {'canciones' if known else 'canciones disponibles'} · {len(self.tracks)} para importar"))
        if not self.library_table.selectionModel().selectedRows() and not self.table.selectionModel().selectedRows() and self.transfer_worker is None:self.clear_inspector()
        self.update_select_all_label()
        self.library_selection_changed()
        self.update_library_summary()
        self.checks_changed()
        self.refresh_collection_grid()
        self.update_buttons()
        self.schedule_artwork()

    def update_library_summary(self):
        from .library_fields import local_tracks
        local=local_tracks(self.phone_tracks)
        missing=sum(track.get('usb_exists') is False for track in self.phone_tracks)
        self.device_metric.setText(tr(f'{len(local)} canciones') if self.usb_connected or self.phone_tracks else tr('Tu biblioteca por USB'))
        text=f'{len(local)} canciones en el iPhone'
        self.device_status.setText(tr(text if self.phone_tracks else 'Conecta tu iPhone para mostrar su música.'))

    def auto_import_prepared(self,target):
        native_token=self.device_details.get('_device_token')
        if self.auto_import.isChecked() and self.connection_token==target and self.library_ready and isinstance(native_token,str) and len(native_token)==64:self.import_songs()

    def paint_transfer_stages(self):
        if not hasattr(self,'stage_labels'):return
        colors=getattr(self,'colors',{'muted':'#8a9b9c','text':'#edf4f3','orange':'#e97824'})
        for index,(widget,title) in enumerate(zip(self.stage_labels,('Preparación','Transferencia','Comprobación'))):
            widget.setText(('✓  ' if index<self.transfer_phase else '●  ' if index==self.transfer_phase else '○  ')+tr(title))
            widget.setStyleSheet('color:'+colors['text' if index<self.transfer_phase else 'orange' if index==self.transfer_phase else 'muted'])

    def choose_folder(self):
        folder=QFileDialog.getExistingDirectory(self,tr('Elegir carpeta de música'),self.library_path.text())
        if folder:self.add_paths([folder])

    def choose_library_path(self):
        folder=QFileDialog.getExistingDirectory(self,tr('Carpeta de música'),self.library_path.text())
        if folder:
            self.library_path.setText(folder)
            if self.persist_settings:QSettings().setValue('library_path',folder)

    def choose_ffmpeg_path(self):
        path,_=QFileDialog.getOpenFileName(self,tr('Elegir ejecutable ffmpeg'),self.ffmpeg_path.text())
        if path:
            self.ffmpeg_path.setText(path)
            self.save_transfer_preferences()

    def check_updates(self, _checked=False, *, automatic=False):
        if getattr(self, 'closing', False) or self.update_worker is not None:
            return
        if hasattr(self, 'check_updates_button'):
            self.check_updates_button.setEnabled(False)
        if not automatic and hasattr(self, 'update_status_label'):
            self.update_status_label.setText(tr('Comprobando GitHub Releases…'))
        self.update_worker = UpdateWorker(self)
        self.update_worker.result.connect(lambda info, auto=automatic: self.update_check_result(info, auto))
        self.update_worker.problem.connect(lambda msg, auto=automatic: self.update_check_problem(msg, auto))
        self.update_worker.finished.connect(self.update_check_finished)
        self.update_worker.start()

    def update_check_result(self, info, automatic=False):
        available = bool(info and info.get('available'))
        self.latest_release = info if available else None
        if available:
            ver = info.get('version') or info.get('tag') or ''
            self.update_banner_label.setText(tr(f'Nueva versión disponible: TUPAQ {ver}'))
            self.update_banner.show()
            self.open_update_button.show()
            self.update_status_label.setText(tr(f'Disponible TUPAQ {ver} en GitHub Releases (actual: {VERSION}).'))
        else:
            self.update_banner.hide()
            self.open_update_button.hide()
            if not automatic:
                self.update_status_label.setText(tr(f'Ya tienes la última versión publicada ({VERSION}).'))

    def update_check_problem(self, message, automatic=False):
        if hasattr(self, 'update_status_label'):
            self.update_status_label.setText(tr(message))

    def update_check_finished(self):
        worker = self.update_worker
        self.update_worker = None
        if worker is not None:
            worker.deleteLater()
        if hasattr(self, 'check_updates_button'):
            self.check_updates_button.setEnabled(True)

    def open_update_release(self):
        from .updates import ALLOWED_PREFIX
        url = (self.latest_release or {}).get('url', '')
        if url.startswith(ALLOWED_PREFIX):
            QDesktopServices.openUrl(QUrl(url))

    def save_transfer_preferences(self,*ignored):
        if not getattr(self,'persist_settings',False):return
        settings=QSettings()
        for control,key in [(self.import_artwork,'send_artwork'),(self.import_lyrics,'send_lyrics'),(self.embed_artwork,'embed_export_artwork'),(self.auto_import,'auto_import'),(self.refresh_after_transfer,'refresh_after_transfer'),(self.export_incremental,'export_incremental'),(self.convert_audio,'convert_audio'),(self.auto_check_updates,'auto_check_updates')]:settings.setValue(key,control.isChecked())
        settings.setValue('metadata_policy','filename' if self.metadata_choice.currentIndex()==1 else 'keep')
        settings.setValue('export_structure','artist_album' if self.export_structure.currentIndex()==1 else 'flat')
        settings.setValue('convert_codec','aac' if self.convert_codec.currentIndex()==1 else 'alac')
        settings.setValue('ffmpeg_path',self.ffmpeg_path.text().strip())

    def change_visual_options(self,*ignored):
        from .interface import apply_theme
        apply_theme(self)
        if getattr(self,'persist_settings',False):
            settings = QSettings()
            settings.setValue('use_accent',self.use_accent.isChecked())
            settings.setValue('reduce_transparency',self.reduce_transparency.isChecked())
            if hasattr(self,'style_choice'):
                settings.setValue('visual_style',{1:'apple_music',2:'liquid_glass'}.get(self.style_choice.currentIndex(),'tupaq'))

    def pause_transfer(self):
        worker=self.transfer_worker
        if worker is None:return
        if worker.control.pause_requested.is_set():
            worker.control.pause_requested.clear();self.pause_transfer_button.setText(tr('Pausar'))
        else:
            worker.control.pause_requested.set();self.pause_transfer_button.setText(tr('Reanudar'))
            self.status.setText(tr('Se pausará al terminar el lote o archivo en curso.'))

    def refresh_device_details(self):
        self.library_ready=False;self.check_device()

    def run_diagnostics(self):
        self.diagnostic_result=None;self.navigate(3);self.start_transfer('diagnose',self.marked_tracks(),self.backup_root)

    def update_diagnostics(self):
        if not hasattr(self,'diagnostic_fields'):return
        from .library_fields import local_tracks
        tracks=local_tracks(self.phone_tracks);known=[t['size'] for t in tracks if type(t.get('size')) is int]
        self.diagnostic_name.setText(self.device_name.text())
        info=self.device_details
        self.diagnostic_model.setText(' · '.join(v for v in (info.get('model'),('iOS '+info['version']) if info.get('version') else '') if v) or tr('Información pendiente de lectura.'))
        self.diagnostic_fields['connection'].setText(tr('Conectado por USB' if self.usb_connected else 'Sin conexión USB'))
        if 'connection_detail' in self.diagnostic_fields:
            self.diagnostic_fields['connection_detail'].setText(tr('AFC · Lectura de catálogo y archivos por USB' if self.usb_connected else 'Conecta el iPhone y desbloquéalo para leer el catálogo.'))
        self.diagnostic_fields['library'].setText(tr(f'{len(tracks)} canciones') if self.library_ready else tr('Pendiente'))
        total=info.get('total_bytes');free=info.get('free_bytes')
        if type(total) is int and total>0 and type(free) is int and 0<=free<=total:
            self.diagnostic_fields['storage'].setText(f'{(total-free)/10**9:.1f} GB / {total/10**9:.1f} GB')
            self.storage_bar.setValue(round((total-free)*1000/total));self.storage_bar.show()
        else:self.diagnostic_fields['storage'].setText(tr('Pendiente'));self.storage_bar.hide()
        battery=info.get('battery')
        if 'battery_health' in self.diagnostic_fields:
            if isinstance(battery,dict) and battery:
                headline_parts=[]
                if 'health_percent' in battery:
                    headline_parts.append(f"{battery['health_percent']:g}%")
                    self.battery_bar.setValue(round(battery['health_percent']*10));self.battery_bar.show()
                elif 'charge_percent' in battery:
                    headline_parts.append(f"{battery['charge_percent']}%")
                    self.battery_bar.setValue(battery['charge_percent']*10);self.battery_bar.show()
                else:
                    self.battery_bar.hide()
                if 'cycle_count' in battery:
                    headline_parts.append(str(tr(f"{battery['cycle_count']} ciclos")))
                self.diagnostic_fields['battery_health'].setText(' · '.join(headline_parts) or tr('Disponible'))
                details=[]
                if 'charge_percent' in battery:
                    charge_suffix = tr(' (cargando)') if battery.get('is_charging') else tr(' (conectado)') if battery.get('external_connected') else ''
                    details.append(str(tr(f"Carga actual: {battery['charge_percent']}%")) + str(charge_suffix))
                if 'max_capacity_mah' in battery and 'design_capacity_mah' in battery:
                    details.append(f"{battery['max_capacity_mah']} / {battery['design_capacity_mah']} mAh")
                if 'temperature_c' in battery:
                    details.append(f"{battery['temperature_c']:.1f} °C")
                if 'voltage_v' in battery:
                    details.append(f"{battery['voltage_v']:.2f} V")
                self.diagnostic_fields['battery_detail'].setText(' · '.join(details) if details else tr('Telemetría de batería leída desde iOS.'))
            else:
                self.diagnostic_fields['battery_health'].setText(tr('Pendiente'))
                self.battery_bar.hide()
                self.diagnostic_fields['battery_detail'].setText(tr('Batería no disponible en esta sesión USB.' if self.usb_connected else 'Conecta el iPhone para consultar la telemetría de batería por USB.'))
        result=self.diagnostic_result
        self.diagnostic_fields['files'].setText(tr(f"{result['diagnosed']} audios leídos · {result.get('files_failed',0)} no disponibles") if result else tr('Pendiente'))
        self.diagnostic_fields['formats'].setText(tr('Formatos admitidos'))
        self.diagnostic_note.setText(tr('Las comprobaciones solo leen el dispositivo; no modifican su biblioteca.')+((' '+tr(f"{result.get('hash_verified',0)} hashes conocidos comprobados · {result.get('hash_mismatches',0)} distintos")) if result else ''))
        if known:self.diagnostic_fields['library'].setText(tr(f'{len(tracks)} canciones')+' · '+byte_label(sum(known)))
        states={'connection':self.usb_connected,'database':self.library_ready,'permissions':self.library_ready}
        for key,passed in states.items():
            value=self.health_fields[key];value.setText(tr('Comprobado' if passed else 'Pendiente'))
            if value.property('passed')!=passed:value.setProperty('passed',passed);value.style().unpolish(value);value.style().polish(value)
        integrity=self.health_fields['integrity'];passed=bool(result and result.get('hash_verified') and not result.get('files_failed'));failed=bool(result and result.get('hash_mismatches'))
        integrity.setText(tr('Diferencias detectadas' if failed else 'Comprobado' if passed else 'Sin recibos previos' if result else 'Pendiente'))
        for key,state in [('passed',passed),('failed',failed)]:
            if integrity.property(key)!=state:integrity.setProperty(key,state);integrity.style().unpolish(integrity);integrity.style().polish(integrity)

    def open_history(self):
        from .history import recent
        from datetime import datetime
        from .i18n import QTableWidget
        dialog=QDialog(self);dialog.setWindowTitle(tr('Historial de transferencias'));dialog.resize(780,440)
        layout=QVBoxLayout(dialog);rows=recent(self.backup_root.parent)
        table=QTableWidget(len(rows),4);table.setHorizontalHeaderLabels(['Fecha','Operación','Estado','Canciones'])
        operations={'import':'Importar','export':'Exportar','export_app':'Copiar a carpeta del iPhone','delete':'Eliminar','verify':'Revisar operación pendiente','resume':'Completar importación pendiente','repair':'Actualizar portadas y fecha','diagnose':'Diagnóstico'}
        states={'completed':'Completada','stopped':'Detenida','cancelled':'Cancelada'}
        for row,item in enumerate(rows):
            try:date=datetime.fromisoformat(item['time']).astimezone().strftime('%Y-%m-%d %H:%M')
            except (ValueError,KeyError):date='—'
            values=[date,tr(operations[item['operation']]),tr(states.get(item.get('status'),'Detenida')),str(item.get('confirmed',0))+' / '+str(item.get('requested',0))]
            for column,value in enumerate(values):table.setItem(row,column,SortableItem(value))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);table.horizontalHeader().setStretchLastSection(True);table.resizeColumnsToContents();layout.addWidget(table)
        if not rows:layout.addWidget(QLabel(tr('Todavía no hay operaciones registradas.')))
        from .interface import button
        layout.addWidget(button('Cerrar','close',dialog.close));dialog.exec()

    def change_motion(self,reduced):
        self.motion.set_enabled(not reduced)
        if self.persist_settings:QSettings().setValue('reduce_motion',bool(reduced))

    def change_mood(self,*ignored):
        from .interface import apply_theme
        apply_theme(self)
        if getattr(self,'persist_settings',False):QSettings().setValue('glass_mood',self.mood_choice.currentIndex())

    def change_theme(self, *ignored):
        hints = QApplication.styleHints()
        index = self.theme_choice.currentIndex()
        if index == 0:
            hints.unsetColorScheme()
        else:
            hints.setColorScheme(Qt.ColorScheme.Dark if index == 2 else Qt.ColorScheme.Light)
        from .interface import apply_theme
        apply_theme(self)
        if self.persist_settings:
            QSettings().setValue('appearance',self.theme_choice.currentIndex())

    def system_theme_changed(self, *ignored):
        if self.theme_choice.currentIndex() == 0:
            from .interface import apply_theme
            apply_theme(self)

    def change_auto_read(self, enabled):
        if self.persist_settings:
            QSettings().setValue('automatic_library',enabled)
        if enabled and self.background_enabled:
            self.device_timer.start()
            self.poll_device()
        else:
            self.device_timer.stop()

    def open_backup_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.backup_root)))

    def poll_device(self):
        if not self.background_enabled or not self.auto_read.isChecked() or self.worker is not None or self.thumbnail_worker is not None or self.app_worker is not None or self.app_codec_worker is not None or self.app_thumb_worker is not None or self.after_artwork is not None or self.after_app_codec is not None or self.after_app_thumb is not None:
            return
        self.check_device(automatic=True)

    def set_connection_status(self,connected,message):
        self.usb_connected=bool(connected)
        self.connection_dot.setProperty('connected',bool(connected))
        self.connection_dot.style().unpolish(self.connection_dot);self.connection_dot.style().polish(self.connection_dot);self.connection_dot.update()
        self.connection_badge.setText(tr(message))
        self.sidebar_dot.setProperty('connected',bool(connected));self.sidebar_dot.style().unpolish(self.sidebar_dot);self.sidebar_dot.style().polish(self.sidebar_dot)
        self.sidebar_connection.setText(tr('iPhone (USB)' if connected else 'Sin conexión USB'))
        self.diagnostic_state.setProperty('connected',bool(connected));self.diagnostic_state.style().unpolish(self.diagnostic_state);self.diagnostic_state.style().polish(self.diagnostic_state);self.diagnostic_state.setText(tr(message))
        self.update_diagnostics()

    def devices_found(self, devices):
        if len(devices) != 1:
            self.connection_generation+=1
            self.connection_token = None
            self.library_ready = False
            self.library_epoch += 1
            self.phone_tracks = []
            self.playlists = []
            self.refresh_playlist_filter()
            self.library_model.checked.clear()
            self.filter_library()
            self.refresh_queue_duplicates()
            self.artwork_attempted.clear()
            self.reset_app_files()
            self.device_name.setText('iPhone');self.device_details={};self.diagnostic_result=None
            self.set_connection_status(False,'Sin conexión USB' if not devices else 'Conecta un solo iPhone')
            self.device_status.setVisible(bool(devices))
            self.device_status.setText(tr('Conecta tu iPhone. Su biblioteca aparecerá automáticamente.' if not devices else 'Se detectó más de un dispositivo Apple. Conecta un solo iPhone para continuar.'))
            return
        token = devices[0].get('token','usb')
        changed = token != self.connection_token
        if changed:
            self.device_details={};self.diagnostic_result=None
            self.connection_generation+=1
            self.connection_token = token
            self.library_ready = False
            self.retry_library_at = 0
            self.library_epoch += 1
            self.phone_tracks = []
            self.playlists = []
            self.refresh_playlist_filter()
            self.library_model.checked.clear()
            self.filter_library()
            self.refresh_queue_duplicates()
            self.artwork_attempted.clear()
            self.reset_app_files()
        stamp=devices[0].get('catalogue_stamp')
        if self.refresh_after_transfer.isChecked() and stamp is not None and self.device_details.get('_catalogue_stamp') is not None and stamp!=self.device_details['_catalogue_stamp']:
            self.library_ready=False;self.retry_library_at=0
        self.set_connection_status(True,'Conectado por USB')
        if not self.library_ready and time.monotonic() >= self.retry_library_at:
            self.load_library(automatic=True)

    def device_problem(self, message):
        self.device_status.show()
        self.connection_generation+=1
        self.connection_token = None
        self.library_ready = False
        self.library_epoch += 1
        self.phone_tracks = []
        self.playlists = []
        self.refresh_playlist_filter()
        self.library_model.checked.clear()
        self.filter_library()
        self.refresh_queue_duplicates()
        self.artwork_attempted.clear()
        self.reset_app_files()
        self.set_connection_status(False,'Servicio USB no disponible')
        if self.connection_token is None:
            self.device_status.setText(tr(message))

    def schedule_artwork(self, *ignored):
        if self.closing:return
        if self.preview_pending is not None and hasattr(self,'artwork_timer'):
            self.artwork_timer.start(0)
        elif self.background_enabled and hasattr(self,'artwork_timer'):
            self.artwork_timer.start(180)

    def fetch_visible_artwork(self):
        if (self.thumbnail_worker is not None or self.library_worker is not None or self.transfer_worker is not None or self.device_worker is not None
            or self.app_worker is not None or self.after_artwork is not None or self.pages.currentIndex() != 0):
            return
        if self.preview_pending is not None:
            track,self.preview_pending=self.preview_pending,None
            self.thumbnail_worker=ArtworkReader([track],self.library_epoch,self)
            self.thumbnail_worker.preview.connect(self.preview_ready)
            self.thumbnail_worker.finished.connect(self.artwork_finished)
            self.thumbnail_worker.start()
            return
        if not self.background_enabled:return
        first = self.library_table.indexAt(QPoint(1,1)).row()
        first = max(first,0)
        count = min(32,max(1,self.library_table.viewport().height()//56+3))
        wanted = [dict(track) for track in self.library_model.tracks[first:first+count]
            if track['id'] not in self.artwork_attempted and (track['id'] not in self.library_model.icons or not track.get('usb_details_read'))
            and (track.get('artwork_paths') or track.get('afc_path'))]
        if not wanted:
            return
        if len(self.artwork_attempted)>4096:
            self.artwork_attempted.clear()
        self.artwork_attempted.update(track['id'] for track in wanted)
        self.thumbnail_worker = ArtworkReader(wanted,self.library_epoch,self)
        self.thumbnail_worker.image.connect(self.phone_artwork_ready)
        self.thumbnail_worker.details.connect(self.phone_details_ready)
        self.thumbnail_worker.finished.connect(self.artwork_finished)
        self.thumbnail_worker.start()

    def phone_artwork_ready(self, epoch, identifier, data):
        if epoch != self.library_epoch:
            return
        image = QPixmap()
        if image.loadFromData(data):
            from .visuals import table_cover
            self.library_model.set_icon(identifier,table_cover(image,28))
            self.artwork_attempted.discard(identifier)
            if self.current_view_mode > 0:
                self.refresh_collection_grid()
            self.library_selection_changed()

    def phone_details_ready(self, epoch, identifier, details):
        if epoch == self.library_epoch:
            self.library_model.set_details(identifier,details)
            row = self.library_model.rows.get(identifier)
            track = self.library_model.tracks[row] if row is not None else None
            if details.get('usb_exists') is False or (track is not None and not self.track_matches_filters(track)):
                self.filter_library()
            else:
                if 'size' in details:self.update_library_size_summary()
                self.library_selection_changed()

    def library_selection_changed(self, *ignored):
        self.update_buttons()
        rows = self.library_table.selectionModel().selectedRows()
        if not rows:
            return
        track = self.library_model.tracks[rows[0].row()]
        self.show_track_details(track,'En el iPhone')

    def local_selection_changed(self):
        self.update_buttons()
        rows=self.table.selectionModel().selectedRows()
        if rows:
            identifier=self.table.item(rows[0].row(),0).data(Qt.ItemDataRole.UserRole)
            if identifier in self.tracks:self.show_track_details(self.tracks[identifier],'Para importar')

    def inspector_closed(self, *ignored):
        self.stop_audio_preview()
        self.inspector_toggle.setChecked(False)

    def stop_audio_preview(self):
        if hasattr(self, 'preview_audio_timer'):
            self.preview_audio_timer.stop()
        if hasattr(self, 'audio_player'):
            self.audio_player.stop()
        if hasattr(self, 'preview_play_button'):
            self.preview_play_button.setText(tr('Escuchar vista previa'))
        if hasattr(self, 'preview_audio_status'):
            self.preview_audio_status.hide()

    def poll_audio_preview(self):
        if not self.audio_player.is_playing:
            self.stop_audio_preview()

    def start_local_audio_preview(self, path):
        try:
            self.audio_player.play(path)
            self.preview_play_button.setText(tr('Detener vista previa'))
            self.preview_audio_status.setText(tr('Reproduciendo vista previa…'))
            self.preview_audio_status.show()
            self.preview_audio_timer.start(500)
        except Exception as error:
            self.preview_audio_status.setText(tr(str(error)))
            self.preview_audio_status.show()

    def toggle_audio_preview(self):
        if self.audio_player.is_playing:
            self.stop_audio_preview()
            return
        if self.preview_audio_worker is not None:
            return
        track = getattr(self, 'preview_track', None)
        if not track:
            return
        if track.get('path') and Path(track['path']).is_file():
            self.start_local_audio_preview(track['path'])
            return
        afc_path = track.get('afc_path')
        if not afc_path:
            return
        if self.preview_temp_dir is None:
            self.preview_temp_dir = Path(tempfile.mkdtemp(prefix='tupaq-preview-'))
        suffix = Path(afc_path).suffix.lower() or '.m4a'
        safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', str(track.get('id') or 'track'))[:64]
        target = self.preview_temp_dir / f'preview-{safe_id}{suffix}'
        if target.is_file() and target.stat().st_size > 0:
            self.start_local_audio_preview(target)
            return
        self.preview_play_button.setEnabled(False)
        self.preview_audio_status.setText(tr('Preparando vista previa desde el iPhone…'))
        self.preview_audio_status.show()
        self.preview_audio_worker = PreviewAudioWorker(afc_path, target, self)
        self.preview_audio_worker.ready.connect(self.preview_audio_ready)
        self.preview_audio_worker.problem.connect(self.preview_audio_problem)
        self.preview_audio_worker.finished.connect(self.preview_audio_finished)
        self.preview_audio_worker.start()

    def preview_audio_ready(self, local_path):
        if not self.closing:
            self.start_local_audio_preview(local_path)

    def preview_audio_problem(self, message):
        self.preview_audio_status.setText(tr(message))
        self.preview_audio_status.show()

    def preview_audio_finished(self):
        worker = self.preview_audio_worker
        self.preview_audio_worker = None
        if worker is not None:
            worker.deleteLater()
        track = getattr(self, 'preview_track', None)
        playable = bool(track and (track.get('path') or (track.get('afc_path') and track.get('usb_exists') is not False)))
        self.preview_play_button.setEnabled(playable)

    def clear_inspector(self):
        self.stop_audio_preview()
        self.preview_generation+=1;self.preview_key=None;self.preview_result={};self.preview_pending=None
        self.scene.set_artwork(None)
        self.cover_metadata.setText('—');self.view_cover.setEnabled(False);self.view_lyrics.setEnabled(False);self.lyrics_status.setText(tr('No se ha detectado letra'))
        if hasattr(self, 'preview_play_button'):
            self.preview_play_button.setEnabled(False)
        self.now_cover.setPixmap(QPixmap());self.now_cover.setText('♪')
        self.now_title.setText(tr('Tu música, siempre contigo.'));self.info_artist.setText(tr('Selecciona una canción para ver sus detalles.'));self.info_origin.setText(tr('TU COLECCIÓN'))
        for value in self.info_fields.values():value.setText('—')
        for value in self.inspector_details:value.hide()

    def show_track_details(self,track,origin):
        if self.preview_key != self.preview_identity(track):
            self.stop_audio_preview()
        for value in self.inspector_details:value.show()
        self.now_title.setText(track.get('title') or tr('Sin título'));self.info_artist.setText(track.get('artist') or tr('Sin artista'))
        self.info_origin.setText(tr(origin.upper()))
        fmt=track.get('format_label') or (f"M4A · {track['format']}" if track.get('container')=='M4A' else track.get('format'))
        rate=track.get('sample_rate');bits=track.get('bit_depth');bitrate=track.get('bit_rate')
        quality=[]
        if type(bits) in (int,float) and 0<bits<=64:quality.append(f'{bits:g} bits')
        if type(rate) in (int,float) and 1000<=rate<=768000:quality.append(f'{rate/1000:g} kHz')
        values={'album':track.get('album') or tr('Sin álbum'),'format':fmt or '—','duration':duration_label(track.get('duration')),
                'quality':' · '.join(quality) or '—','bitrate':f'{bitrate:g} kbps' if type(bitrate) in (int,float) and 0<bitrate<10**7 else '—',
                'genre':track.get('genre') or '—','year':str(track.get('year') or '—'),
                'size':byte_label(track.get('size')),'availability':'Original del ordenador' if track.get('path') else
                'Disponible por USB' if track.get('afc_path') and track.get('usb_exists') is not False else 'Sin acceso USB'}
        for key,value in values.items():
            if key in self.info_fields:self.info_fields[key].setText(value)
        if hasattr(self, 'preview_play_button'):
            playable = bool(track.get('path') or (track.get('afc_path') and track.get('usb_exists') is not False))
            self.preview_play_button.setEnabled(playable and self.preview_audio_worker is None)
        if self.preview_result.get('image') is not None and self.preview_key==self.preview_identity(track):
            self.request_preview(track);return
        image=QPixmap()
        if track.get('thumbnail'):image.loadFromData(track['thumbnail'])
        icon=self.library_model.icons.get(track.get('id'),self.default_music_icon)
        cover_source=image if not image.isNull() else (icon.pixmap(96,96) if icon is not self.default_music_icon else None)
        self.scene.set_artwork(cover_source,self.preview_identity(track))
        from .visuals import rounded_cover
        self.now_cover.setPixmap(rounded_cover(image if not image.isNull() else icon.pixmap(224,224),224))
        self.request_preview(track)

    def preview_identity(self,track):
        return ('local',track.get('id'),track.get('path'),track.get('custom_artwork_path')) if track.get('path') else ('phone',self.connection_token,track.get('id'),self.library_model.cover_key(track))

    def request_preview(self,track):
        from .lyrics import label
        self.preview_track=track
        key=self.preview_identity(track)
        if key!=self.preview_key:
            self.preview_key=key;self.preview_generation+=1;self.preview_result={}
            self.cover_metadata.setText(tr('Leyendo carátula original…'));self.view_cover.setEnabled(False);self.view_lyrics.setEnabled(False)
            self.preview_pending={**track,'_preview':self.preview_generation} if track.get('path') or self.background_enabled else None
            if self.thumbnail_worker is not None:self.thumbnail_worker.stop()
            self.schedule_artwork()
        self.lyrics_status.setText(('♫  ' if any(track.get(k) for k in ('lyrics_embedded','lyrics_registered','lyrics_online_available')) else '')+label(track))
        self.render_preview()

    def preview_ready(self,generation,result):
        if generation!=self.preview_generation:return
        self.preview_result=result
        self.preview_track.update({key:value for key,value in result.items() if key.startswith('lyrics_') and key!='lyrics_text'})
        identifier=self.preview_track.get('id')
        if not self.preview_track.get('path'):
            self.library_model.set_details(identifier,{key:value for key,value in self.preview_track.items() if key.startswith('lyrics_')})
        from .lyrics import label
        self.lyrics_status.setText(('♫  ' if any(self.preview_track.get(k) for k in ('lyrics_embedded','lyrics_registered','lyrics_online_available')) else '')+label(self.preview_track))
        self.render_preview()

    def render_preview(self):
        result=self.preview_result;image=result.get('image')
        if image is not None and not image.isNull():
            ratio=self.devicePixelRatioF();key=f'{image.cacheKey()}:{ratio}'
            if self.now_cover.property('previewImageKey')!=key or self.now_cover.pixmap().isNull():
                pixmap=QPixmap.fromImage(image).scaled(round(224*ratio),round(224*ratio),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
                pixmap.setDevicePixelRatio(ratio);self.now_cover.setPixmap(pixmap);self.now_cover.setProperty('previewImageKey',key)
            self.scene.set_artwork(image,self.preview_key)
            self.cover_metadata.setText(f"{result['cover_width']} × {result['cover_height']} px · {byte_label(result['cover_bytes'])} · {result['cover_format']}")
        elif result:
            self.cover_metadata.setText(tr('Sin carátula original accesible'))
            self.now_cover.setPixmap(self.default_music_icon.pixmap(96,96))
            self.now_cover.setProperty('previewImageKey',None)
            self.scene.set_artwork(None)
        self.view_cover.setEnabled(bool(result.get('cover')))
        self.view_lyrics.setEnabled(bool(result.get('lyrics_text')))

    def open_cover(self):
        image=preview_image(self.preview_result.get('cover'),original=True)
        if image is None:return
        dialog=QDialog(self);dialog.setWindowTitle(tr('Carátula original · 100%'));dialog.resize(760,700)
        layout=QVBoxLayout(dialog);metadata=QLabel(self.cover_metadata.text());layout.addWidget(metadata)
        scroll=QScrollArea();label=QLabel();pixmap=QPixmap.fromImage(image);pixmap.setDevicePixelRatio(self.devicePixelRatioF());label.setPixmap(pixmap);label.setFixedSize(pixmap.deviceIndependentSize().toSize());scroll.setWidget(label);layout.addWidget(scroll);dialog.exec()

    def open_lyrics(self):
        text=self.preview_result.get('lyrics_text')
        if not text:return
        dialog=QDialog(self);dialog.setWindowTitle(tr('Letra incluida en el archivo'));dialog.resize(580,640)
        layout=QVBoxLayout(dialog);notice=QLabel(tr('Conservar la letra dentro del archivo no garantiza que Música del iPhone la muestre.'));notice.setWordWrap(True);layout.addWidget(notice)
        editor=QPlainTextEdit();editor.setReadOnly(True);editor.setPlainText(text);layout.addWidget(editor);dialog.exec()

    def artwork_finished(self):
        worker = self.thumbnail_worker
        self.thumbnail_worker = None
        worker.deleteLater()
        pending,self.after_artwork = self.after_artwork,None
        self.update_buttons()
        if pending:
            if pending[0] == 'library':
                self.load_library(automatic=pending[1])
            elif pending[0] == 'app_files':
                self.start_app_action(*pending[1:])
            else:
                self.start_transfer(*pending[1:])
        else:
            self.schedule_artwork()

    def import_songs(self):
        rows = self.table.selectionModel().selectedRows()
        identifiers = [self.table.item(r.row(),0).data(Qt.ItemDataRole.UserRole) for r in rows] if rows else list(self.tracks)
        self.start_transfer('import',[dict(self.tracks[i]) for i in identifiers],self.backup_root)

    def marked_tracks(self):
        from .library_fields import local_tracks
        return [dict(track) for track in local_tracks(self.phone_tracks) if track['id'] in self.library_model.checked]

    def update_library_size_summary(self):
        if not hasattr(self,'library_size_summary'):
            return
        from .library_fields import local_tracks
        local=local_tracks(self.phone_tracks)
        library_sizes=[t['size'] for t in local if type(t.get('size')) is int and t['size']>=0]
        if not library_sizes:
            self.library_size_summary.setText('')
            self.library_size_summary.setVisible(False)
            return
        total_label=byte_label(sum(library_sizes))
        marked=self.marked_tracks()
        fmt=self.active_format_filter()
        active=self.exportable_tracks() if fmt else marked
        if active:
            selected_sizes=[t['size'] for t in active if type(t.get('size')) is int and t['size']>=0]
            if selected_sizes:
                self.library_size_summary.setText(tr(f'Selección: {byte_label(sum(selected_sizes))} · Biblioteca: {total_label}'))
                self.library_size_summary.setVisible(True)
                return
        elif marked and fmt:
            self.library_size_summary.setText(tr(f'Selección: {byte_label(0)} · Biblioteca: {total_label}'))
            self.library_size_summary.setVisible(True)
            return
        self.library_size_summary.setText(tr(f'Biblioteca: {total_label}'))
        self.library_size_summary.setVisible(True)

    def checks_changed(self):
        marked=self.marked_tracks()
        fmt=self.active_format_filter()
        if fmt:
            exportable=self.exportable_tracks()
            if len(exportable)!=len(marked):
                self.selection_count.setText(tr(f'{len(exportable)} seleccionadas ({fmt})') if exportable or marked else '')
            else:
                self.selection_count.setText(tr(f'{len(marked)} seleccionadas' if marked else ''))
        else:
            count=len(marked);self.selection_count.setText(tr(f'{count} seleccionadas' if count else ''))
        self.selection_count.setVisible(bool(self.selection_count.text()))
        self.update_library_size_summary()
        visible={track['id'] for track in self.library_model.tracks};checked=visible & self.library_model.checked
        self.select_visible.blockSignals(True)
        self.select_visible.setCheckState(Qt.CheckState.Checked if visible and checked==visible else Qt.CheckState.PartiallyChecked if checked else Qt.CheckState.Unchecked)
        self.select_visible.blockSignals(False)
        if self.current_view_mode > 0 and hasattr(self, 'collection_grid'):
            self.collection_grid.sync_checks(self.library_model.checked)
        self.update_buttons()

    def delete_songs(self):
        selected=self.marked_tracks()
        if not selected:return
        if len(selected)>MAX_SELECTION:
            QMessageBox.information(self,tr('Selección demasiado grande'),tr('Puedes procesar hasta 50.000 canciones por operación.'));return
        dialog=QMessageBox(self);dialog.setWindowTitle(tr('Eliminar del iPhone'))
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(tr(f"¿Eliminar {len(selected)} canciones de la biblioteca de Música del iPhone?"))
        dialog.setInformativeText(tr('Esta acción elimina las canciones del iPhone. Conserva los audios que quieras guardar en el ordenador. La copia del catálogo no permite recuperar por sí sola los audios.')+'\n\n'+'\n'.join(t['title'] for t in selected[:5]))
        dialog.setStandardButtons(QMessageBox.StandardButton.Cancel|QMessageBox.StandardButton.Yes)
        dialog.setDetailedText('\n'.join(f"{t['title']} — {t.get('artist','Sin artista')}" for t in selected[:100]))
        dialog.button(QMessageBox.StandardButton.Cancel).setText(tr('Cancelar'))
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel);dialog.button(QMessageBox.StandardButton.Yes).setText(tr('Eliminar canciones'))
        if dialog.exec()==QMessageBox.StandardButton.Yes:self.start_transfer('delete',selected,self.backup_root)

    def open_export_menu(self):
        selected=self.exportable_tracks()
        if not selected:
            return
        from PySide6.QtWidgets import QMenu
        menu=QMenu(self)
        to_pc=menu.addAction(str(tr('Exportar al ordenador…')))
        to_ios=menu.addAction(str(tr('Copiar a carpeta del iPhone…')))
        def _acrylic():
            from .native_glass import apply_windows_popup_acrylic
            apply_windows_popup_acrylic(menu,dark=getattr(self,'theme_dark',True),reduced=bool(hasattr(self,'reduce_transparency') and self.reduce_transparency.isChecked()))
        menu.aboutToShow.connect(_acrylic)
        chosen=menu.exec(self.export_phone.mapToGlobal(QPoint(0,self.export_phone.height()+4)))
        if chosen is to_pc:
            self.export_songs()
        elif chosen is to_ios:
            self.copy_songs_to_ios_folder()

    def export_songs(self):
        selected=self.exportable_tracks()
        if not selected:
            return
        fmt=self.active_format_filter()
        structure='artist_album' if hasattr(self,'export_structure') and self.export_structure.currentIndex()==1 else 'flat'
        incremental=bool(hasattr(self,'export_incremental') and self.export_incremental.isChecked())
        pl=self.active_playlist()
        extra={}
        if fmt:extra['expected_format']=fmt
        if structure!='flat':extra['folder_structure']=structure
        if incremental:extra['incremental']=True
        if pl is not None:
            extra['playlist_name']=pl['name']
            order={tid:idx for idx,tid in enumerate(pl['track_ids'])}
            selected=sorted(selected,key=lambda t:order.get(t['id'],len(order)))
        folder = QFileDialog.getExistingDirectory(self,tr('Guardar audio del iPhone en…'),self.library_path.text())
        if folder:
            items=[dict(t,embed_artwork=self.embed_artwork.isChecked(),**extra) for t in selected]
            self.start_transfer('export',items,Path(folder))

    def copy_songs_to_ios_folder(self):
        selected=self.exportable_tracks()
        if not selected:
            return
        if not self.app_list or self.app_list_token != self.connection_token:
            if self.connection_token:
                self.pending_ios_copy=True
                self.start_app_action('list_apps')
            else:
                QMessageBox.information(self,tr('Copiar a carpeta del iPhone'),tr('Conecta tu iPhone por USB para ver las apps compatibles con Archivos.'))
            return
        self._open_ios_copy_dialog(selected)

    def _continue_pending_ios_copy(self):
        selected=self.exportable_tracks()
        if not selected:
            return
        if not self.app_list:
            QMessageBox.information(
                self,
                tr('Copiar a carpeta del iPhone'),
                tr('No se encontraron apps con intercambio de archivos habilitado en este iPhone. Instala una app compatible (como VLC o Documents) para copiar canciones en una carpeta visible desde Archivos.'),
            )
            return
        self._open_ios_copy_dialog(selected)

    def _open_ios_copy_dialog(self, selected):
        from PySide6.QtWidgets import QFormLayout, QHBoxLayout
        from .i18n import QComboBox as I18nCombo, QLineEdit as I18nLine, QCheckBox as I18nCheck, QPushButton as I18nButton, QLabel as I18nLabel
        from .app_files import normalize_relative
        dialog=QDialog(self)
        dialog.setWindowTitle(str(tr('Copiar a carpeta del iPhone')))
        dialog.setMinimumWidth(460)
        root=QVBoxLayout(dialog);root.setContentsMargins(20,18,20,18);root.setSpacing(14)
        intro=I18nLabel(tr('Las canciones se copiarán en Documentos de la app elegida y aparecerán en la app Archivos del iPhone.'))
        intro.setObjectName('muted');intro.setWordWrap(True);root.addWidget(intro)
        form=QFormLayout();form.setSpacing(10)
        app_combo=I18nCombo()
        preselect=0
        for idx,app in enumerate(self.app_list):
            label=f"{app['name']} ({app['bundle_id']})" if app['name']!=app['bundle_id'] else app['bundle_id']
            app_combo.addItem(label,app['bundle_id'])
            if app['bundle_id']==self.app_current_bundle:
                preselect=idx
        app_combo.setCurrentIndex(preselect)
        form.addRow(I18nLabel(tr('Aplicación en el iPhone')),app_combo)
        subfolder_input=I18nLine()
        subfolder_input.setPlaceholderText(tr('Ej.: Música (vacío = raíz de Documentos)'))
        form.addRow(I18nLabel(tr('Subcarpeta (opcional)')),subfolder_input)
        structure_combo=I18nCombo()
        structure_combo.addItem(str(tr('Todo en la misma carpeta')),'flat')
        structure_combo.addItem(str(tr('Artista / Álbum / 01 - Canción')),'artist_album')
        if hasattr(self,'export_structure') and self.export_structure.currentIndex()==1:
            structure_combo.setCurrentIndex(1)
        form.addRow(I18nLabel(tr('Organización')),structure_combo)
        conflict_combo=I18nCombo()
        conflict_combo.addItem(str(tr('Omitir')),'skip')
        conflict_combo.addItem(str(tr('Renombrar')),'rename')
        conflict_combo.addItem(str(tr('Reemplazar')),'replace')
        form.addRow(I18nLabel(tr('Si ya existe')),conflict_combo)
        embed_check=I18nCheck(tr('Incrustar carátula en cada archivo'))
        embed_check.setChecked(self.embed_artwork.isChecked())
        form.addRow('',embed_check)
        root.addLayout(form)
        sizes=[t['size'] for t in selected if type(t.get('size')) is int and t['size']>=0]
        size_note=f" · {byte_label(sum(sizes))}" if sizes else ''
        space_note=I18nLabel(str(tr(f'{len(selected)} canciones'))+size_note+' — '+str(tr('Las copias ocuparán espacio adicional en el iPhone mientras estén en ambos sitios.')))
        space_note.setObjectName('muted');space_note.setWordWrap(True);root.addWidget(space_note)
        buttons=QHBoxLayout();buttons.addStretch()
        cancel_btn=I18nButton(tr('Cancelar'));cancel_btn.clicked.connect(dialog.reject);buttons.addWidget(cancel_btn)
        copy_btn=I18nButton(tr('Copiar al iPhone'));copy_btn.setObjectName('primary');copy_btn.setDefault(True)
        chosen_dest={}
        def accept_dialog():
            raw_sub=subfolder_input.text().strip()
            try:
                clean_sub=normalize_relative(raw_sub) if raw_sub else ''
            except AppFilesError as error:
                QMessageBox.warning(dialog,tr('Subcarpeta no válida'),tr(str(error)))
                return
            chosen_dest.update(
                bundle_id=app_combo.currentData(),
                subfolder=clean_sub,
                structure=structure_combo.currentData(),
                conflict_policy=conflict_combo.currentData(),
                embed_artwork=embed_check.isChecked(),
            )
            dialog.accept()
        copy_btn.clicked.connect(accept_dialog);buttons.addWidget(copy_btn)
        root.addLayout(buttons)
        if dialog.exec()==QDialog.DialogCode.Accepted and chosen_dest.get('bundle_id'):
            fmt=self.active_format_filter()
            pl=self.active_playlist()
            ordered=selected
            if pl is not None:
                order={tid:idx for idx,tid in enumerate(pl['track_ids'])}
                ordered=sorted(selected,key=lambda t:order.get(t['id'],len(order)))
            extra={'expected_format':fmt} if fmt else {}
            items=[dict(t,embed_artwork=chosen_dest['embed_artwork'],**extra) for t in ordered]
            destination={
                'bundle_id':chosen_dest['bundle_id'],
                'subfolder':chosen_dest['subfolder'],
                'structure':chosen_dest['structure'],
                'conflict_policy':chosen_dest['conflict_policy'],
            }
            self.start_transfer('export_app',items,destination)

    def start_transfer(self, mode, selected, destination):
        if self.transfer_worker is not None or self.worker is not None or self.library_worker is not None or self.device_worker is not None or self.app_worker is not None:
            return
        if mode == 'import' and not selected:return
        if mode=='import':selected=[dict(t,metadata_policy='filename' if self.metadata_choice.currentIndex()==1 else 'keep',send_artwork=self.import_artwork.isChecked(),send_lyrics=self.import_lyrics.isChecked(),required_device_token=self.device_details.get('_device_token')) for t in selected]
        if self.thumbnail_worker is not None:
            self.after_artwork = ('transfer',mode,selected,destination)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True);self.cancel_transfer_button.setVisible(mode in ('import','export','export_app','delete','diagnose'))
            self.thumbnail_worker.stop()
            self.update_buttons()
            return
        if self.app_codec_worker is not None:
            self.after_app_codec = ('transfer',mode,selected,destination)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True);self.cancel_transfer_button.setVisible(mode in ('import','export','export_app','delete','diagnose'))
            self.app_codec_worker.stop()
            self.update_buttons()
            return
        if self.app_thumb_worker is not None:
            self.after_app_thumb = ('transfer',mode,selected,destination)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True);self.cancel_transfer_button.setVisible(mode in ('import','export','export_app','delete','diagnose'))
            self.app_thumb_worker.stop()
            self.update_buttons()
            return
        try:
            self.backup_root.parent.mkdir(parents=True,exist_ok=True)
        except OSError:
            self.cancel_transfer_button.hide()
            self.show_library_error('No se pudo preparar la carpeta local de datos de TUPAQ.\nDiagnóstico: transfer:local-folder')
            return
        self.transfer_outcome = None
        self.transfer_diagnostic = ''
        self.activity_message=''
        self.table.setSortingEnabled(False)
        self.transfer_phase=0;self.paint_transfer_stages()
        self.progress_track_id = None
        self.transfer_worker = TransferWorker(mode,selected,destination,self.backup_root.parent/'transfer.lock',self)
        self.transfer_worker.progress.connect(self.transfer_progress)
        self.transfer_worker.result.connect(self.transfer_result)
        self.transfer_worker.problem.connect(self.transfer_problem)
        self.transfer_worker.finished.connect(self.transfer_finished)
        self.progress.setRange(0,100)
        self.progress.setValue(0)
        self.progress.show();self.import_progress.show()
        self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True)
        self.cancel_transfer_button.setVisible(mode in ('import','export','export_app','delete','diagnose'))
        self.pause_transfer_button.setText(tr('Pausar'));self.pause_transfer_button.setEnabled(True)
        self.pause_transfer_button.setVisible(mode in ('export','export_app','diagnose') or mode=='import' and (len(selected)>49 or sum(t.get('size',0) for t in selected)>2*1024**3) or mode=='delete' and len(selected)>100)
        self.status.setText(tr('Preparando transferencia…'))
        self.update_buttons()
        self.transfer_worker.start()

    def cancel_transfer(self):
        if self.app_worker is not None:
            if self.app_worker.action not in ('upload','export','stage_music','delete'):return
            self.app_worker.cancel()
            self.cancel_transfer_button.setEnabled(False)
            self.cancel_transfer_button.setText(tr('Cancelando…'))
            self.status.setText(tr('Cancelando la operación…'))
            self.app_status.setText(tr('Cancelando la operación…'))
            return
        worker=self.transfer_worker
        if worker is None:
            if self.after_app_codec and self.after_app_codec[0]=='app_files' and self.after_app_codec[1] in ('upload','export','stage_music','delete'):
                self.after_app_codec=None;self.cancel_transfer_button.hide();self.status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.app_status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.update_buttons()
                return
            if self.after_app_codec and self.after_app_codec[0]=='transfer' and self.after_app_codec[1] in ('import','export','export_app','delete','diagnose'):
                self.after_app_codec=None;self.cancel_transfer_button.hide();self.status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.update_buttons()
                return
            if self.after_app_thumb and self.after_app_thumb[0]=='app_files' and self.after_app_thumb[1] in ('upload','export','stage_music','delete'):
                self.after_app_thumb=None;self.cancel_transfer_button.hide();self.status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.app_status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.update_buttons()
                return
            if self.after_app_thumb and self.after_app_thumb[0]=='transfer' and self.after_app_thumb[1] in ('import','export','export_app','delete','diagnose'):
                self.after_app_thumb=None;self.cancel_transfer_button.hide();self.status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.update_buttons()
                return
            if self.after_artwork and self.after_artwork[0]=='app_files' and self.after_artwork[1] in ('upload','export','stage_music','delete'):
                self.after_artwork=None;self.cancel_transfer_button.hide();self.status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.app_status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.update_buttons()
                return
            if self.after_artwork and self.after_artwork[0]=='transfer' and self.after_artwork[1] in ('import','export','export_app','delete','diagnose'):
                self.after_artwork=None;self.cancel_transfer_button.hide();self.status.setText(tr('Operación cancelada antes de iniciar el envío.'));self.update_buttons()
            return
        if worker.mode not in ('import','export','export_app','delete','diagnose'):return
        immediate=worker.cancel()
        self.cancel_transfer_button.setEnabled(False);self.pause_transfer_button.setEnabled(False)
        self.cancel_transfer_button.setText(tr('Cancelando…' if immediate else 'Finalizando…'))
        self.status.setText(tr('Cancelando la operación…' if immediate else 'El envío de cambios ya comenzó. Se finalizará este lote para no dejar canciones incompletas.'))

    def transfer_progress(self, value, total, label, identifier=''):
        if total>0:
            self.progress.setRange(0,max(1,total));self.progress.setValue(value)
            self.import_progress.setRange(0,max(1,total));self.import_progress.setValue(value)
        control=self.transfer_worker.control if self.transfer_worker is not None else None
        if not (control and control.event.is_set()):self.status.setText(tr(label));self.transfer_stage.setText(tr(label))
        phase_label=label.partition(' · ')[2] if label.startswith('Lote ') else label
        if phase_label.startswith(('Importando:','Exportando:','Leyendo del iPhone:','Copiando a carpeta del iPhone:','Enviando metadatos')):self.transfer_phase=1
        elif phase_label.startswith(('Comprobando las canciones','Esperando la actualización','Importación comprobada','Exportada:','Omitida por formato distinto:','Omitida (ya exportada):')):self.transfer_phase=2
        elif phase_label.startswith(('Leyendo el estado','Preparando el envío','Comprobando operaciones','Buscando canciones')):self.transfer_phase=0
        self.paint_transfer_stages()
        if identifier and identifier != self.progress_track_id and identifier in self.tracks:
            if self.progress_track_id in self.queue_status:self.queue_status[self.progress_track_id].setText(tr('Enviada'))
            self.progress_track_id = identifier
            if identifier in self.queue_status:self.queue_status[identifier].setText(tr('Enviando…'))
            track = self.tracks[identifier]
            self.show_track_details(track,'Importando')

    def transfer_problem(self, message):
        self.transfer_diagnostic=message
        self.show_library_error(message)
        self.status.setText(tr('Comprobación detenida. Consulta el diagnóstico.' if self.transfer_worker is not None and self.transfer_worker.mode=='diagnose' else 'Transferencia detenida. Consulta el diagnóstico antes de repetirla.'))
        self.activity_message=self.status.text()

    def transfer_result(self, result):
        self.transfer_outcome = result
        if not any(result.get(k) for k in ('cancelled','bulk_stopped','metadata_unverified','files_failed')) and any(k in result for k in ('imported','exported','copied_to_app','deleted','diagnosed')):self.transfer_phase=3;self.paint_transfer_stages()
        if result.get('bulk') and (result.get('cancelled') or result.get('bulk_stopped')):
            self.status.setText(tr(f"Operación detenida: {result['processed']} de {result['requested']} canciones comprobadas."))
            if result.get('diagnostic'):
                self.transfer_diagnostic=f"TUPAQ {VERSION}\nDiagnóstico: {result['diagnostic']}\nLotes comprobados: {result['batches_completed']}"
                self.last_diagnostic=self.transfer_diagnostic;self.copy_diagnostic.setEnabled(True)
        elif result.get('cancelled'):
            if 'copied_to_app' in result:
                self.status.setText(tr(f"Copia cancelada. Se conservaron {result.get('copied_to_app',0)} archivos completos en el iPhone."))
            elif 'exported' in result:
                self.status.setText(tr(f"Exportación cancelada. Se conservaron {result.get('exported',0)} archivos completos."))
            else:
                self.status.setText(tr('Operación cancelada antes de enviar cambios a Música.'))
        elif 'diagnosed' in result:
            self.diagnostic_result=result
            self.transfer_diagnostic=format_diagnostics(result);self.last_diagnostic=self.transfer_diagnostic;self.copy_diagnostic.setEnabled(True)
            self.status.setText(tr(f"{result['diagnosed']} audios leídos · {result.get('files_failed',0)} no disponibles"))
            self.update_diagnostics()
        elif 'deleted' in result:
            self.status.setText(tr(f"{result['deleted']} canciones eliminadas de la biblioteca."))
            self.library_model.checked.difference_update(result.get('item_ids',[]))
        elif 'copied_to_app' in result:
            skipped_format = result.get('skipped_format',0)
            skipped_existing = result.get('skipped_existing',0)
            if skipped_format:
                self.status.setText(tr(f"{result['copied_to_app']} canciones copiadas en la carpeta del iPhone. {skipped_format} omitidas por formato distinto."))
            else:
                self.status.setText(tr(f"{result['copied_to_app']} canciones copiadas y verificadas en la carpeta del iPhone."))
            if skipped_existing:self.status.setText(self.status.text()+' '+tr(f"{skipped_existing} omitidos (ya existían)."))
            if result.get('covers_embedded'):self.status.setText(self.status.text()+' '+tr(f"{result['covers_embedded']} carátulas incrustadas en las copias."))
            if result.get('bundle_id') and result.get('bundle_id') == self.app_current_bundle:
                self.app_pending_refresh = True
        elif 'exported' in result:
            skipped_format = result.get('skipped_format',0)
            skipped_existing = result.get('skipped_existing',0)
            if skipped_format:
                self.status.setText(tr(f"{result['exported']} archivos exportados y comprobados. {skipped_format} omitidos por formato distinto."))
            else:
                self.status.setText(tr(f"{result['exported']} archivos exportados y comprobados."))
            if skipped_existing:self.status.setText(self.status.text()+' '+tr(f"{skipped_existing} omitidos (ya existían)."))
            if result.get('covers_embedded'):self.status.setText(self.status.text()+' '+tr(f"{result['covers_embedded']} carátulas incrustadas en las copias."))
            if result.get('playlist_file'):self.status.setText(self.status.text()+' '+tr('Playlist .m3u8 guardada.'))
        elif 'reconciled' in result and 'imported' not in result:
            self.status.setText(tr(f"{result.get('verified',0)} audios comprobados · {result.get('metadata_unverified',0)} con metadatos por revisar · {result.get('retired',0)} retirados por el iPhone · {result.get('removed',0)} eliminaciones comprobadas"))
        elif 'updated' in result:
            self.status.setText(tr(f"{result['updated']} canciones actualizadas · {result['covers']} portadas comprobadas."))
        else:
            count = result.get('imported',result.get('verified',0))
            skipped = result.get('already_imported',0)
            self.status.setText(tr(f'{count} canciones importadas y comprobadas. Ya importadas: {skipped}. Copia del catálogo en Ver respaldo.'))
            if result.get('lyrics_registered'):self.status.setText(self.status.text()+' '+tr(f"Letras de texto registradas: {result['lyrics_registered']}."))

        if result.get('cancel_deferred'):self.status.setText(tr('El lote ya enviado se completó y verificó. La solicitud de cancelación llegó después de iniciar los cambios en Música.'))
        if result.get('metadata_unverified') and 'imported' in result:
            self.status.setText(tr(f"Audios comprobados. {result['metadata_unverified']} canciones conservan metadatos pendientes de revisión."))
        if result.get('metadata_unverified'):
            self.transfer_diagnostic=f'TUPAQ {VERSION}\nDiagnóstico: metadata:unverified\nDatos del protocolo: '+json.dumps(result.get('metadata_diagnostics',[]),sort_keys=True)
            self.last_diagnostic=self.transfer_diagnostic;self.copy_diagnostic.setEnabled(True)
        self.transfer_stage.setText(self.status.text())
        self.activity_message=self.status.text()

    def transfer_finished(self):
        worker = self.transfer_worker
        self.transfer_worker = None
        try:
            from .history import record
            if isinstance(worker.mode,str) and isinstance(worker.selected,(list,tuple)):record(self.backup_root.parent,worker.mode,len(worker.selected),self.transfer_outcome or ({'exported':len(worker.control.files)} if worker.mode=='export' else {'copied_to_app':len(worker.control.files)} if worker.mode=='export_app' else {}),self.transfer_diagnostic)
        except OSError:pass # History never changes a verified native operation's result.
        worker.deleteLater()
        self.progress.hide();self.cancel_transfer_button.hide();self.pause_transfer_button.hide();self.import_progress.hide()
        if self.transfer_outcome:
            completed = set(self.transfer_outcome.get('source_ids',[]))
            for row in range(self.table.rowCount()-1,-1,-1):
                identifier = self.table.item(row,0).data(Qt.ItemDataRole.UserRole)
                if identifier in completed:
                    self.tracks.pop(identifier,None);self.queue_status.pop(identifier,None)
                    self.table.removeRow(row)
        self.table.setSortingEnabled(True)
        if self.transfer_outcome and self.transfer_outcome.get('deleted'):
            removed=set(self.transfer_outcome.get('item_ids',[]));self.phone_tracks=[t for t in self.phone_tracks if t['id'] not in removed]
            self.library_model.checked.difference_update(removed);self.filter_library()
        elif self.transfer_outcome and self.transfer_outcome.get('format_updates'):
            updates=self.transfer_outcome['format_updates']
            for track in self.phone_tracks:
                if track['id'] in updates:
                    track.update(updates[track['id']])
            self.filter_library()
        self.update_buttons()
        if self.refresh_after_transfer.isChecked() and self.transfer_outcome and any(key in self.transfer_outcome for key in ('imported','verified','updated','deleted')):
            self.load_library()
        elif self.app_pending_refresh and self.app_current_bundle:
            self.app_pending_refresh = False
            self.load_app_folder(self.app_current_path)

    def choose_files(self):
        audio_filter = (
            'Audio (*.mp3 *.wav *.m4a *.alac *.aif *.aiff *.flac *.ogg *.oga *.opus *.wma *.mka *.webm);;Todos los archivos (*)'
            if hasattr(self, 'convert_audio') and self.convert_audio.isChecked()
            else 'Audio (*.mp3 *.wav *.m4a *.alac *.aif *.aiff);;Todos los archivos (*)'
        )
        paths, _ = QFileDialog.getOpenFileNames(self, tr('Elegir canciones'), self.library_path.text(), tr(audio_filter))
        self.add_paths(paths)

    def check_device(self, automatic=False):
        if self.device_worker is not None or self.transfer_worker is not None or self.library_worker is not None or self.app_worker is not None or self.after_artwork is not None or self.after_app_codec is not None or self.after_app_thumb is not None:
            return
        if self.app_codec_worker is not None:
            if not automatic:
                self.after_app_codec = ('device',)
                self.app_codec_worker.stop()
                self.update_buttons()
            return
        if self.app_thumb_worker is not None:
            if not automatic:
                self.after_app_thumb = ('device',)
                self.app_thumb_worker.stop()
                self.update_buttons()
            return
        self.device_button.setEnabled(False)
        if not automatic:
            self.device_status.setText(tr('Consultando el servicio local de Apple…'))
        probe=automatic and self.refresh_after_transfer.isChecked() and time.monotonic()-self.last_stamp_probe>=30
        if probe:self.last_stamp_probe=time.monotonic()
        self.device_worker = DeviceReader(self,stamp=self.device_details.get('_catalogue_stamp') if probe else None,token=self.connection_token)
        self.device_worker.result.connect(self.devices_found)
        self.device_worker.problem.connect(self.device_problem)
        self.device_worker.finished.connect(self.device_finished)
        self.update_buttons()
        self.device_worker.start()

    def device_finished(self):
        worker = self.device_worker
        self.device_worker = None
        if worker is not None:
            worker.deleteLater()
        self.device_button.setEnabled(True)
        self.update_buttons()
        self.schedule_artwork()

    def current_library_result(self):
        worker=self.sender()
        return worker is not None and worker is self.library_worker and worker.connection_generation==self.connection_generation

    def accept_library_result(self,tracks,diagnostic):
        if self.current_library_result():self.show_library(tracks,diagnostic)

    def accept_library_problem(self,message):
        if self.current_library_result():self.library_problem(message)

    def accept_library_name(self,name):
        if self.current_library_result():self.device_name.setText(name);self.update_diagnostics()

    def accept_library_info(self,info):
        if self.current_library_result():
            self.device_details=info
            self.playlists=list(info.get('_playlists') or [])
            self.refresh_playlist_filter()
            self.update_diagnostics()

    def load_library(self, automatic=False):
        if self.library_worker is not None or self.transfer_worker is not None or self.app_worker is not None:
            return
        if self.thumbnail_worker is not None:
            self.after_artwork = ('library',automatic)
            self.thumbnail_worker.stop()
            self.update_buttons()
            return
        if self.app_codec_worker is not None:
            self.after_app_codec = ('library',automatic)
            self.app_codec_worker.stop()
            self.update_buttons()
            return
        if self.app_thumb_worker is not None:
            self.after_app_thumb = ('library',automatic)
            self.app_thumb_worker.stop()
            self.update_buttons()
            return
        self.library_epoch += 1
        self.artwork_attempted.clear()
        self.library_ready = False
        if not self.phone_tracks:self.library_heading.setText(tr('En el iPhone · leyendo…'))
        self.library_button.setEnabled(False)
        self.copy_diagnostic.setEnabled(False)
        # Preserve the active page while refreshing: imported music never blanks the UI.
        self.device_status.show()
        self.device_status.setText(tr('Actualizando biblioteca… Puedes seguir viendo tus canciones.' if self.phone_tracks else 'Leyendo la biblioteca del iPhone…'))
        self.library_worker = LibraryReader(self)
        self.library_worker.connection_generation=self.connection_generation
        self.library_worker.result.connect(self.accept_library_result)
        self.library_worker.problem.connect(self.accept_library_problem)
        self.library_worker.name.connect(self.accept_library_name)
        self.library_worker.info.connect(self.accept_library_info)
        self.library_worker.finished.connect(self.library_finished)
        self.update_buttons()
        self.library_empty.refresh()
        self.library_worker.start()

    def show_library(self, tracks, diagnostic=''):
        previous={track['id']:track for track in self.phone_tracks}
        for track in tracks:
            old=previous.get(track['id'])
            if old and self.library_model.cover_key(old)==self.library_model.cover_key(track):
                if not track.get('duration') and old.get('duration',0)>0:track['duration']=old['duration']
        self.phone_tracks = tracks
        from .library_fields import local_tracks
        self.library_model.checked.intersection_update(t['id'] for t in local_tracks(tracks))
        self.filter_library()
        self.refresh_queue_duplicates()
        self.device_status.setVisible(not bool(tracks))
        self.last_diagnostic = self.transfer_diagnostic or diagnostic or format_diagnostics({'tracks_returned': len(tracks)})
        self.copy_diagnostic.setEnabled(True)
        self.library_ready = True
        self.retry_library_at = 0
        self.set_connection_status(True,'Conectado por USB')
        self.update_library_summary()
        if not tracks:self.device_status.setText(tr('No se encontraron canciones. Esto no confirma que Música esté vacía. Copia el diagnóstico.'))
        self.update_buttons()
        self.schedule_artwork()

    def library_problem(self, message):
        self.device_status.show()
        self.library_ready = False
        self.retry_library_at = time.monotonic()+20
        self.show_library_error(message)
        if self.phone_tracks:self.device_status.setText(tr('No se pudo actualizar. Se mantiene la vista anterior.\n'+message))

    def show_library_error(self, message):
        self.last_diagnostic = message
        self.device_status.setText(tr(message))
        self.copy_diagnostic.setEnabled(True)

    def library_finished(self):
        worker = self.library_worker
        self.library_worker = None
        if worker is not None:
            worker.deleteLater()
        self.library_button.setEnabled(True)
        self.update_buttons()
        self.library_empty.refresh()
        self.schedule_artwork()

    def add_paths(self, paths):
        if len(paths)+len(self.tracks)>MAX_SELECTION:
            QMessageBox.information(self,tr('Selección demasiado grande'),tr('Puedes procesar hasta 50.000 canciones por operación.'));return
        if self.worker is not None or self.transfer_worker is not None or not paths:
            return
        self.errors.clear()
        self.preparation_count_before=len(self.tracks)
        self.auto_target_token=self.connection_token if self.auto_import.isChecked() and self.library_ready else None
        self.navigate(2)
        self.errors.hide()
        self.duplicates = 0
        self.progress.setRange(0, len(paths))
        self.progress.setValue(0)
        self.progress.show()
        self.status.setText(tr('Revisando canciones…'))
        convert = bool(hasattr(self, 'convert_audio') and self.convert_audio.isChecked())
        codec = 'aac' if hasattr(self, 'convert_codec') and self.convert_codec.currentIndex() == 1 else 'alac'
        ffmpeg = self.ffmpeg_path.text().strip() if hasattr(self, 'ffmpeg_path') else ''
        if convert and self.converted_temp_dir is None:
            self.converted_temp_dir = Path(tempfile.mkdtemp(prefix='tupaq-converted-'))
        self.worker = Reader(
            [Path(path) for path in paths],
            self,
            MAX_SELECTION-len(self.tracks),
            convert_audio=convert,
            convert_codec=codec,
            ffmpeg_path=ffmpeg,
            temp_dir=self.converted_temp_dir,
        )
        self.worker.track.connect(self.accept_reader_track)
        self.worker.problem.connect(self.show_problem)
        self.worker.progress.connect(self.preparation_progress)
        self.worker.finished.connect(self.read_finished)
        self.update_buttons()
        self.worker.start()

    def preparation_progress(self,value,total):
        self.progress.setRange(0,max(1,total));self.progress.setValue(value);self.status.setText(tr(f'Preparando {value} de {total} canciones…'))

    def accept_reader_track(self,track):
        worker=self.sender()
        try:self.accept_track(track)
        finally:worker.credits.release()

    def refresh_queue_duplicates(self):
        if not self.tracks:
            if hasattr(self, 'remove_duplicates'):
                self.remove_duplicates.hide()
            return
        from .library_fields import local_tracks
        from .duplicates import matches_phone_library
        local = local_tracks(self.phone_tracks)
        dups = 0
        for tid, track in self.tracks.items():
            matched = bool(local) and matches_phone_library(track, local)
            track['in_phone'] = matched
            if matched:
                dups += 1
            item = self.queue_status.get(tid)
            if item is not None:
                current_src = getattr(item.text(), 'source', item.text())
                if current_src not in ('Enviando…', 'Enviada'):
                    item.setText(tr('Ya en el iPhone' if matched else 'Convertida' if track.get('converted_from') else 'Preparada'))
        if hasattr(self, 'remove_duplicates'):
            self.remove_duplicates.setVisible(dups > 0)

    def remove_duplicate_tracks(self):
        self.activity_message = ''
        removed = 0
        for row in range(self.table.rowCount() - 1, -1, -1):
            identifier = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            track = self.tracks.get(identifier)
            if track and track.get('in_phone'):
                self.tracks.pop(identifier, None)
                self.queue_status.pop(identifier, None)
                self.table.removeRow(row)
                removed += 1
        if removed:
            self.status.setText(tr(f'{removed} canciones repetidas quitadas de la cola.'))
        self.update_buttons()

    def edit_selected_metadata(self):
        rows = self.table.selectionModel().selectedRows()
        if len(rows) != 1:
            return
        row = rows[0].row()
        identifier = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        track = self.tracks.get(identifier)
        if track is None:
            return
        from .metadata_editor import MetadataEditorDialog
        dialog = MetadataEditorDialog(track, self.default_music_icon, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        overrides, custom_cover = dialog.result_values()
        track['metadata_overrides'] = overrides
        if custom_cover:
            track['custom_artwork_path'] = custom_cover
            try:
                track['thumbnail'] = thumbnail(Path(custom_cover).read_bytes(), 64)
            except (OSError, ValueError):
                pass
        else:
            track.pop('custom_artwork_path', None)
            try:
                track['thumbnail'] = thumbnail(read_artwork(track['path']), 64)
            except (OSError, ValueError):
                track['thumbnail'] = None
        for key in ('title', 'artist', 'album', 'genre', 'year'):
            if key in overrides:
                val = overrides[key]
                if key == 'title' and not val:
                    continue
                track[key] = val
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        try:
            self.table.item(row, 0).setText(track['title'])
            self.table.item(row, 1).setText(track['artist'] or tr('Sin artista'))
            self.table.item(row, 2).setText(track['album'] or tr('Sin álbum'))
            pic = QPixmap()
            if track.get('thumbnail') and pic.loadFromData(track['thumbnail']):
                from .visuals import table_cover
                self.table.item(row, 0).setIcon(table_cover(pic, 28))
            else:
                self.table.item(row, 0).setIcon(self.default_music_icon)
        finally:
            self.table.setSortingEnabled(sorting)
        self.refresh_queue_duplicates()
        self.show_track_details(track, 'Para importar')
        self.status.setText(tr('Metadatos actualizados en la cola. El archivo original no se ha modificado.'))
        self.update_buttons()

    def accept_track(self, track):
        if track['id'] in self.tracks:
            self.duplicates += 1
            return
        self.tracks[track['id']] = track
        from .library_fields import local_tracks
        from .duplicates import matches_phone_library
        local = local_tracks(self.phone_tracks)
        in_phone = bool(local) and matches_phone_library(track, local)
        track['in_phone'] = in_phone
        status_label = tr('Ya en el iPhone' if in_phone else 'Convertida' if track.get('converted_from') else 'Preparada')
        picture=QPixmap()
        if track.get('thumbnail'):picture.loadFromData(track['thumbnail'])
        if not self.table.rowCount() or self.worker is None:self.show_track_details(track,'Para importar')
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        row = self.table.rowCount()
        self.table.insertRow(row)
        values = [track['title'], track['artist'] or tr('Sin artista'), track['album'] or tr('Sin álbum'),
                  (f"M4A · {track['format']}" if track.get('container') == 'M4A' else track['format']), duration_label(track.get('duration')), byte_label(track['size']),status_label]
        for column, value in enumerate(values):
            item = SortableItem(value)
            if column == 3:item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            elif column == 4:
                item.setData(SORT_ROLE,track['duration'])
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            elif column == 5:
                item.setData(SORT_ROLE,track['size'])
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            if column == 0:
                item.setData(Qt.ItemDataRole.UserRole, track['id'])
                from .lyrics import state,label
                from .models import LYRICS_ROLE
                item.setData(LYRICS_ROLE,state(track))
                origin_tip = f"{track['converted_from']} → {track['filename']}" if track.get('converted_from') else track['filename']
                item.setToolTip(origin_tip+'\n'+label(track))
                if not picture.isNull():
                    from .visuals import table_cover
                    item.setIcon(table_cover(picture,28))
                else:
                    item.setIcon(self.default_music_icon)
            self.table.setItem(row, column, item)
            if column==6:self.queue_status[track['id']]=item
        self.table.setRowHeight(row,max(44,QFontMetrics(self.table.font()).height()+16))
        self.table.setSortingEnabled(sorting and self.worker is None)
        if in_phone and hasattr(self, 'remove_duplicates'):
            self.remove_duplicates.show()

    def show_problem(self, message):
        self.errors.addItem(tr(message))
        self.errors.show()

    def read_finished(self):
        self.table.setSortingEnabled(True)
        worker = self.worker
        self.worker = None
        if worker is not None:
            worker.deleteLater()
        self.progress.hide()
        failed=getattr(worker,'problem_count',self.errors.count()) if worker is not None else self.errors.count()
        self.status.setText(tr(f'{len(self.tracks)} para importar · Duplicadas omitidas: {self.duplicates}'
                            f' · No añadidas: {failed}'))
        self.transfer_stage.setText(tr(f'{len(self.tracks)} canciones preparadas. Pulsa Importar para continuar.') if self.tracks else tr('Selecciona canciones para preparar la importación.'))
        self.update_buttons()
        if self.auto_import.isChecked() and self.auto_target_token is not None and self.auto_target_token==self.connection_token and self.library_ready and len(self.tracks)>self.preparation_count_before:
            target=self.auto_target_token;self.auto_target_token=None;QTimer.singleShot(0,lambda:self.auto_import_prepared(target))

    def remove_selection(self):
        self.activity_message=''
        for row in sorted({index.row() for index in self.table.selectionModel().selectedRows()}, reverse=True):
            identifier=self.table.item(row,0).data(Qt.ItemDataRole.UserRole);self.tracks.pop(identifier);self.queue_status.pop(identifier,None)
            self.table.removeRow(row)
        self.status.setText(tr(f'{len(self.tracks)} para importar. Los archivos originales se conservan.'))
        self.update_buttons()

    def clear_tracks(self):
        self.activity_message=''
        self.clear_inspector();self.transfer_phase=0;self.paint_transfer_stages()
        self.table.setRowCount(0)
        self.tracks.clear();self.queue_status.clear()
        self.errors.clear()
        self.errors.hide()
        self.status.setText(tr('Lista vaciada. Los archivos originales se conservan.'))
        self.update_buttons()

    def export_list(self, path):
        with Path(path).open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow([str(tr(label)) for label in ['Archivo', 'Título', 'Artista', 'Álbum', 'Formato', 'Duración (segundos)', 'Tamaño (bytes)', 'SHA-256']])
            for track in self.tracks.values():
                writer.writerow([csv_value(track[key]) for key in
                    ['filename', 'title', 'artist', 'album', 'format', 'duration', 'size', 'id']])

    def choose_export(self):
        path, _ = QFileDialog.getSaveFileName(self, tr('Guardar lista'), 'tupaq-canciones.csv', tr('CSV (*.csv)'))
        if path:
            try:
                self.export_list(path)
                self.status.setText(tr('Lista guardada.'))
            except OSError:
                QMessageBox.warning(self, tr('No se pudo guardar'), tr('Elige una carpeta donde tengas permiso para escribir.'))

    def reset_app_files(self):
        self.app_codec_epoch += 1
        self.app_thumb_epoch += 1
        self.after_app_codec = None
        self.after_app_thumb = None
        if self.app_codec_worker is not None:
            self.app_codec_worker.stop()
        if self.app_thumb_worker is not None:
            self.app_thumb_worker.stop()
        self.app_list = []
        self.app_list_token = None
        self.app_entries = []
        self.app_checked.clear()
        self.app_current_bundle = None
        self.app_current_path = ''
        self.app_pending_refresh = False
        self.pending_ios_copy = False
        self.pending_staged_paths = None
        if not hasattr(self,'app_selector'):return
        self.app_selector.blockSignals(True)
        self.app_selector.clear()
        self.app_selector.blockSignals(False)
        if hasattr(self, 'app_search'):
            self.app_search.blockSignals(True)
            self.app_search.clear()
            self.app_search.blockSignals(False)
        if hasattr(self, 'app_format_filter'):
            self.app_format_filter.blockSignals(True)
            self.app_format_filter.clear()
            self.app_format_filter.addItem(str(tr('Todos los tipos')), '')
            self.app_format_filter.blockSignals(False)
        if hasattr(self, 'app_select_all'):
            self.app_select_all.blockSignals(True)
            self.app_select_all.setCheckState(Qt.CheckState.Unchecked)
            self.app_select_all.blockSignals(False)
        self.app_table.setRowCount(0)
        self.app_path_label.setText('/Documents')
        self.rebuild_app_breadcrumbs()
        self.app_entries_count.setText('')
        self.app_status.setText(tr('Conecta tu iPhone y pulsa Actualizar para ver las apps con archivos compartidos.'))
        self.update_buttons()

    def app_conflict_policy(self):
        if not hasattr(self, 'app_conflict'):
            return 'skip'
        idx = self.app_conflict.currentIndex()
        return ('skip', 'rename', 'replace')[idx] if 0 <= idx <= 2 else 'skip'

    def shortcut_rename_app(self):
        if self.pages.currentIndex() == 4 and hasattr(self, 'app_rename') and self.app_rename.isEnabled():
            self.rename_app_entry()

    def load_apps(self):
        self.start_app_action('list_apps')

    def app_selected(self, index):
        bundle_id = self.app_selector.itemData(index) if index >= 0 else None
        self.app_codec_epoch += 1
        self.app_thumb_epoch += 1
        if self.app_codec_worker is not None:
            self.app_codec_worker.stop()
        if self.app_thumb_worker is not None:
            self.app_thumb_worker.stop()
        self.app_checked.clear()
        if not bundle_id:
            self.app_current_bundle = None
            self.app_current_path = ''
            self.app_entries = []
            self.populate_app_table()
            self.update_buttons()
            return
        self.app_current_bundle = bundle_id
        self.app_current_path = ''
        self.app_entries = []
        self.populate_app_table()
        self.update_buttons()
        self.load_app_folder('')

    def load_app_folder(self, relative=None):
        if not self.app_current_bundle:
            return
        target = self.app_current_path if relative is None else relative
        self.start_app_action('list_folder', self.app_current_bundle, target)

    def app_go_up(self):
        if not self.app_current_bundle or not self.app_current_path:
            return
        self.load_app_folder(parent_relative(self.app_current_path))

    def app_entry_activated(self, row, _column=0):
        item = self.app_table.item(row, 0)
        if item is None:
            return
        rel = item.data(Qt.ItemDataRole.UserRole)
        entry = next((e for e in self.app_entries if e['relative'] == rel), None)
        if entry and entry.get('kind') == 'dir':
            self.load_app_folder(entry['relative'])

    def selected_app_entries(self):
        if not hasattr(self,'app_table'):
            return []
        by_rel = {entry['relative']: entry for entry in self.app_entries}
        if self.app_checked:
            checked_entries = [entry for entry in self.app_entries if entry['relative'] in self.app_checked]
            if checked_entries:
                return checked_entries
        selected = []
        for idx in self.app_table.selectionModel().selectedRows():
            item = self.app_table.item(idx.row(), 0)
            if item is not None:
                entry = by_rel.get(item.data(Qt.ItemDataRole.UserRole))
                if entry is not None:
                    selected.append(entry)
        return selected

    def _sync_app_select_all(self):
        if not hasattr(self, 'app_select_all') or not hasattr(self, 'app_table'):
            return
        visible_rels = set()
        for row in range(self.app_table.rowCount()):
            item = self.app_table.item(row, 0)
            if item is not None:
                rel = item.data(Qt.ItemDataRole.UserRole)
                if rel:
                    visible_rels.add(rel)
        checked_visible = visible_rels & self.app_checked
        self.app_select_all.blockSignals(True)
        self.app_select_all.setCheckState(
            Qt.CheckState.Checked if visible_rels and checked_visible == visible_rels
            else Qt.CheckState.PartiallyChecked if checked_visible
            else Qt.CheckState.Unchecked
        )
        self.app_select_all.blockSignals(False)

    def app_item_changed(self, item):
        if self._updating_app_table or item is None or item.column() != 0:
            return
        rel = item.data(Qt.ItemDataRole.UserRole)
        if not rel:
            return
        if item.checkState() == Qt.CheckState.Checked:
            self.app_checked.add(rel)
        else:
            self.app_checked.discard(rel)
            if not self.app_checked:
                self.app_table.clearSelection()
        self._sync_app_select_all()
        self.update_buttons()

    def toggle_all_app_entries(self, checked=None):
        if not hasattr(self, 'app_table'):
            return
        visible_rels = []
        for row in range(self.app_table.rowCount()):
            item = self.app_table.item(row, 0)
            if item is not None:
                rel = item.data(Qt.ItemDataRole.UserRole)
                if rel:
                    visible_rels.append((item, rel))
        if not visible_rels:
            self._sync_app_select_all()
            self.update_buttons()
            return
        rel_set = {rel for _, rel in visible_rels}
        if self.sender() is getattr(self, 'app_select_all', None) or checked is None:
            want_checked = not (rel_set <= self.app_checked)
        else:
            want_checked = bool(checked)
        self._updating_app_table = True
        try:
            state = Qt.CheckState.Checked if want_checked else Qt.CheckState.Unchecked
            for item, rel in visible_rels:
                if want_checked:
                    self.app_checked.add(rel)
                else:
                    self.app_checked.discard(rel)
                item.setCheckState(state)
        finally:
            self._updating_app_table = False
        if not want_checked and not self.app_checked:
            self.app_table.clearSelection()
        self._sync_app_select_all()
        self.update_buttons()

    def choose_app_files(self):
        if not self.app_current_bundle:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, tr('Elegir archivos para copiar a la app'), self.library_path.text(), tr('Todos los archivos (*)'))
        if paths:
            self.upload_app_paths(paths)

    def choose_app_upload_folder(self):
        if not self.app_current_bundle:
            return
        folder = QFileDialog.getExistingDirectory(self, tr('Elegir carpeta para copiar a la app'), self.library_path.text())
        if folder:
            self.upload_app_paths([folder])

    def upload_app_paths(self, paths):
        if not paths or not self.app_current_bundle:
            return
        clean = [str(Path(p)) for p in paths]
        policy = self.app_conflict_policy()
        payload = clean if policy == 'skip' else {'paths': clean, 'conflict_policy': policy}
        self.start_app_action('upload', self.app_current_bundle, self.app_current_path, payload)

    def create_app_folder(self):
        if not self.app_current_bundle:
            return
        name, ok = QInputDialog.getText(self, tr('Nueva carpeta'), tr('Nombre de la nueva carpeta en Documentos:'))
        if ok and name.strip():
            self.start_app_action('create_folder', self.app_current_bundle, self.app_current_path, name.strip())

    def rename_app_entry(self):
        selected = self.selected_app_entries()
        if len(selected) != 1 or not self.app_current_bundle:
            return
        entry = selected[0]
        new_name, ok = QInputDialog.getText(self, tr('Renombrar elemento'), tr('Nuevo nombre en Documentos:'), text=entry['name'])
        if ok and new_name.strip() and new_name.strip() != entry['name']:
            self.start_app_action('rename', self.app_current_bundle, self.app_current_path, (entry['relative'], new_name.strip()))

    def export_app_entries(self):
        selected = self.selected_app_entries()
        if not selected or not self.app_current_bundle:
            return
        folder = QFileDialog.getExistingDirectory(self, tr('Guardar archivos de la app en…'), self.library_path.text())
        if folder:
            items = [e['relative'] for e in selected]
            policy = self.app_conflict_policy()
            payload = (items, str(Path(folder))) if policy == 'skip' else {'items': items, 'destination': str(Path(folder)), 'conflict_policy': policy}
            self.start_app_action('export', self.app_current_bundle, self.app_current_path, payload)

    def send_app_entries_to_music(self):
        selected = self.selected_app_entries()
        if not selected or not self.app_current_bundle:
            return
        if self.app_import_temp_dir is None:
            self.app_import_temp_dir = Path(tempfile.mkdtemp(prefix='tupaq-ios-import-'))
        allow_convert = bool(hasattr(self, 'convert_audio') and self.convert_audio.isChecked())
        payload = {
            'items': [e['relative'] for e in selected],
            'destination': str(self.app_import_temp_dir),
            'allow_convert': allow_convert,
        }
        self.start_app_action('stage_music', self.app_current_bundle, self.app_current_path, payload)

    def delete_app_entries(self):
        selected = self.selected_app_entries()
        if not selected or not self.app_current_bundle:
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle(tr('Eliminar archivos de la app'))
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(tr(f'¿Eliminar {len(selected)} elementos de esta aplicación en el iPhone?'))
        dialog.setInformativeText(tr('Esta acción elimina los archivos o carpetas seleccionados de Documentos en el iPhone y no se puede deshacer.') + '\n\n' + '\n'.join(e['name'] for e in selected[:5]))
        dialog.setDetailedText('\n'.join(documents_path(e['relative']) for e in selected[:100]))
        dialog.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes)
        dialog.button(QMessageBox.StandardButton.Cancel).setText(tr('Cancelar'))
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        dialog.button(QMessageBox.StandardButton.Yes).setText(tr('Eliminar elementos'))
        if dialog.exec() == QMessageBox.StandardButton.Yes:
            self.start_app_action('delete', self.app_current_bundle, self.app_current_path, [e['relative'] for e in selected])

    def start_app_action(self, action, bundle_id=None, relative='', payload=None):
        if self.app_worker is not None or self.transfer_worker is not None or self.library_worker is not None or self.device_worker is not None or self.worker is not None:
            return
        if self.thumbnail_worker is not None:
            self.after_artwork = ('app_files', action, bundle_id, relative, payload)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True)
            self.cancel_transfer_button.setVisible(action in ('upload', 'export', 'stage_music', 'delete'))
            self.thumbnail_worker.stop()
            self.update_buttons()
            return
        if self.app_codec_worker is not None:
            self.after_app_codec = ('app_files', action, bundle_id, relative, payload)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True)
            self.cancel_transfer_button.setVisible(action in ('upload', 'export', 'stage_music', 'delete'))
            self.app_codec_worker.stop()
            self.update_buttons()
            return
        if self.app_thumb_worker is not None:
            self.after_app_thumb = ('app_files', action, bundle_id, relative, payload)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True)
            self.cancel_transfer_button.setVisible(action in ('upload', 'export', 'stage_music', 'delete'))
            self.app_thumb_worker.stop()
            self.update_buttons()
            return
        labels = {
            'list_apps': 'Leyendo las apps compatibles del iPhone…',
            'list_folder': 'Leyendo la carpeta de la aplicación…',
            'create_folder': 'Creando carpeta en el iPhone…',
            'rename': 'Renombrando elemento en el iPhone…',
            'upload': 'Copiando archivos a la aplicación…',
            'export': 'Exportando archivos de la aplicación…',
            'stage_music': 'Preparando canciones desde el iPhone…',
            'delete': 'Eliminando archivos de la aplicación…',
        }
        status_label = tr(labels.get(action, 'Leyendo la carpeta de la aplicación…'))
        self.app_pending_refresh = False
        self.app_status.setText(status_label)
        self.status.setText(status_label)
        self.app_worker = AppFilesWorker(action, bundle_id, relative, payload, self)
        self.app_worker.progress.connect(self.app_action_progress)
        self.app_worker.result.connect(self.app_action_result)
        self.app_worker.problem.connect(self.app_action_problem)
        self.app_worker.finished.connect(self.app_action_finished)
        if action in ('upload', 'export', 'stage_music', 'delete'):
            self.progress.setRange(0, 100);self.progress.setValue(0)
            self.cancel_transfer_button.setText(tr('Cancelar'));self.cancel_transfer_button.setEnabled(True);self.cancel_transfer_button.show()
        else:
            self.progress.setRange(0, 0)
            self.cancel_transfer_button.hide()
        self.progress.show()
        self.update_buttons()
        self.app_worker.start()

    def app_action_progress(self, value, total, label):
        if total > 0:
            self.progress.setRange(0, max(1, total));self.progress.setValue(value)
        control = self.app_worker.control if self.app_worker is not None else None
        if not (control and control.event.is_set()):
            message = tr(label)
            self.status.setText(message)
            self.app_status.setText(message)

    def app_action_result(self, result):
        action = result.get('action')
        if action == 'list_apps':
            apps = result.get('apps', [])
            previous = self.app_current_bundle
            self.app_list = apps
            self.app_list_token = self.connection_token
            self.app_selector.blockSignals(True)
            self.app_selector.clear()
            selected_idx = -1
            for idx, app in enumerate(apps):
                label = f"{app['name']} ({app['bundle_id']})" if app['name'] != app['bundle_id'] else app['bundle_id']
                self.app_selector.addItem(label, app['bundle_id'])
                if app['bundle_id'] == previous:
                    selected_idx = idx
            if apps and selected_idx < 0:
                selected_idx = 0
            if selected_idx >= 0:
                self.app_selector.setCurrentIndex(selected_idx)
                self.app_current_bundle = apps[selected_idx]['bundle_id']
                if self.app_current_bundle != previous:
                    self.app_current_path = ''
                    self.app_entries = []
                    self.app_checked.clear()
                if not self.pending_ios_copy or self.pages.currentIndex() == 4:
                    self.app_pending_refresh = True
                message = tr(f'{len(apps)} apps con intercambio de archivos disponibles.')
            else:
                self.app_current_bundle = None
                self.app_current_path = ''
                self.app_entries = []
                self.app_checked.clear()
                self.populate_app_table()
                message = tr('No se encontraron apps con intercambio de archivos habilitado en este iPhone.')
            self.app_selector.blockSignals(False)
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'list_folder':
            previous_path = self.app_current_path
            self.app_current_bundle = result.get('bundle_id', self.app_current_bundle)
            self.app_current_path = result.get('relative', '')
            self.app_entries = result.get('entries', [])
            if self.app_current_path != previous_path:
                self.app_checked.clear()
            else:
                self.app_checked.intersection_update(e['relative'] for e in self.app_entries)
            self.app_codec_epoch += 1
            self.app_thumb_epoch += 1
            self._apply_cached_app_codecs()
            self.populate_app_table()
            message = tr('Carpeta vacía.') if not self.app_entries else tr(f'{len(self.app_entries)} elementos en la carpeta.')
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'create_folder':
            self.app_current_path = result.get('relative', self.app_current_path)
            if result.get('entries') is not None:
                self.app_entries = result['entries']
                self.app_checked.intersection_update(e['relative'] for e in self.app_entries)
                self._apply_cached_app_codecs()
                self.populate_app_table()
            message = tr('Carpeta creada y verificada en el iPhone.')
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'rename':
            self.app_current_path = result.get('relative', self.app_current_path)
            if result.get('entries') is not None:
                self.app_entries = result['entries']
                self.app_checked.intersection_update(e['relative'] for e in self.app_entries)
                self._apply_cached_app_codecs()
                self.populate_app_table()
            message = tr('Elemento renombrado y verificado en el iPhone.')
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'upload':
            if result.get('entries') is not None:
                self.app_entries = result['entries']
                self.app_checked.intersection_update(e['relative'] for e in self.app_entries)
                self._apply_cached_app_codecs()
                self.populate_app_table()
            elif result.get('cancelled'):
                self.app_pending_refresh = True
            uploaded = result.get('uploaded', 0)
            skipped = result.get('skipped', 0)
            message = tr(f'Copia cancelada. Copiados: {uploaded} · Omitidos: {skipped}.' if result.get('cancelled')
                         else f'Copia completada y verificada. Copiados: {uploaded} · Omitidos: {skipped}.')
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'export':
            exported = result.get('exported', 0)
            skipped = result.get('skipped', 0)
            message = tr(f'Exportación cancelada. Exportados: {exported} · Omitidos: {skipped}.' if result.get('cancelled')
                         else f'Exportación completada. Exportados: {exported} · Omitidos: {skipped}.')
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'stage_music':
            staged = result.get('staged') or []
            skipped_conv = result.get('skipped_convertible', 0)
            if result.get('cancelled'):
                message = tr(f'Preparación cancelada. Se prepararon {len(staged)} canciones.') if staged else tr('Preparación cancelada.')
                if staged:
                    self.pending_staged_paths = list(staged)
            elif staged:
                self.pending_staged_paths = list(staged)
                message = tr(f'{len(staged)} canciones listas para añadir a la cola de Importar.')
            elif skipped_conv:
                message = tr('Se encontraron archivos FLAC u otros formatos convertibles. Activa la conversión automática en Preferencias para enviarlos a Música.')
            else:
                message = tr('No se encontraron archivos de audio compatibles en la selección.')
            self.app_status.setText(message)
            self.status.setText(message)
        elif action == 'delete':
            if result.get('entries') is not None:
                self.app_entries = result['entries']
                self.app_checked.intersection_update(e['relative'] for e in self.app_entries)
                self._apply_cached_app_codecs()
                self.populate_app_table()
            elif result.get('cancelled'):
                self.app_pending_refresh = True
            deleted = result.get('deleted', 0)
            message = tr(f'Eliminación cancelada. Eliminados: {deleted}.' if result.get('cancelled')
                         else f'Elementos eliminados y verificados: {deleted}.')
            self.app_status.setText(message)
            self.status.setText(message)
        self.activity_message = self.status.text()
        self.update_buttons()

    def app_action_problem(self, message):
        self.pending_ios_copy = False
        self.pending_staged_paths = None
        self.last_diagnostic = message
        self.copy_diagnostic.setEnabled(True)
        self.app_status.setText(tr(message))
        self.status.setText(tr('No se pudo completar la operación en archivos de apps.'))
        self.activity_message = self.status.text()

    def app_action_finished(self):
        worker = self.app_worker
        self.app_worker = None
        if worker is not None:
            worker.deleteLater()
        self.progress.hide()
        self.progress.setRange(0, 100)
        self.cancel_transfer_button.hide()
        self.update_buttons()
        if self.pending_ios_copy:
            self.pending_ios_copy = False
            self._continue_pending_ios_copy()
        elif self.pending_staged_paths:
            paths = self.pending_staged_paths
            self.pending_staged_paths = None
            self.add_paths(paths)
        elif self.app_pending_refresh and self.app_current_bundle:
            self.app_pending_refresh = False
            self.load_app_folder(self.app_current_path)
        else:
            self.schedule_artwork()
            self.schedule_app_codecs()

    def _app_entry_thumbnail_icon(self, entry):
        kind = entry.get('kind', 'file')
        if kind == 'dir':
            return getattr(self, 'default_folder_icon', QIcon())
        thumb = entry.get('thumbnail')
        if thumb:
            cached_icon = entry.get('_icon')
            if cached_icon is not None:
                return cached_icon
            if isinstance(thumb, QIcon):
                entry['_icon'] = thumb
                return thumb
            from .visuals import table_cover
            if isinstance(thumb, QPixmap) and not thumb.isNull():
                icon = table_cover(thumb, 28)
                entry['_icon'] = icon
                return icon
            if isinstance(thumb, (bytes, bytearray, memoryview)):
                pix = QPixmap()
                if pix.loadFromData(bytes(thumb)):
                    icon = table_cover(pix, 28)
                    entry['_icon'] = icon
                    return icon
        from .app_files import IMAGE_THUMB_EXTENSIONS, AUDIO_THUMB_EXTENSIONS
        suffix = Path(entry.get('name', '')).suffix.lower()
        if suffix in IMAGE_THUMB_EXTENSIONS:
            return getattr(self, 'default_image_icon', getattr(self, 'default_file_icon', QIcon()))
        if suffix in AUDIO_THUMB_EXTENSIONS:
            return getattr(self, 'default_audio_file_icon', getattr(self, 'default_file_icon', QIcon()))
        return getattr(self, 'default_file_icon', QIcon())

    def refresh_app_table_icons(self):
        if not hasattr(self,'app_table'):return
        by_rel = {entry['relative']: entry for entry in self.app_entries}
        self._updating_app_table = True
        try:
            for row in range(self.app_table.rowCount()):
                item = self.app_table.item(row, 0)
                if item is None:continue
                entry = by_rel.get(item.data(Qt.ItemDataRole.UserRole))
                if entry is not None:
                    item.setIcon(self._app_entry_thumbnail_icon(entry))
        finally:
            self._updating_app_table = False

    def rebuild_app_breadcrumbs(self):
        if not hasattr(self,'app_breadcrumbs'):return
        from PySide6.QtWidgets import QPushButton as RawButton
        while self.app_breadcrumbs.count():
            child = self.app_breadcrumbs.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()
        parts = [part for part in self.app_current_path.split('/') if part]
        segments = [(str(tr('Documentos')), '')]
        acc = []
        for part in parts:
            acc.append(part)
            segments.append((part, '/'.join(acc)))
        for idx, (label, target) in enumerate(segments):
            if idx:
                sep = QLabel('›')
                sep.setObjectName('muted')
                self.app_breadcrumbs.addWidget(sep)
            crumb = RawButton(label)
            crumb.setObjectName('crumb')
            crumb.setCursor(Qt.CursorShape.PointingHandCursor)
            is_current = idx == len(segments) - 1
            crumb.setProperty('current', is_current)
            crumb.setEnabled(bool(self.app_current_bundle) and not is_current)
            if not is_current:
                crumb.clicked.connect(lambda _=False, dest=target: self.load_app_folder(dest))
            self.app_breadcrumbs.addWidget(crumb)

    @staticmethod
    def _app_entry_extension(entry):
        if entry.get('kind', 'file') != 'file':
            return ''
        ext = Path(entry.get('name', '')).suffix.lstrip('.').strip().upper()
        return ext if ext and len(ext) <= 16 and ext.isalnum() else ''

    @staticmethod
    def _app_codec_cache_key(bundle_id, entry):
        modified = entry.get('modified')
        mtime = modified.timestamp() if hasattr(modified, 'timestamp') else None
        return (bundle_id, entry.get('relative'), entry.get('size'), mtime)

    def _apply_cached_app_codecs(self):
        if not self.app_current_bundle:
            return
        for entry in self.app_entries:
            key = self._app_codec_cache_key(self.app_current_bundle, entry)
            if self._app_entry_extension(entry) == 'M4A' and 'codec' not in entry:
                if key in self.app_codec_cache:
                    entry['codec'] = self.app_codec_cache[key]
            if 'thumbnail' not in entry and key in self.app_thumb_cache:
                entry['thumbnail'] = self.app_thumb_cache[key]

    @classmethod
    def _app_entry_type_label(cls, entry):
        kind = entry.get('kind', 'file')
        if kind == 'dir':
            return tr('Carpeta')
        if kind == 'link':
            return tr('Enlace')
        ext = cls._app_entry_extension(entry)
        codec = str(entry.get('codec') or '').upper()
        if ext == 'M4A' and codec in ('AAC', 'ALAC'):
            return tr(f'Archivo M4A · {codec}')
        return tr(f'Archivo {ext}') if ext else tr('Archivo')

    @classmethod
    def _app_entry_type_sort_key(cls, entry):
        from .models import text_key
        kind = entry.get('kind', 'file')
        if kind == 'dir':
            return '0:' + text_key(entry.get('name', ''))
        if kind != 'file':
            return '2:' + text_key(entry.get('name', ''))
        ext = cls._app_entry_extension(entry)
        codec = str(entry.get('codec') or '').upper()
        if ext == 'M4A' and codec in ('AAC', 'ALAC'):
            type_token = f'm4a:{codec.casefold()}'
        elif ext:
            type_token = ext.casefold()
        else:
            type_token = '~'
        return f'1:{type_token}:' + text_key(entry.get('name', ''))

    @classmethod
    def _app_entry_matches_filter(cls, entry, filter_value):
        if not filter_value:
            return True
        kind = entry.get('kind', 'file')
        if filter_value == 'dir':
            return kind == 'dir'
        if filter_value == 'audio':
            if kind != 'file':
                return False
            from .audio import EXTENSIONS
            from .transcode import CONVERTIBLE_EXTENSIONS
            suffix = Path(entry.get('name', '')).suffix.casefold()
            return suffix in EXTENSIONS or suffix in CONVERTIBLE_EXTENSIONS or suffix == '.aac'
        if filter_value == 'no_ext':
            return kind == 'file' and not cls._app_entry_extension(entry)
        if filter_value == 'codec:AAC':
            if kind != 'file':
                return False
            ext = cls._app_entry_extension(entry)
            return ext == 'AAC' or (ext == 'M4A' and str(entry.get('codec') or '').upper() == 'AAC')
        if filter_value == 'codec:ALAC':
            if kind != 'file':
                return False
            ext = cls._app_entry_extension(entry)
            return ext == 'ALAC' or (ext == 'M4A' and str(entry.get('codec') or '').upper() == 'ALAC')
        if filter_value.startswith('ext:'):
            return kind == 'file' and cls._app_entry_extension(entry) == filter_value[4:]
        return True

    def refresh_app_format_filter(self):
        if not hasattr(self, 'app_format_filter'):
            return
        from .audio import EXTENSIONS
        from .transcode import CONVERTIBLE_EXTENSIONS
        audio_exts = {e.casefold() for e in EXTENSIONS} | {e.casefold() for e in CONVERTIBLE_EXTENSIONS} | {'.aac'}
        previous = self.app_format_filter.currentData()
        dir_count = 0
        audio_count = 0
        no_ext_count = 0
        aac_count = 0
        alac_count = 0
        ext_counts = {}
        for entry in self.app_entries:
            kind = entry.get('kind', 'file')
            if kind == 'dir':
                dir_count += 1
            elif kind == 'file':
                suffix = Path(entry.get('name', '')).suffix.casefold()
                if suffix in audio_exts:
                    audio_count += 1
                ext = self._app_entry_extension(entry)
                codec = str(entry.get('codec') or '').upper()
                if ext == 'AAC' or (ext == 'M4A' and codec == 'AAC'):
                    aac_count += 1
                if ext == 'ALAC' or (ext == 'M4A' and codec == 'ALAC'):
                    alac_count += 1
                if ext:
                    ext_counts[ext] = ext_counts.get(ext, 0) + 1
                else:
                    no_ext_count += 1
        self.app_format_filter.blockSignals(True)
        self.app_format_filter.clear()
        self.app_format_filter.addItem(str(tr('Todos los tipos')), '')
        if dir_count:
            self.app_format_filter.addItem(str(tr(f'Carpetas ({dir_count})')), 'dir')
        if audio_count:
            self.app_format_filter.addItem(str(tr(f'Audio ({audio_count})')), 'audio')
        added_codecs = False
        for ext in sorted(ext_counts):
            if ext in ('AAC', 'ALAC'):
                continue
            self.app_format_filter.addItem(f'{ext} ({ext_counts[ext]})', f'ext:{ext}')
            if ext == 'M4A':
                self.app_format_filter.addItem(str(tr(f'M4A · AAC ({aac_count})')), 'codec:AAC')
                self.app_format_filter.addItem(str(tr(f'M4A · ALAC ({alac_count})')), 'codec:ALAC')
                added_codecs = True
        if not added_codecs:
            if aac_count:
                self.app_format_filter.addItem(str(tr(f'M4A · AAC ({aac_count})')), 'codec:AAC')
            if alac_count:
                self.app_format_filter.addItem(str(tr(f'M4A · ALAC ({alac_count})')), 'codec:ALAC')
        if no_ext_count:
            self.app_format_filter.addItem(str(tr(f'Sin extensión ({no_ext_count})')), 'no_ext')
        if previous:
            idx = self.app_format_filter.findData(previous)
            if idx >= 0:
                self.app_format_filter.setCurrentIndex(idx)
        self.app_format_filter.blockSignals(False)

    def schedule_app_codecs(self):
        if (not self.background_enabled or self.closing or self.pages.currentIndex() != 4
                or not self.app_current_bundle or not self.app_entries
                or self.app_codec_worker is not None or self.app_thumb_worker is not None
                or self.app_worker is not None or self.transfer_worker is not None
                or self.library_worker is not None or self.device_worker is not None
                or self.thumbnail_worker is not None
                or self.after_artwork is not None or self.after_app_codec is not None or self.after_app_thumb is not None):
            return
        bundle_id = self.app_current_bundle
        pending_items = []
        seen = set()
        if hasattr(self, 'app_table'):
            by_rel = {e['relative']: e for e in self.app_entries}
            for row in range(self.app_table.rowCount()):
                item = self.app_table.item(row, 0)
                if item is None:
                    continue
                rel = item.data(Qt.ItemDataRole.UserRole)
                entry = by_rel.get(rel)
                if entry and self._app_entry_extension(entry) == 'M4A' and 'codec' not in entry:
                    key = self._app_codec_cache_key(bundle_id, entry)
                    if key not in self.app_codec_cache:
                        pending_items.append((entry['relative'], entry.get('size')))
                        seen.add(entry['relative'])
        for entry in self.app_entries:
            if entry['relative'] in seen:
                continue
            if self._app_entry_extension(entry) == 'M4A' and 'codec' not in entry:
                key = self._app_codec_cache_key(bundle_id, entry)
                if key not in self.app_codec_cache:
                    pending_items.append((entry['relative'], entry.get('size')))
        if not pending_items:
            self.schedule_app_thumbnails()
            return
        self.app_codec_worker = AppCodecWorker(bundle_id, pending_items, self.app_codec_epoch, self)
        self.app_codec_worker.batch.connect(self.app_codec_batch_ready)
        self.app_codec_worker.finished.connect(self.app_codec_finished)
        self.app_codec_worker.start()

    def app_codec_batch_ready(self, epoch, bundle_id, mapping):
        if epoch != self.app_codec_epoch or bundle_id != self.app_current_bundle or not mapping:
            return
        by_rel = {e['relative']: e for e in self.app_entries}
        updated_rels = set()
        for rel, codec in mapping.items():
            entry = by_rel.get(rel)
            if entry is None:
                continue
            key = self._app_codec_cache_key(bundle_id, entry)
            self.app_codec_cache[key] = codec
            entry['codec'] = codec
            updated_rels.add(rel)
        if not updated_rels:
            return
        fmt_filter = self.app_format_filter.currentData() if hasattr(self, 'app_format_filter') else ''
        if fmt_filter in ('codec:AAC', 'codec:ALAC'):
            self.populate_app_table()
            return
        self.refresh_app_format_filter()
        if hasattr(self, 'app_table'):
            sorting = self.app_table.isSortingEnabled()
            self.app_table.setSortingEnabled(False)
            self._updating_app_table = True
            try:
                for row in range(self.app_table.rowCount()):
                    name_item = self.app_table.item(row, 0)
                    if name_item is None:
                        continue
                    rel = name_item.data(Qt.ItemDataRole.UserRole)
                    if rel in updated_rels:
                        entry = by_rel[rel]
                        kind_item = self.app_table.item(row, 1)
                        if kind_item is not None:
                            kind_item.setText(self._app_entry_type_label(entry))
                            kind_item.setData(SORT_ROLE, self._app_entry_type_sort_key(entry))
            finally:
                self._updating_app_table = False
                self.app_table.setSortingEnabled(sorting)

    def app_codec_finished(self):
        worker = self.app_codec_worker
        self.app_codec_worker = None
        if worker is not None:
            worker.deleteLater()
        pending, self.after_app_codec = self.after_app_codec, None
        self.update_buttons()
        if pending:
            if pending[0] == 'device':
                self.check_device()
            elif pending[0] == 'library':
                self.load_library(automatic=pending[1])
            elif pending[0] == 'app_files':
                self.start_app_action(*pending[1:])
            elif pending[0] == 'transfer':
                self.start_transfer(*pending[1:])
        else:
            self.schedule_app_thumbnails()

    def schedule_app_thumbnails(self):
        if (not self.background_enabled or self.closing or self.pages.currentIndex() != 4
                or not self.app_current_bundle or not self.app_entries
                or self.app_thumb_worker is not None or self.app_codec_worker is not None
                or self.app_worker is not None or self.transfer_worker is not None
                or self.library_worker is not None or self.device_worker is not None
                or self.thumbnail_worker is not None
                or self.after_artwork is not None or self.after_app_codec is not None or self.after_app_thumb is not None):
            return
        from .app_files import IMAGE_THUMB_EXTENSIONS, AUDIO_THUMB_EXTENSIONS
        supported = IMAGE_THUMB_EXTENSIONS | AUDIO_THUMB_EXTENSIONS
        bundle_id = self.app_current_bundle
        pending_items = []
        seen = set()
        if hasattr(self, 'app_table'):
            by_rel = {e['relative']: e for e in self.app_entries}
            for row in range(self.app_table.rowCount()):
                item = self.app_table.item(row, 0)
                if item is None:
                    continue
                rel = item.data(Qt.ItemDataRole.UserRole)
                entry = by_rel.get(rel)
                if (entry and entry.get('kind', 'file') == 'file'
                        and Path(entry.get('name', '')).suffix.lower() in supported
                        and 'thumbnail' not in entry):
                    key = self._app_codec_cache_key(bundle_id, entry)
                    if key not in self.app_thumb_cache:
                        pending_items.append((entry['relative'], entry.get('size')))
                        seen.add(entry['relative'])
        for entry in self.app_entries:
            if entry['relative'] in seen:
                continue
            if (entry.get('kind', 'file') == 'file'
                    and Path(entry.get('name', '')).suffix.lower() in supported
                    and 'thumbnail' not in entry):
                key = self._app_codec_cache_key(bundle_id, entry)
                if key not in self.app_thumb_cache:
                    pending_items.append((entry['relative'], entry.get('size')))
        if not pending_items:
            return
        self.app_thumb_worker = AppThumbnailWorker(bundle_id, pending_items, self.app_thumb_epoch, self)
        self.app_thumb_worker.batch.connect(self.app_thumb_batch_ready)
        self.app_thumb_worker.finished.connect(self.app_thumb_finished)
        self.app_thumb_worker.start()

    def app_thumb_batch_ready(self, epoch, bundle_id, mapping):
        if epoch != self.app_thumb_epoch or bundle_id != self.app_current_bundle or not mapping:
            return
        by_rel = {e['relative']: e for e in self.app_entries}
        updated_rels = set()
        for rel, data in mapping.items():
            entry = by_rel.get(rel)
            if entry is None:
                continue
            key = self._app_codec_cache_key(bundle_id, entry)
            if len(self.app_thumb_cache) > 1024:
                self.app_thumb_cache.clear()
            raw = bytes(data) if data else b''
            self.app_thumb_cache[key] = raw
            entry['thumbnail'] = raw
            entry.pop('_icon', None)
            if raw:
                updated_rels.add(rel)
        if not updated_rels or not hasattr(self, 'app_table'):
            return
        sorting = self.app_table.isSortingEnabled()
        self.app_table.setSortingEnabled(False)
        self._updating_app_table = True
        try:
            for row in range(self.app_table.rowCount()):
                name_item = self.app_table.item(row, 0)
                if name_item is None:
                    continue
                rel = name_item.data(Qt.ItemDataRole.UserRole)
                if rel in updated_rels:
                    name_item.setIcon(self._app_entry_thumbnail_icon(by_rel[rel]))
        finally:
            self._updating_app_table = False
            self.app_table.setSortingEnabled(sorting)

    def app_thumb_finished(self):
        worker = self.app_thumb_worker
        self.app_thumb_worker = None
        if worker is not None:
            worker.deleteLater()
        pending, self.after_app_thumb = self.after_app_thumb, None
        self.update_buttons()
        if pending:
            if pending[0] == 'device':
                self.check_device()
            elif pending[0] == 'library':
                self.load_library(automatic=pending[1])
            elif pending[0] == 'app_files':
                self.start_app_action(*pending[1:])
            elif pending[0] == 'transfer':
                self.start_transfer(*pending[1:])

    def populate_app_table(self, *ignored):
        if not hasattr(self,'app_table'):return
        self.app_path_label.setText(documents_path(self.app_current_path))
        self.rebuild_app_breadcrumbs()
        self.refresh_app_format_filter()
        query = self.app_search.text().strip().casefold() if hasattr(self, 'app_search') else ''
        fmt_filter = self.app_format_filter.currentData() if hasattr(self, 'app_format_filter') else ''
        visible = [
            e for e in self.app_entries
            if (not query or query in e['name'].casefold()) and self._app_entry_matches_filter(e, fmt_filter)
        ]
        if self.app_entries:
            filtered = bool(query or fmt_filter)
            self.app_entries_count.setText(
                tr(f'{len(visible)} de {len(self.app_entries)} elementos') if filtered else tr(f'{len(self.app_entries)} elementos')
            )
        else:
            self.app_entries_count.setText('')
        sorting = self.app_table.isSortingEnabled()
        self.app_table.setSortingEnabled(False)
        self._updating_app_table = True
        try:
            self.app_table.setRowCount(0)
            for row, entry in enumerate(visible):
                self.app_table.insertRow(row)
                kind = entry.get('kind', 'file')
                kind_label = self._app_entry_type_label(entry)
                size = entry.get('size')
                modified = entry.get('modified')
                from .models import text_key
                name_item = SortableItem(entry['name'])
                name_item.setData(Qt.ItemDataRole.UserRole, entry['relative'])
                name_item.setData(SORT_ROLE, ('0:' if kind == 'dir' else '1:') + text_key(entry['name']))
                name_item.setFlags(name_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                name_item.setCheckState(Qt.CheckState.Checked if entry['relative'] in self.app_checked else Qt.CheckState.Unchecked)
                name_item.setIcon(self._app_entry_thumbnail_icon(entry))
                kind_item = SortableItem(kind_label)
                kind_item.setData(SORT_ROLE, self._app_entry_type_sort_key(entry))
                size_item = SortableItem('—' if size is None else byte_label(size))
                size_item.setData(SORT_ROLE, -1 if size is None else size)
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                mod_item = SortableItem(modified.strftime('%Y-%m-%d %H:%M') if modified is not None else '—')
                mod_item.setData(SORT_ROLE, modified.timestamp() if modified is not None else 0)
                mod_item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                for col, item in enumerate((name_item, kind_item, size_item, mod_item)):
                    self.app_table.setItem(row, col, item)
                self.app_table.setRowHeight(row, max(40, QFontMetrics(self.app_table.font()).height() + 14))
        finally:
            self._updating_app_table = False
            self.app_table.setSortingEnabled(sorting)
        self._sync_app_select_all()
        self.update_buttons()

    def dragEnterEvent(self, event):
        if not any(url.isLocalFile() for url in event.mimeData().urls()):
            event.ignore();return
        if self.pages.currentIndex() == 4:
            busy = (self.worker is not None or self.transfer_worker is not None or self.app_worker is not None
                    or self.library_worker is not None or self.device_worker is not None or self.after_artwork is not None
                    or self.after_app_codec is not None or self.after_app_thumb is not None)
            if not busy and self.app_current_bundle:
                self.drop_veil.reveal('Suelta archivos o carpetas aquí', 'Se copiarán en la carpeta actual de la aplicación seleccionada.')
                event.acceptProposedAction()
            else:
                event.ignore()
            return
        if self.worker is None and self.transfer_worker is None:
            self.drop_veil.reveal('Suelta tus canciones aquí', 'Se añadirán a la cola. Tú decides cuándo importarlas.');event.acceptProposedAction()
        else:event.ignore()

    def dragLeaveEvent(self,event):
        self.drop_veil.hide();event.accept()

    def dropEvent(self, event):
        self.drop_veil.hide()
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if self.pages.currentIndex() == 4:
            if self.app_current_bundle and paths:
                self.upload_app_paths(paths)
            event.acceptProposedAction()
            return
        self.add_paths(paths)
        event.acceptProposedAction()

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, 'native_glass') and not self.native_glass.active:
            if not (hasattr(self, 'reduce_transparency') and self.reduce_transparency.isChecked()):
                from .interface import apply_theme
                apply_theme(self)
        from .interface import sync_glass_surfaces
        sync_glass_surfaces(self)
        QTimer.singleShot(0, lambda: sync_glass_surfaces(self))

    def closeEvent(self, event):
        if self.transfer_worker is not None:
            self.status.setText(tr('Espera a que termine la transferencia y su comprobación antes de cerrar.'))
            event.ignore()
            return
        if self.app_worker is not None:
            self.status.setText(tr('Espera a que termine la operación en archivos de apps antes de cerrar.'))
            event.ignore()
            return
        if self.library_worker is not None:
            self.device_status.setText(tr('Espera a que termine la lectura de la biblioteca antes de cerrar la ventana.'))
            event.ignore()
            return
        if self.tracks and QMessageBox.question(self, tr('Cerrar TUPAQ'),
            tr('La lista no se conserva al cerrar. ¿Quieres salir?'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            event.ignore()
            return
        self.stop_audio_preview()
        if hasattr(self, 'native_glass'):
            self.native_glass.clear()
        self.motion.set_enabled(False)
        self.closing=True;self.preview_pending=None;self.preview_generation+=1
        self.after_artwork = None
        self.after_app_codec = None
        self.after_app_thumb = None
        self.device_timer.stop()
        self.artwork_timer.stop()
        if hasattr(self, 'update_timer'):
            self.update_timer.stop()
        if self.thumbnail_worker is not None:
            self.thumbnail_worker.stop()
            self.thumbnail_worker.wait()
        if self.app_codec_worker is not None:
            self.app_codec_worker.stop()
            self.app_codec_worker.wait()
        if self.app_thumb_worker is not None:
            self.app_thumb_worker.stop()
            self.app_thumb_worker.wait()
        if self.worker is not None:
            self.worker.requestInterruption()
            self.worker.wait()
        if self.device_worker is not None:
            self.device_worker.wait()
        if self.update_worker is not None:
            self.update_worker.wait()
        if self.preview_audio_worker is not None:
            self.preview_audio_worker.wait()
        for temp_dir in (self.preview_temp_dir, self.converted_temp_dir, self.app_import_temp_dir):
            if temp_dir is not None:
                shutil.rmtree(temp_dir, ignore_errors=True)
        self.preview_temp_dir = None
        self.converted_temp_dir = None
        self.app_import_temp_dir = None
        event.accept()


def smoke(app, window, fixtures, output=None):
    for name in ('check-light.svg','check-dark.svg'):
        assert not QImage(str(Path(__file__).with_name('assets')/name)).isNull()
    assert window.windowTitle() == f'TUPAQ {VERSION}' and app.applicationName() == 'TUPAQ'
    # Verify frozen package carries valid root CA certificates for HTTPS update checks on macOS/Windows.
    from .updates import build_ssl_context
    ssl_ctx = build_ssl_context()
    assert ssl_ctx.cert_store_stats().get('x509_ca', 0) > 0
    # Import the USB transport inside the frozen build without opening a device.
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.afc import AfcService
    from pymobiledevice3.services.house_arrest import HouseArrestService
    from pymobiledevice3.services.installation_proxy import InstallationProxyService
    assert callable(create_using_usbmux) and callable(AfcService)
    assert callable(HouseArrestService) and callable(InstallationProxyService)
    vectors = plistlib.loads((fixtures/'sync/grappa-fixed-vectors.plist').read_bytes())
    assert len(vectors) == 4
    for vector in vectors:
        session = FixedHostSession(vector['request'], vector['reply'])
        assert session.sign(vector['operation']) == vector['sidecar']
        session.close()
    files = [fixtures/name for name in ['sample.mp3', 'sample.wav', 'sample.aiff', 'sample.m4a', 'covered-aac.m4a']]
    with tempfile.TemporaryDirectory(prefix='importios-native-test-') as temporary:
        folder = Path(temporary)
        from .recovery import pending_receipt
        from .sync.protocol import ProtocolError
        try:
            pending_receipt(folder)
            raise AssertionError('Empty folder cannot own a pending import')
        except ProtocolError as error:
            assert str(error) == 'pending-import-count'
        from .sync.artwork import prepare
        picture=prepare(fixtures/'covered-aac.m4a',folder/'prepared-artwork','M4A')
        assert picture and Path(picture['path']).read_bytes().startswith(b'\xff\xd8')
        try:
            run_transfer('repair',[],folder/'unowned',lambda *args:None)
            raise AssertionError('Metadata updates need an owned receipt')
        except TransferError as error:
            assert 'metadata-no-owned-tracks' in error.diagnostic
        invalid = folder/'broken.wav'
        invalid.write_bytes(b'not audio')
        window.add_paths(files+[files[0], invalid])
        deadline = time.monotonic()+45
        while window.worker is not None:
            app.processEvents()
            if time.monotonic() > deadline:
                raise RuntimeError('Native audio inspection timed out')
            time.sleep(0.005)
        assert window.table.rowCount() == 5
        for column in (0,4,5):
            window.table.sortItems(column,Qt.SortOrder.DescendingOrder)
            identifiers=[]
            for row in range(window.table.rowCount()):
                identifier=window.table.item(row,0).data(Qt.ItemDataRole.UserRole)
                identifiers.append(identifier)
                assert window.table.item(row,0).text()==window.tracks[identifier]['title']
                assert window.table.item(row,5).data(SORT_ROLE)==window.tracks[identifier]['size']
            assert set(identifiers)==set(window.tracks)
        assert {track['format'] for track in window.tracks.values()} == {'MP3', 'WAV', 'AIFF', 'ALAC', 'AAC'}
        covered_row = next(row for row in range(window.table.rowCount()) if window.table.item(row,0).text() == 'M4A con portada')
        assert not window.table.item(covered_row,0).icon().isNull()
        window.table.selectRow(covered_row)
        app.processEvents()
        assert window.now_title.text() == 'M4A con portada'
        assert window.duplicates == 1
        assert window.errors.count() == 1
        path = folder/'list.csv'
        window.export_list(path)
        with path.open(encoding='utf-8-sig', newline='') as stream:
            assert len(list(csv.reader(stream))) == 6
        if output:
            assert window.grab().save(str(output))
        window.table.selectRow(0)
        window.remove_selection()
        assert len(window.tracks) == window.table.rowCount() == 4
        window.clear_tracks()
        assert not window.tracks and window.table.rowCount() == 0
        assert not window.export.isEnabled()
        assert all(path.exists() for path in files)
        window.show_library([{'is_local':True,'id': 'test', 'title': 'Canción sintética', 'artist': 'Prueba', 'album': 'Prueba', 'duration': 1}])
        assert window.library_model.rowCount() == 1
        assert window.library_model.data(window.library_model.index(0, 0)) == 'Canción sintética'
        window.show_library([], format_diagnostics({'items_total': 3, 'music_items': 0, 'tracks_returned': 0}))
        assert window.copy_diagnostic.isEnabled() and window.library_model.rowCount() == 0
        assert 'no confirma' in window.device_status.text()
        window.copy_diagnostic.click()
        assert '"items_total": 3' in QApplication.clipboard().text()
        # Exercise a reference-shaped iOS catalogue through SQLite, the worker,
        # its signal and the UI. This used to hide music with media_type=8.
        catalogue = folder/'ios27.sqlitedb'
        with closing(sqlite3.connect(catalogue)) as db:
            db.executescript((fixtures/'library-ios27.sql').read_text(encoding='utf-8'))
        original_reader = globals()['read_phone_library']
        def simulated_catalogue(diagnostics=None, device_info=None):
            rows=read_catalogue(catalogue, diagnostics)
            for row in rows:row['is_local']=True
            return rows
        try:
            globals()['read_phone_library'] = simulated_catalogue
            window.devices_found([{'token':'simulated-attach'}])
            deadline = time.monotonic()+10
            while window.library_worker is not None or window.after_artwork is not None:
                app.processEvents()
                if time.monotonic() > deadline:
                    raise RuntimeError('Library result signal timed out')
                time.sleep(0.005)
        finally:
            globals()['read_phone_library'] = original_reader
        window.copy_diagnostic.click()
        assert '"music_items": 1' in QApplication.clipboard().text()
        assert '"music_type_code": 8' in QApplication.clipboard().text()
        assert window.library_model.rowCount() == 1
        assert window.library_model.data(window.library_model.index(0, 0)) == 'Canción de catálogo iOS 27'
        assert window.pages.currentIndex() == 2 and window.library_ready
        window.navigate(0)
        window.devices_found([{'token':'simulated-attach'}])
        assert window.library_worker is None
        window.library_model.set_icon(window.library_model.tracks[0]['id'],window.default_music_icon)
        window.library_table.selectRow(0)
        assert 'Canción de catálogo iOS 27' in window.now_title.text()
        for choice,dark in [(2,True),(1,False),(0,False)]:
            window.theme_choice.setCurrentIndex(choice)
            if choice:
                assert window.theme_dark == dark
        # Exercise transfer controls and the real Qt worker/lock/signals, while
        # the protocol itself is replayed in test_transfers (never a real phone).
        track = inspect_audio(fixtures/'covered-aac.m4a','covered-aac.m4a')
        track['path'] = str(fixtures/'covered-aac.m4a')
        track['thumbnail'] = thumbnail(read_artwork(fixtures/'covered-aac.m4a'))
        window.accept_track(track)
        window.navigate(0)
        assert window.import_phone.isEnabled()
        window.show_library([{'id':'synthetic','title':'USB audio','artist':'Prueba','album':'Prueba',
                             'duration':1,'afc_path':'iTunes_Control/Music/F00/AAAA.m4a'}])
        window.navigate(0)
        window.library_table.selectRow(0)
        window.library_model.setData(window.library_model.index(0,0),Qt.CheckState.Checked,Qt.ItemDataRole.CheckStateRole)
        assert window.export_phone.isEnabled()
        original_transfer = globals()['run_transfer']
        original_backup = window.backup_root
        def simulated_transfer(mode, selected, destination, progress):
            if mode == 'export':
                assert selected[0]['afc_path'].endswith('.m4a')
            else:
                assert mode in ('resume','repair') and selected[0]['id'] == track['id']
            progress(1,2,'Transferencia de prueba',track['id'])
            # Return no completion claim in the resume UI smoke: the real
            # verifier is covered by metadata-first transport replay tests.
            if mode in ('resume','repair'):
                return {}
            return {'exported':1,'files':[]}
        try:
            globals()['run_transfer'] = simulated_transfer
            window.backup_root = folder/'synthetic-backups'
            window.start_transfer('export',list(window.library_model.tracks),folder)
            assert not window.import_phone.isEnabled() and not window.export_phone.isEnabled()
            deadline = time.monotonic()+10
            while window.transfer_worker is not None:
                app.processEvents()
                if time.monotonic() > deadline:
                    raise RuntimeError('Transfer worker did not finish')
                time.sleep(0.005)
            assert '1 archivos exportados' in window.status.text()
            assert window.progress_track_id == track['id']
            assert not window.now_cover.pixmap().isNull()
            window.backup_root.mkdir()
            window.update_buttons()
            window.navigate(3);window.advanced.setChecked(True)
            assert window.resume_import.isEnabled()
            for button in (window.resume_import,window.repair_metadata):
                button.click()
                deadline = time.monotonic()+10
                while window.transfer_worker is not None:
                    app.processEvents()
                    if time.monotonic() > deadline:
                        raise RuntimeError('Maintenance control did not finish')
                    time.sleep(0.005)
        finally:
            globals()['run_transfer'] = original_transfer
            window.backup_root = original_backup
        window.show_library_error('Error de prueba\nDiagnóstico: usb:ConnectionRefusedError')
        window.device_status.setText('Otro estado de prueba')
        window.copy_diagnostic.click()
        assert QApplication.clipboard().text() == 'Error de prueba\nDiagnóstico: usb:ConnectionRefusedError'
        # Exercise the actual frozen translations, not only source-level mocks.
        assert not app._tupaq_qt_translator.isEmpty()
        queued=set(window.tracks);marked=set(window.library_model.checked)
        window.language_choice.setCurrentIndex(1)
        assert window.heading.text()=='Library' and window.nav_buttons[1].text()=='Settings'
        assert window.table.horizontalHeaderItem(0).text()=='Song'
        assert window.library_model.headerData(5,Qt.Orientation.Horizontal)=='Size'
        assert queued==set(window.tracks) and marked==window.library_model.checked
        window.language_choice.setCurrentIndex(0)
        assert window.heading.text()=='Biblioteca' and not app._tupaq_qt_translator.isEmpty()


def main():
    parser = argparse.ArgumentParser(description='TUPAQ: aplicación de escritorio')
    parser.add_argument('--smoke-fixtures', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--smoke-report', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--smoke-screenshot', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName('TUPAQ')
    app.setOrganizationName('TUPAQ')
    from .visuals import app_icon
    app.setWindowIcon(app_icon())
    window = Window(auto_connect=not bool(args.smoke_fixtures))
    window.show()
    if args.smoke_fixtures:
        smoke(app, window, args.smoke_fixtures, args.smoke_screenshot)
        if args.smoke_report:
            args.smoke_report.write_text('native-ui-smoke-passed', encoding='ascii')
        return
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
