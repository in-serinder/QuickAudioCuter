"""音频文件读写、裁剪与 MP3 编码（lameenc 优先，ffmpeg 兜底）。"""

from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path
from typing import Optional

import numpy as np

_lameenc = None
_lameenc_checked = False


def _get_lameenc():
    global _lameenc, _lameenc_checked
    if not _lameenc_checked:
        _lameenc_checked = True
        try:
            import lameenc  # type: ignore

            _lameenc = lameenc
        except Exception:
            _lameenc = None
    return _lameenc


def ffmpeg_path() -> Optional[str]:
    return shutil.which("ffmpeg")


def mp3_available() -> bool:
    return _get_lameenc() is not None or ffmpeg_path() is not None


# --------------------------------------------------------------------------- 读写
def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        channels = wf.getnchannels()
        sr = wf.getframerate()
        width = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if width != 2:
        raise ValueError(f"暂只支持 16bit WAV（当前 {width * 8}bit）")
    data = np.frombuffer(raw, dtype="<i2")
    if channels > 1:
        data = data.reshape(-1, channels)
    else:
        data = data.reshape(-1, 1)
    return data, sr


def write_wav(path: str | Path, data: np.ndarray, sr: int) -> None:
    channels = data.shape[1] if data.ndim > 1 else 1
    flat = data.astype("<i2", copy=False).reshape(-1)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(flat.tobytes())


# --------------------------------------------------------------------------- MP3
def encode_mp3(dst: str | Path, data: np.ndarray, sr: int, bitrate: int = 192) -> str:
    """把 int16 PCM 数据编码成 MP3，返回实际使用的编码器名称。"""
    channels = data.shape[1] if data.ndim > 1 else 1
    pcm = data.astype("<i2", copy=False).reshape(-1).tobytes()

    lameenc = _get_lameenc()
    if lameenc is not None:
        enc = lameenc.Encoder()
        enc.set_bit_rate(int(bitrate))
        enc.set_in_sample_rate(int(sr))
        enc.set_channels(int(channels))
        enc.set_quality(2)
        payload = enc.encode(pcm) + enc.flush()
        Path(dst).write_bytes(bytes(payload))
        return "lameenc"

    exe = ffmpeg_path()
    if exe:
        cmd = [
            exe, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "s16le", "-ar", str(int(sr)), "-ac", str(int(channels)), "-i", "pipe:0",
            "-codec:a", "libmp3lame", "-b:a", f"{int(bitrate)}k",
            str(dst),
        ]
        proc = subprocess.run(cmd, input=pcm, capture_output=True)
        if proc.returncode != 0 or not Path(dst).exists():
            raise RuntimeError("ffmpeg 编码失败：" + proc.stderr.decode("utf-8", "ignore")[-400:])
        return "ffmpeg"

    raise RuntimeError("缺少 MP3 编码器，请先 pip install lameenc（或安装 ffmpeg）")


# --------------------------------------------------------------------------- 裁剪
def slice_audio(data: np.ndarray, sr: int, start_s: float, end_s: float) -> np.ndarray:
    total = data.shape[0]
    start = int(max(0.0, min(start_s, total / sr)) * sr)
    end = int(max(0.0, min(end_s, total / sr)) * sr)
    if end - start < 1:
        end = min(total, start + 1)
    return data[start:end]


def export(
    src_wav: str | Path,
    dst: str | Path,
    *,
    start_s: float | None = None,
    end_s: float | None = None,
    fmt: str = "mp3",
    bitrate: int = 192,
) -> str:
    """把临时录音按选区导出，返回写入的路径。"""
    data, sr = read_wav(src_wav)
    duration = data.shape[0] / sr
    start = 0.0 if start_s is None else max(0.0, float(start_s))
    end = duration if end_s is None else min(duration, float(end_s))
    if end - start <= 0.01:
        raise ValueError("选区过短")
    chunk = slice_audio(data, sr, start, end)

    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    fmt = (fmt or "wav").lower()
    if fmt == "mp3":
        encode_mp3(dst, chunk, sr, bitrate)
    else:
        write_wav(dst, chunk, sr)
    return str(dst)


def unique_path(folder: str | Path, stem: str, ext: str) -> Path:
    folder = Path(folder)
    ext = ext if ext.startswith(".") else "." + ext
    candidate = folder / f"{stem}{ext}"
    index = 2
    while candidate.exists():
        candidate = folder / f"{stem}({index}){ext}"
        index += 1
    return candidate


# --------------------------------------------------------------------------- 波形
def peaks(data: np.ndarray, buckets: int = 1600) -> np.ndarray:
    """把 PCM 压缩成 0..1 的峰值包络，用于绘制波形。"""
    if data.size == 0:
        return np.zeros(buckets, dtype=np.float32)
    mono = data.astype(np.float32)
    if mono.ndim > 1:
        mono = mono.mean(axis=1)
    mono = np.abs(mono) / 32768.0
    total = mono.shape[0]
    buckets = max(1, int(buckets))
    if total <= buckets:
        out = np.zeros(buckets, dtype=np.float32)
        out[:total] = mono
        return out
    edges = np.linspace(0, total, buckets + 1).astype(np.int64)
    out = np.zeros(buckets, dtype=np.float32)
    step = max(1, total // buckets)
    for i in range(buckets):
        seg = mono[edges[i]: edges[i + 1]] if edges[i + 1] > edges[i] else mono[edges[i]: edges[i] + step]
        if seg.size:
            out[i] = float(seg.max())
    return np.clip(out, 0.0, 1.0)


def fmt_time(seconds: float, with_tenths: bool = True) -> str:
    seconds = max(0.0, float(seconds))
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(int(minutes), 60)
    if with_tenths:
        body = f"{rest:04.1f}"
    else:
        body = f"{int(rest):02d}"
    if hours:
        return f"{hours}:{minutes:02d}:{body}"
    return f"{minutes:02d}:{body}"


def default_stem(prefix: str = "录音") -> str:
    from datetime import datetime

    return f"{prefix}_{datetime.now():%Y-%m-%d_%H-%M-%S}"
