"""Bounded embedded-image decoding into small PNG previews (with pure-Python fallback when PySide6 is excluded)."""
import struct

try:
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSize, Qt
    from PySide6.QtGui import QImageReader
    _HAS_QT = True
except ImportError:
    _HAS_QT = False

PREVIEW_BYTES = 20 * 1024 * 1024
PREVIEW_PIXELS = 36_000_000


def _sniff_image_meta(data: bytes):
    if not data or len(data) > PREVIEW_BYTES:
        return None
    if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data) >= 24:
        w, h = struct.unpack('>II', data[16:24])
        if w > 0 and h > 0 and w * h <= PREVIEW_PIXELS:
            return {'cover_width': w, 'cover_height': h, 'cover_bytes': len(data), 'cover_format': 'PNG'}
    if data.startswith(b'\xff\xd8'):
        return {'cover_width': 0, 'cover_height': 0, 'cover_bytes': len(data), 'cover_format': 'JPEG'}
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return {'cover_width': 0, 'cover_height': 0, 'cover_bytes': len(data), 'cover_format': 'WEBP'}
    if data.startswith((b'GIF87a', b'GIF89a')):
        return {'cover_width': 0, 'cover_height': 0, 'cover_bytes': len(data), 'cover_format': 'GIF'}
    return None


def image_info(data):
    if not data or len(data) > PREVIEW_BYTES:
        return None
    if not _HAS_QT:
        return _sniff_image_meta(data)
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > PREVIEW_PIXELS:
        return None
    return {
        'cover_width': size.width(),
        'cover_height': size.height(),
        'cover_bytes': len(data),
        'cover_format': bytes(reader.format()).decode('ascii', errors='replace').upper(),
    }


def preview_image(data, original=False):
    if not _HAS_QT:
        return None
    info = image_info(data)
    if not info:
        return None
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAllocationLimit(192)
    reader.setAutoTransform(True)
    size = reader.size()
    if not original and max(size.width(), size.height()) > 1024:
        reader.setScaledSize(size.scaled(QSize(1024, 1024), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return None if image.isNull() else image


def thumbnail(data, limit=96):
    if not data or len(data) > 5 * 1024 * 1024:
        return None
    if not _HAS_QT:
        meta = _sniff_image_meta(data)
        return bytes(data) if meta else None
    source = QBuffer()
    source.setData(QByteArray(data))
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(source)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 16_000_000:
        return None
    reader.setScaledSize(size.scaled(QSize(limit, limit), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return None
    result = QBuffer()
    result.open(QIODevice.OpenModeFlag.WriteOnly)
    return bytes(result.data()) if image.save(result, 'PNG') else None
