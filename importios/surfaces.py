"""Finder/Apple Music Tahoe 26 surfaces: edge-to-edge #262627/#FFFFFF canvas, glass cutouts, and Mica top depth."""
import sys
from PySide6.QtCore import Qt, QRect, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


class Atmosphere(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.dark = True
        self.mood = 3
        self.native_glass = False
        self.reduced = False
        self.sidebar_rect = None
        self.glass_rects = []
        self.header_bottom = 0
        self.cache = None
        self.artwork = None
        self.artwork_key = None
        self.setObjectName('shell')

    def set_scene(self, dark, mood, native_glass=False):
        if (self.dark, self.mood, self.native_glass) != (dark, mood, bool(native_glass)):
            self.dark, self.mood, self.native_glass = dark, mood, bool(native_glass)
            self.cache = None
            self.update()

    def set_reduced(self, reduced):
        if self.reduced != bool(reduced):
            self.reduced = bool(reduced)
            self.cache = None
            self.update()

    def set_sidebar_rect(self, rect):
        if rect != self.sidebar_rect:
            self.sidebar_rect = rect
            self.cache = None
            self.update()

    def set_glass_rects(self, rects):
        cleaned = [(QRect(r), float(rad)) for r, rad in rects if r.isValid() and not r.isEmpty()]
        if cleaned != self.glass_rects:
            self.glass_rects = cleaned
            self.cache = None
            self.update()

    def set_header_bottom(self, y):
        y = max(0, int(y))
        if y != self.header_bottom:
            self.header_bottom = y
            self.cache = None
            self.update()

    def set_artwork(self, image=None, key=None):
        # Content-focused Tahoe 26 layout never bleeds full-window blurred album art behind tables.
        self.artwork = None
        self.artwork_key = None

    def paintEvent(self, event):
        size = self.size()
        if size.isEmpty():
            return
        if self.cache is None or self.cache.size() != size:
            self.cache = self._render(size)
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.cache)

    def _render(self, size):
        from PySide6.QtGui import QPixmap
        pix = QPixmap(size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Exact Finder & Apple Music Tahoe 26 canvas (`#262627` dark / `#FFFFFF` light) without boxy content borders.
        content_color = QColor('#262627' if self.dark else '#FFFFFF')
        sidebar_fallback = QColor('#1E1E20' if self.dark else '#F2F2F6')

        cutouts = QPainterPath()
        if self.native_glass and not self.reduced:
            if self.sidebar_rect and self.sidebar_rect.isValid():
                cutouts.addRoundedRect(QRectF(self.sidebar_rect), 16, 16)
            for rect, radius in self.glass_rects:
                cutouts.addRoundedRect(QRectF(rect), radius, radius)

        full_rect = QRectF(self.rect())
        if self.native_glass and not self.reduced and sys.platform == 'win32' and self.header_bottom > 0:
            # Windows 11 Mica warms the top header chrome while keeping the content canvas crisp.
            header_rect = QRectF(0, 0, self.width(), min(self.height(), self.header_bottom))
            body_rect = QRectF(0, header_rect.bottom(), self.width(), max(0, self.height() - header_rect.bottom()))
            win_chrome = QColor(34, 34, 36, 198) if self.dark else QColor(246, 246, 249, 208)
            hp = QPainterPath()
            hp.addRect(header_rect)
            bp = QPainterPath()
            bp.addRect(body_rect)
            if not cutouts.isEmpty():
                hp = hp.subtracted(cutouts)
                bp = bp.subtracted(cutouts)
            p.fillPath(hp, win_chrome)
            p.fillPath(bp, content_color)
        else:
            canvas = QPainterPath()
            canvas.addRect(full_rect)
            if not cutouts.isEmpty():
                canvas = canvas.subtracted(cutouts)
            p.fillPath(canvas, content_color)

        # Fallback floating sidebar glass capsule when OS backdrop is reduced/offscreen.
        if not (self.native_glass and not self.reduced) and self.sidebar_rect and self.sidebar_rect.isValid():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sidebar_fallback)
            p.drawRoundedRect(QRectF(self.sidebar_rect), 16, 16)
            edge = QColor(255, 255, 255, 26) if self.dark else QColor(0, 0, 0, 16)
            p.setPen(QPen(edge, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.sidebar_rect).adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)

        p.end()
        return pix
