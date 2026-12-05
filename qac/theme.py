"""视觉样式：调色板、全局 QSS、程序化绘制的托盘/窗口图标（不依赖任何图片资源）。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

BG = "#14161b"
PANEL = "#1c2028"
PANEL_2 = "#222732"
BORDER = "#2e3440"
TEXT = "#e9ecf3"
MUTED = "#98a2b3"
ACCENT = "#ff5c5c"
ACCENT_2 = "#ff8a3d"
OK = "#35d07f"

def build_qss(check_image: str = "") -> str:
    """构建全局样式；check_image 是勾选图标路径（由 ensure_check_image 生成）。"""
    return f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "PingFang SC",
                 "Noto Sans CJK SC", "Source Han Sans SC", sans-serif;
    font-size: 13px;
}}
QDialog {{ background: {BG}; }}
QLabel {{ background: transparent; color: {TEXT}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#title {{ font-size: 17px; font-weight: 600; }}
QLabel#hint {{ color: {MUTED}; font-size: 12px; }}

QPushButton {{
    background: {PANEL_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 15px;
    color: {TEXT};
}}
QPushButton:hover {{ background: #2b3140; border-color: #3c4454; }}
QPushButton:pressed {{ background: #191d25; }}
QPushButton:disabled {{ color: #5b6373; background: #1a1e25; border-color: #242a34; }}
QPushButton#primary {{
    background: {ACCENT}; border: none; color: #ffffff; font-weight: 600;
}}
QPushButton#primary:hover {{ background: #ff7373; }}
QPushButton#primary:pressed {{ background: #e04a4a; }}
QPushButton#ghost {{ background: transparent; border: 1px solid {BORDER}; color: #c3cad6; }}
QPushButton#ghost:hover {{ background: {PANEL_2}; }}
QPushButton#danger {{ background: transparent; border: 1px solid #7a3a3a; color: #ff8f8f; }}
QPushButton#danger:hover {{ background: #3a1f22; }}

QLineEdit, QSpinBox, QComboBox, QDoubleSpinBox {{
    background: #171b22;
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background: {PANEL};
    border: 1px solid {BORDER};
    selection-background-color: #333b4b;
    outline: none;
}}
QComboBox::drop-down {{ border: none; width: 20px; }}

QCheckBox {{ background: transparent; spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {BORDER}; background: #171b22;
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{check_image}"); }}

QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 10px;
    padding: 10px 10px 8px 10px;
    background: {PANEL};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: {MUTED};
    background: transparent;
}}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #39414f; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4a5464; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: #2c3443; }}
QMenu::item:disabled {{ color: #6b7383; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}

QToolTip {{
    background: {PANEL_2}; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px;
}}
QMessageBox {{ background: {BG}; }}
QSlider::groove:horizontal {{ height: 4px; background: #2b313d; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; background: {ACCENT};
}}
"""


def mix(color_a: str, color_b: str, t: float) -> QColor:
    a, b = QColor(color_a), QColor(color_b)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


def _draw_icon(painter: QPainter, size: float, recording: bool = False) -> None:
    rect = QRectF(0, 0, size, size)
    radius = size * 0.26

    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor(ACCENT))
    grad.setColorAt(1.0, QColor(ACCENT_2 if not recording else "#ff3b52"))
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(size * 0.04, size * 0.04, -size * 0.04, -size * 0.04), radius, radius)
    painter.fillPath(path, grad)

    # 白色波形（5 根柱子），中间高两边低
    bars = (0.30, 0.52, 0.72, 0.46, 0.24)
    bar_w = size * 0.075
    gap = size * 0.055
    total_w = len(bars) * bar_w + (len(bars) - 1) * gap
    start_x = (size - total_w) / 2
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 235))
    for index, rel_h in enumerate(bars):
        h = size * rel_h
        x = start_x + index * (bar_w + gap)
        y = (size - h) / 2
        painter.drawRoundedRect(QRectF(x, y, bar_w, h), bar_w / 2, bar_w / 2)


def make_icon(recording: bool = False) -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        _draw_icon(painter, float(size), recording)
        painter.end()
        icon.addPixmap(pix)
    return icon


def dot_pixmap(color: str, diameter: int = 12) -> QPixmap:
    pix = QPixmap(diameter, diameter)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(QPointF(diameter / 2, diameter / 2), diameter / 2 - 0.5, diameter / 2 - 0.5)
    painter.end()
    return pix


def ensure_check_image() -> str:
    """在配置目录生成一个白色勾选图标，供 QSS 的 checkbox 使用。"""
    from .config import app_dir

    assets = app_dir() / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    path = assets / "check.png"
    if not path.exists():
        pix = QPixmap(12, 12)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor("#ffffff"), 1.9)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline(QPolygonF([QPointF(2.6, 6.3), QPointF(4.9, 8.7), QPointF(9.6, 2.9)]))
        painter.end()
        pix.save(str(path), "PNG")
    return path.as_posix()


def make_close_icon(color: str = "#c8cfdb", size: int = 13) -> QIcon:
    icon = QIcon()
    for scale in (1, 2):
        pix = QPixmap(size * scale, size * scale)
        pix.fill(Qt.GlobalColor.transparent)
        pix.setDevicePixelRatio(float(scale))
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(color), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        inset = 2.5
        painter.drawLine(QPointF(inset, inset), QPointF(size - inset, size - inset))
        painter.drawLine(QPointF(size - inset, inset), QPointF(inset, size - inset))
        painter.end()
        icon.addPixmap(pix)
    return icon


def install_styles(app) -> None:
    app.setStyleSheet(build_qss(ensure_check_image()))
