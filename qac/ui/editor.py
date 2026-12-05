"""剪辑窗口：波形选区、试听、导出 WAV / MP3。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import exporter, theme
from ..config import BITRATES, Config
from ..exporter import fmt_time
from .waveform import WaveformView

try:  # 试听需要 QtMultimedia，缺失时自动降级为“不可试听”
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

    _MULTIMEDIA = True
except Exception:  # pragma: no cover
    QAudioOutput = None  # type: ignore[assignment]
    QMediaPlayer = None  # type: ignore[assignment]
    _MULTIMEDIA = False


class _Player(QObject):
    position = Signal(float)
    finished = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._stop_at = 0.0
        self._active = False
        self._player = None
        if _MULTIMEDIA:
            try:
                self._player = QMediaPlayer(self)  # type: ignore[misc]
                self._audio = QAudioOutput(self)   # type: ignore[misc]
                self._audio.setVolume(0.9)
                self._player.setAudioOutput(self._audio)
                self._player.positionChanged.connect(self._on_position)
                self._player.playbackStateChanged.connect(self._on_state)
            except Exception:
                self._player = None

    @property
    def available(self) -> bool:
        return self._player is not None

    def load(self, path: str) -> None:
        if self._player is None:
            return
        self._player.setSource(QUrl.fromLocalFile(path))

    def play(self, start: float, end: float) -> None:
        if self._player is None:
            return
        self._stop_at = max(start + 0.05, end)
        self._active = True
        self._player.setPosition(int(start * 1000))
        self._player.play()

    def stop(self) -> None:
        self._active = False
        if self._player is not None:
            self._player.stop()

    @property
    def playing(self) -> bool:
        return bool(self._player is not None and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)

    def _on_position(self, ms: int) -> None:
        seconds = ms / 1000.0
        self.position.emit(seconds)
        if self._active and seconds >= self._stop_at:
            self.stop()
            self.finished.emit()

    def _on_state(self, state) -> None:
        if self._player is None:
            return
        if state == QMediaPlayer.PlaybackState.StoppedState and self._active:
            self._active = False


class EditorWindow(QWidget):
    saved = Signal(str)
    discardRequested = Signal()

    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("录音剪辑 · QuickAudioCuter")
        self.setWindowIcon(theme.make_icon())
        self.resize(900, 430)
        self.setMinimumSize(680, 380)

        self._cfg = cfg
        self._wav_path: Optional[str] = None
        self._duration = 0.0

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        self._title = QLabel("录音完成")
        self._title.setObjectName("title")
        header.addWidget(self._title)
        header.addStretch(1)
        hint = QLabel("拖动选区两端裁剪 · 双击全选 · 空格试听")
        hint.setObjectName("hint")
        header.addWidget(hint)
        root.addLayout(header)

        self.waveform = WaveformView(self)
        self.waveform.selectionChanged.connect(self._on_selection)
        root.addWidget(self.waveform, 1)

        info = QHBoxLayout()
        info.setSpacing(18)
        self._total_label = QLabel("总时长 --:--")
        self._sel_label = QLabel("选区 --:--")
        self._len_label = QLabel("选中 --:--")
        for label in (self._total_label, self._sel_label, self._len_label):
            label.setStyleSheet(f"color:{theme.MUTED};")
            info.addWidget(label)
        info.addStretch(1)
        self._out_label = QLabel("")
        self._out_label.setObjectName("hint")
        info.addWidget(self._out_label)
        root.addLayout(info)

        row = QHBoxLayout()
        row.setSpacing(10)

        self._play_btn = QPushButton("▶ 试听选区")
        self._play_btn.setObjectName("ghost")
        self._play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._play_btn.clicked.connect(self._toggle_play)
        if not _MULTIMEDIA:
            self._play_btn.setEnabled(False)
            self._play_btn.setToolTip("缺少 QtMultimedia 组件，无法试听")
        row.addWidget(self._play_btn)

        row.addWidget(QLabel("格式"))
        self._fmt_combo = QComboBox()
        self._fmt_combo.addItem("MP3", "mp3")
        self._fmt_combo.addItem("WAV", "wav")
        self._fmt_combo.currentIndexChanged.connect(self._on_fmt_changed)
        row.addWidget(self._fmt_combo)

        self._bitrate_combo = QComboBox()
        for rate in BITRATES:
            self._bitrate_combo.addItem(f"{rate} kbps", rate)
        row.addWidget(self._bitrate_combo)

        row.addStretch(1)

        self._discard_btn = QPushButton("放弃")
        self._discard_btn.setObjectName("danger")
        self._discard_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._discard_btn.clicked.connect(self._discard)
        row.addWidget(self._discard_btn)

        self._save_as_btn = QPushButton("另存为…")
        self._save_as_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_as_btn.clicked.connect(lambda: self._save(ask=True))
        row.addWidget(self._save_as_btn)

        self._save_btn = QPushButton("保存")
        self._save_btn.setObjectName("primary")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.clicked.connect(lambda: self._save(ask=False))
        row.addWidget(self._save_btn)
        root.addLayout(row)

        self._player = _Player(self)
        self._player.position.connect(self._on_play_position)
        self._player.finished.connect(self._on_play_finished)

        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.setInterval(120)
        self._restore_timer.timeout.connect(self._reset_play_button)

        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self._save(ask=False))
        QShortcut(QKeySequence("Space"), self, activated=self._toggle_play)

        self._apply_config()

    # ---------------- 载入 ----------------
    def load(self, wav_path: str) -> bool:
        self._wav_path = str(wav_path)
        try:
            data, sr = exporter.read_wav(wav_path)
            self._duration = data.shape[0] / sr
            self.waveform.set_audio(exporter.peaks(data, 1400), self._duration)
            self._player.load(str(wav_path))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "读取录音失败", str(exc))
            return False
        self._title.setText(f"录音完成 · {fmt_time(self._duration)}")
        self._total_label.setText(f"总时长 {fmt_time(self._duration)}")
        self._on_selection(0.0, self._duration)
        self._out_label.setText(f"保存到 {self._cfg.out_dir}")
        self._out_label.setToolTip(str(self._cfg.out_dir))
        return True

    def _apply_config(self) -> None:
        index = self._fmt_combo.findData(self._cfg.fmt)
        self._fmt_combo.setCurrentIndex(max(0, index))
        rate_index = self._bitrate_combo.findData(self._cfg.bitrate)
        self._bitrate_combo.setCurrentIndex(max(0, rate_index))
        self._on_fmt_changed()

    def _on_fmt_changed(self) -> None:
        self._bitrate_combo.setEnabled(self._fmt_combo.currentData() == "mp3")

    # ---------------- 选区 ----------------
    def _on_selection(self, start: float, end: float) -> None:
        self._sel_label.setText(f"选区 {fmt_time(start)} → {fmt_time(end)}")
        self._len_label.setText(f"选中 {fmt_time(end - start)}")
        self._save_btn.setEnabled(end - start >= 0.1)
        self._save_as_btn.setEnabled(end - start >= 0.1)

    # ---------------- 试听 ----------------
    def _toggle_play(self) -> None:
        if self._player.playing:
            self._player.stop()
            self._restore_timer.start()
            return
        start, end = self.waveform.selection
        if end - start < 0.1:
            return
        self._player.play(start, end)
        self._play_btn.setText("■ 停止试听")

    def _on_play_position(self, seconds: float) -> None:
        self.waveform.set_playhead(seconds)

    def _on_play_finished(self) -> None:
        self._restore_timer.start()

    def _reset_play_button(self) -> None:
        self._play_btn.setText("▶ 试听选区")
        self.waveform.set_playhead(None)

    # ---------------- 保存 ----------------
    def _save(self, ask: bool = False) -> None:
        if not self._wav_path:
            return
        start, end = self.waveform.selection
        if end - start < 0.1:
            QMessageBox.information(self, "选区太短", "请先选择至少 0.1 秒的片段。")
            return
        fmt = self._fmt_combo.currentData() or "wav"
        bitrate = int(self._bitrate_combo.currentData() or 192)

        if ask:
            suggested = str(self._cfg.out_dir / f"{exporter.default_stem()}.{fmt}")
            target, _ = QFileDialog.getSaveFileName(
                self, "保存音频", suggested, "MP3 音频 (*.mp3);;WAV 音频 (*.wav)"
            )
            if not target:
                return
            if fmt == "mp3" and not target.lower().endswith(".mp3"):
                target += ".mp3"
            elif fmt == "wav" and not target.lower().endswith(".wav"):
                target += ".wav"
        else:
            target = str(exporter.unique_path(self._cfg.out_dir, exporter.default_stem(), fmt))

        self._player.stop()
        try:
            self.setCursor(Qt.CursorShape.WaitCursor)
            exporter.export(self._wav_path, target, start_s=start, end_s=end, fmt=fmt, bitrate=bitrate)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        finally:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        self.saved.emit(target)
        self.close()

    def _discard(self) -> None:
        self._player.stop()
        self.discardRequested.emit()
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._player.stop()
        super().closeEvent(event)
