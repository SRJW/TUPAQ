"""Consistent system iconography: native SF Symbols on macOS and unified 1.55px vector icons elsewhere."""
from functools import lru_cache
import ctypes
from ctypes import c_char_p, c_uint64, c_void_p
import os
from pathlib import Path
import sys
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter, QPen, QFont, QPainterPath

_SF_SYMBOLS = {
    'library': 'music.note.list',
    'home': 'house',
    'phone': 'iphone',
    'usb': 'cable.connector',
    'upload': 'arrow.up.circle',
    'download': 'arrow.down.circle',
    'pulse': 'waveform.path.ecg',
    'pause': 'pause.fill',
    'history': 'clock.arrow.circlepath',
    'file': 'doc',
    'tag': 'tag',
    'image': 'photo',
    'sun': 'sun.max',
    'globe': 'globe',
    'info': 'info.circle',
    'settings': 'gearshape',
    'plus': 'plus',
    'refresh': 'arrow.clockwise',
    'copy': 'doc.on.doc',
    'folder': 'folder',
    'up': 'chevron.up',
    'trash': 'trash',
    'close': 'xmark',
    'music': 'music.note',
    'search': 'magnifyingglass',
}

_MAC_SYMBOL_RT = None


def _mac_symbol_rt():
    global _MAC_SYMBOL_RT
    if _MAC_SYMBOL_RT is not None:
        return _MAC_SYMBOL_RT
    if sys.platform != 'darwin' or os.environ.get('QT_QPA_PLATFORM', '').casefold() in {'offscreen', 'minimal', 'vnc', 'linuxfb'}:
        _MAC_SYMBOL_RT = False
        return False
    try:
        objc = ctypes.CDLL('/usr/lib/libobjc.A.dylib')
        ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
        objc.objc_getClass.argtypes = [c_char_p]
        objc.objc_getClass.restype = c_void_p
        objc.sel_registerName.argtypes = [c_char_p]
        objc.sel_registerName.restype = c_void_p
        addr = ctypes.cast(objc.objc_msgSend, c_void_p).value
        _MAC_SYMBOL_RT = {
            'objc': objc,
            'ptr': ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p)(addr),
            'ptr_bytes': ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_char_p)(addr),
            'ptr_ptr_ptr': ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_void_p, c_void_p)(addr),
            'uint64': ctypes.CFUNCTYPE(c_uint64, c_void_p, c_void_p)(addr),
        }
    except Exception:
        _MAC_SYMBOL_RT = False
    return _MAC_SYMBOL_RT


@lru_cache(maxsize=64)
def _sf_symbol_mask(symbol_name: str, size: int) -> QPixmap | None:
    rt = _mac_symbol_rt()
    if not rt:
        return None
    try:
        objc = rt['objc']
        ns_string_cls = objc.objc_getClass(b'NSString')
        ns_image_cls = objc.objc_getClass(b'NSImage')
        if not ns_string_cls or not ns_image_cls:
            return None
        name_obj = rt['ptr_bytes'](ns_string_cls, objc.sel_registerName(b'stringWithUTF8String:'), symbol_name.encode('utf-8'))
        image = rt['ptr_ptr_ptr'](ns_image_cls, objc.sel_registerName(b'imageWithSystemSymbolName:accessibilityDescription:'), name_obj, None)
        if not image:
            return None
        tiff_data = rt['ptr'](image, objc.sel_registerName(b'TIFFRepresentation'))
        if not tiff_data:
            return None
        length = int(rt['uint64'](tiff_data, objc.sel_registerName(b'length')))
        bytes_ptr = rt['ptr'](tiff_data, objc.sel_registerName(b'bytes'))
        if not bytes_ptr or length <= 0:
            return None
        raw = ctypes.string_at(bytes_ptr, length)
        pix = QPixmap()
        if not pix.loadFromData(raw):
            return None
        target = size * 2
        scaled = pix.scaled(target, target, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(2)
        return scaled
    except Exception:
        return None


@lru_cache(maxsize=1)
def app_icon():
    """The approved Encuentro artwork, shared by all app-brand surfaces."""
    icon = QIcon(str(Path(__file__).with_name('assets') / 'tupaq.png'))
    if icon.isNull():
        raise RuntimeError('TUPAQ brand icon is missing or unreadable')
    return icon


def line_icon(kind, color='#6e6e73', size=18):
    symbol_name = _SF_SYMBOLS.get(kind)
    if symbol_name:
        mask = _sf_symbol_mask(symbol_name, size)
        if mask is not None and not mask.isNull():
            image = QPixmap(size * 2, size * 2)
            image.setDevicePixelRatio(2)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            ind = mask.deviceIndependentSize()
            p.drawPixmap(QPointF((size - ind.width()) / 2, (size - ind.height()) / 2), mask)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            p.fillRect(QRectF(0, 0, size, size), QColor(color))
            p.end()
            return QIcon(image)

    image = QPixmap(size * 2, size * 2)
    image.setDevicePixelRatio(2)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    p.setPen(QPen(QColor(color), 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if kind == 'home':
        p.drawPolyline([QPointF(3, 11), QPointF(12, 3), QPointF(21, 11)])
        p.drawPolyline([QPointF(5, 10), QPointF(5, 20.5), QPointF(10, 20.5), QPointF(10, 14), QPointF(14, 14), QPointF(14, 20.5), QPointF(19, 20.5), QPointF(19, 10)])
    elif kind == 'library':
        for y in (6.5, 11.5, 16.5):
            p.drawPolyline([QPointF(3.5, y), QPointF(12, y - 3.5), QPointF(20.5, y), QPointF(12, y + 3.5), QPointF(3.5, y)])
    elif kind in ('phone', 'usb'):
        p.drawRoundedRect(QRectF(7.2, 2.5, 9.6, 19), 2.2, 2.2)
        p.drawLine(QPointF(10.5, 5.2), QPointF(13.5, 5.2))
        p.drawPoint(QPointF(12, 18.6))
        if kind == 'usb':
            p.drawLine(QPointF(3.2, 9), QPointF(3.2, 16))
            p.drawLine(QPointF(3.2, 16), QPointF(6, 16))
    elif kind in ('upload', 'download'):
        y1, y2 = (16, 4.5) if kind == 'upload' else (4.5, 16)
        p.drawLine(QPointF(12, y1), QPointF(12, y2))
        dy = 3.8 if kind == 'upload' else -3.8
        p.drawLine(QPointF(12, y2), QPointF(8.2, y2 + dy))
        p.drawLine(QPointF(12, y2), QPointF(15.8, y2 + dy))
        p.drawPolyline([QPointF(4.5, 17), QPointF(4.5, 20.5), QPointF(19.5, 20.5), QPointF(19.5, 17)])
    elif kind == 'pulse':
        p.drawPolyline([QPointF(2.5, 12), QPointF(7, 12), QPointF(10, 4.5), QPointF(14, 19.5), QPointF(17, 12), QPointF(21.5, 12)])
    elif kind == 'pause':
        p.drawLine(QPointF(8.5, 5.5), QPointF(8.5, 18.5))
        p.drawLine(QPointF(15.5, 5.5), QPointF(15.5, 18.5))
    elif kind == 'history':
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 0, 300 * 16)
        p.drawLine(QPointF(12, 7.5), QPointF(12, 12))
        p.drawLine(QPointF(12, 12), QPointF(15.5, 13.8))
    elif kind == 'file':
        p.drawPolyline([QPointF(6.5, 2.5), QPointF(14, 2.5), QPointF(18.5, 7), QPointF(18.5, 21.5), QPointF(6.5, 21.5), QPointF(6.5, 2.5)])
        p.drawPolyline([QPointF(14, 2.5), QPointF(14, 7.5), QPointF(18.5, 7.5)])
    elif kind == 'tag':
        p.drawPolyline([QPointF(3.5, 3.5), QPointF(12, 3.5), QPointF(21, 12.5), QPointF(12.5, 21), QPointF(3.5, 12), QPointF(3.5, 3.5)])
        p.drawEllipse(QRectF(6.5, 6.5, 2.8, 2.8))
    elif kind == 'image':
        p.drawRoundedRect(QRectF(3.5, 3.5, 17, 17), 2.5, 2.5)
        p.drawEllipse(QRectF(6.5, 6.5, 2.6, 2.6))
        p.drawPolyline([QPointF(4.5, 17.5), QPointF(10, 12), QPointF(14, 15.8), QPointF(17.5, 12.2), QPointF(20.5, 15)])
    elif kind == 'sun':
        p.drawEllipse(QRectF(7.5, 7.5, 9, 9))
        for a, b, c, d in [(12, 2, 12, 4.5), (12, 19.5, 12, 22), (2, 12, 4.5, 12), (19.5, 12, 22, 12), (4.8, 4.8, 6.6, 6.6), (17.4, 17.4, 19.2, 19.2), (4.8, 19.2, 6.6, 17.4), (17.4, 6.6, 19.2, 4.8)]:
            p.drawLine(QPointF(a, b), QPointF(c, d))
    elif kind == 'globe':
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        p.drawEllipse(QRectF(8, 3.5, 8, 17))
        p.drawLine(QPointF(3.5, 12), QPointF(20.5, 12))
    elif kind == 'info':
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        p.drawPoint(QPointF(12, 7.5))
        p.drawLine(QPointF(12, 11), QPointF(12, 16.5))
    elif kind == 'settings':
        for y, x in [(6.5, 8.5), (12, 15.5), (17.5, 10)]:
            p.drawLine(QPointF(3.5, y), QPointF(20.5, y))
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x, y), 2.0, 2.0)
            p.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == 'plus':
        p.drawLine(QPointF(6.5, 12), QPointF(17.5, 12))
        p.drawLine(QPointF(12, 6.5), QPointF(12, 17.5))
    elif kind == 'refresh':
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 35 * 16, 280 * 16)
        p.drawPolyline([QPointF(15, 3.5), QPointF(19.5, 4.5), QPointF(19.5, 9)])
    elif kind == 'copy':
        p.drawRoundedRect(QRectF(8.2, 7.2, 11.3, 13.3), 2, 2)
        p.drawPolyline([QPointF(5.5, 16), QPointF(4, 16), QPointF(4, 3.5), QPointF(14.5, 3.5)])
    elif kind == 'folder':
        p.drawPolyline([QPointF(3.5, 7.2), QPointF(3.5, 4.5), QPointF(9.8, 4.5), QPointF(11.8, 7.2), QPointF(20.5, 7.2), QPointF(20.5, 19.5), QPointF(3.5, 19.5), QPointF(3.5, 7.2), QPointF(20.5, 7.2)])
    elif kind == 'up':
        p.drawLine(QPointF(12, 18.5), QPointF(12, 5.5))
        p.drawPolyline([QPointF(6.5, 11), QPointF(12, 5.5), QPointF(17.5, 11)])
    elif kind == 'trash':
        p.drawLine(QPointF(4.5, 6.5), QPointF(19.5, 6.5))
        p.drawRoundedRect(QRectF(7, 6.5, 10, 14), 1.5, 1.5)
        p.drawLine(QPointF(9.5, 3.8), QPointF(14.5, 3.8))
        p.drawLine(QPointF(10.2, 10), QPointF(10.2, 16.8))
        p.drawLine(QPointF(13.8, 10), QPointF(13.8, 16.8))
    elif kind == 'close':
        p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
        p.drawLine(QPointF(6.5, 17.5), QPointF(17.5, 6.5))
    elif kind == 'search':
        p.drawEllipse(QRectF(4.2, 4.2, 11.8, 11.8))
        p.drawLine(QPointF(14.6, 14.6), QPointF(19.6, 19.6))
    elif kind == 'music':
        p.drawLine(QPointF(9.5, 16.5), QPointF(9.5, 6))
        p.drawLine(QPointF(9.5, 6), QPointF(18.5, 4.2))
        p.drawLine(QPointF(18.5, 4.2), QPointF(18.5, 14.8))
        p.drawEllipse(QRectF(5.0, 14.6, 4.4, 3.8))
        p.drawEllipse(QRectF(14.1, 12.8, 4.4, 3.8))
    else:
        font = QFont()
        font.setPixelSize(20)
        p.setFont(font)
        p.drawText(QRectF(0, 0, 24, 24), Qt.AlignmentFlag.AlignCenter, '♪')
    p.end()
    return QIcon(image)


def rounded_cover(source, size=120, radius=12):
    output = QPixmap(size * 2, size * 2)
    output.setDevicePixelRatio(2)
    output.fill(Qt.GlobalColor.transparent)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(clip)
    edge = min(source.width(), source.height())
    painter.drawPixmap(QRectF(0, 0, size, size), source, QRectF((source.width() - edge) / 2, (source.height() - edge) / 2, edge, edge))
    painter.end()
    return output


def table_cover(source, size=30):
    return QIcon(rounded_cover(source, size=size, radius=6))


def music_placeholder_icon(background, border, foreground, size=30):
    output = QPixmap(size * 2, size * 2)
    output.setDevicePixelRatio(2)
    output.fill(Qt.GlobalColor.transparent)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(border), 0.8))
    painter.setBrush(QColor(background))
    painter.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 6, 6)
    painter.setPen(QColor(foreground))
    font = QFont()
    font.setPixelSize(round(size * 0.52))
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, '♪')
    painter.end()
    return QIcon(output)
