"""UI Automation probe: is the element under a screen point an editable text box?

Pure ctypes COM — no comtypes/pywin32. UIA is the cross-app signal that works
for Win32 edits, Win11 Notepad (RichEditD2DPT Document), Electron/OpenCode and
Chromium page inputs/contenteditable.

Vtable indices (UIAutomationClient.h):
  IUIAutomation:        ElementFromPoint=7, GetFocusedElement=8
  IUIAutomationElement: GetCurrentPropertyValue=10
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import uuid

from . import winutil

IS_WIN = sys.platform == "win32"

UIA_ControlType = 30003
UIA_IsTextPatternAvailable = 30040
UIA_IsValuePatternAvailable = 30043
UIA_ValueIsReadOnly = 30046

CT_COMBOBOX = 50003
CT_EDIT = 50004
CT_GROUP = 50026
CT_DOCUMENT = 50030

if IS_WIN:
    from ctypes import wintypes

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    def _guid(text: str) -> GUID:
        g = GUID()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(text).bytes_le, ctypes.sizeof(g))
        return g

    CLSID_CUIAUTOMATION = _guid("{FF48DBA4-60EF-4201-AA87-54103EEF594E}")
    IID_IUIAUTOMATION = _guid("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class _VariantUnion(ctypes.Union):
        _fields_ = [
            ("lVal", wintypes.LONG),
            ("ulVal", wintypes.ULONG),
            ("boolVal", wintypes.VARIANT_BOOL),
            ("llVal", ctypes.c_longlong),
            ("ullVal", ctypes.c_ulonglong),
            ("dblVal", ctypes.c_double),
            ("bstrVal", ctypes.c_void_p),
            ("punkVal", ctypes.c_void_p),
            ("pad", ctypes.c_ulonglong * 2),
        ]

    class VARIANT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [
            ("vt", wintypes.WORD),
            ("wReserved1", wintypes.WORD),
            ("wReserved2", wintypes.WORD),
            ("wReserved3", wintypes.WORD),
            ("u", _VariantUnion),
        ]

    # VARIANT must be 24 bytes on x64 (8 header + 16 union incl. DECIMAL)
    assert ctypes.sizeof(VARIANT) == 24, ctypes.sizeof(VARIANT)

    _GET_PROP_PROTO = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(VARIANT))

    ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = (
        ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = ()
    ole32.CoUninitialize.restype = None

    def _vfn(ptr, index: int, restype, argtypes: tuple):
        vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0]
        addr = ctypes.cast(ctypes.c_void_p(vtbl), ctypes.POINTER(ctypes.c_void_p))[index]
        return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(addr)

    class _Uia:
        """Owns the COM UIAutomation object; use from ONE thread only."""

        def __init__(self):
            hr = ole32.CoInitializeEx(None, 0x0)  # MTA (recommended for UIA clients)
            if hr not in (0, 1):
                raise OSError(f"CoInitializeEx 0x{hr & 0xffffffff:08x}")
            self._uninit = True
            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(CLSID_CUIAUTOMATION), None, 1,
                                        ctypes.byref(IID_IUIAUTOMATION), ctypes.byref(ptr))
            if hr != 0 or not ptr.value:
                raise OSError(f"CUIAutomation create 0x{hr & 0xffffffff:08x}")
            self._uia = ptr
            self._from_point = _vfn(ptr, 7, ctypes.c_long,
                                    (POINT, ctypes.POINTER(ctypes.c_void_p)))
            self._release_proto = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)

        def close(self) -> None:
            try:
                _vfn(self._uia, 2, ctypes.c_ulong, ())(self._uia)
            except Exception:
                pass
            if getattr(self, "_uninit", False):
                self._uninit = False
                ole32.CoUninitialize()

        def _release(self, elem) -> None:
            try:
                vtbl = ctypes.cast(elem, ctypes.POINTER(ctypes.c_void_p))[0]
                addr = ctypes.cast(ctypes.c_void_p(vtbl), ctypes.POINTER(ctypes.c_void_p))[2]
                self._release_proto(addr)(elem)
            except Exception:
                pass

        def _prop(self, elem, prop_id: int):
            var = VARIANT()
            try:
                vtbl = ctypes.cast(elem, ctypes.POINTER(ctypes.c_void_p))[0]
                addr = ctypes.cast(ctypes.c_void_p(vtbl), ctypes.POINTER(ctypes.c_void_p))[10]
                hr = _GET_PROP_PROTO(addr)(elem, prop_id, ctypes.byref(var))
            except Exception:
                return None
            if hr != 0:
                return None
            vt = int(var.vt)
            if vt == 3:        # VT_I4
                return int(var.lVal)
            if vt == 19:       # VT_UI4
                return int(var.ulVal)
            if vt == 11:       # VT_BOOL
                return bool(var.boolVal)
            return None

        def check(self, x: int, y: int) -> int:
            """-1 = point is on one of our own windows, 1 = editable, 0 = not."""
            if winutil.window_pid_at(x, y) == os.getpid():
                return -1
            elem = ctypes.c_void_p()
            hr = self._from_point(self._uia, POINT(int(x), int(y)), ctypes.byref(elem))
            if hr != 0 or not elem.value:
                return 0
            try:
                ct = self._prop(elem, UIA_ControlType)
                root_cls = winutil.root_class_at(x, y) or ""
                chrome_family = root_cls.startswith(winutil.CHROME_CLASS_PREFIX)
                if ct in (CT_EDIT, CT_COMBOBOX):
                    ro = self._prop(elem, UIA_ValueIsReadOnly)
                    if ro is True:
                        return 0
                    if ct == CT_COMBOBOX:
                        # only an editable combo takes text; drop-down lists are read-only
                        val = self._prop(elem, UIA_IsValuePatternAvailable)
                        return 1 if val is True else 0
                    return 1
                if ct == CT_GROUP:
                    # Chrome/Electron contenteditable surfaces expose Group + TextPattern
                    if not chrome_family:
                        return 0
                    return 1 if self._prop(elem, UIA_IsTextPatternAvailable) is True else 0
                if ct == CT_DOCUMENT:
                    if chrome_family:
                        # Chrome's page Document covers the whole page and reports
                        # ValuePattern even over plain text and buttons — never a field.
                        return 0
                    ro = self._prop(elem, UIA_ValueIsReadOnly)
                    if ro is True:
                        return 0
                    txt = self._prop(elem, UIA_IsTextPatternAvailable)
                    val = self._prop(elem, UIA_IsValuePatternAvailable)
                    return 1 if (txt is True or val is True) else 0
                return 0
            finally:
                self._release(elem)


class EditProbe:
    """Single worker thread that owns the UIA COM object and answers point probes."""

    def __init__(self, on_result):
        self._on_result = on_result   # called on the worker thread: (token, x, y, editable)
        self._cond = threading.Condition()
        self._pending: tuple | None = None
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not IS_WIN or self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="uia-probe", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._cond:
            self._running = False
            self._pending = None
            self._cond.notify()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout=1.0)

    def probe(self, token: int, x: int, y: int) -> None:
        with self._cond:
            if not self._running:
                return
            self._pending = (int(token), int(x), int(y))
            self._cond.notify()

    def _run(self) -> None:
        uia = None
        if IS_WIN:
            try:
                uia = _Uia()
            except Exception:
                uia = None
        try:
            while True:
                with self._cond:
                    while self._running and self._pending is None:
                        self._cond.wait(0.5)
                    if not self._running:
                        return
                    token, x, y = self._pending
                    self._pending = None
                ed = 0
                if uia is not None:
                    try:
                        ed = uia.check(x, y)
                    except Exception:
                        ed = 0
                try:
                    self._on_result(token, x, y, ed)
                except Exception:
                    pass
        finally:
            if uia is not None:
                try:
                    uia.close()
                except Exception:
                    pass
