"""Tests for native macOS NSGlassEffectView and Windows 11 DWM Acrylic glass bridges."""
import ctypes
import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QPoint

from importios import native_glass


class _FakeWindow:
    def __init__(self, visible=True, wid=0x1234):
        self._visible = visible
        self._wid = wid

    def isVisible(self):
        return self._visible

    def winId(self):
        return self._wid

    def width(self):
        return 1280

    def height(self):
        return 800

    def mapTo(self, _parent, point):
        return QPoint(10, 10) + point

    def findChildren(self, _cls):
        return []

    def installEventFilter(self, _flt):
        pass

    def removeEventFilter(self, _flt):
        pass


class _FakeRuntime:
    def __init__(self, *, has_glass_class=True):
        self.has_glass_class = has_glass_class
        self.calls = []
        self._next_obj = 1000
        self._classes = {
            'NSColor': 10,
            'NSAppearance': 11,
            'NSString': 12,
            'NSVisualEffectView': 13,
        }
        if has_glass_class:
            self._classes['NSGlassEffectView'] = 14

    def cls(self, name):
        return self._classes.get(name)

    def sel(self, name):
        return name

    def responds(self, obj, selector):
        return selector in {'setCornerRadius:', 'setStyle:', 'set_variant:', 'setTintColor:'}

    def nsstring(self, text):
        return f'NSString({text})'

    def _ptr(self, obj, sel):
        self.calls.append(('ptr', obj, sel))
        if sel == 'window':
            return 200
        if sel == 'superview':
            return 201
        if sel == 'alloc':
            self._next_obj += 1
            return self._next_obj
        if sel == 'clearColor':
            return 300
        return 400

    def _ptr_ptr(self, obj, sel, arg):
        self.calls.append(('ptr_ptr', obj, sel, arg))
        return 500

    def _ptr_rect(self, obj, sel, frame):
        self.calls.append(('ptr_rect', obj, sel, (frame.size.width, frame.size.height)))
        return obj

    def _uint64(self, obj, sel):
        self.calls.append(('uint64', obj, sel))
        return 0x0F

    def _void(self, obj, sel):
        self.calls.append(('void', obj, sel))

    def _void_bool(self, obj, sel, val):
        self.calls.append(('void_bool', obj, sel, val))

    def _void_ptr(self, obj, sel, val):
        self.calls.append(('void_ptr', obj, sel, val))

    def _void_int64(self, obj, sel, val):
        self.calls.append(('void_int64', obj, sel, val))

    def _void_uint64(self, obj, sel, val):
        self.calls.append(('void_uint64', obj, sel, val))

    def _void_double(self, obj, sel, val):
        self.calls.append(('void_double', obj, sel, val))

    def _void_rect(self, obj, sel, frame):
        self.calls.append(('void_rect', obj, sel, (frame.origin.x, frame.origin.y, frame.size.width, frame.size.height)))

    def _void_addsub(self, container, sel, view, place, rel):
        self.calls.append(('addsub', container, sel, view, place, rel))


class NativeGlassTests(unittest.TestCase):
    def test_windows_11_acrylic_and_clear_configure_dwm_attributes(self):
        fake_dwm = MagicMock()
        fake_dwm.DwmSetWindowAttribute.return_value = 0
        fake_dwm.DwmExtendFrameIntoClientArea.return_value = 0
        win = _FakeWindow(visible=True, wid=0xBEEF)

        with patch.object(native_glass.sys, 'platform', 'win32'), \
             patch.object(native_glass, '_is_offscreen_platform', return_value=False), \
             patch.object(native_glass, '_dwmapi', return_value=fake_dwm):
            self.assertTrue(native_glass.apply_windows_glass(win, dark=True, reduced=False))
            attrs = [call.args[1] for call in fake_dwm.DwmSetWindowAttribute.call_args_list]
            self.assertEqual(attrs, [
                native_glass.DWMWA_USE_IMMERSIVE_DARK_MODE,
                native_glass.DWMWA_WINDOW_CORNER_PREFERENCE,
                native_glass.DWMWA_SYSTEMBACKDROP_TYPE,
            ])
            backdrop_arg = fake_dwm.DwmSetWindowAttribute.call_args_list[-1].args[2]
            self.assertEqual(ctypes.cast(backdrop_arg, ctypes.POINTER(ctypes.c_int)).contents.value, native_glass.DWMSBT_TRANSIENTWINDOW)
            self.assertEqual(fake_dwm.DwmExtendFrameIntoClientArea.call_count, 1)

            self.assertTrue(native_glass.clear_windows_glass(win, dark=False))
            clear_backdrop = fake_dwm.DwmSetWindowAttribute.call_args_list[-1].args[2]
            self.assertEqual(ctypes.cast(clear_backdrop, ctypes.POINTER(ctypes.c_int)).contents.value, native_glass.DWMSBT_NONE)

    def test_macos_26_nsglasseffectview_configures_window_and_clears_cleanly(self):
        win = _FakeWindow(visible=True, wid=0xCAFE)
        rt = _FakeRuntime(has_glass_class=True)
        ctrl = native_glass.NativeGlassController(win)
        ctrl._rt = rt

        with patch.object(native_glass.sys, 'platform', 'darwin'), \
             patch.object(native_glass, '_is_offscreen_platform', return_value=False), \
             patch.object(ctrl, '_runtime', return_value=rt):
            self.assertTrue(ctrl.apply(dark=True, reduced=False, appearance_mode=2))
            self.assertTrue(ctrl.active)
            # Verify NSGlassEffectView created, window configured for full-size transparent chrome, and DarkAqua applied
            rects = [c for c in rt.calls if c[0] == 'ptr_rect']
            self.assertEqual(len(rects), 1)
            self.assertIn(('void_bool', 200, 'setOpaque:', False), rt.calls)
            self.assertIn(('void_bool', 200, 'setTitlebarAppearsTransparent:', True), rt.calls)
            self.assertIn(('ptr_ptr', 11, 'appearanceNamed:', 'NSString(NSAppearanceNameDarkAqua)'), rt.calls)

            ctrl.clear()
            self.assertFalse(ctrl.active)
            self.assertIn(('void_bool', 200, 'setOpaque:', True), rt.calls)
            self.assertIn(('void', 1001, 'removeFromSuperview'), rt.calls)

    def test_macos_fallback_uses_nsvisualeffectview_when_nsglasseffectview_absent(self):
        win = _FakeWindow(visible=True, wid=0xCAFE)
        rt = _FakeRuntime(has_glass_class=False)
        ctrl = native_glass.NativeGlassController(win)
        ctrl._rt = rt

        with patch.object(native_glass.sys, 'platform', 'darwin'), \
             patch.object(native_glass, '_is_offscreen_platform', return_value=False), \
             patch.object(ctrl, '_runtime', return_value=rt):
            self.assertTrue(ctrl.apply(dark=False, reduced=False, appearance_mode=1))
            self.assertIn(('void_int64', 1001, 'setMaterial:', native_glass._NS_VISUAL_EFFECT_MATERIAL_UNDER_WINDOW), rt.calls)
            self.assertIn(('void_int64', 1001, 'setBlendingMode:', native_glass._NS_VISUAL_EFFECT_BLENDING_BEHIND_WINDOW), rt.calls)
            self.assertIn(('ptr_ptr', 11, 'appearanceNamed:', 'NSString(NSAppearanceNameAqua)'), rt.calls)
            ctrl.clear()
