"""Окно Читалки через прямые вызовы Windows.

Методы окна из pywebview, вызванные не из потока окна, иногда намертво блокируют программу.
Вызовы через ctypes отпускают интерпретатор на время работы и такой блокировки не дают.
"""

from __future__ import annotations

import os
import sys
import time

SW_RESTORE = 9
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW = 0x0002, 0x0001, 0x0040


def _own_windows() -> list[int]:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []
    pid = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):  # GW_OWNER
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found


def set_title(text: str) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    for hwnd in _own_windows():
        ctypes.windll.user32.SetWindowTextW(hwnd, text)


def bring_to_front() -> None:
    if sys.platform != "win32":
        return
    import ctypes

    user32 = ctypes.windll.user32
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
    for hwnd in _own_windows():
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        # Окно, открытое по сигналу из фона, Windows оставляет за браузером: ненадолго ставим поверх всех.
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)
        user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
