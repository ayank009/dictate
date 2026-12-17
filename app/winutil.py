"""Win32 helpers: taskbar-tab removal (ITaskbarList) and window probes for UIA."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
import uuid

IS_WIN = sys.platform == "win32"
CHROME_CLASS_PREFIX = "Chrome_WidgetWin"

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    def _guid(text: str) -> GUID:
        g = GUID()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(text).bytes_le, ctypes.sizeof(g))
        return g

    CLSID_TASKBAR_LIST = _guid("{56FDF344-FD6D-11d0-958A-006097C9A090}")
    IID_ITASKBAR_LIST = _guid("{56FDF342-FD6D-11d0-958A-006097C9A090}")

    for _n, _a in (
        ("GetClassNameW", (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)),
        ("GetWindowTextW", (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)),
        ("GetAncestor", (wintypes.HWND, wintypes.UINT)),
        ("IsWindowVisible", (wintypes.HWND,)),
    ):
        _f = getattr(user32, _n)
        _f.argtypes = _a
        _f.restype = ctypes.c_int if _n in ("GetClassNameW", "GetWindowTextW") else wintypes.HWND
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.WindowFromPoint.argtypes = (POINT,)
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT)
    user32.SetWindowPos.restype = wintypes.BOOL
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (WNDENUMPROC, wintypes.LPARAM)
    user32.EnumWindows.restype = wintypes.BOOL

    _long_t = ctypes.c_ssize_t if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
    _get_long = user32.GetWindowLongPtrW if hasattr(user32, "GetWindowLongPtrW") else user32.GetWindowLongW
    _set_long = user32.SetWindowLongPtrW if hasattr(user32, "SetWindowLongPtrW") else user32.SetWindowLongW
    _get_long.argtypes = (wintypes.HWND, ctypes.c_int)
    _get_long.restype = _long_t
    _set_long.argtypes = (wintypes.HWND, ctypes.c_int, _long_t)
    _set_long.restype = _long_t

    ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = (ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
    ole32.CoCreateInstance.restype = ctypes.c_long

    GWL_EXSTYLE = -20
    GA_ROOT = 2
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_APPWINDOW = 0x00040000
    SWP = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED

    def _com_call(ptr, index: int, restype, argtypes: tuple, *args):
        vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0]
        addr = ctypes.cast(ctypes.c_void_p(vtbl), ctypes.POINTER(ctypes.c_void_p))[index]
        proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
        return proto(addr)(ptr, *args)

    class _TaskbarList:
        """ITaskbarList on the calling thread (STA). vtable: HrInit=3, AddTab=4, DeleteTab=5."""

        def __init__(self):
            hr = ole32.CoInitializeEx(None, 0x2)
            if hr not in (0, 1):
                raise OSError(f"CoInitializeEx 0x{hr & 0xffffffff:08x}")
            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(CLSID_TASKBAR_LIST), None, 1,
                                        ctypes.byref(IID_ITASKBAR_LIST), ctypes.byref(ptr))
            if hr != 0 or not ptr.value:
                raise OSError(f"ITaskbarList create 0x{hr & 0xffffffff:08x}")
            self._ptr = ptr
            hr = _com_call(ptr, 3, ctypes.c_long, ())
            if hr != 0:
                raise OSError(f"HrInit 0x{hr & 0xffffffff:08x}")

        def delete_tab(self, hwnd: int) -> None:
            _com_call(self._ptr, 5, ctypes.c_long, (wintypes.HWND,), int(hwnd))

    _tls = threading.local()

    def _taskbar():
        tb = getattr(_tls, "taskbar", None)
        if tb is None:
            try:
                tb = _TaskbarList()
            except Exception:
                tb = False
            _tls.taskbar = tb
        return tb or None

    def exclude_from_taskbar(hwnd: int) -> None:
        """Mark the window tool-window style and drop its taskbar button."""
        if not hwnd:
            return
        try:
            ex = int(_get_long(hwnd, GWL_EXSTYLE))
            want = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            if want != ex:
                _set_long(hwnd, GWL_EXSTYLE, want)
                user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP)
        except Exception:
            pass
        try:
            tb = _taskbar()
            if tb is not None:
                tb.delete_tab(hwnd)
        except Exception:
            pass

    def get_window_class(hwnd: int) -> str:
        try:
            buf = ctypes.create_unicode_buffer(128)
            n = user32.GetClassNameW(hwnd, buf, 128)
            return buf.value if n > 0 else ""
        except Exception:
            return ""

    def window_pid(hwnd: int) -> int:
        try:
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return int(pid.value)
        except Exception:
            return 0

    def window_pid_at(x: int, y: int) -> int:
        try:
            hwnd = user32.WindowFromPoint(POINT(int(x), int(y)))
            return window_pid(hwnd) if hwnd else 0
        except Exception:
            return 0

    def root_class_at(x: int, y: int) -> str:
        try:
            hwnd = user32.WindowFromPoint(POINT(int(x), int(y)))
            if not hwnd:
                return ""
            root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
            return get_window_class(root)
        except Exception:
            return ""

    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = (wintypes.HWND,)
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.IsWindow.argtypes = (wintypes.HWND,)
    user32.IsWindow.restype = wintypes.BOOL
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def foreground_hwnd() -> int:
        try:
            return int(user32.GetForegroundWindow() or 0)
        except Exception:
            return 0

    def window_title(hwnd: int) -> str:
        try:
            buf = ctypes.create_unicode_buffer(256)
            n = user32.GetWindowTextW(int(hwnd), buf, 256)
            return buf.value if n > 0 else ""
        except Exception:
            return ""

    def is_window(hwnd: int) -> bool:
        try:
            return bool(user32.IsWindow(int(hwnd)))
        except Exception:
            return False

    def is_descendant_pid(pid: int, root_pid: int) -> bool:
        try:
            return int(pid) in _descendant_pids(int(root_pid))
        except Exception:
            return False

    def restore_foreground(hwnd: int) -> bool:
        """Put `hwnd` back in front after a hidden Chrome window stole focus."""
        if not hwnd or not is_window(hwnd):
            return False
        try:
            if int(user32.GetForegroundWindow() or 0) == int(hwnd):
                return True
            user32.SetForegroundWindow(int(hwnd))
            if int(user32.GetForegroundWindow() or 0) == int(hwnd):
                return True
            fg = int(user32.GetForegroundWindow() or 0)
            me = int(kernel32.GetCurrentThreadId())
            fg_tid = int(user32.GetWindowThreadProcessId(fg, None)) if fg else 0
            attached = False
            if fg_tid and fg_tid != me:
                attached = bool(user32.AttachThreadInput(me, fg_tid, True))
            try:
                user32.BringWindowToTop(int(hwnd))
                user32.SetForegroundWindow(int(hwnd))
            finally:
                if attached:
                    user32.AttachThreadInput(me, fg_tid, False)
        except Exception:
            pass
        try:
            return int(user32.GetForegroundWindow() or 0) == int(hwnd)
        except Exception:
            return False

    def _enum_chrome_windows() -> list:
        out = []

        def _cb(hwnd, _lp):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                cls = get_window_class(hwnd)
                if not cls.startswith(CHROME_CLASS_PREFIX):
                    return True
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                out.append((int(hwnd), cls, window_pid(hwnd), buf.value))
            except Exception:
                pass
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return out

    class _PE32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PE32W))
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PE32W))
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    def _descendant_pids(root_pid: int) -> set:
        out = {int(root_pid)}
        try:
            snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
            if not snap or snap == ctypes.c_void_p(-1).value:
                return out
            try:
                pe = _PE32W()
                pe.dwSize = ctypes.sizeof(pe)
                kids: dict = {}
                ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
                while ok:
                    kids.setdefault(int(pe.th32ParentProcessID), []).append(int(pe.th32ProcessID))
                    ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
                stack = [int(root_pid)]
                while stack:
                    for c in kids.get(stack.pop(), ()):
                        if c not in out:
                            out.add(c)
                            stack.append(c)
            finally:
                kernel32.CloseHandle(snap)
        except Exception:
            pass
        return out

    def _hide_chrome_watch(pid: int, title: str, duration: float) -> None:
        end = time.monotonic() + duration
        pids = {int(pid)} if pid else set()
        last_scan = 0.0
        while time.monotonic() < end:
            now = time.monotonic()
            if pid and now - last_scan > 1.0:
                last_scan = now
                pids |= _descendant_pids(pid)
            for hwnd, _cls, wpid, wtitle in _enum_chrome_windows():
                if wpid in pids or (title and wtitle == title):
                    exclude_from_taskbar(hwnd)
            time.sleep(0.12)

    def hide_chrome_windows_async(pid: int, title: str = "", duration: float = 15.0) -> None:
        """Watch for Chrome windows of `pid` (process tree) and strip their taskbar tabs."""
        if not pid and not title:
            return
        threading.Thread(target=_hide_chrome_watch, args=(int(pid or 0), title, float(duration)),
                         name="hide-chrome-windows", daemon=True).start()
else:  # pragma: no cover - non-Windows stub
    def exclude_from_taskbar(hwnd: int) -> None: ...
    def window_pid_at(x: int, y: int) -> int: return 0
    def root_class_at(x: int, y: int) -> str: return ""
    def hide_chrome_windows_async(pid: int, title: str = "", duration: float = 15.0) -> None: ...
    def foreground_hwnd() -> int: return 0
    def window_title(hwnd: int) -> str: return ""
    def is_window(hwnd: int) -> bool: return False
    def is_descendant_pid(pid: int, root_pid: int) -> bool: return False
    def restore_foreground(hwnd: int) -> bool: return False
