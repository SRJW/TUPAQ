"""Official OS backdrop materials: macOS 26 NSGlassEffectView/NSGlassEffectContainerView and Win11 Mica/Acrylic."""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import c_bool, c_char_p, c_double, c_int, c_int64, c_uint64, c_void_p

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtWidgets import QWidget


def _is_offscreen_platform() -> bool:
    platform = os.environ.get('QT_QPA_PLATFORM', '').casefold()
    return platform in {'offscreen', 'minimal', 'vnc', 'linuxfb'}


# ---------------------------------------------------------------------------
# Windows 11 DWM (Mica base window + Acrylic transient popups)
# ---------------------------------------------------------------------------

DWMWA_USE_HOSTBACKDROPBRUSH = 17
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_CAPTION_COLOR = 35
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWA_COLOR_DEFAULT = 0xFFFFFFFF

DWMWCP_DEFAULT = 0
DWMWCP_ROUND = 2

DWMSBT_AUTO = 0
DWMSBT_NONE = 1
DWMSBT_MAINWINDOW = 2       # Mica (long-lived application window backdrop)
DWMSBT_TRANSIENTWINDOW = 3  # Desktop Acrylic (transient menus/popups/toolbars)
DWMSBT_TABBEDWINDOW = 4     # Mica Alt


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ('cxLeftWidth', c_int),
        ('cxRightWidth', c_int),
        ('cyTopHeight', c_int),
        ('cyBottomHeight', c_int),
    ]


def _dwmapi():
    if sys.platform != 'win32':
        return None
    try:
        if sys.getwindowsversion().build < 22621:
            return None
        return ctypes.windll.dwmapi
    except Exception:
        return None


def apply_windows_glass(window: QWidget, *, dark: bool, reduced: bool = False, caption: int | None = None) -> bool:
    """Apply Windows 11 Mica base backdrop to the main window (never full-window Acrylic)."""
    if sys.platform != 'win32' or _is_offscreen_platform() or not window.isVisible():
        return False
    dwm = _dwmapi()
    if dwm is None:
        return False
    try:
        hwnd = int(window.winId())
        if not hwnd:
            return False
        dark_val = c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        host_backdrop = c_int(0 if reduced else 1)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_USE_HOSTBACKDROPBRUSH, ctypes.byref(host_backdrop), ctypes.sizeof(host_backdrop))
        caption_default = c_int(-1 if caption is None else caption)  # default 0xFFFFFFFF or a COLORREF (0x00BBGGRR)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_CAPTION_COLOR, ctypes.byref(caption_default), ctypes.sizeof(caption_default))
        corner = c_int(DWMWCP_ROUND)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), ctypes.sizeof(corner))
        backdrop = c_int(DWMSBT_NONE if reduced else DWMSBT_MAINWINDOW)
        rc = dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        margins = _MARGINS(0, 0, 0, 0) if reduced else _MARGINS(-1, -1, -1, -1)
        rc_margin = dwm.DwmExtendFrameIntoClientArea(c_void_p(hwnd), ctypes.byref(margins))
        return rc == 0 and rc_margin == 0
    except Exception:
        return False


def apply_windows_popup_acrylic(popup: QWidget, *, dark: bool, reduced: bool = False) -> bool:
    """Apply Windows 11 Desktop Acrylic material to transient popups, menus, and floating sheets."""
    if sys.platform != 'win32' or _is_offscreen_platform() or not popup.isVisible():
        return False
    dwm = _dwmapi()
    if dwm is None:
        return False
    try:
        hwnd = int(popup.winId())
        if not hwnd:
            return False
        dark_val = c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        corner = c_int(DWMWCP_ROUND)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), ctypes.sizeof(corner))
        backdrop = c_int(DWMSBT_NONE if reduced else DWMSBT_TRANSIENTWINDOW)
        rc = dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        return rc == 0
    except Exception:
        return False


def clear_windows_glass(window: QWidget, *, dark: bool = True) -> bool:
    """Restore standard opaque Windows DWM frame."""
    if sys.platform != 'win32' or _is_offscreen_platform():
        return False
    dwm = _dwmapi()
    if dwm is None:
        return False
    try:
        hwnd = int(window.winId())
        if not hwnd:
            return False
        dark_val = c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        backdrop = c_int(DWMSBT_NONE)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        margins = _MARGINS(0, 0, 0, 0)
        dwm.DwmExtendFrameIntoClientArea(c_void_p(hwnd), ctypes.byref(margins))
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# macOS 26 Tahoe AppKit (NSGlassEffectContainerView + NSGlassEffectView)
# ---------------------------------------------------------------------------

_NS_WINDOW_BELOW = -1
_NS_VIEW_WIDTH_SIZABLE = 2
_NS_VIEW_HEIGHT_SIZABLE = 16
_NS_FULL_SIZE_CONTENT_VIEW_MASK = 1 << 15
_NS_WINDOW_TITLE_VISIBLE = 0
_NS_WINDOW_TITLE_HIDDEN = 1
_NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW = 0
_NS_VISUAL_EFFECT_BLENDING_WITHIN_WINDOW = 1
_NS_VISUAL_EFFECT_STATE_ACTIVE = 1
_NS_VISUAL_EFFECT_MATERIAL_POPOVER = 6
_NS_VISUAL_EFFECT_MATERIAL_SIDEBAR = 7
_NS_VISUAL_EFFECT_MATERIAL_HEADER_VIEW = 10


class _NSPoint(ctypes.Structure):
    _fields_ = [('x', c_double), ('y', c_double)]


class _NSSize(ctypes.Structure):
    _fields_ = [('width', c_double), ('height', c_double)]


class _NSRect(ctypes.Structure):
    _fields_ = [('origin', _NSPoint), ('size', _NSSize)]


def _ns_rect(x: float, y: float, w: float, h: float) -> _NSRect:
    return _NSRect(_NSPoint(float(x), float(y)), _NSSize(max(1.0, float(w)), max(1.0, float(h))))


class _ObjCRuntime:
    """Zero-dependency ctypes bridge over Apple libobjc + AppKit (arm64 & x86_64 safe)."""

    def __init__(self):
        self.objc = ctypes.CDLL('/usr/lib/libobjc.A.dylib')
        self.appkit = ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
        self.foundation = ctypes.CDLL('/System/Library/Frameworks/Foundation.framework/Foundation')

        self.objc.objc_getClass.argtypes = [c_char_p]
        self.objc.objc_getClass.restype = c_void_p
        self.objc.sel_registerName.argtypes = [c_char_p]
        self.objc.sel_registerName.restype = c_void_p

        addr = ctypes.cast(self.objc.objc_msgSend, c_void_p).value
        self._ptr = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p)(addr)
        self._ptr_ptr = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_void_p)(addr)
        self._ptr_bytes = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_char_p)(addr)
        self._ptr_rect = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, _NSRect)(addr)
        self._ptr_rgba = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_double, c_double, c_double, c_double)(addr)
        self._bool_ptr = ctypes.CFUNCTYPE(c_bool, c_void_p, c_void_p, c_void_p)(addr)
        self._uint64 = ctypes.CFUNCTYPE(c_uint64, c_void_p, c_void_p)(addr)
        self._void = ctypes.CFUNCTYPE(None, c_void_p, c_void_p)(addr)
        self._void_bool = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, c_bool)(addr)
        self._void_ptr = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, c_void_p)(addr)
        self._void_int64 = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, c_int64)(addr)
        self._void_uint64 = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, c_uint64)(addr)
        self._void_double = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, c_double)(addr)
        self._void_rect = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, _NSRect)(addr)
        self._void_addsub = ctypes.CFUNCTYPE(None, c_void_p, c_void_p, c_void_p, c_int64, c_void_p)(addr)

    def cls(self, name: str) -> int | None:
        return self.objc.objc_getClass(name.encode('ascii'))

    def sel(self, name: str) -> int:
        return self.objc.sel_registerName(name.encode('ascii'))

    def responds(self, obj: int, selector: str) -> bool:
        return bool(obj and self._bool_ptr(obj, self.sel('respondsToSelector:'), self.sel(selector)))

    def nsstring(self, text: str) -> int:
        cls = self.cls('NSString')
        return self._ptr_bytes(cls, self.sel('stringWithUTF8String:'), text.encode('utf-8'))

    def nscolor(self, r: float, g: float, b: float, a: float) -> int:
        cls = self.cls('NSColor')
        return self._ptr_rgba(cls, self.sel('colorWithRed:green:blue:alpha:'), r, g, b, a)


def _create_glass_container(rt: _ObjCRuntime, frame: _NSRect, *, spacing: float = 8.0) -> int | None:
    """Create NSGlassEffectContainerView on macOS 26+ to cleanly merge adjacent glass zones."""
    container_cls = rt.cls('NSGlassEffectContainerView')
    if not container_cls:
        return None
    alloc = rt._ptr(container_cls, rt.sel('alloc'))
    view = rt._ptr_rect(alloc, rt.sel('initWithFrame:'), frame)
    if not view:
        return None
    if rt.responds(view, 'setSpacing:'):
        rt._void_double(view, rt.sel('setSpacing:'), float(spacing))
    rt._void_uint64(view, rt.sel('setAutoresizingMask:'), _NS_VIEW_WIDTH_SIZABLE | _NS_VIEW_HEIGHT_SIZABLE)
    rt._void_bool(view, rt.sel('setWantsLayer:'), True)
    return view


def _create_macos_glass_view(
    rt: _ObjCRuntime,
    frame: _NSRect,
    *,
    corner_radius: float = 14.0,
    style: int = 0,
    interactive: bool = False,
    variant: int | None = None,
    tint_rgba: tuple[float, float, float, float] | None = None,
    material: int = _NS_VISUAL_EFFECT_MATERIAL_SIDEBAR,
    blending: int = _NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW,
) -> int | None:
    """Create official NSGlassEffectView (macOS 26+) or NSVisualEffectView fallback."""
    glass_cls = rt.cls('NSGlassEffectView')
    if glass_cls:
        alloc = rt._ptr(glass_cls, rt.sel('alloc'))
        glass = rt._ptr_rect(alloc, rt.sel('initWithFrame:'), frame)
        if glass:
            if rt.responds(glass, 'setCornerRadius:'):
                rt._void_double(glass, rt.sel('setCornerRadius:'), float(corner_radius))
            if rt.responds(glass, 'setStyle:'):
                rt._void_int64(glass, rt.sel('setStyle:'), int(style))
            if rt.responds(glass, 'setEffectIsInteractive:'):
                rt._void_bool(glass, rt.sel('setEffectIsInteractive:'), bool(interactive))
            if variant is not None and rt.responds(glass, 'set_variant:'):
                rt._void_int64(glass, rt.sel('set_variant:'), int(variant))
            if rt.responds(glass, 'setTintColor:'):
                tint = rt.nscolor(*tint_rgba) if tint_rgba else None
                rt._void_ptr(glass, rt.sel('setTintColor:'), tint)
            rt._void_bool(glass, rt.sel('setWantsLayer:'), True)
            return glass

    vev_cls = rt.cls('NSVisualEffectView')
    if not vev_cls:
        return None
    alloc = rt._ptr(vev_cls, rt.sel('alloc'))
    view = rt._ptr_rect(alloc, rt.sel('initWithFrame:'), frame)
    if not view:
        return None
    rt._void_int64(view, rt.sel('setMaterial:'), int(material))
    rt._void_int64(view, rt.sel('setBlendingMode:'), int(blending))
    rt._void_int64(view, rt.sel('setState:'), _NS_VISUAL_EFFECT_STATE_ACTIVE)
    rt._void_bool(view, rt.sel('setWantsLayer:'), True)
    if corner_radius > 0:
        layer = rt._ptr(view, rt.sel('layer'))
        if layer:
            rt._void_double(layer, rt.sel('setCornerRadius:'), float(corner_radius))
            rt._void_bool(layer, rt.sel('setMasksToBounds:'), True)
    return view


class _NativeGlassFilter(QObject):
    """Synchronize functional glass frames to Qt widgets without continuous repaint loops."""

    def __init__(self, controller: NativeGlassController):
        super().__init__(controller.window if isinstance(controller.window, QObject) else None)
        self.controller = controller

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.LayoutRequest):
            self.controller.sync_geometry()
        return super().eventFilter(watched, event)


class NativeGlassController:
    """Manages functional-zone native OS glass (macOS Tahoe 26 NSGlassEffectView + Windows 11 Mica)."""

    def __init__(self, window: QWidget):
        self.window = window
        self.active = False
        self.dark = True
        self.reduced = False
        self._rt: _ObjCRuntime | None = None
        self._glass_container: int | None = None
        self._panel_views: list[tuple[QWidget, int, float]] = []
        self._saved_mac: dict | None = None
        self._filter: _NativeGlassFilter | None = None

    def _runtime(self) -> _ObjCRuntime | None:
        if sys.platform != 'darwin' or _is_offscreen_platform():
            return None
        if self._rt is None:
            try:
                self._rt = _ObjCRuntime()
            except Exception:
                return None
        return self._rt

    def apply(self, *, dark: bool, reduced: bool = False, appearance_mode: int = 2, caption: int | None = None) -> bool:
        """Apply native OS backdrop materials. Content tables stay crisp and clean."""
        self.dark = dark
        self.reduced = reduced
        if _is_offscreen_platform():
            self.active = False
            return False

        if sys.platform == 'win32':
            self.active = apply_windows_glass(self.window, dark=dark, reduced=reduced, caption=caption)
            return self.active

        if sys.platform == 'darwin':
            if reduced:
                self.clear()
                return False
            return self._apply_macos(dark=dark, appearance_mode=appearance_mode)

        self.active = False
        return False

    def _apply_macos(self, *, dark: bool, appearance_mode: int) -> bool:
        if not self.window.isVisible():
            self.active = False
            return False
        rt = self._runtime()
        if rt is None:
            self.active = False
            return False
        try:
            root_view = int(self.window.winId())
            if not root_view:
                return False
            ns_window = rt._ptr(root_view, rt.sel('window'))
            if not ns_window:
                return False

            if self._saved_mac is None:
                mask = rt._uint64(ns_window, rt.sel('styleMask'))
                self._saved_mac = {'styleMask': mask}

            # Keep NSWindow opaque with matching Finder/Apple Music canvas color so Tahoe 26 rounded window corners
            # and traffic light backdrop remain intact while glass panels float cleanly inside the frame.
            rt._void_bool(ns_window, rt.sel('setOpaque:'), True)
            win_bg = rt.nscolor(0.149, 0.149, 0.153, 1.0) if dark else rt.nscolor(1.0, 1.0, 1.0, 1.0)
            rt._void_ptr(ns_window, rt.sel('setBackgroundColor:'), win_bg)

            mask = rt._uint64(ns_window, rt.sel('styleMask'))
            rt._void_uint64(ns_window, rt.sel('setStyleMask:'), mask | _NS_FULL_SIZE_CONTENT_VIEW_MASK)
            rt._void_bool(ns_window, rt.sel('setTitlebarAppearsTransparent:'), True)
            rt._void_int64(ns_window, rt.sel('setTitleVisibility:'), _NS_WINDOW_TITLE_HIDDEN)
            rt._void_bool(ns_window, rt.sel('setMovableByWindowBackground:'), True)

            app_cls = rt.cls('NSAppearance')
            if app_cls:
                if appearance_mode == 0:
                    rt._void_ptr(ns_window, rt.sel('setAppearance:'), None)
                else:
                    name = 'NSAppearanceNameDarkAqua' if dark else 'NSAppearanceNameAqua'
                    app_obj = rt._ptr_ptr(app_cls, rt.sel('appearanceNamed:'), rt.nsstring(name))
                    rt._void_ptr(ns_window, rt.sel('setAppearance:'), app_obj)

            superview = rt._ptr(root_view, rt.sel('superview'))
            host_parent = superview or rt._ptr(ns_window, rt.sel('contentView')) or root_view
            title_h = self._macos_titlebar_height()
            win_frame = _ns_rect(0, 0, float(self.window.width()), float(self.window.height() + title_h))

            if self._glass_container is None:
                glass_container = _create_glass_container(rt, win_frame, spacing=8.0)
                if glass_container:
                    rt._void_addsub(host_parent, rt.sel('addSubview:positioned:relativeTo:'), glass_container, _NS_WINDOW_BELOW, root_view if superview else None)
                    self._glass_container = glass_container
            target_parent = self._glass_container or host_parent

            sidebar_tint = (0.11, 0.12, 0.135, 0.64) if dark else (0.93, 0.955, 0.99, 0.44)
            toolbar_tint = (0.24, 0.24, 0.255, 0.62) if dark else (0.99, 0.99, 1.0, 0.72)

            if not self._panel_views:
                specs = []
                if hasattr(self.window, 'sidebar'):
                    specs.append((
                        self.window.sidebar,
                        0.0,
                        False,
                        sidebar_tint,
                        _NS_VISUAL_EFFECT_MATERIAL_SIDEBAR,
                        _NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW,
                    ))
                for widget in getattr(self.window, 'toolbar_glass_widgets', ()):
                    specs.append((
                        widget,
                        17.0,
                        True,  # effectIsInteractive enabled for floating toolbar glass capsules
                        toolbar_tint,
                        _NS_VISUAL_EFFECT_MATERIAL_HEADER_VIEW,
                        _NS_VISUAL_EFFECT_BLENDING_WITHIN_WINDOW,
                    ))
                for widget, radius, interactive, tint_rgba, mat, blending in specs:
                    rect = self._qt_widget_ns_rect(widget, title_h=title_h)
                    panel_glass = _create_macos_glass_view(
                        rt,
                        rect,
                        corner_radius=radius,
                        style=0,
                        interactive=interactive,
                        variant=None,
                        tint_rgba=tint_rgba,
                        material=mat,
                        blending=blending,
                    )
                    if panel_glass:
                        if target_parent == self._glass_container:
                            rt._void_ptr(target_parent, rt.sel('addSubview:'), panel_glass)
                        else:
                            rt._void_addsub(target_parent, rt.sel('addSubview:positioned:relativeTo:'), panel_glass, _NS_WINDOW_BELOW, root_view if superview else None)
                        self._panel_views.append((widget, panel_glass, radius))
                        if self._filter is None:
                            self._filter = _NativeGlassFilter(self)
                            self.window.installEventFilter(self._filter)
                        widget.installEventFilter(self._filter)
            else:
                for widget, panel_glass, _ in self._panel_views:
                    if panel_glass and rt.responds(panel_glass, 'setTintColor:'):
                        tint = sidebar_tint if widget is getattr(self.window, 'sidebar', None) else toolbar_tint
                        rt._void_ptr(panel_glass, rt.sel('setTintColor:'), rt.nscolor(*tint))

            self.active = bool(self._panel_views)
            self.sync_geometry()
            return self.active
        except Exception:
            self.active = False
            return False

    def _macos_titlebar_height(self) -> float:
        try:
            g = self.window.geometry()
            fg = self.window.frameGeometry()
            if g.isValid() and fg.isValid():
                return float(max(0, min(64, g.top() - fg.top())))
        except Exception:
            pass
        return 0.0

    def _qt_widget_ns_rect(self, widget: QWidget, *, title_h: float | None = None) -> _NSRect:
        pos = widget.mapTo(self.window, QPoint(0, 0))
        wh = float(self.window.height())
        w = float(widget.width())
        h = float(widget.height())
        if title_h is None:
            title_h = self._macos_titlebar_height()
        if widget is getattr(self.window, 'sidebar', None):
            # Edge-to-edge Finder-style sidebar spanning full window height behind traffic lights.
            return _ns_rect(float(pos.x()), 0.0, w, wh + max(0.0, float(title_h)))
        ns_y = wh - float(pos.y()) - h
        return _ns_rect(float(pos.x()), ns_y, w, h)

    def sync_geometry(self) -> None:
        if not self.active or self._rt is None:
            return
        rt = self._rt
        title_h = self._macos_titlebar_height()
        if self._glass_container:
            rt._void_rect(self._glass_container, rt.sel('setFrame:'), _ns_rect(0, 0, float(self.window.width()), float(self.window.height() + title_h)))
        for widget, glass_view, _ in self._panel_views:
            if glass_view:
                rt._void_bool(glass_view, rt.sel('setHidden:'), not widget.isVisible())
                if widget.isVisible():
                    rt._void_rect(glass_view, rt.sel('setFrame:'), self._qt_widget_ns_rect(widget, title_h=title_h))

    def clear(self) -> None:
        """Detach native glass views cleanly."""
        was_active = self.active
        self.active = False

        if sys.platform == 'win32':
            if was_active:
                clear_windows_glass(self.window, dark=self.dark)
            return

        if sys.platform == 'darwin' and self._rt is not None:
            rt = self._rt
            if self._filter is not None:
                self.window.removeEventFilter(self._filter)
                for widget, _, _ in self._panel_views:
                    try:
                        widget.removeEventFilter(self._filter)
                    except RuntimeError:
                        pass
                self._filter = None

            for _, view, _ in self._panel_views:
                try:
                    rt._void(view, rt.sel('removeFromSuperview'))
                    rt._void(view, rt.sel('release'))
                except Exception:
                    pass
            self._panel_views.clear()

            if self._glass_container:
                try:
                    rt._void(self._glass_container, rt.sel('removeFromSuperview'))
                    rt._void(self._glass_container, rt.sel('release'))
                except Exception:
                    pass
                self._glass_container = None

            if self._saved_mac is not None:
                try:
                    root_view = int(self.window.winId())
                    ns_window = rt._ptr(root_view, rt.sel('window')) if root_view else None
                    if ns_window:
                        rt._void_bool(ns_window, rt.sel('setOpaque:'), True)
                        rt._void_ptr(ns_window, rt.sel('setBackgroundColor:'), None)
                        rt._void_uint64(ns_window, rt.sel('setStyleMask:'), self._saved_mac['styleMask'])
                        rt._void_bool(ns_window, rt.sel('setTitlebarAppearsTransparent:'), False)
                        rt._void_int64(ns_window, rt.sel('setTitleVisibility:'), _NS_WINDOW_TITLE_VISIBLE)
                        rt._void_bool(ns_window, rt.sel('setMovableByWindowBackground:'), False)
                        rt._void_ptr(ns_window, rt.sel('setAppearance:'), None)
                except Exception:
                    pass
                self._saved_mac = None
