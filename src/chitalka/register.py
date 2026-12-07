"""Связь с файлами FB2 и автозапуск слежения. Только для текущего пользователя, без прав администратора."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROG_ID = "Chitalka.fb2"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ZIP_VERB = r"Software\Classes\SystemFileAssociations\.zip\shell\Chitalka"
APP_KEY = r"Software\Classes\Applications\Chitalka.exe"
USER_CHOICE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.fb2\UserChoice"


def _exe() -> Path:
    if not getattr(sys, "frozen", False):
        raise SystemExit("Связывать с FB2 нужно собранную программу: dist\\Chitalka\\Chitalka.exe --register")
    return Path(sys.executable)


def _set(root, path: str, values: dict) -> None:
    import winreg

    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_WRITE) as key:
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def _delete_tree(root, path: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_tree(root, path + "\\" + child)
        winreg.DeleteKey(root, path)
    except FileNotFoundError:
        pass


def _user_choice() -> str:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, USER_CHOICE) as key:
            return str(winreg.QueryValueEx(key, "ProgId")[0])
    except OSError:
        return ""


def _notify_shell() -> None:
    import ctypes

    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED


def _shortcut(exe: Path) -> None:
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut("
        "[Environment]::GetFolderPath('Desktop') + '\\Читалка.lnk'); "
        f"$s.TargetPath = '{exe}'; $s.WorkingDirectory = '{exe.parent}'; $s.IconLocation = '{exe},0'; $s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )


def needs_register() -> bool:
    """Собранная программа ещё не связана с FB2 (или её папку перенесли)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    import winreg

    expected = f'"{sys.executable}" "%1"'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROG_ID}\shell\open\command") as key:
            current = winreg.QueryValueEx(key, "")[0]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "Chitalka")
    except OSError:
        return True
    return str(current).lower() != expected.lower()


def register() -> str:
    import winreg

    exe = _exe()
    hkcu = winreg.HKEY_CURRENT_USER
    open_cmd = f'"{exe}" "%1"'
    _set(hkcu, rf"Software\Classes\{PROG_ID}", {"": "Книга FB2", "FriendlyTypeName": "Книга FB2"})
    _set(hkcu, rf"Software\Classes\{PROG_ID}\DefaultIcon", {"": f'"{exe}",0'})
    _set(hkcu, rf"Software\Classes\{PROG_ID}\shell\open\command", {"": open_cmd})
    _set(hkcu, r"Software\Classes\.fb2", {"": PROG_ID, "Content Type": "application/x-fictionbook+xml"})
    _set(hkcu, r"Software\Classes\.fb2\OpenWithProgids", {PROG_ID: ""})
    _set(hkcu, APP_KEY, {"FriendlyAppName": "Читалка"})
    _set(hkcu, APP_KEY + r"\SupportedTypes", {".fb2": "", ".zip": ""})
    _set(hkcu, APP_KEY + r"\shell\open\command", {"": open_cmd})
    # Windows видит у «книга.fb2.zip» только «.zip»: отбирать все архивы у Проводника нельзя,
    # поэтому для них пункт в меню правой кнопки, а скачанные открывает слежение.
    _set(hkcu, ZIP_VERB, {"": "Читать в Читалке", "Icon": f'"{exe}",0'})
    _set(hkcu, ZIP_VERB + r"\command", {"": open_cmd})
    _set(hkcu, RUN_KEY, {"Chitalka": f'"{exe}" --watch'})
    _notify_shell()
    _shortcut(exe)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([str(exe), "--watch"], creationflags=flags, close_fds=True)

    choice = _user_choice()
    lines = ["Готово: Читалка следит за Загрузками и запускается вместе с Windows."]
    if choice and choice != PROG_ID:
        lines.append(f"Для .fb2 Windows сейчас выбирает {choice}: один раз выберите «Открыть с помощью → Читалка → Всегда».")
    else:
        lines.append("Файлы .fb2 открываются Читалкой.")
    return "\n".join(lines)


def unregister() -> str:
    import winreg

    hkcu = winreg.HKEY_CURRENT_USER
    for path in (rf"Software\Classes\{PROG_ID}", APP_KEY, ZIP_VERB):
        _delete_tree(hkcu, path)
    try:
        with winreg.OpenKey(hkcu, r"Software\Classes\.fb2", 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            if winreg.QueryValueEx(key, "")[0] == PROG_ID:
                winreg.DeleteValue(key, "")
    except OSError:
        pass
    try:
        with winreg.OpenKey(hkcu, r"Software\Classes\.fb2\OpenWithProgids", 0, winreg.KEY_WRITE) as key:
            winreg.DeleteValue(key, PROG_ID)
    except OSError:
        pass
    try:
        with winreg.OpenKey(hkcu, RUN_KEY, 0, winreg.KEY_WRITE) as key:
            winreg.DeleteValue(key, "Chitalka")
    except OSError:
        pass
    _notify_shell()
    return "Связь с FB2 и слежение за Загрузками убраны. Работающее слежение закроется после выхода из Windows."
