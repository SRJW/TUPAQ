"""Clean Tahoe 26 window surface: native OS glass under functional sidebar, crisp canvas under content."""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget


class Atmosphere(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.dark = True
        self.mood = 3
        self.native_glass = False
        self.reduced = False
        self.sidebar_rect = None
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

        # Clean sober Tahoe canvas (never brown/purple gradients, never pure #000000 in dark).
        content_color = QColor('#1E1E20' if self.dark else '#FFFFFF')
        sidebar_color = QColor('#262629' if self.dark else '#F3F3F6')

        if self.native_glass and not self.reduced:
            # Leave window frame & sidebar region clear so native macOS NSGlassEffectView / Win11 Mica shows through,
            # while content area remains sober and legible.
            if self.sidebar_rect and self.sidebar_rect.isValid():
                path = QPainterPath()
                path.addRect(QRectF(self.rect()))
                side = QPainterPath()
                side.addRoundedRect(QRectF(self.sidebar_rect), 16, 16)
                p.fillPath(path.subtracted(side), content_color)
            else:
                p.fillRect(self.rect(), content_color)
        else:
            p.fillRect(self.rect(), content_color)
            if self.sidebar_rect and self.sidebar_rect.isValid():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sidebar_color)
                p.drawRoundedRect(QRectF(self.sidebar_rect), 14, 14)

        p.end()
        return pix
