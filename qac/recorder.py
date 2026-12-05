"""系统音频回环录音（WASAPI loopback，通过 soundcard 实现）。

设计要点：
* 采集线程**常驻待命**：应用启动后就把回环流打开，持续读入一个内存环形缓冲。
  这样按下快捷键时不需要重新打开设备（WASAPI 打开一次要 0.3~0.6 秒，会吃掉开头）。
* `preroll_ms` 决定缓冲多少“按下之前”的音频，开始录音时先把它写进文件，实现
  类似 NVIDIA 回放（Instant Replay）的“刚刚那段也录进去”效果。
* 录音在后台线程里流式写入临时 WAV，UI 线程只收进度信号。
"""

from __future__ import annotations

import threading
import time
import wave
from collections import deque
from pathlib import Path
from typing import List, Tuple

import numpy as np
from PySide6.QtCore import QObject, Signal

_BLOCK_SECONDS = 0.02  # 20ms 一块：停止响应快，缓冲粒度细


# --------------------------------------------------------------------------- 设备
def _soundcard():
    import soundcard as sc  # 延迟导入，避免启动即失败

    return sc


def default_loopback_name() -> str:
    try:
        sc = _soundcard()
        return str(sc.default_speaker().name)
    except Exception:
        return ""


def list_loopback_devices() -> List[Tuple[str, str]]:
    """返回 [(设备名, 显示名)]，设备名为空字符串表示“跟随系统默认扬声器”。"""
    items: List[Tuple[str, str]] = [("", "系统默认扬声器（自动跟随）")]
    try:
        sc = _soundcard()
    except Exception:
        return items
    default_name = ""
    try:
        default_name = str(sc.default_speaker().name)
    except Exception:
        pass
    seen: set[str] = set()
    try:
        for mic in sc.all_microphones(include_loopback=True):
            if not getattr(mic, "isloopback", False):
                continue
            name = str(mic.name)
            if name in seen:
                continue
            seen.add(name)
            label = name + ("（默认）" if name == default_name else "")
            items.append((name, label))
    except Exception:
        pass
    return items


def resolve_loopback_mic(device_name: str = ""):
    """取到用于录音的回环麦克风对象。"""
    sc = _soundcard()
    name = (device_name or "").strip()
    if not name:
        speaker = sc.default_speaker()
        return sc.get_microphone(id=str(speaker.name), include_loopback=True)
    for mic in sc.all_microphones(include_loopback=True):
        if getattr(mic, "isloopback", False) and str(mic.name) == name:
            return mic
    # 配置里的设备已经不存在：回退到默认扬声器
    speaker = sc.default_speaker()
    return sc.get_microphone(id=str(speaker.name), include_loopback=True)


# --------------------------------------------------------------------------- 录音器
class Recorder(QObject):
    progress = Signal(float, float)   # (已录秒数（含预录）, 当前峰值 0..1)
    finished = Signal(str, dict)      # (wav 路径, meta)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: threading.Thread | None = None
        self._stop_all = threading.Event()
        self._lock = threading.RLock()

        self._params: tuple[str, int, int] = ("", 48000, 2)
        self._preroll_frames = 0
        self._reopen = False

        self._want_start: str | None = None
        self._want_stop = False

        self._recording = False
        self._wav_path = ""
        self._meta: dict = {}
        self._frames = 0
        self._live_frames = 0

        self._blocks: deque[np.ndarray] = deque()
        self._buf_frames = 0
        self._started_at = 0.0

    # ---------------- 状态 ----------------
    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def wav_path(self) -> str:
        return self._wav_path

    @property
    def meta(self) -> dict:
        return dict(self._meta)

    @property
    def elapsed(self) -> float:
        if not self._started_at:
            return 0.0
        return max(0.0, time.monotonic() - self._started_at)

    # ---------------- 生命周期 ----------------
    def configure(self, device: str, samplerate: int, channels: int, preroll_ms: int = 1000) -> None:
        """设置参数并（重新）打开常驻采集流。可在未录音时随时调用。"""
        frames = int(max(0, preroll_ms) / 1000.0 * max(1, int(samplerate)))
        with self._lock:
            changed = self._params != (device, int(samplerate), int(channels))
            self._params = (device, int(samplerate), int(channels))
            self._preroll_frames = frames
            if changed:
                self._reopen = True
                self._drop_buffer()
        self._ensure_thread()

    def shutdown(self) -> None:
        self._stop_all.set()
        with self._lock:
            self._want_stop = True
        self._join(1.5)

    # ---------------- 控制 ----------------
    def start(
        self,
        wav_path: str | Path,
        *,
        device: str = "",
        samplerate: int = 48000,
        channels: int = 2,
        preroll_ms: int = 1000,
    ) -> bool:
        if self._recording:
            return False
        frames = int(max(0, preroll_ms) / 1000.0 * max(1, int(samplerate)))
        with self._lock:
            params = (device, int(samplerate), int(channels))
            if self._params != params:
                self._params = params
                self._reopen = True
                self._drop_buffer()
            self._preroll_frames = frames
            self._wav_path = str(wav_path)
            self._want_start = str(wav_path)
            self._want_stop = False
            self._recording = True
            self._frames = 0
            self._live_frames = 0
            self._started_at = time.monotonic()
            self._meta = {
                "samplerate": int(samplerate),
                "channels": int(channels),
                "device": device,
                "preroll_ms": int(preroll_ms),
                "wav": str(wav_path),
            }
        self._ensure_thread()
        return True

    def stop(self) -> None:
        if not self._recording:
            return
        with self._lock:
            self._want_stop = True

    # ---------------- 线程管理 ----------------
    def _ensure_thread(self) -> None:
        with self._lock:
            alive = self._thread is not None and self._thread.is_alive()
            if alive or self._stop_all.is_set():
                return
            self._thread = threading.Thread(target=self._loop, name="qac-recorder", daemon=True)
            self._thread.start()

    def _join(self, timeout: float) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _drop_buffer(self) -> None:
        self._blocks.clear()
        self._buf_frames = 0

    # ---------------- 线程体 ----------------
    def _loop(self) -> None:
        while not self._stop_all.is_set():
            with self._lock:
                device, samplerate, channels = self._params
                self._reopen = False
                self._drop_buffer()
            try:
                mic = resolve_loopback_mic(device)
                with mic.recorder(samplerate=samplerate, channels=channels,
                                  blocksize=max(256, int(samplerate * _BLOCK_SECONDS))) as rec:
                    self._session(rec, samplerate, channels)
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    was_recording = self._recording
                    self._recording = False
                    self._want_start = None
                    self._want_stop = False
                    self._started_at = 0.0
                if was_recording:
                    self._meta.update(error=str(exc))
                    self.failed.emit(f"{type(exc).__name__}: {exc}")
                self._stop_all.wait(2.0)

    def _session(self, rec, samplerate: int, channels: int) -> None:
        block_frames = max(256, int(samplerate * _BLOCK_SECONDS))
        wf: wave.Wave_write | None = None
        last_emit = 0.0

        try:
            while not self._stop_all.is_set() and not self._reopen:
                raw = rec.record(numframes=block_frames)
                if raw is None or len(raw) == 0:
                    continue
                arr = self._normalize(raw, channels)
                if arr is None:
                    continue
                pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")

                with self._lock:
                    start_req = self._want_start
                    stop_req = self._want_stop
                    if start_req is not None:
                        self._want_start = None
                    if stop_req:
                        self._want_stop = False
                    preroll_blocks = list(self._blocks) if start_req else []

                if stop_req and wf is not None:
                    wf = self._close_wav(wf)

                if start_req is not None:
                    wf = self._open_wav(start_req, samplerate, channels)
                    with self._lock:
                        self._drop_buffer()
                        self._frames = 0
                        for buffered in preroll_blocks:
                            if wf is not None:
                                wf.writeframes(buffered.tobytes())
                                self._frames += int(buffered.shape[0])
                    self._recording = True

                if wf is not None:
                    wf.writeframes(pcm.tobytes())
                    with self._lock:
                        self._frames += int(pcm.shape[0])
                        self._live_frames += int(pcm.shape[0])
                else:
                    self._push_buffer(pcm)

                now = time.monotonic()
                if now - last_emit >= 0.05:
                    last_emit = now
                    level = float(np.max(np.abs(arr))) if arr.size else 0.0
                    self.progress.emit(self._frames / samplerate if wf is not None else 0.0,
                                       min(1.0, level))
        finally:
            if wf is not None:
                self._close_wav(wf)

    # ---------------- 文件与缓冲 ----------------
    def _open_wav(self, path: str, samplerate: int, channels: int):
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            wf = wave.open(path, "wb")
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(samplerate)
            return wf
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._recording = False
                self._want_start = None
            self.failed.emit(f"无法写入临时录音文件：{exc}")
            return None

    def _close_wav(self, wf):
        try:
            wf.close()
        except Exception:
            pass
        with self._lock:
            self._recording = False
            self._started_at = 0.0
            meta = dict(self._meta)
            meta["duration"] = self._frames / max(1, meta.get("samplerate", 48000))
            meta["live_duration"] = self._live_frames / max(1, meta.get("samplerate", 48000))
            meta["frames"] = self._frames
            path = self._wav_path
        self.finished.emit(path, meta)
        return None

    def _push_buffer(self, pcm: np.ndarray) -> None:
        limit = self._preroll_frames
        if limit <= 0:
            return
        self._blocks.append(pcm)
        self._buf_frames += int(pcm.shape[0])
        while self._buf_frames > limit and self._blocks:
            dropped = self._blocks.popleft()
            self._buf_frames -= int(dropped.shape[0])

    @staticmethod
    def _normalize(raw, channels: int) -> np.ndarray | None:
        arr = np.asarray(raw, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(-1, 1)
        if arr.size == 0:
            return None
        if arr.shape[1] != channels:
            if arr.shape[1] > channels:
                arr = arr[:, :channels]
            else:
                arr = np.repeat(arr, channels, axis=1)
        return arr
