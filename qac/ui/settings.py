"""设置对话框：快捷键、音频参数、保存位置、行为开关。"""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..config import BITRATES, SAMPLE_RATES, Config
from ..exporter import mp3_available
from ..hotkey import combo_from_event, describe_combo, parse_combo
from ..recorder import list_loopback_devices

PREROLL_CHOICES = (
    (0, "关闭"),
    (500, "0.5 秒"),
    (1000, "1 秒"),
    (2000, "2 秒"),
    (3000, "3 秒"),
)

DURATION_CHOICES = (
    (0, "不限时长"),
    (1, "1 分钟"),
    (3, "3 分钟"),
    (5, "5 分钟"),
    (10, "10 分钟"),
    (20, "20 分钟"),
    (30, "30 分钟"),
    (60, "1 小时"),
)


class HotkeyEdit(QPushButton):
    """点一下开始捕获组合键，按下即生效。"""

    def __init__(self, combo: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._combo = combo
        self._capturing = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(180)
        self.setToolTip("点击后按下新的组合键，Esc 取消")
        self.clicked.connect(self.start_capture)
        self._refresh_text()

    @property
    def combo(self) -> str:
        return self._combo

    def set_combo(self, combo: str) -> None:
        self._combo = combo
        self._refresh_text()

    def _refresh_text(self) -> None:
        self.setText(f"  {describe_combo(self._combo)}  " if self._combo else "  未设置  ")
        self.setStyleSheet("")

    def start_capture(self) -> None:
        self._capturing = True
        self.setText("  请按下组合键…  ")
        self.setStyleSheet(f"border:1px solid {theme.ACCENT}; color:{theme.ACCENT};")
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self._capturing:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Escape:
            self._capturing = False
            self._refresh_text()
            return
        combo = combo_from_event(event)
        if combo and parse_combo_safe(combo):
            self._combo = combo
            self._capturing = False
            self._refresh_text()
            return
        event.accept()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        if self._capturing:
            self._capturing = False
            self._refresh_text()
        super().focusOutEvent(event)


def parse_combo_safe(combo: str) -> bool:
    try:
        parse_combo(combo)
        return True
    except Exception:
        return False


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置 · QuickAudioCuter")
        self.setWindowIcon(theme.make_icon())
        self.setModal(True)
        self.resize(580, 700)
        self.setMinimumWidth(520)

        self.result_config = Config()
        self.result_config.copy_from(cfg)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        title = QLabel("设置")
        title.setObjectName("title")
        root.addWidget(title)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        form = QVBoxLayout(content)
        form.setContentsMargins(0, 0, 8, 0)
        form.setSpacing(10)

        # -------- 快捷键 --------
        hotkey_box = QGroupBox("快捷键")
        hotkey_layout = QFormLayout(hotkey_box)
        hotkey_layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        hotkey_layout.setSpacing(6)
        self.hotkey_edit = HotkeyEdit(cfg.hotkey, self)
        tip = QLabel("按一次开始，再按一次结束")
        tip.setObjectName("hint")
        hotkey_row = QHBoxLayout()
        hotkey_row.setSpacing(10)
        hotkey_row.addWidget(self.hotkey_edit)
        hotkey_row.addWidget(tip)
        hotkey_row.addStretch(1)
        hotkey_layout.addRow("全局快捷键", hotkey_row)
        form.addWidget(hotkey_box)

        # -------- 录音 --------
        audio_box = QGroupBox("录音")
        audio_grid = QGridLayout(audio_box)
        audio_grid.setContentsMargins(8, 12, 8, 6)
        audio_grid.setHorizontalSpacing(8)
        audio_grid.setVerticalSpacing(6)
        audio_grid.setColumnMinimumWidth(0, 92)
        audio_grid.setColumnStretch(1, 1)
        audio_grid.setColumnStretch(2, 1)

        self.device_combo = QComboBox()
        self.device_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.device_combo.setMinimumContentsLength(18)
        self.device_combo.setToolTip("选择当前实际在播放声音的设备（默认扬声器会自动跟随系统）")
        refresh_btn = QPushButton("刷新")
        refresh_btn.setObjectName("ghost")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._reload_devices)
        device_row = QHBoxLayout()
        device_row.setSpacing(8)
        device_row.addWidget(self.device_combo, 1)
        device_row.addWidget(refresh_btn)
        audio_grid.addWidget(QLabel("录音设备"), 0, 0)
        audio_grid.addLayout(device_row, 0, 1, 1, 2)

        self.sr_combo = QComboBox()
        for rate in SAMPLE_RATES:
            self.sr_combo.addItem(f"{rate} Hz", rate)
        self.ch_combo = QComboBox()
        self.ch_combo.addItem("立体声", 2)
        self.ch_combo.addItem("单声道", 1)
        audio_grid.addWidget(QLabel("采样率 / 声道"), 1, 0)
        audio_grid.addWidget(self.sr_combo, 1, 1)
        audio_grid.addWidget(self.ch_combo, 1, 2)

        self.max_combo = QComboBox()
        for minutes, label in DURATION_CHOICES:
            self.max_combo.addItem(label, minutes)
        self.preroll_combo = QComboBox()
        for ms, label in PREROLL_CHOICES:
            self.preroll_combo.addItem(label, ms)
        self.preroll_combo.setToolTip("按下快捷键时，把之前这么长的声音也一起录进去（0 表示只录按下之后的）")
        audio_grid.addWidget(QLabel("最长录音 / 预录"), 2, 0)
        audio_grid.addWidget(self.max_combo, 2, 1)
        audio_grid.addWidget(self.preroll_combo, 2, 2)
        form.addWidget(audio_box)

        # -------- 保存 --------
        save_box = QGroupBox("保存")
        save_layout = QFormLayout(save_box)
        save_layout.setSpacing(6)

        self.fmt_combo = QComboBox()
        self.fmt_combo.addItem("MP3 · 体积小", "mp3")
        self.fmt_combo.addItem("WAV · 无损", "wav")
        self.fmt_combo.currentIndexChanged.connect(self._sync_bitrate)
        self.bitrate_combo = QComboBox()
        for rate in BITRATES:
            self.bitrate_combo.addItem(f"{rate} kbps", rate)
        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(8)
        fmt_row.addWidget(self.fmt_combo, 1)
        fmt_row.addWidget(self.bitrate_combo, 1)
        save_layout.addRow("格式 / 码率", fmt_row)

        self.dir_edit = QLineEdit()
        self.dir_edit.setReadOnly(True)
        self.dir_edit.setPlaceholderText("默认：音乐/QuickAudioCuter")
        browse_btn = QPushButton("选择…")
        browse_btn.setObjectName("ghost")
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._pick_dir)
        open_btn = QPushButton("打开")
        open_btn.setObjectName("ghost")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda: self._open_dir(self.dir_edit.text()))
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse_btn)
        dir_row.addWidget(open_btn)
        save_layout.addRow("保存目录", dir_row)

        self.mp3_warning = QLabel("未检测到 MP3 编码器：执行 pip install lameenc 后才能保存 MP3（否则请选 WAV）")
        self.mp3_warning.setObjectName("hint")
        self.mp3_warning.setWordWrap(True)
        self.mp3_warning.setStyleSheet(f"color:{theme.ACCENT_2};")
        self.mp3_warning.setVisible(not mp3_available())
        save_layout.addRow("", self.mp3_warning)
        form.addWidget(save_box)

        # -------- 行为 --------
        behave_box = QGroupBox("行为")
        behave_row = QHBoxLayout(behave_box)
        behave_row.setContentsMargins(8, 12, 8, 6)
        behave_row.setSpacing(18)
        self.open_editor_check = QCheckBox("录完自动打开剪辑窗口")
        self.open_editor_check.setToolTip("关闭后录制结束会直接把整段音频存到保存目录")
        self.beep_check = QCheckBox("开始 / 结束提示音")
        behave_row.addWidget(self.open_editor_check)
        behave_row.addWidget(self.beep_check)
        behave_row.addStretch(1)
        form.addWidget(behave_box)

        form.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # -------- 按钮 --------
        buttons = QHBoxLayout()
        restore_btn = QPushButton("恢复默认")
        restore_btn.setObjectName("ghost")
        restore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        restore_btn.clicked.connect(self._restore_defaults)
        buttons.addWidget(restore_btn)
        buttons.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        ok_btn = QPushButton("保存")
        ok_btn.setObjectName("primary")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._apply)
        buttons.addWidget(ok_btn)
        root.addLayout(buttons)

        self._load_devices(cfg.device)
        self._load_values(cfg)

    # ---------------- 初始化 ----------------
    def _load_values(self, cfg: Config) -> None:
        index = self.fmt_combo.findData(cfg.fmt)
        self.fmt_combo.setCurrentIndex(max(0, index))
        index = self.bitrate_combo.findData(cfg.bitrate)
        self.bitrate_combo.setCurrentIndex(max(0, index))
        index = self.sr_combo.findData(cfg.samplerate)
        self.sr_combo.setCurrentIndex(max(0, index))
        index = self.ch_combo.findData(cfg.channels)
        self.ch_combo.setCurrentIndex(max(0, index))
        index = self.max_combo.findData(cfg.max_minutes)
        if index < 0:
            self.max_combo.addItem(f"{cfg.max_minutes} 分钟", cfg.max_minutes)
            index = self.max_combo.count() - 1
        self.max_combo.setCurrentIndex(index)
        index = self.preroll_combo.findData(cfg.preroll_ms)
        if index < 0:
            self.preroll_combo.addItem(f"{cfg.preroll_ms} 毫秒", cfg.preroll_ms)
            index = self.preroll_combo.count() - 1
        self.preroll_combo.setCurrentIndex(index)
        self.dir_edit.setText(cfg.output_dir)
        self.open_editor_check.setChecked(cfg.open_editor)
        self.beep_check.setChecked(cfg.play_beep)
        self._sync_bitrate()

    def _load_devices(self, wanted: str) -> None:
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        for name, label in list_loopback_devices():
            self.device_combo.addItem(label, name)
        index = self.device_combo.findData(wanted or "")
        self.device_combo.setCurrentIndex(max(0, index))
        self.device_combo.blockSignals(False)

    def _reload_devices(self) -> None:
        current = self.device_combo.currentData() or ""
        self._load_devices(current)

    def _sync_bitrate(self) -> None:
        self.bitrate_combo.setEnabled(self.fmt_combo.currentData() == "mp3")

    # ---------------- 交互 ----------------
    def _pick_dir(self) -> None:
        start = self.dir_edit.text() or str(Config().out_dir)
        chosen = QFileDialog.getExistingDirectory(self, "选择保存目录", start)
        if chosen:
            self.dir_edit.setText(chosen)

    def _open_dir(self, path: str) -> None:
        target = path or str(Config().out_dir)
        try:
            os.startfile(target)  # type: ignore[attr-defined]
        except Exception:
            subprocess.Popen(["explorer", target])

    def _restore_defaults(self) -> None:
        default = Config()
        self.hotkey_edit.set_combo(default.hotkey)
        self._load_values(default)
        self._load_devices(default.device)

    def _apply(self) -> None:
        hotkey = self.hotkey_edit.combo
        if not parse_combo_safe(hotkey):
            QMessageBox.warning(self, "快捷键无效", "请设置一个包含 Ctrl / Alt / Shift / Win 的组合键。")
            return
        cfg = Config()
        cfg.hotkey = hotkey
        cfg.fmt = self.fmt_combo.currentData() or "mp3"
        cfg.bitrate = int(self.bitrate_combo.currentData() or 192)
        cfg.samplerate = int(self.sr_combo.currentData() or 48000)
        cfg.channels = int(self.ch_combo.currentData() or 2)
        cfg.device = self.device_combo.currentData() or ""
        cfg.max_minutes = int(self.max_combo.currentData() or 0)
        cfg.preroll_ms = int(self.preroll_combo.currentData() or 0)
        cfg.output_dir = self.dir_edit.text().strip()
        cfg.open_editor = self.open_editor_check.isChecked()
        cfg.play_beep = self.beep_check.isChecked()
        cfg.sanitize()
        self.result_config.copy_from(cfg)
        self.accept()
