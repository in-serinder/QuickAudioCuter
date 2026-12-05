"""录制悬浮条：类似截图工具弹出的小窗口，显示计时与电平，可停止 / 放弃。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..exporter import fmt_time

BAR_WIDTH = 540
BAR_HEIGHT = 88


class _RecDot(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self._phase = 0.0

    def set_phase(self, phase: float) -> None:
        self._phase = phase
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2, self.height() / 2
        pulse = 0.55 + 0.45 * abs((self._phase % 1.0) * 2 - 1)
        glow = QColor(theme.ACCENT)
        glow.setAlphaF(0.18 + 0.30 * pulse)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(cx - 9, cy - 9, 18, 18))
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawEllipse(QRectF(cx - 5, cy - 5, 10, 10))
        painter.end()


class _LevelMeter(QWidget):
    SEGMENTS = 22

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(126, 22)
        self._level = 0.0
        self._target = 0.0

    def set_level(self, value: float) -> None:
        self._target = max(0.0, min(1.0, float(value)))

    def tick(self) -> None:
        # 上升快、回落慢，观感更像真实的电平表
        if self._target > self._level:
            self._level = self._target
        else:
            self._level = max(self._target, self._level * 0.82)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        gap = 2.0
        seg_w = (self.width() - gap * (self.SEGMENTS - 1)) / self.SEGMENTS
        active = int(round(self._level ** 0.6 * self.SEGMENTS))
        for i in range(self.SEGMENTS):
            if i < active:
                ratio = i / max(1, self.SEGMENTS - 1)
                color = theme.mix(theme.OK, theme.ACCENT, min(1.0, ratio * 1.25))
            else:
                color = QColor("#2a3040")
            painter.setBrush(color)
            h = 10 + 10 * (i / (self.SEGMENTS - 1))
            painter.drawRoundedRect(QRectF(i * (seg_w + gap), (self.height() - h) / 2, seg_w, h), 1.4, 1.4)
        painter.end()


class RecordingBar(QWidget):
    stopRequested = Signal()
    cancelRequested = Signal()
    limitReached = Signal()

    def __init__(self, hotkey_label: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(BAR_WIDTH, BAR_HEIGHT)
        self.setWindowTitle("正在录音")

        self._drag_offset: QPoint | None = None
        self._hotkey_label = hotkey_label
        self._limit_seconds = 0
        self._limit_fired = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 12, 14, 8)
        root.setSpacing(2)

        row = QHBoxLayout()
        row.setSpacing(12)
        self._dot = _RecDot(self)
        row.addWidget(self._dot)

        rec_label = QLabel("REC")
        rec_font = QFont("Segoe UI", 9)
        rec_font.setBold(True)
        rec_label.setFont(rec_font)
        rec_label.setStyleSheet(f"color:{theme.ACCENT}; letter-spacing:2px;")
        row.addWidget(rec_label)

        self._timer_label = QLabel("00:00.0")
        timer_font = QFont("Consolas", 19)
        timer_font.setBold(True)
        self._timer_label.setFont(timer_font)
        self._timer_label.setStyleSheet(f"color:{theme.TEXT};")
        self._timer_label.setMinimumWidth(112)
        row.addWidget(self._timer_label)

        self._meter = _LevelMeter(self)
        row.addWidget(self._meter)
        row.addStretch(1)

        self._stop_btn = QPushButton("停止")
        self._stop_btn.setObjectName("primary")
        self._stop_btn.setFixedHeight(34)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setToolTip("结束录音并进入剪辑（Enter）")
        self._stop_btn.clicked.connect(self.stopRequested)
        row.addWidget(self._stop_btn)

        self._cancel_btn = QPushButton()
        self._cancel_btn.setObjectName("ghost")
        self._cancel_btn.setIcon(theme.make_close_icon())
        self._cancel_btn.setIconSize(QSize(14, 14))
        self._cancel_btn.setFixedSize(34, 34)
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setToolTip("放弃本次录音（Esc）")
        self._cancel_btn.clicked.connect(self.cancelRequested)
        row.addWidget(self._cancel_btn)
        root.addLayout(row)

        hint = f"再按一次 {hotkey_label} 或点“停止”结束录音" if hotkey_label else "点“停止”结束录音"
        self._hint = QLabel(hint)
        self._hint.setObjectName("hint")
        hint_font = QFont("Microsoft YaHei UI", 8)
        self._hint.setFont(hint_font)
        self._hint.setStyleSheet(f"color:{theme.MUTED};")
        root.addWidget(self._hint)

        self._shown = 0.0
        self._ticker = QTimer(self)
        self._ticker.setInterval(50)
        self._ticker.timeout.connect(self._on_tick)

        self._phase = 0.0

    # ---------------- 展示 ----------------
    def set_hotkey_label(self, label: str) -> None:
        self._hotkey_label = label
        self._hint.setText(f"再按一次 {label} 或点“停止”结束录音" if label else "点“停止”结束录音")

    def start_display(self, limit_minutes: int = 0) -> None:
        self._limit_seconds = max(0, int(limit_minutes)) * 60
        self._limit_fired = False
        self._phase = 0.0
        self._meter.set_level(0.0)
        self._shown = 0.0
        self._timer_label.setText("00:00.0")
        self._place()
        self.show()
        self.raise_()
        self._ticker.start()

    def stop_display(self) -> None:
        self._ticker.stop()
        self.hide()

    @property
    def elapsed(self) -> float:
        return self._shown

    def set_progress(self, seconds: float) -> None:
        """用录音线程上报的真实时长驱动计时，避免显示时长与实际波形不一致。"""
        self._shown = max(self._shown, float(seconds))

    def _place(self) -> None:
        screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.move(area.center().x() - BAR_WIDTH // 2, area.bottom() - BAR_HEIGHT - 64)

    # ---------------- 数据 ----------------
    def set_level(self, value: float) -> None:
        self._meter.set_level(value)

    def _on_tick(self) -> None:
        seconds = self._shown
        self._timer_label.setText(fmt_time(seconds))
        self._phase = (self._phase + 0.05) % 1.0
        self._dot.set_phase(self._phase)
        self._meter.tick()
        if self._limit_seconds and not self._limit_fired and seconds >= self._limit_seconds:
            self._limit_fired = True
            self.limitReached.emit()

    # ---------------- 绘制 ----------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        bg = QColor("#15181f")
        bg.setAlpha(246)
        painter.fillPath(path, bg)
        painter.setPen(QColor("#343b48"))
        painter.drawPath(path)
        # 左侧强调条
        accent = QRectF(rect.left() + 1, rect.top() + 18, 3, rect.height() - 36)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawRoundedRect(accent, 1.5, 1.5)
        painter.end()

    # ---------------- 交互 ----------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.cancelRequested.emit()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.stopRequested.emit()
        else:
            super().keyPressEvent(event)
