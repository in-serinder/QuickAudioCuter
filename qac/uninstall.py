"""卸载流程（由安装后的 QuickAudioCuter.exe --uninstall 触发）。"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from . import winintegrate as wi
from .config import Config


def run_uninstall(app: QApplication, silent: bool = False) -> int:
    if not getattr(sys, "frozen", False):
        if not silent:
            QMessageBox.warning(
                None,
                "无法卸载",
                "当前是以源码方式运行的，卸载功能只在安装版程序中可用。\n"
                "如果你装过安装包，请从开始菜单或“应用和功能”里卸载。",
            )
        return 2

    install_dir = Path(sys.executable).resolve().parent

    if not silent:
        box = QMessageBox()
        box.setWindowTitle("卸载 QuickAudioCuter")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("确定要从这台电脑上卸载 QuickAudioCuter 吗？")
        box.setInformativeText(
            f"程序目录：{install_dir}\n\n"
            "• 会删除程序文件、桌面/开始菜单快捷方式、开机自启项和卸载登记\n"
            f"• 不会删除你的录音文件和设置（{Config().out_dir}、配置文件）"
        )
        yes = box.addButton("卸载", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return 0

    try:
        wi.set_autostart(install_dir / wi.APP_EXE, False)
        wi.remove_shortcuts()
        wi.remove_registry()
    except Exception:
        pass

    wi.schedule_delete_dir(install_dir, 2)

    if not silent:
        info = QMessageBox()
        info.setWindowTitle("卸载完成")
        info.setIcon(QMessageBox.Icon.Information)
        info.setText("QuickAudioCuter 已从系统中移除。")
        info.setInformativeText(f"录音文件与设置都还在：\n{Config().out_dir}")
        info.exec()
    return 0
