"""QuickAudioCuter 安装程序（PySide6 向导，无需管理员权限）。

打包方式见 tools/build_release.py：把 onedir 产物作为 payload 一起塞进单文件 exe。
静默安装：QuickAudioCuter_Setup_x.y.z.exe --silent --dir "D:\\Apps\\QuickAudioCuter" [--no-desktop] [--no-autostart]
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qac import theme
from qac import winintegrate as wi

APP_NAME = "QuickAudioCuter"
APP_DISPLAY = wi.APP_DISPLAY
VERSION = "1.0.0"


# --------------------------------------------------------------------------- 工具
def payload_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidate = Path(base) / "payload"
        if candidate.exists():
            return candidate
    if getattr(sys, "frozen", False):  # onedir 版安装程序：payload 就在 exe 旁边
        candidate = Path(sys.executable).resolve().parent / "payload"
        if candidate.exists():
            return candidate
    for candidate in (ROOT / "release" / APP_NAME, ROOT / "dist" / APP_NAME):
        if (candidate / wi.APP_EXE).exists():
            return candidate
    return ROOT / "dist" / APP_NAME


def default_target() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(local) / "Programs" / APP_NAME


def payload_size_mb() -> float:
    folder = payload_dir()
    total = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total / (1024 * 1024)


def validate_target(target: Path) -> Optional[str]:
    text = str(target).strip()
    if not text:
        return "请填写安装位置。"
    try:
        target = Path(text)
    except Exception:
        return "安装位置不是有效路径。"
    if not target.is_absolute():
        return "请使用绝对路径。"
    lowered = str(target).lower()
    for bad in ("\\windows", "\\program files", "\\program files (x86)", "\\programdata"):
        if lowered.startswith("c:" + bad):
            return "请不要安装到系统目录，换一个普通文件夹（默认位置即可）。"
    if target.drive and len(str(target)) <= 3:
        return "请不要直接安装到盘符根目录。"
    return None


def install_to(
    target: Path,
    *,
    desktop_shortcut: bool = True,
    autostart: bool = False,
    progress: Optional[Callable[[int, int, Path], None]] = None,
) -> Path:
    source = payload_dir()
    if not source.exists():
        raise RuntimeError(f"安装包内缺少程序文件：{source}")

    target = Path(target)
    wi.kill_running()
    target.mkdir(parents=True, exist_ok=True)

    files = sorted(p for p in source.rglob("*") if p.is_file())
    total = len(files)
    for index, src in enumerate(files, start=1):
        rel = src.relative_to(source)
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if progress:
            progress(index, total, rel)

    exe = target / wi.APP_EXE
    if not exe.exists():
        raise RuntimeError("复制完成但找不到主程序，安装包可能已损坏。")

    paths = wi.shortcut_paths()
    wi.create_shortcut(
        paths["startmenu"], exe, workdir=target, icon=f"{exe},0",
        description=f"{APP_DISPLAY} - 快捷键截取系统音频并剪辑",
    )
    wi.create_shortcut(
        paths["uninstall"], exe, arguments="--uninstall", workdir=target, icon=f"{exe},0",
        description="卸载 QuickAudioCuter",
    )
    if desktop_shortcut:
        wi.create_shortcut(paths["desktop"], exe, workdir=target, icon=f"{exe},0", description=APP_DISPLAY)
    else:
        wi.remove_file(paths["desktop"])

    wi.set_autostart(exe, enabled=autostart)
    wi.install_registry(target, VERSION)
    return exe


# --------------------------------------------------------------------------- 界面
class InstallerWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} 安装程序")
        self.setWindowIcon(theme.make_icon())
        self.setFixedSize(640, 435)

        self._installed_exe: Optional[Path] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_options_page())
        self.stack.addWidget(self._build_progress_page())
        self.stack.addWidget(self._build_done_page())
        root.addWidget(self.stack, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("ghost")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.close)
        self.primary_btn = QPushButton("安装")
        self.primary_btn.setObjectName("primary")
        self.primary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary_btn.setDefault(True)
        self.primary_btn.clicked.connect(self._on_primary)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.primary_btn)
        root.addLayout(buttons)

    # ---------------- 页面 ----------------
    def _build_header(self, subtitle: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(theme.make_icon().pixmap(56, 56))
        icon.setFixedSize(56, 56)
        row.addWidget(icon)

        texts = QVBoxLayout()
        texts.setSpacing(2)
        title = QLabel(f"安装 {APP_DISPLAY}")
        title.setObjectName("title")
        sub = QLabel(subtitle)
        sub.setObjectName("hint")
        texts.addWidget(title)
        texts.addWidget(sub)
        row.addLayout(texts, 1)
        return row

    def _build_options_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addLayout(self._build_header(f"版本 {VERSION} · 常驻托盘的快捷键录音工具"))

        hint = QLabel("安装位置")
        hint.setObjectName("hint")
        layout.addWidget(hint)

        path_row = QHBoxLayout()
        self.dir_edit = QLineEdit(str(default_target()))
        browse = QPushButton("浏览…")
        browse.setObjectName("ghost")
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.clicked.connect(self._browse)
        path_row.addWidget(self.dir_edit, 1)
        path_row.addWidget(browse)
        layout.addLayout(path_row)

        layout.addSpacing(4)
        self.desktop_check = QCheckBox("创建桌面快捷方式")
        self.desktop_check.setChecked(True)
        self.autostart_check = QCheckBox("开机自动启动（登录后静默驻留托盘）")
        self.launch_check = QCheckBox("安装完成后立即启动")
        self.launch_check.setChecked(True)
        layout.addWidget(self.desktop_check)
        layout.addWidget(self.autostart_check)
        layout.addWidget(self.launch_check)

        features = QLabel(
            "· 回环录制系统正在播放的声音，不需要麦克风或“立体声混音”\n"
            "· 按 Ctrl+Alt+S 开始，再按一次结束并进入波形剪辑\n"
            "· 导出 MP3 / WAV，可设置预录缓冲与最长录音时长"
        )
        features.setObjectName("hint")
        features.setWordWrap(True)
        features.setContentsMargins(0, 10, 0, 0)
        layout.addWidget(features)

        self.info_label = QLabel()
        self.info_label.setObjectName("hint")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        existing = wi.installed_location()
        self.upgrade_label = QLabel()
        self.upgrade_label.setWordWrap(True)
        self.upgrade_label.setStyleSheet(f"color:{theme.ACCENT_2};")
        layout.addWidget(self.upgrade_label)
        if existing:
            self.dir_edit.setText(str(existing))
            old_version = wi.installed_version() or "未知"
            self.upgrade_label.setText(
                f"检测到已安装版本 {old_version}（{existing}），继续将覆盖升级，设置和录音会保留。"
            )
        else:
            self.upgrade_label.hide()

        layout.addStretch(1)
        self._refresh_info()

        self.dir_edit.textChanged.connect(self._refresh_info)
        return page

    def _build_progress_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(self._build_header("正在写入文件…"))

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(True)
        self.progress.setFixedHeight(18)
        layout.addWidget(self.progress)

        self.progress_detail = QLabel("准备中…")
        self.progress_detail.setObjectName("hint")
        layout.addWidget(self.progress_detail)

        self.task_label = QLabel("请稍候，安装过程不会修改系统设置，也不需要管理员权限。")
        self.task_label.setObjectName("hint")
        self.task_label.setWordWrap(True)
        layout.addWidget(self.task_label)
        layout.addStretch(1)
        return page

    def _build_done_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(self._build_header("安装完成，程序已在后台待命"))

        self.done_label = QLabel()
        self.done_label.setWordWrap(True)
        self.done_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.done_label)

        tip = QLabel("按 Ctrl+Alt+S（或单击托盘图标）即可开始截取电脑正在播放的声音。")
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        layout.addWidget(tip)
        layout.addStretch(1)
        return page

    # ---------------- 行为 ----------------
    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择安装位置", self.dir_edit.text())
        if folder:
            self.dir_edit.setText(str(Path(folder) / APP_NAME))

    def _refresh_info(self) -> None:
        try:
            size = payload_size_mb()
        except Exception:
            size = 0.0
        self.info_label.setText(
            f"将安装到当前用户目录，占用约 {size:.0f} MB，无需管理员权限。"
            "卸载可从开始菜单快捷方式或 Windows“应用和功能”进行。"
        )

    def _on_primary(self) -> None:
        if self.stack.currentIndex() == 2:
            self._finish()
            return
        target_text = self.dir_edit.text().strip()
        error = validate_target(Path(target_text) if target_text else default_target())
        if error:
            QMessageBox.warning(self, "安装位置不可用", error)
            return

        target = Path(target_text)
        self.stack.setCurrentIndex(1)
        self.primary_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.primary_btn.setText("安装中…")
        self.progress.setValue(0)
        self.progress_detail.setText("正在准备…")
        QApplication.processEvents()

        start = time.monotonic()

        def on_progress(index: int, total: int, rel: Path) -> None:
            percent = int(index * 100 / max(1, total))
            if index % 8 == 0 or index == total:
                self.progress.setValue(percent)
                text = str(rel)
                self.progress_detail.setText(text if len(text) < 72 else "…" + text[-71:])
                QApplication.processEvents()

        try:
            exe = install_to(
                target,
                desktop_shortcut=self.desktop_check.isChecked(),
                autostart=self.autostart_check.isChecked(),
                progress=on_progress,
            )
        except Exception as exc:  # noqa: BLE001
            self.stack.setCurrentIndex(0)
            self.primary_btn.setEnabled(True)
            self.cancel_btn.setEnabled(True)
            self.primary_btn.setText("安装")
            QMessageBox.critical(self, "安装失败", f"{type(exc).__name__}: {exc}")
            return

        self._installed_exe = exe
        elapsed = max(0.0, time.monotonic() - start)
        self.progress.setValue(100)
        self.progress_detail.setText("完成")
        self.done_label.setText(
            f"程序位置：{exe}\n"
            f"耗时：{elapsed:.1f} 秒\n"
            "桌面与开始菜单快捷方式已就绪，也可以从 Windows“应用和功能”卸载。"
        )
        self.stack.setCurrentIndex(2)
        self.primary_btn.setText("完成")
        self.primary_btn.setEnabled(True)
        self.cancel_btn.hide()
        QApplication.processEvents()

    def _finish(self) -> None:
        if self._installed_exe and self.launch_check.isChecked():
            try:
                subprocess.Popen(
                    [str(self._installed_exe)],
                    cwd=str(self._installed_exe.parent),
                    creationflags=wi.DETACHED_PROCESS,
                    close_fds=True,
                )
            except Exception:
                pass
        self.close()


# --------------------------------------------------------------------------- 入口
def parse_args(argv: list[str]) -> dict:
    opts = {"silent": False, "dir": "", "desktop": True, "autostart": False, "launch": False}
    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg == "--silent":
            opts["silent"] = True
        elif arg == "--no-desktop":
            opts["desktop"] = False
        elif arg == "--no-autostart":
            opts["autostart"] = False
        elif arg == "--dir" and index + 1 < len(argv):
            index += 1
            opts["dir"] = argv[index]
        elif arg == "--launch":
            opts["launch"] = True
        index += 1
    return opts


def main(argv: list[str]) -> int:
    opts = parse_args(argv)
    target = Path(opts["dir"]) if opts["dir"] else default_target()

    if opts["silent"]:
        try:
            exe = install_to(target, desktop_shortcut=opts["desktop"], autostart=opts["autostart"])
        except Exception as exc:  # noqa: BLE001
            print(f"[install] failed: {type(exc).__name__}: {exc}")
            return 1
        print(f"[install] ok: {exe}")
        return 0

    app = QApplication(argv)
    app.setApplicationName(f"{APP_NAME} Setup")
    app.setStyle("Fusion")
    theme.install_styles(app)

    window = InstallerWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
