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
        sidebar_fallback = QColor('#1D1E22' if self.dark else '#ECF1F8')

        has_sidebar = bool(self.sidebar_rect and self.sidebar_rect.isValid())
        sidebar_flush = has_sidebar and self.sidebar_rect.x() <= 1 and self.sidebar_rect.y() <= 1
        sidebar_r = 0.0 if sidebar_flush else 16.0

        cutouts = QPainterPath()
        if self.native_glass and not self.reduced:
            if has_sidebar:
                if sidebar_r > 0:
                    cutouts.addRoundedRect(QRectF(self.sidebar_rect), sidebar_r, sidebar_r)
                else:
                    cutouts.addRect(QRectF(self.sidebar_rect))
            for rect, radius in self.glass_rects:
                cutouts.addRoundedRect(QRectF(rect), radius, radius)

        full_rect = QRectF(self.rect())
        canvas = QPainterPath()
        canvas.addRect(full_rect)
        if not cutouts.isEmpty():
            canvas = canvas.subtracted(cutouts)
        p.fillPath(canvas, content_color)

        # Fallback flush sidebar fill when OS native backdrop is reduced or offscreen.
        if not (self.native_glass and not self.reduced) and has_sidebar:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sidebar_fallback)
            if sidebar_r > 0:
                p.drawRoundedRect(QRectF(self.sidebar_rect), sidebar_r, sidebar_r)
            else:
                p.drawRect(QRectF(self.sidebar_rect))

        if has_sidebar:
            edge = QColor(255, 255, 255, 22) if self.dark else QColor(0, 0, 0, 20)
            p.setPen(QPen(edge, 1.0))
            if sidebar_flush:
                x = float(self.sidebar_rect.right()) + 0.5
                p.drawLine(int(x), 0, int(x), self.height())
            elif not (self.native_glass and not self.reduced):
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(self.sidebar_rect).adjusted(0.5, 0.5, -0.5, -0.5), sidebar_r, sidebar_r)

        p.end()
        return pix
