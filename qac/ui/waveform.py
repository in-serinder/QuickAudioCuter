"""波形显示 + 选区拖拽控件。"""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .. import theme
from ..exporter import fmt_time

PAD_X = 10
PAD_TOP = 10
PAD_BOTTOM = 22
HANDLE_HIT = 8


class WaveformView(QWidget):
    selectionChanged = Signal(float, float)   # start, end (秒)
    seekRequested = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._peaks = np.zeros(1, dtype=np.float32)
        self._duration = 0.0
        self._start = 0.0
        self._end = 0.0
        self._playhead: Optional[float] = None
        self._drag: Optional[str] = None  # "start" / "end" / "new"
        self._anchor = 0.0
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---------------- 数据 ----------------
    def set_audio(self, peaks: np.ndarray, duration: float) -> None:
        self._peaks = np.asarray(peaks, dtype=np.float32) if len(peaks) else np.zeros(1, dtype=np.float32)
        self._duration = float(duration)
        self._start, self._end = 0.0, self._duration
        self._playhead = None
        self.update()

    def set_selection(self, start: float, end: float, emit: bool = False) -> None:
        self._start = max(0.0, min(float(start), self._duration))
        self._end = max(self._start, min(float(end), self._duration))
        self.update()
        if emit:
            self.selectionChanged.emit(self._start, self._end)

    def set_playhead(self, seconds: Optional[float]) -> None:
        self._playhead = seconds
        self.update()

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def selection(self) -> tuple[float, float]:
        return self._start, self._end

    # ---------------- 坐标换算 ----------------
    def _track_rect(self) -> QRectF:
        return QRectF(PAD_X, PAD_TOP, max(1.0, self.width() - PAD_X * 2), max(1.0, self.height() - PAD_TOP - PAD_BOTTOM))

    def _time_to_x(self, seconds: float) -> float:
        rect = self._track_rect()
        if self._duration <= 0:
            return rect.left()
        return rect.left() + rect.width() * (seconds / self._duration)

    def _x_to_time(self, x: float) -> float:
        rect = self._track_rect()
        if rect.width() <= 0 or self._duration <= 0:
            return 0.0
        ratio = (x - rect.left()) / rect.width()
        return max(0.0, min(self._duration, ratio * self._duration))

    # ---------------- 绘制 ----------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(outer, 10, 10)
        painter.fillPath(path, QColor("#111419"))
        painter.setPen(QPen(QColor(theme.BORDER)))
        painter.drawPath(path)

        rect = self._track_rect()
        center_y = rect.center().y()

        # 选区背景
        x_start = self._time_to_x(self._start)
        x_end = self._time_to_x(self._end)
        sel = QRectF(x_start, rect.top(), max(1.0, x_end - x_start), rect.height())
        painter.fillRect(sel, QColor(255, 92, 92, 26))

        # 中线
        painter.setPen(QPen(QColor("#232936"), 1))
        painter.drawLine(QPointF(rect.left(), center_y), QPointF(rect.right(), center_y))

        # 波形
        peaks = self._peaks
        count = max(1, int(rect.width()))
        step = max(1, count // 420)
        bar_w = max(1.0, step * 0.52)
        half = rect.height() / 2 - 2
        wave_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        wave_grad.setColorAt(0.0, QColor("#ffa08f"))
        wave_grad.setColorAt(0.5, QColor(theme.ACCENT))
        wave_grad.setColorAt(1.0, QColor("#ffa08f"))
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(0, count, step):
            idx = int(i / count * len(peaks))
            value = float(peaks[min(idx, len(peaks) - 1)])
            if value <= 0.0005:
                continue
            x = rect.left() + i
            h = max(1.0, (value ** 0.72) * half)
            inside = x_start <= x <= x_end
            painter.setBrush(wave_grad if inside else QColor("#39424f"))
            painter.drawRoundedRect(QRectF(x, center_y - h, bar_w, h * 2), bar_w / 2, bar_w / 2)

        # 时间刻度
        tick_pen = QPen(QColor("#252b36"))
        painter.setPen(tick_pen)
        painter.setFont(QFont("Consolas", 7))
        ticks = self._tick_times()
        for sec in ticks:
            x = self._time_to_x(sec)
            painter.setPen(tick_pen)
            painter.drawLine(QPointF(x, rect.bottom()), QPointF(x, rect.bottom() + 4))
            painter.setPen(QColor("#5f6879"))
            label = fmt_time(sec, with_tenths=False)
            painter.drawText(QRectF(x - 26, rect.bottom() + 3, 52, 14), Qt.AlignmentFlag.AlignHCenter, label)

        # 选区边界手柄
        for x, active in ((x_start, self._drag == "start"), (x_end, self._drag == "end")):
            painter.setPen(QPen(QColor(theme.ACCENT if not active else "#ffffff"), 2))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT if not active else "#ffffff"))
            for y in (rect.top() + 2, rect.bottom() - 10):
                painter.drawRoundedRect(QRectF(x - 3.5, y, 7, 9), 3, 3)

        # 播放头
        if self._playhead is not None:
            px = self._time_to_x(self._playhead)
            painter.setPen(QPen(QColor("#ffffff"), 1.4))
            painter.drawLine(QPointF(px, rect.top()), QPointF(px, rect.bottom()))
        painter.end()

    def _tick_times(self) -> list[float]:
        if self._duration <= 0:
            return []
        target = 5
        candidates = [0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600]
        step = candidates[-1]
        for cand in candidates:
            if self._duration / cand <= target:
                step = cand
                break
        ticks = []
        value = 0.0
        while value <= self._duration + 1e-6:
            ticks.append(value)
            value += step
        return ticks

    # ---------------- 交互 ----------------
    def _hit(self, x: float) -> Optional[str]:
        if abs(x - self._time_to_x(self._start)) <= HANDLE_HIT:
            return "start"
        if abs(x - self._time_to_x(self._end)) <= HANDLE_HIT:
            return "end"
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._duration <= 0:
            return
        x = event.position().x()
        hit = self._hit(x)
        self._drag = hit or "new"
        if hit:
            self._anchor = self._start if hit == "start" else self._end
        else:
            self._anchor = self._x_to_time(x)
            self.set_selection(self._anchor, self._anchor)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        x = event.position().x()
        if self._drag is None:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._hit(x) else Qt.CursorShape.CrossCursor)
            return
        value = self._x_to_time(x)
        if self._drag == "start":
            self.set_selection(min(value, self._end - 0.05), self._end)
        elif self._drag == "end":
            self.set_selection(self._start, max(value, self._start + 0.05))
        else:
            self.set_selection(min(self._anchor, value), max(self._anchor, value))
            self._drag = "new"
            self._anchor = self._anchor
        self.selectionChanged.emit(self._start, self._end)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag == "new" and self._end - self._start < 0.15:
            self.set_selection(0.0, self._duration)
            self.selectionChanged.emit(self._start, self._end)
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.set_selection(0.0, self._duration, emit=True)
        self._drag = None
