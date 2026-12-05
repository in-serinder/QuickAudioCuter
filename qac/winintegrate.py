"""Windows 集成能力：快捷方式、注册表（卸载信息 / 开机自启 / App Paths）、删除目录。

安装程序与主程序的卸载流程共用这里，避免两份重复实现。
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import tempfile
import time
import winreg
from pathlib import Path
from typing import Optional

APP_DISPLAY = "QuickAudioCuter 快录音频"
APP_EXE = "QuickAudioCuter.exe"
PUBLISHER = "QuickAudioCuter"

UNINSTALL_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\QuickAudioCuter"
RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_PATHS_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths\QuickAudioCuter.exe"

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

# CSIDL
_CSIDL_DESKTOPDIRECTORY = 0x0010
_CSIDL_PROGRAMS = 0x0002
_CSIDL_STARTMENU = 0x000B


# --------------------------------------------------------------------------- 路径
def _shell_folder(csidl: int) -> Path:
    buf = ctypes.create_unicode_buffer(1024)
    try:
        if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return Path.home()


def desktop_dir() -> Path:
    return _shell_folder(_CSIDL_DESKTOPDIRECTORY)


def programs_dir() -> Path:
    """开始菜单 -> 程序。"""
    return _shell_folder(_CSIDL_PROGRAMS)


def start_menu_dir() -> Path:
    return _shell_folder(_CSIDL_STARTMENU)


def shortcut_paths() -> dict[str, Path]:
    desktop = desktop_dir()
    programs = programs_dir()
    return {
        "desktop": desktop / "QuickAudioCuter.lnk",
        "startmenu": programs / "QuickAudioCuter.lnk",
        "uninstall": programs / "卸载 QuickAudioCuter.lnk",
    }


# --------------------------------------------------------------------------- 进程
def kill_running(exclude_current: bool = True) -> None:
    """结束正在运行的实例（升级/卸载前调用）。"""
    cmd = ["taskkill", "/IM", APP_EXE, "/F"]
    if exclude_current:
        cmd.extend(["/FI", f"PID ne {os.getpid()}"])
    try:
        subprocess.run(cmd, capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=10)
    except Exception:
        pass
    if exclude_current:
        time.sleep(0.4)


def schedule_delete_dir(path: str | Path, delay: int = 2) -> None:
    """当前进程退出后再删除目录（自我卸载用）。

    直接把 powershell 以 DETACHED_PROCESS 拉起来，在某些作业对象（job）里会随父进程一起被结束，
    所以用 `cmd /c start` 真正把子进程分离出去；脚本写到临时目录，执行完自己删掉。
    """
    script_file = Path(tempfile.gettempdir()) / f"qac-cleanup-{os.getpid()}.ps1"
    lines = [
        f"Start-Sleep -Seconds {int(delay)}",
        f"Remove-Item -LiteralPath {_ps_quote(path)} -Recurse -Force -ErrorAction SilentlyContinue",
        "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue",
        "",
    ]
    script = chr(10).join(lines)
    try:
        script_file.write_text(script, encoding="utf-8-sig")
        subprocess.Popen(
            ["cmd", "/c", "start", "", "/min", "powershell", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script_file)],
            creationflags=CREATE_NO_WINDOW,
            close_fds=True,
        )
    except Exception:
        pass


# --------------------------------------------------------------------------- 快捷方式
def _ps_quote(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def create_shortcut(
    lnk: str | Path,
    target: str | Path,
    *,
    arguments: str = "",
    workdir: str | Path = "",
    icon: str = "",
    description: str = "",
) -> bool:
    script = (
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({_ps_quote(lnk)});"
        f"$s.TargetPath={_ps_quote(target)};"
        f"$s.Arguments={_ps_quote(arguments)};"
        f"$s.WorkingDirectory={_ps_quote(workdir or Path(target).parent)};"
        f"$s.IconLocation={_ps_quote(icon or str(target))};"
        f"$s.Description={_ps_quote(description)};"
        "$s.Save()"
    )
    try:
        Path(lnk).parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
            timeout=20,
        )
        return proc.returncode == 0 and Path(lnk).exists()
    except Exception:
        return False


def remove_file(path: str | Path) -> None:
    try:
        p = Path(path)
        if p.exists():
            p.unlink()
    except OSError:
        pass


def remove_shortcuts() -> None:
    for path in shortcut_paths().values():
        remove_file(path)


# --------------------------------------------------------------------------- 注册表
def _set_value(key, name: str, value, kind=None) -> None:
    if kind is None:
        kind = winreg.REG_SZ
    winreg.SetValueEx(key, name, 0, kind, value)


def dir_size_kb(path: str | Path) -> int:
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
    except OSError:
        pass
    return max(0, total // 1024)


def install_registry(install_dir: str | Path, version: str) -> None:
    install_dir = Path(install_dir)
    exe = install_dir / APP_EXE
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_SUBKEY) as key:
        _set_value(key, "DisplayName", APP_DISPLAY)
        _set_value(key, "DisplayVersion", str(version))
        _set_value(key, "Publisher", PUBLISHER)
        _set_value(key, "DisplayIcon", f"{exe},0")
        _set_value(key, "InstallLocation", str(install_dir))
        _set_value(key, "UninstallString", f'"{exe}" --uninstall')
        _set_value(key, "QuietUninstallString", f'"{exe}" --uninstall --silent')
        _set_value(key, "InstallDate", time.strftime("%Y%m%d"))
        _set_value(key, "EstimatedSize", dir_size_kb(install_dir), winreg.REG_DWORD)
        _set_value(key, "NoModify", 1, winreg.REG_DWORD)
        _set_value(key, "NoRepair", 1, winreg.REG_DWORD)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APP_PATHS_SUBKEY) as key:
        _set_value(key, "", str(exe))
        _set_value(key, "Path", str(install_dir))


def _delete_tree(root, subkey: str) -> None:
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_ALL_ACCESS) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_tree(root, f"{subkey}\\{child}")
    except OSError:
        return
    try:
        winreg.DeleteKey(root, subkey)
    except OSError:
        pass


def remove_registry() -> None:
    _delete_tree(winreg.HKEY_CURRENT_USER, UNINSTALL_SUBKEY)
    _delete_tree(winreg.HKEY_CURRENT_USER, APP_PATHS_SUBKEY)


def installed_location() -> Optional[Path]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_SUBKEY) as key:
            value, _ = winreg.QueryValueEx(key, "InstallLocation")
            path = Path(value)
            return path if path.exists() else None
    except OSError:
        return None


def installed_version() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_SUBKEY) as key:
            value, _ = winreg.QueryValueEx(key, "DisplayVersion")
            return str(value)
    except OSError:
        return ""


# --------------------------------------------------------------------------- 开机自启
def set_autostart(exe: str | Path, enabled: bool = True) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, "QuickAudioCuter", 0, winreg.REG_SZ, f'"{exe}"')
            else:
                try:
                    winreg.DeleteValue(key, "QuickAudioCuter")
                except OSError:
                    pass
    except OSError:
        pass


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY) as key:
            winreg.QueryValueEx(key, "QuickAudioCuter")
            return True
    except OSError:
        return False
