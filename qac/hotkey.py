"""Windows 全局快捷键（RegisterHotKey + Qt 原生事件过滤器）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Qt, Signal

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

_MOD_BITS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}

_VK_SPECIAL = {
    "space": 0x20, "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B,
    "insert": 0x2D, "ins": 0x2D, "delete": 0x2E, "del": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "printscreen": 0x2C, "prtsc": 0x2C, "pause": 0x13, "capslock": 0x14,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}

_DISPLAY = {
    "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win",
    "space": "Space", "enter": "Enter", "esc": "Esc", "tab": "Tab",
    "delete": "Delete", "insert": "Insert", "home": "Home", "end": "End",
    "pageup": "PgUp", "pagedown": "PgDn", "up": "↑", "down": "↓",
    "left": "←", "right": "→", "printscreen": "PrtSc",
}


def parse_combo(combo: str) -> tuple[int, int]:
    """'ctrl+alt+r' -> (modifier flags, virtual-key code)。解析失败抛 ValueError。"""
    mods = 0
    key = ""
    for part in str(combo or "").lower().replace(" ", "").split("+"):
        if not part:
            continue
        if part in _MOD_BITS:
            mods |= _MOD_BITS[part]
        elif part in ("control", "cmd", "meta", "super"):
            mods |= _MOD_BITS["ctrl"] if part == "control" else _MOD_BITS["win"]
        else:
            key = part
    if not key:
        raise ValueError("快捷键缺少主键")
    if not mods:
        raise ValueError("快捷键需要包含 Ctrl / Alt / Shift / Win 至少一个修饰键")

    if key in _VK_SPECIAL:
        vk = _VK_SPECIAL[key]
    elif len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif len(key) == 1:
        res = ctypes.windll.user32.VkKeyScanW(ord(key))
        vk = res & 0xFF
        if vk == 0xFF:
            raise ValueError(f"不支持的按键：{key}")
    else:
        raise ValueError(f"不支持的按键：{key}")
    return mods, vk


def describe_combo(combo: str) -> str:
    parts = [p for p in str(combo or "").lower().split("+") if p]
    out = []
    for part in parts:
        label = _DISPLAY.get(part)
        if label is None:
            label = part.upper() if len(part) <= 2 else part.capitalize()
        out.append(label)
    return "+".join(out)


def combo_from_event(event) -> str:
    """从 Qt 按键事件生成快捷键字符串；只按了修饰键时返回空串。"""
    key = event.key()
    modifiers = event.modifiers()
    if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
        return ""

    parts: list[str] = []
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        parts.append("ctrl")
    if modifiers & Qt.KeyboardModifier.AltModifier:
        parts.append("alt")
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        parts.append("shift")
    if modifiers & Qt.KeyboardModifier.MetaModifier:
        parts.append("win")

    if not parts:
        return ""

    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        name = chr(ord("a") + int(key) - int(Qt.Key.Key_A))
    elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        name = chr(ord("0") + int(key) - int(Qt.Key.Key_0))
    elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
        name = f"f{int(key) - int(Qt.Key.Key_F1) + 1}"
    else:
        name = {
            Qt.Key.Key_Space: "space", Qt.Key.Key_Return: "enter", Qt.Key.Key_Enter: "enter",
            Qt.Key.Key_Escape: "esc", Qt.Key.Key_Tab: "tab", Qt.Key.Key_Insert: "insert",
            Qt.Key.Key_Delete: "delete", Qt.Key.Key_Home: "home", Qt.Key.Key_End: "end",
            Qt.Key.Key_PageUp: "pageup", Qt.Key.Key_PageDown: "pagedown",
            Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down", Qt.Key.Key_Left: "left",
            Qt.Key.Key_Right: "right", Qt.Key.Key_Print: "printscreen",
        }.get(key, "")
    if not name:
        return ""
    return "+".join(parts + [name])


class HotkeyManager(QObject, QAbstractNativeEventFilter):
    """注册一个系统级热键。需要传入一个真实窗口句柄（隐藏窗口即可）。"""

    triggered = Signal()

    def __init__(self, hwnd: int, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        QAbstractNativeEventFilter.__init__(self)
        self._hwnd = int(hwnd)
        self._id = 0xB0C1
        self._registered = False
        self._current = ""
        QCoreApplication.instance().installNativeEventFilter(self)

    @property
    def current(self) -> str:
        return self._current

    @property
    def registered(self) -> bool:
        return self._registered

    def register(self, combo: str) -> bool:
        self.unregister()
        try:
            mods, vk = parse_combo(combo)
        except ValueError:
            return False
        ok = bool(ctypes.windll.user32.RegisterHotKey(self._hwnd, self._id, mods | MOD_NOREPEAT, vk))
        if ok:
            self._registered = True
            self._current = combo
        return ok

    def unregister(self) -> None:
        if self._registered:
            ctypes.windll.user32.UnregisterHotKey(self._hwnd, self._id)
            self._registered = False
            self._current = ""

    def dispose(self) -> None:
        self.unregister()
        try:
            QCoreApplication.instance().removeNativeEventFilter(self)
        except Exception:
            pass

    # ---------------- 原生事件 ----------------
    def nativeEventFilter(self, event_type, message):  # noqa: N802
        try:
            et = bytes(event_type) if not isinstance(event_type, str) else event_type.encode()
        except Exception:
            et = b""
        if et not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0
        try:
            msg = wintypes.MSG.from_address(int(message))
        except Exception:
            return False, 0
        if msg.message == WM_HOTKEY and int(msg.wParam) == self._id:
            self.triggered.emit()
            return True, 0
        return False, 0
