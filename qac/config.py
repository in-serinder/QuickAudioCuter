"""配置读写：JSON 存放在 %APPDATA%\\QuickAudioCuter\\config.json。"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import APP_NAME

FORMATS = ("mp3", "wav")
BITRATES = (128, 192, 256, 320)
SAMPLE_RATES = (44100, 48000)


def app_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or tempfile.gettempdir()
    path = Path(base) / APP_NAME / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_output_dir() -> Path:
    music = Path.home() / "Music"
    if not music.exists():
        music = Path.home()
    path = music / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Config:
    hotkey: str = "ctrl+alt+s"          # 全局快捷键（小写，用 + 连接）
    fmt: str = "mp3"                    # mp3 / wav
    bitrate: int = 192                  # mp3 码率 kbps
    samplerate: int = 48000
    channels: int = 2                   # 1 / 2
    device: str = ""                    # 回环设备名，空 = 默认扬声器
    output_dir: str = ""                # 空 = 音乐/QuickAudioCuter
    open_editor: bool = True            # 录完自动打开剪辑窗口
    max_minutes: int = 0                # 0 = 不限时长
    preroll_ms: int = 1000              # 按下快捷键前额外保留的音频（0 = 关闭）
    play_beep: bool = True              # 开始/结束提示音

    # ---------- 路径 ----------
    @property
    def out_dir(self) -> Path:
        raw = (self.output_dir or "").strip()
        path = Path(raw) if raw else default_output_dir()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            path = default_output_dir()
        return path

    # ---------- 读写 ----------
    @classmethod
    def path(cls) -> Path:
        return app_dir() / "config.json"

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        try:
            raw = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cfg
        if not isinstance(raw, dict):
            return cfg
        known = {f.name: f.type for f in fields(cls)}
        for key, value in raw.items():
            if key not in known:
                continue
            try:
                setattr(cfg, key, value)
            except Exception:
                continue
        cfg.sanitize()
        return cfg

    def save(self) -> None:
        self.sanitize()
        data = json.dumps(asdict(self), ensure_ascii=False, indent=2)
        cls = type(self)
        tmp = cls.path().with_suffix(".json.tmp")
        tmp.write_text(data, encoding="utf-8")
        os.replace(tmp, cls.path())

    def sanitize(self) -> None:
        if str(self.fmt).lower() not in FORMATS:
            self.fmt = "mp3"
        self.fmt = str(self.fmt).lower()
        try:
            self.bitrate = int(self.bitrate)
        except Exception:
            self.bitrate = 192
        if self.bitrate not in BITRATES:
            self.bitrate = min(BITRATES, key=lambda b: abs(b - self.bitrate))
        try:
            self.samplerate = int(self.samplerate)
        except Exception:
            self.samplerate = 48000
        if self.samplerate not in SAMPLE_RATES:
            self.samplerate = 48000
        try:
            self.channels = int(self.channels)
        except Exception:
            self.channels = 2
        if self.channels not in (1, 2):
            self.channels = 2
        try:
            self.max_minutes = max(0, int(self.max_minutes))
        except Exception:
            self.max_minutes = 0
        try:
            self.preroll_ms = max(0, min(3000, int(self.preroll_ms)))
        except Exception:
            self.preroll_ms = 1000
        self.hotkey = normalize_hotkey(self.hotkey) or "ctrl+alt+s"
        self.device = str(self.device or "")
        self.output_dir = str(self.output_dir or "")
        self.open_editor = bool(self.open_editor)
        self.play_beep = bool(self.play_beep)

    def copy_from(self, other: "Config") -> None:
        for f in fields(self):
            setattr(self, f.name, getattr(other, f.name))
        self.sanitize()


def normalize_hotkey(text: str) -> str:
    """归一化快捷键字符串，例如 'Ctrl+Shift+R' -> 'ctrl+shift+r'。"""
    order = ("ctrl", "alt", "shift", "win")
    mods: list[str] = []
    key = ""
    for part in str(text or "").replace(" ", "").split("+"):
        if not part:
            continue
        low = part.lower()
        alias = {"control": "ctrl", "cmd": "win", "meta": "win", "super": "win"}.get(low, low)
        if alias in order:
            if alias not in mods:
                mods.append(alias)
        else:
            key = alias
    if not key:
        return ""
    mods.sort(key=order.index)
    if not mods:
        return ""
    return "+".join(mods + [key]).lower()
