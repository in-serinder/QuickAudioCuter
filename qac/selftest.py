"""离线自检：不注册全局快捷键、不弹托盘，验证编码链路与界面能否正常构建。"""

from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
from PySide6.QtWidgets import QApplication

from . import exporter
from .config import Config, cache_dir, normalize_hotkey
from .hotkey import describe_combo, parse_combo


def _make_test_wav(path: Path, seconds: float = 2.0, sr: int = 48000) -> Path:
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False, dtype=np.float32)
    left = 0.45 * np.sin(2 * np.pi * 440 * t)
    right = 0.30 * np.sin(2 * np.pi * 660 * t)
    data = np.stack([left, right], axis=1)
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def run_selftest(app: QApplication, main_app) -> int:
    checks: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))
        print(("[OK]  " if ok else "[FAIL] ") + name + (f"  ({detail})" if detail else ""))

    work = cache_dir() / "selftest"
    work.mkdir(parents=True, exist_ok=True)
    src = _make_test_wav(work / "sine.wav")

    # ---- 1. WAV 读取 ----
    try:
        data, sr = exporter.read_wav(src)
        record("读取 WAV", data.shape == (96000, 2) and sr == 48000, f"shape={data.shape} sr={sr}")
    except Exception as exc:  # noqa: BLE001
        record("读取 WAV", False, str(exc))
        data, sr = np.zeros((1, 2), dtype=np.int16), 48000

    # ---- 2. 波形峰值 ----
    try:
        peaks = exporter.peaks(data, 800)
        record("波形包络", len(peaks) == 800 and 0.2 < float(peaks.max()) <= 1.0, f"max={peaks.max():.2f}")
    except Exception as exc:  # noqa: BLE001
        record("波形包络", False, str(exc))

    # ---- 3. MP3 导出 ----
    try:
        mp3_path = work / "full.mp3"
        exporter.export(src, mp3_path, start_s=0.0, end_s=2.0, fmt="mp3", bitrate=192)
        head = mp3_path.read_bytes()[:3]
        record("导出 MP3", mp3_path.stat().st_size > 2000 and (head == b"ID3" or head[0] == 0xFF),
               f"{mp3_path.stat().st_size} bytes")
    except Exception as exc:  # noqa: BLE001
        record("导出 MP3", False, str(exc))

    # ---- 4. 选区裁剪 ----
    try:
        clip = work / "clip.wav"
        exporter.export(src, clip, start_s=0.5, end_s=1.5, fmt="wav")
        clipped, csr = exporter.read_wav(clip)
        dur = clipped.shape[0] / csr
        record("选区裁剪 WAV", abs(dur - 1.0) < 0.01, f"duration={dur:.3f}s")
    except Exception as exc:  # noqa: BLE001
        record("选区裁剪 WAV", False, str(exc))

    # ---- 5. 配置与快捷键解析 ----
    try:
        cfg = Config()
        cfg.fmt = "MP3"
        cfg.bitrate = 999
        cfg.channels = 9
        cfg.sanitize()
        ok = cfg.fmt == "mp3" and cfg.bitrate == 320 and cfg.channels == 2
        record("配置归一化", ok, f"fmt={cfg.fmt} bitrate={cfg.bitrate} ch={cfg.channels}")
    except Exception as exc:  # noqa: BLE001
        record("配置归一化", False, str(exc))

    try:
        combo = normalize_hotkey(" Alt + Ctrl + R ")
        mods, vk = parse_combo(combo)
        record("快捷键解析", combo == "ctrl+alt+r" and mods == 0x0003 and vk == ord("R"),
               f"{combo} -> mods=0x{mods:x} vk=0x{vk:x} ({describe_combo(combo)})")
    except Exception as exc:  # noqa: BLE001
        record("快捷键解析", False, str(exc))

    # ---- 6. 界面构建 ----
    try:
        from .ui.editor import EditorWindow

        cfg = Config()
        editor = EditorWindow(cfg)
        editor.load(str(src))
        app.processEvents()
        editor.resize(900, 430)
        app.processEvents()
        shot = work / "editor.png"
        editor.grab().save(str(shot))
        record("剪辑窗口", editor.waveform.duration > 1.9, f"截图 {shot.name}")
        editor.close()
        editor.deleteLater()
    except Exception as exc:  # noqa: BLE001
        record("剪辑窗口", False, f"{type(exc).__name__}: {exc}")

    try:
        from .ui.settings import SettingsDialog

        dialog = SettingsDialog(Config())
        dialog.show()
        app.processEvents()
        shot = work / "settings.png"
        dialog.grab().save(str(shot))
        record("设置窗口", dialog.hotkey_edit.combo != "", f"快捷键={describe_combo(dialog.hotkey_edit.combo)}")
        dialog.close()
        dialog.deleteLater()
    except Exception as exc:  # noqa: BLE001
        record("设置窗口", False, f"{type(exc).__name__}: {exc}")

    try:
        bar = main_app.overlay
        bar.set_hotkey_label(describe_combo(main_app.cfg.hotkey))
        bar.start_display(0)
        bar.set_level(0.65)
        app.processEvents()
        shot = work / "overlay.png"
        bar.grab().save(str(shot))
        bar.stop_display()
        record("录制悬浮条", True, f"截图 {shot.name}")
    except Exception as exc:  # noqa: BLE001
        record("录制悬浮条", False, f"{type(exc).__name__}: {exc}")

    # ---- 7. 剪辑窗口保存流程 ----
    try:
        from .ui.editor import EditorWindow

        out_dir = work / "out"
        out_dir.mkdir(exist_ok=True)
        for stale in out_dir.glob("*"):
            stale.unlink()
        cfg = Config()
        cfg.output_dir = str(out_dir)
        cfg.fmt = "mp3"
        editor = EditorWindow(cfg)
        editor.load(str(src))
        editor.waveform.set_selection(0.4, 1.6, emit=True)
        saved_paths: list[str] = []
        editor.saved.connect(saved_paths.append)
        editor._save(ask=False)  # noqa: SLF001 - 自检直接走保存分支
        app.processEvents()
        produced = list(out_dir.glob("*.mp3"))
        ok = bool(saved_paths) and bool(produced) and produced[0].stat().st_size > 2000
        record("剪辑窗口保存", ok, produced[0].name if produced else "未生成文件")
        editor.deleteLater()
    except Exception as exc:  # noqa: BLE001
        record("剪辑窗口保存", False, f"{type(exc).__name__}: {exc}")

    # ---- 8. 设置项应用 ----
    try:
        from .ui.settings import SettingsDialog

        dialog = SettingsDialog(Config())
        dialog.fmt_combo.setCurrentIndex(dialog.fmt_combo.findData("wav"))
        dialog.bitrate_combo.setCurrentIndex(dialog.bitrate_combo.findData(320))
        dialog.sr_combo.setCurrentIndex(dialog.sr_combo.findData(44100))
        dialog.ch_combo.setCurrentIndex(dialog.ch_combo.findData(1))
        dialog.max_combo.setCurrentIndex(dialog.max_combo.findData(5))
        dialog.preroll_combo.setCurrentIndex(dialog.preroll_combo.findData(2000))
        dialog.open_editor_check.setChecked(False)
        dialog._apply()  # noqa: SLF001
        rc = dialog.result_config
        ok = (rc.fmt == "wav" and rc.bitrate == 320 and rc.samplerate == 44100
              and rc.channels == 1 and rc.max_minutes == 5 and rc.preroll_ms == 2000
              and rc.open_editor is False)
        record("设置项应用", ok, f"{rc.fmt}/{rc.bitrate}k/{rc.samplerate}Hz/{rc.channels}ch preroll={rc.preroll_ms}ms")
        dialog.deleteLater()
    except Exception as exc:  # noqa: BLE001
        record("设置项应用", False, f"{type(exc).__name__}: {exc}")

    # ---- 9. 回环设备 ----
    try:
        from .recorder import list_loopback_devices

        devices = list_loopback_devices()
        record("回环设备枚举", len(devices) >= 1, f"{len(devices)} 项，默认：{devices[1][1] if len(devices) > 1 else '无'}")
    except Exception as exc:  # noqa: BLE001
        record("回环设备枚举", False, str(exc))

    failed = [name for name, ok, _ in checks if not ok]
    print("-" * 56)
    print(f"通过 {len(checks) - len(failed)}/{len(checks)}；失败项：{failed or '无'}")

    try:  # 打包后的程序没有控制台，把结果同时落盘方便验证
        lines = [f"{'OK  ' if ok else 'FAIL'}  {name}  {detail}".rstrip() for name, ok, detail in checks]
        lines.append("")
        lines.append(f"result: {len(checks) - len(failed)}/{len(checks)} passed, failed={failed or 'none'}")
        lines.append(f"python: {sys.version.split()[0]}  frozen: {getattr(sys, 'frozen', False)}")
        (cache_dir() / "selftest_report.txt").write_text(chr(10).join(lines), encoding="utf-8")
    except Exception:
        pass
    main_app.hotkey.dispose()
    app.quit()
    return 0 if not failed else 1
