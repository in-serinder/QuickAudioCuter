"""程序入口。

用法:
    python main.py                常驻托盘运行
    python main.py --selftest     离线自检（不弹托盘、不注册快捷键）
    python main.py --smoke        真实桌面冒烟测试（3 秒后退出）
    QuickAudioCuter.exe --uninstall [--silent]   卸载（仅安装版可用）
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from qac import APP_NAME, APP_TITLE, __version__, theme
from qac.app import MainApp, SingleInstanceGuard


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    testing = "--selftest" in argv
    smoke = "--smoke" in argv
    uninstall = "--uninstall" in argv
    silent = "--silent" in argv

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    theme.install_styles(app)
    app.setWindowIcon(theme.make_icon())

    if uninstall:
        from qac.uninstall import run_uninstall

        return run_uninstall(app, silent=silent)

    if not testing and not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, APP_TITLE, "当前系统没有可用的通知区域（系统托盘），程序无法常驻运行。")
        return 1

    holder: dict[str, MainApp] = {}
    guard = SingleInstanceGuard(
        app,
        on_activate=lambda: holder["app"].on_second_instance() if "app" in holder else None,
    )
    if not guard.is_primary and not testing:
        return 0

    main_app = MainApp(app, testing=testing)
    holder["app"] = main_app

    if testing:
        from qac.selftest import run_selftest

        return run_selftest(app, main_app)

    if smoke:  # 真实桌面环境下的短时冒烟测试：验证托盘与全局快捷键，3 秒后自动退出
        from PySide6.QtCore import QTimer

        print(f"[smoke] tray={QSystemTrayIcon.isSystemTrayAvailable()} "
              f"hotkey={main_app.cfg.hotkey} registered={main_app.hotkey.registered}")
        QTimer.singleShot(3000, main_app.quit)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
