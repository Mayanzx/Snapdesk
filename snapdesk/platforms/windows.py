"""Implementação para Windows usando a API Win32 via ctypes (sem dependências)."""

from __future__ import annotations

import ctypes
import subprocess
import time
from ctypes import wintypes

from ..model import Monitor, Rect, WindowInfo
from . import browsers
from .base import Backend

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

# Faz o Windows nos dar coordenadas em pixels reais, mesmo com escala 125%/150%.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
except (AttributeError, OSError):
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()

# Constantes Win32
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MONITORINFOF_PRIMARY = 1
WM_CLOSE = 0x0010
SW_MAXIMIZE = 3
SW_SHOWNOACTIVATE = 4
SW_MINIMIZE = 6
SW_SHOWMINNOACTIVE = 7
SW_RESTORE = 9
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200

IGNORED_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
}


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", wintypes.POINT),
        ("ptMaxPosition", wintypes.POINT),
        ("rcNormalPosition", wintypes.RECT),
    ]


MonitorEnumProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)
WndEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindow.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
]
kernel32.OpenProcess.restype = wintypes.HANDLE


def _rect(r: wintypes.RECT) -> Rect:
    return Rect(r.left, r.top, r.right, r.bottom)


def _exe_of(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def _is_cloaked(hwnd) -> bool:
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return cloaked.value != 0


def _class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, len(buf))
    return buf.value


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


class WindowsBackend(Backend):
    can_pin = True
    can_read_tabs = True

    def monitors(self) -> list[Monitor]:
        result: list[Monitor] = []

        def cb(hmon, hdc, lprect, lparam):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(info)
            user32.GetMonitorInfoW(hmon, ctypes.byref(info))
            result.append(Monitor(
                id=info.szDevice,
                rect=_rect(info.rcMonitor),
                work_area=_rect(info.rcWork),
                primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
            ))
            return True

        user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
        return result

    def windows(self) -> list[WindowInfo]:
        result: list[WindowInfo] = []

        def cb(hwnd, lparam):
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
                return True
            ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            if ex & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
                return True
            if _class_name(hwnd) in IGNORED_CLASSES or _is_cloaked(hwnd):
                return True
            title = _title(hwnd)
            if not title:
                return True
            exe = _exe_of(hwnd)
            if not exe:  # sem permissão (ex.: app rodando como administrador)
                return True

            wp = WINDOWPLACEMENT()
            wp.length = ctypes.sizeof(wp)
            user32.GetWindowPlacement(hwnd, ctypes.byref(wp))
            state = {2: "minimized", 3: "maximized"}.get(wp.showCmd, "normal")

            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            rect = _rect(r)
            if state == "minimized":
                # Janela minimizada fica fora da tela; usamos a posição "normal" dela.
                # Obs.: rcNormalPosition é relativa à área útil do monitor principal.
                prim = next((m for m in self.monitors() if m.primary), None)
                dx, dy = (prim.work_area.left - prim.rect.left, prim.work_area.top - prim.rect.top) if prim else (0, 0)
                n = wp.rcNormalPosition
                rect = Rect(n.left + dx, n.top + dy, n.right + dx, n.bottom + dy)

            result.append(WindowInfo(int(hwnd), title, exe, rect, state, bool(ex & WS_EX_TOPMOST)))
            return True

        user32.EnumWindows(WndEnumProc(cb), 0)
        return result

    def place(self, handle: int, rect: Rect, state: str) -> None:
        hwnd = wintypes.HWND(handle)
        if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        flags = SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER
        # Duas vezes: ao trocar para um monitor com escala diferente, o Windows
        # reajusta o tamanho depois do primeiro movimento.
        for _ in range(2):
            user32.SetWindowPos(hwnd, None, rect.left, rect.top, rect.width, rect.height, flags)
        if state == "maximized":
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
        elif state == "minimized":
            user32.ShowWindow(hwnd, SW_MINIMIZE)

    def set_pinned(self, handle: int, pinned: bool) -> None:
        hwnd = wintypes.HWND(handle)
        if not user32.SetWindowPos(hwnd, HWND_TOPMOST if pinned else HWND_NOTOPMOST, 0, 0, 0, 0,
                                   SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
            raise ctypes.WinError(ctypes.get_last_error())
        if pinned and user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)

    def browser_tabs(self, window: WindowInfo) -> tuple[list[str], bool]:
        if not browsers.is_browser(window.exe):
            return [], False
        hwnd = wintypes.HWND(window.handle)
        if not user32.IsIconic(hwnd):
            return browsers.read_tabs(window.handle, window.exe)
        # Minimizado, o navegador pode esconder as abas: mostra a janela só durante a leitura.
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(wp)
        user32.GetWindowPlacement(hwnd, ctypes.byref(wp))
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        try:
            return browsers.read_tabs(window.handle, window.exe)
        finally:
            wp.showCmd = SW_SHOWMINNOACTIVE
            user32.SetWindowPlacement(hwnd, ctypes.byref(wp))

    def open_browser(self, exe: str, urls: list[str], popup: bool = False) -> None:
        self._start([exe, *browsers.new_window_args(exe, urls, popup)])

    def is_blank_browser(self, window: WindowInfo) -> bool:
        return browsers.is_browser(window.exe) and browsers.is_blank(window.handle)

    def close_window(self, handle: int) -> None:
        user32.PostMessageW(wintypes.HWND(handle), WM_CLOSE, 0, 0)

    def add_tabs(self, handle: int, exe: str, urls: list[str]) -> None:
        # O navegador abre os links na última janela usada, então trazemos esta para a frente.
        browsers.focus(handle)
        for args in browsers.new_tab_args(exe, urls):
            self._start([exe, *args])
            time.sleep(0.3)  # mantém a ordem das abas

    def launch(self, exe: str) -> None:
        self._start([exe])

    @staticmethod
    def _start(args: list[str]) -> None:
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        subprocess.Popen(
            args,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
