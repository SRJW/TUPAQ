"""Native OS glass surfaces: Apple NSGlassEffectView (macOS 26+) and Win32 DWM Acrylic (Windows 11)."""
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
# Windows 11 DWM Acrylic / Mica Backdrop
# ---------------------------------------------------------------------------

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38

DWMWCP_DEFAULT = 0
DWMWCP_ROUND = 2

DWMSBT_AUTO = 0
DWMSBT_NONE = 1
DWMSBT_MAINWINDOW = 2       # Mica
DWMSBT_TRANSIENTWINDOW = 3  # Desktop Acrylic (real-time blur behind window)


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
        return ctypes.windll.dwmapi
    except Exception:
        return None


def apply_windows_glass(window: QWidget, *, dark: bool, reduced: bool = False) -> bool:
    """Enable native Windows 11 Desktop Acrylic blur behind the window."""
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
        corner = c_int(DWMWCP_ROUND)
        dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), ctypes.sizeof(corner))
        backdrop = c_int(DWMSBT_MAINWINDOW if reduced else DWMSBT_TRANSIENTWINDOW)
        rc = dwm.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        margins = _MARGINS(-1, -1, -1, -1)
        rc_margin = dwm.DwmExtendFrameIntoClientArea(c_void_p(hwnd), ctypes.byref(margins))
        return rc == 0 and rc_margin == 0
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
# macOS AppKit / NSGlassEffectView (macOS 26+) & NSVisualEffectView fallback
# ---------------------------------------------------------------------------

_NS_WINDOW_BELOW = -1
_NS_VIEW_WIDTH_SIZABLE = 2
_NS_VIEW_HEIGHT_SIZABLE = 16
_NS_FULL_SIZE_CONTENT_VIEW_MASK = 1 << 15
_NS_WINDOW_TITLE_VISIBLE = 0
_NS_WINDOW_TITLE_HIDDEN = 1
_NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW = 0
_NS_VISUAL_EFFECT_STATE_ACTIVE = 1
_NS_VISUAL_EFFECT_MATERIAL_SIDEBAR = 7
_NS_VISUAL_EFFECT_MATERIAL_HUD = 13
_NS_VISUAL_EFFECT_MATERIAL_UNDER_WINDOW = 21


class _NSPoint(ctypes.Structure):
    _fields_ = [('x', c_double), ('y', c_double)]


class _NSSize(ctypes.Structure):
    _fields_ = [('width', c_double), ('height', c_double)]


class _NSRect(ctypes.Structure):
    _fields_ = [('origin', _NSPoint), ('size', _NSSize)]


def _ns_rect(x: float, y: float, w: float, h: float) -> _NSRect:
    return _NSRect(_NSPoint(float(x), float(y)), _NSSize(max(1.0, float(w)), max(1.0, float(h))))


class _ObjCRuntime:
    """Minimal safe ctypes wrapper over Apple libobjc + AppKit without PyObjC dependency."""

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


def _create_macos_glass_view(rt: _ObjCRuntime, frame: _NSRect, *, corner_radius: float = 0.0,
                             style: int = 0, variant: int | None = None,
                             material: int = _NS_VISUAL_EFFECT_MATERIAL_UNDER_WINDOW) -> int | None:
    """Create NSGlassEffectView on macOS 26+ Tahoe/27, or NSVisualEffectView on earlier macOS."""
    glass_cls = rt.cls('NSGlassEffectView')
    if glass_cls:
        alloc = rt._ptr(glass_cls, rt.sel('alloc'))
        glass = rt._ptr_rect(alloc, rt.sel('initWithFrame:'), frame)
        if glass:
            if rt.responds(glass, 'setCornerRadius:'):
                rt._void_double(glass, rt.sel('setCornerRadius:'), float(corner_radius))
            if rt.responds(glass, 'setStyle:'):
                rt._void_int64(glass, rt.sel('setStyle:'), int(style))
            if variant is not None and rt.responds(glass, 'set_variant:'):
                rt._void_int64(glass, rt.sel('set_variant:'), int(variant))
            if rt.responds(glass, 'setTintColor:'):
                rt._void_ptr(glass, rt.sel('setTintColor:'), None)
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
    rt._void_int64(view, rt.sel('setBlendingMode:'), _NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW)
    rt._void_int64(view, rt.sel('setState:'), _NS_VISUAL_EFFECT_STATE_ACTIVE)
    rt._void_bool(view, rt.sel('setWantsLayer:'), True)
    if corner_radius > 0:
        layer = rt._ptr(view, rt.sel('layer'))
        if layer:
            rt._void_double(layer, rt.sel('setCornerRadius:'), float(corner_radius))
            rt._void_bool(layer, rt.sel('setMasksToBounds:'), True)
    return view


class _NativeGlassFilter(QObject):
    """Keep macOS subview glass panels synchronized to Qt widget geometry."""

    def __init__(self, controller: NativeGlassController):
        super().__init__(controller.window)
        self.controller = controller

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self.controller.sync_geometry()
        return super().eventFilter(watched, event)


class NativeGlassController:
    """Manages native macOS 26/27 NSGlassEffectView or Windows 11 DWM Acrylic layers."""

    def __init__(self, window: QWidget):
        self.window = window
        self.active = False
        self.dark = True
        self.reduced = False
        self._rt: _ObjCRuntime | None = None
        self._window_glass: int | None = None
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

    def apply(self, *, dark: bool, reduced: bool = False, appearance_mode: int = 2) -> bool:
        """Apply native OS Liquid Glass backing. Returns True when an OS compositor glass layer is active."""
        self.dark = dark
        self.reduced = reduced
        if _is_offscreen_platform():
            self.active = False
            return False

        if sys.platform == 'win32':
            self.active = apply_windows_glass(self.window, dark=dark, reduced=reduced)
            return self.active

        if sys.platform == 'darwin':
            return self._apply_macos(dark=dark, reduced=reduced, appearance_mode=appearance_mode)

        self.active = False
        return False

    def _apply_macos(self, *, dark: bool, reduced: bool, appearance_mode: int) -> bool:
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
                self._saved_mac = {
                    'styleMask': mask,
                    'titlebarAppearsTransparent': False,
                    'titleVisibility': _NS_WINDOW_TITLE_VISIBLE,
                }

            # Configure unified full-size transparent window & titlebar
            rt._void_bool(ns_window, rt.sel('setOpaque:'), False)
            color_cls = rt.cls('NSColor')
            clear_color = rt._ptr(color_cls, rt.sel('clearColor'))
            rt._void_ptr(ns_window, rt.sel('setBackgroundColor:'), clear_color)

            mask = rt._uint64(ns_window, rt.sel('styleMask'))
            rt._void_uint64(ns_window, rt.sel('setStyleMask:'), mask | _NS_FULL_SIZE_CONTENT_VIEW_MASK)
            rt._void_bool(ns_window, rt.sel('setTitlebarAppearsTransparent:'), True)
            rt._void_int64(ns_window, rt.sel('setTitleVisibility:'), _NS_WINDOW_TITLE_HIDDEN)
            rt._void_bool(ns_window, rt.sel('setMovableByWindowBackground:'), True)

            # Force NSWindow Aqua / DarkAqua when user explicitly selects Claro (1) or Oscuro (2)
            app_cls = rt.cls('NSAppearance')
            if app_cls:
                if appearance_mode == 0:
                    rt._void_ptr(ns_window, rt.sel('setAppearance:'), None)
                else:
                    name = 'NSAppearanceNameDarkAqua' if dark else 'NSAppearanceNameAqua'
                    app_obj = rt._ptr_ptr(app_cls, rt.sel('appearanceNamed:'), rt.nsstring(name))
                    rt._void_ptr(ns_window, rt.sel('setAppearance:'), app_obj)

            superview = rt._ptr(root_view, rt.sel('superview'))
            container = superview or rt._ptr(ns_window, rt.sel('contentView')) or root_view
            w = float(self.window.width())
            h = float(self.window.height())

            if self._window_glass is None:
                glass = _create_macos_glass_view(
                    rt,
                    _ns_rect(0, 0, w, h),
                    corner_radius=0.0,
                    style=1 if not reduced else 0,  # Clear luminous glass over desktop, regular if reduced
                    material=_NS_VISUAL_EFFECT_MATERIAL_UNDER_WINDOW,
                )
                if glass:
                    rt._void_uint64(glass, rt.sel('setAutoresizingMask:'), _NS_VIEW_WIDTH_SIZABLE | _NS_VIEW_HEIGHT_SIZABLE)
                    rel = root_view if superview else None
                    rt._void_addsub(container, rt.sel('addSubview:positioned:relativeTo:'), glass, _NS_WINDOW_BELOW, rel)
                    self._window_glass = glass

            # Attach floating native NSGlassEffectView islands for sidebar & bottom capsule
            if not self._panel_views:
                targets = []
                if hasattr(self.window, 'sidebar'):
                    targets.append((self.window.sidebar, 16.0, 16, _NS_VISUAL_EFFECT_MATERIAL_SIDEBAR))
                for child in self.window.findChildren(QWidget):
                    if child.objectName() == 'activityBar':
                        targets.append((child, 15.0, 2, _NS_VISUAL_EFFECT_MATERIAL_HUD))
                        break
                for widget, radius, variant, mat in targets:
                    rect = self._qt_widget_ns_rect(widget)
                    panel_glass = _create_macos_glass_view(
                        rt, rect, corner_radius=radius, style=0, variant=variant, material=mat
                    )
                    if panel_glass:
                        rt._void_addsub(container, rt.sel('addSubview:positioned:relativeTo:'), panel_glass, _NS_WINDOW_BELOW, root_view if superview else None)
                        self._panel_views.append((widget, panel_glass, radius))
                        if self._filter is None:
                            self._filter = _NativeGlassFilter(self)
                            self.window.installEventFilter(self._filter)
                        widget.installEventFilter(self._filter)

            self.sync_geometry()
            self.active = self._window_glass is not None
            return self.active
        except Exception:
            self.active = False
            return False

    def _qt_widget_ns_rect(self, widget: QWidget) -> _NSRect:
        pos = widget.mapTo(self.window, QPoint(0, 0))
        wh = float(self.window.height())
        w = float(widget.width())
        h = float(widget.height())
        ns_y = wh - float(pos.y()) - h
        return _ns_rect(float(pos.x()), ns_y, w, h)

    def sync_geometry(self) -> None:
        if not self.active or self._rt is None:
            return
        rt = self._rt
        if self._window_glass:
            rt._void_rect(self._window_glass, rt.sel('setFrame:'), _ns_rect(0, 0, float(self.window.width()), float(self.window.height())))
        for widget, glass_view, _ in self._panel_views:
            if glass_view:
                rt._void_bool(glass_view, rt.sel('setHidden:'), not widget.isVisible())
                if widget.isVisible():
                    rt._void_rect(glass_view, rt.sel('setFrame:'), self._qt_widget_ns_rect(widget))

    def clear(self) -> None:
        """Detach native glass views and restore normal window frame."""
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

            if self._window_glass:
                try:
                    rt._void(self._window_glass, rt.sel('removeFromSuperview'))
                    rt._void(self._window_glass, rt.sel('release'))
                except Exception:
                    pass
                self._window_glass = None

            if self._saved_mac is not None:
                try:
                    root_view = int(self.window.winId())
                    ns_window = rt._ptr(root_view, rt.sel('window')) if root_view else None
                    if ns_window:
                        rt._void_bool(ns_window, rt.sel('setOpaque:'), True)
                        rt._void_uint64(ns_window, rt.sel('setStyleMask:'), self._saved_mac['styleMask'])
                        rt._void_bool(ns_window, rt.sel('setTitlebarAppearsTransparent:'), False)
                        rt._void_int64(ns_window, rt.sel('setTitleVisibility:'), _NS_WINDOW_TITLE_VISIBLE)
                        rt._void_bool(ns_window, rt.sel('setMovableByWindowBackground:'), False)
                        rt._void_ptr(ns_window, rt.sel('setAppearance:'), None)
                except Exception:
                    pass
                self._saved_mac = None
