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
        from PySide6.QtGui import QPixmap, QLinearGradient, QRadialGradient, QBrush
        pix = QPixmap(size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(size.width()), float(size.height())

        # DriverHub-style canvas: deep tinted base with soft emerald glows; every panel floats above it as a card.
        if self.dark:
            base_top, base_bottom = QColor('#0d1312'), QColor('#080b0b')
            glow = QColor(24, 190, 124, 46)
            glow2 = QColor(24, 190, 124, 24)
        else:
            base_top, base_bottom = QColor('#f4f8f6'), QColor('#e9f1ed')
            glow = QColor(52, 211, 153, 70)
            glow2 = QColor(110, 231, 183, 42)
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, base_top)
        grad.setColorAt(1.0, base_bottom)
        p.fillRect(QRectF(0, 0, w, h), QBrush(grad))
        for cx, cy, radius, color in ((w * 0.02, h * 1.02, max(w, h) * 0.62, glow), (w * 0.98, h * -0.05, max(w, h) * 0.5, glow2)):
            radial = QRadialGradient(cx, cy, radius)
            transparent = QColor(color)
            transparent.setAlpha(0)
            radial.setColorAt(0.0, color)
            radial.setColorAt(1.0, transparent)
            p.fillRect(QRectF(0, 0, w, h), QBrush(radial))

        if self.sidebar_rect and self.sidebar_rect.isValid():
            rect = QRectF(self.sidebar_rect)
            card = QColor(255, 255, 255, 12) if self.dark else QColor(255, 255, 255, 170)
            edge = QColor(255, 255, 255, 26) if self.dark else QColor(0, 0, 0, 20)
            if self.dark:
                backing = QColor(16, 22, 21)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(backing)
                p.drawRoundedRect(rect, 22, 22)
            p.setPen(QPen(edge, 1.0))
            p.setBrush(card)
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 22, 22)

        p.end()
        return pix
