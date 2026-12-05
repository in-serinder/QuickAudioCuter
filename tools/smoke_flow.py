"""真实桌面环境的端到端冒烟测试：快捷键链路 → 录音 → 悬浮条 → 剪辑窗口。

    python tools/smoke_flow.py

会在屏幕上短暂出现录制悬浮条（约 2 秒），不会保存任何音频文件。
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qac import theme  # noqa: E402
from qac.app import MainApp  # noqa: E402
from qac.exporter import read_wav  # noqa: E402

result: dict[str, object] = {}


def play_tone(seconds: float = 1.2, volume: float = 0.05) -> None:
    import soundcard as sc

    sr = 48000
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False, dtype=np.float32)
    tone = volume * np.sin(2 * np.pi * 720 * t)
    data = np.stack([tone, tone], axis=1)
    try:
        with sc.default_speaker().player(samplerate=sr, channels=2) as player:
            player.play(data)
    except Exception as exc:  # noqa: BLE001
        result["tone_error"] = str(exc)


def main() -> int:
    app = QApplication(sys.argv)
    theme.install_styles(app)
    main_app = MainApp(app, testing=False)

    def step_start() -> None:
        result["overlay_before"] = main_app.overlay.isVisible()
        main_app.start_recording()
        result["overlay_visible"] = main_app.overlay.isVisible()
        threading.Thread(target=play_tone, daemon=True).start()

    def step_stop() -> None:
        wav = main_app.recorder.wav_path
        result["wav_path"] = wav
        main_app.finish_recording()

    def step_check() -> None:
        editor = main_app._editor  # noqa: SLF001
        result["overlay_after"] = main_app.overlay.isVisible()
        result["editor_open"] = editor is not None and editor.isVisible()
        if editor is not None:
            result["editor_duration"] = editor.waveform.duration
            result["selection"] = editor.waveform.selection
            editor._discard()  # noqa: SLF001
        wav = str(result.get("wav_path") or "")
        if Path(wav).exists():
            data, sr = read_wav(wav)
            result["captured_seconds"] = round(data.shape[0] / sr, 2)
            result["has_signal"] = bool(float(np.max(np.abs(data))) > 200)
        QTimer.singleShot(300, app.quit)

    QTimer.singleShot(2200, step_start)   # 给常驻采集流留出预热时间
    QTimer.singleShot(4000, step_stop)
    QTimer.singleShot(5200, step_check)
    QTimer.singleShot(12000, app.quit)
    app.exec()

    print("--- 端到端结果 ---")
    for key, value in result.items():
        print(f"{key}: {value}")
    ok = (
        result.get("overlay_visible") is True
        and result.get("overlay_after") is False
        and result.get("editor_open") is True
        and float(result.get("editor_duration") or 0) > 2.7
    )
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
