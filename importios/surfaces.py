"""Tahoe 26 layered window surfaces: native OS glass cutouts, depth-separated header chrome, and crisp content plane."""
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

        # Depth-separated Tahoe 26 planes:
        # 1. Window shell / chrome backdrop (deeper & softly translucent over Win11 Mica)
        # 2. Content surface (calm, legible `#1D1D20` dark / `#FFFFFF` light)
        if self.native_glass and not self.reduced and sys.platform == 'win32':
            chrome_color = QColor(20, 20, 23, 190) if self.dark else QColor(244, 244, 247, 204)
        else:
            chrome_color = QColor('#161618' if self.dark else '#F4F4F7')
        content_color = QColor('#1D1D20' if self.dark else '#FFFFFF')
        sidebar_fallback = QColor('#232327' if self.dark else '#EFEFF4')

        full_rect = QRectF(self.rect())
        cutouts = QPainterPath()
        if self.native_glass and not self.reduced:
            if self.sidebar_rect and self.sidebar_rect.isValid():
                cutouts.addRoundedRect(QRectF(self.sidebar_rect), 16, 16)
            for rect, radius in self.glass_rects:
                cutouts.addRoundedRect(QRectF(rect), radius, radius)

        # Paint chrome/shell base minus transparent native-glass cutouts
        base_path = QPainterPath()
        base_path.addRect(full_rect)
        if not cutouts.isEmpty():
            base_path = base_path.subtracted(cutouts)
        p.fillPath(base_path, chrome_color)

        # Paint elevated content area starting to the right of sidebar and below header chrome when defined
        content_left = (self.sidebar_rect.right() + 9) if (self.sidebar_rect and self.sidebar_rect.isValid()) else 0
        content_top = self.header_bottom if self.header_bottom > 0 else 0
        if content_left < self.width() and content_top < self.height():
            content_rect = QRectF(content_left, content_top, self.width() - content_left - 8, self.height() - content_top - 8)
            if content_rect.width() > 40 and content_rect.height() > 40:
                content_path = QPainterPath()
                content_path.addRoundedRect(content_rect, 12, 12)
                if not cutouts.isEmpty():
                    content_path = content_path.subtracted(cutouts)
                p.fillPath(content_path, content_color)
                rim = QColor(255, 255, 255, 16) if self.dark else QColor(0, 0, 0, 14)
                p.setPen(QPen(rim, 1.0))
                p.drawRoundedRect(content_rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        # Fallback sidebar backing when OS glass is offscreen / unavailable / reduced
        if not (self.native_glass and not self.reduced) and self.sidebar_rect and self.sidebar_rect.isValid():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sidebar_fallback)
            p.drawRoundedRect(QRectF(self.sidebar_rect), 16, 16)
            edge = QColor(255, 255, 255, 20) if self.dark else QColor(0, 0, 0, 14)
            p.setPen(QPen(edge, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.sidebar_rect).adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)

        p.end()
        return pix
