"""生成 README 用的界面截图（真实字体渲染，但不显示到屏幕上）。

    python tools/make_screenshots.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qac import theme  # noqa: E402
from qac import exporter  # noqa: E402
from qac.config import Config, cache_dir  # noqa: E402
from qac.ui.editor import EditorWindow  # noqa: E402
from qac.ui.overlay import RecordingBar  # noqa: E402
from qac.ui.settings import SettingsDialog  # noqa: E402

DOCS = ROOT / "docs"


def _no_show(widget: QWidget) -> None:
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)


def _demo_wav(path: Path, seconds: float = 16.0, sr: int = 48000) -> Path:
    """带停顿与强弱变化的示例音频，波形截出来更像真实录音。"""
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False, dtype=np.float32)
    env = np.zeros_like(t)
    rng = np.random.default_rng(7)
    pos = 0.0
    while pos < seconds - 0.6:
        length = float(rng.uniform(0.6, 2.4))
        a, b = int(pos * sr), min(int((pos + length) * sr), t.size)
        if b > a:
            env[a:b] = np.hanning(b - a) * float(rng.uniform(0.35, 0.95))
        pos += length + float(rng.uniform(0.15, 0.7))
    sig = 0.5 * np.sin(2 * np.pi * 220 * t) + 0.28 * np.sin(2 * np.pi * 660 * t)
    sig = sig * env * 0.55
    data = np.stack([sig, sig * 0.82], axis=1)
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    exporter.write_wav(path, pcm, sr)
    return path


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    theme.install_styles(app)
    DOCS.mkdir(parents=True, exist_ok=True)
    work = cache_dir() / "shots"
    work.mkdir(parents=True, exist_ok=True)
    cfg = Config()
    wav = _demo_wav(work / "demo.wav")

    editor = EditorWindow(cfg)
    _no_show(editor)
    editor.load(str(wav))
    editor.resize(900, 430)
    editor.show()
    editor.waveform.set_selection(2.6, 11.4, emit=True)
    editor.waveform.set_playhead(6.4)
    app.processEvents()
    time.sleep(0.2)
    app.processEvents()
    editor.grab().save(str(DOCS / "editor.png"))
    editor.close()

    dialog = SettingsDialog(cfg)
    _no_show(dialog)
    dialog.show()
    app.processEvents()
    time.sleep(0.15)
    app.processEvents()
    dialog.grab().save(str(DOCS / "settings.png"))
    dialog.close()

    bar = RecordingBar("Ctrl+Alt+S")
    _no_show(bar)
    bar.start_display(0)
    bar.set_level(0.58)
    app.processEvents()
    time.sleep(1.4)
    app.processEvents()
    bar.grab().save(str(DOCS / "overlay.png"))
    bar.stop_display()

    print("截图已写入:", DOCS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
