"""Native system typography aligned across macOS (SF Pro) and Windows 11 (Segoe UI Variable)."""
import sys
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo

SF_FAMILIES = ('SF Pro Text', 'SF Pro', 'SF Pro Display', 'SF UI Text', 'SF UI Display')
WIN_FAMILIES = ('Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI')


def css_family(family):
    return family.replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ').replace('\r', ' ')


def configure(app, path=None, family=None):
    # Ignore legacy file/family preferences, including installed Mori fonts.
    old = getattr(app, 'typography_font_id', None)
    if old is not None:
        QFontDatabase.removeApplicationFont(old)
    app.typography_font_id = None
    app.typography_font_path = None
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    if sys.platform == 'win32':
        installed = set(QFontDatabase.families())
        local_sf = [name for name in SF_FAMILIES if name in installed]
        font.setFamilies(local_sf + ['Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI', font.family()])
        font.setPointSizeF(max(10.0, font.pointSizeF()))
    elif sys.platform != 'darwin':
        font.setPointSizeF(max(10.0, font.pointSizeF()))
    font.setWeight(QFont.Weight.Normal)
    font.setStretch(QFont.Stretch.Unstretched)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100)
    font.setKerning(True)
    app.setFont(font)
    actual = QFontInfo(app.font()).family()
    apple = sys.platform in ('darwin', 'win32') and (actual in SF_FAMILIES or actual.startswith(('.SF', 'SF Pro', '.AppleSystemUIFont')))
    status = ('San Francisco' if apple else actual) + ' · fuente del sistema'
    app.typography_family = actual
    app.typography_status = status
    app.typography_is_apple = apple
    app.typography_is_mori = False  # Read-only compatibility with older preference/test clients.
    return status
