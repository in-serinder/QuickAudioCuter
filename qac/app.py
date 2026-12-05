"""主控制器：托盘、全局快捷键、录制悬浮条与剪辑窗口的串联。"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QAction, QFont
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QWidget,
)

from . import APP_TITLE, __version__, exporter, theme
from .config import Config, cache_dir
from .exporter import fmt_time
from .hotkey import HotkeyManager, describe_combo
from .recorder import Recorder, resolve_loopback_mic
from .ui.editor import EditorWindow
from .ui.overlay import RecordingBar
from .ui.settings import SettingsDialog


def _beep(kind: str) -> None:
    def run() -> None:
        try:
            import winsound

            if kind == "start":
                winsound.Beep(920, 70)
            elif kind == "stop":
                winsound.Beep(620, 90)
            else:
                winsound.Beep(320, 140)
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()


class MainApp(QObject):
    def __init__(self, app: QApplication, testing: bool = False) -> None:
        super().__init__(app)
        self.app = app
        self.testing = testing
        self.cfg = Config.load()
        self._first_run = not Config.path().exists()
        self._discarding = False
        self._editor: Optional[EditorWindow] = None
        self._last_wav: Optional[str] = None
        self._recording = False
        self._finalizing = False

        # 隐藏窗口只为拿到一个真实 HWND 给 RegisterHotKey 用
        self._anchor = QWidget()
        self._anchor.setWindowTitle("QuickAudioCuter Hotkey Host")
        self._anchor.resize(1, 1)
        self._anchor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self._anchor.show()

        self.recorder = Recorder(self)
        if not testing:
            # 启动即打开回环流待命，这样按下快捷键能立刻开录（也才有预录缓冲）
            self.recorder.configure(self.cfg.device, self.cfg.samplerate, self.cfg.channels, self.cfg.preroll_ms)
        self.overlay = RecordingBar(describe_combo(self.cfg.hotkey))
        self.overlay.stopRequested.connect(self.finish_recording)
        self.overlay.cancelRequested.connect(self.cancel_recording)
        self.overlay.limitReached.connect(self.finish_recording)

        self.recorder.progress.connect(self._on_progress)
        self.recorder.finished.connect(self._on_record_finished)
        self.recorder.failed.connect(self._on_record_failed)

        self.hotkey = HotkeyManager(int(self._anchor.winId()), self)
        self.hotkey.triggered.connect(self.toggle_recording)

        self._build_tray()
        self._clean_cache()

        if not testing:
            self._bootstrap_hotkey()
            QTimer.singleShot(600, self._first_run_tip)

    # ------------------------------------------------------------------ 托盘
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(theme.make_icon(), self)
        self.tray.setToolTip(self._tooltip_text())

        menu = QMenu()
        font = QFont("Microsoft YaHei UI", 9)
        menu.setFont(font)

        self.record_action = QAction(self._record_action_text(), self)
        self.record_action.triggered.connect(self.toggle_recording)
        menu.addAction(self.record_action)

        self.editor_action = QAction("剪辑上次录音…", self)
        self.editor_action.triggered.connect(self.open_last_recording)
        self.editor_action.setEnabled(False)
        menu.addAction(self.editor_action)

        menu.addSeparator()
        settings_action = QAction("设置…", self)
        settings_action.triggered.connect(self.open_settings)
        menu.addAction(settings_action)

        folder_action = QAction("打开保存文件夹", self)
        folder_action.triggered.connect(self.open_output_dir)
        menu.addAction(folder_action)

        menu.addSeparator()
        about_action = QAction("关于", self)
        about_action.triggered.connect(self.show_about)
        menu.addAction(about_action)

        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit)
        menu.addAction(quit_action)

        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        if not self.testing:
            self.tray.show()

    def _tooltip_text(self) -> str:
        hotkey = describe_combo(self.cfg.hotkey)
        if self._recording:
            return f"正在录音 · 再按 {hotkey} 结束"
        return f"QuickAudioCuter · {hotkey} 开始录音（单击托盘图标）"

    def _record_action_text(self) -> str:
        hotkey = describe_combo(self.cfg.hotkey)
        if self._recording:
            return f"停止录音\t{hotkey}"
        return f"开始录音\t{hotkey}"

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_recording()

    def on_second_instance(self) -> None:
        """用户又启动了一次：提示已有实例，并把托盘图标亮出来。"""
        self.tray.show()
        self._notify("程序已在运行", f"按 {describe_combo(self.cfg.hotkey)} 开始录音，单击托盘图标同样可以。")

    # ------------------------------------------------------------------ 快捷键
    def _install_hotkey(self, silent: bool) -> bool:
        ok = self.hotkey.register(self.cfg.hotkey)
        if not ok and not silent:
            QMessageBox.warning(
                None,
                "快捷键注册失败",
                f"无法注册全局快捷键 {describe_combo(self.cfg.hotkey)}，可能已被其他程序占用。\n"
                "请在“设置”里换一个组合键。录制期间仍可通过托盘菜单操作。",
            )
        return ok

    _FALLBACK_HOTKEYS = ("ctrl+alt+s", "ctrl+shift+s", "ctrl+alt+f9", "ctrl+shift+f9", "alt+shift+r")

    def _bootstrap_hotkey(self) -> None:
        """启动时注册快捷键；被占用就自动换一个可用的，并告知用户。"""
        wanted = self.cfg.hotkey
        if self._install_hotkey(silent=True):
            return
        for combo in self._FALLBACK_HOTKEYS:
            if combo == wanted:
                continue
            if self.hotkey.register(combo):
                self.cfg.hotkey = combo
                self.cfg.save()
                self.overlay.set_hotkey_label(describe_combo(combo))
                self.record_action.setText(self._record_action_text())
                self.tray.setToolTip(self._tooltip_text())
                label_old, label_new = describe_combo(wanted), describe_combo(combo)
                QTimer.singleShot(
                    1500,
                    lambda: self._notify(
                        "快捷键已自动调整",
                        f"{label_old} 已被其他程序占用，改用 {label_new}。可在设置里修改。",
                        7000,
                    ),
                )
                return
        QTimer.singleShot(800, self._hotkey_wizard)

    def _hotkey_wizard(self) -> None:
        QMessageBox.warning(
            None,
            "快捷键注册失败",
            f"无法注册 {describe_combo(self.cfg.hotkey)}，可能已被其他程序占用。\n请选择一个新组合键。",
        )
        self.open_settings()

    def _first_run_tip(self) -> None:
        if self.testing or not self._first_run:
            return
        self._first_run = False
        self.cfg.save()
        self.tray.showMessage(
            "QuickAudioCuter 已在后台运行",
            f"按 {describe_combo(self.cfg.hotkey)} 开始截取电脑正在播放的声音，再按一次结束并剪辑。",
            QSystemTrayIcon.MessageIcon.Information,
            6000,
        )

    # ------------------------------------------------------------------ 录音流程
    def toggle_recording(self) -> None:
        if self._recording:
            self.finish_recording()
        elif self._finalizing:
            return
        else:
            self.start_recording()

    def start_recording(self) -> None:
        if self._recording or self._finalizing:
            return
        try:
            resolve_loopback_mic(self.cfg.device)
        except Exception as exc:  # noqa: BLE001
            self._error(
                "无法访问录音设备",
                f"{exc}\n\n请确认系统中存在可用的扬声器/耳机，并在设置里重新选择“录音设备”。",
            )
            return
        self._clean_cache(keep=self._last_wav)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        wav = cache_dir() / f"take_{stamp}.wav"
        index = 2
        while wav.exists():
            wav = cache_dir() / f"take_{stamp}_{index}.wav"
            index += 1
        ok = self.recorder.start(
            wav,
            device=self.cfg.device,
            samplerate=self.cfg.samplerate,
            channels=self.cfg.channels,
            preroll_ms=self.cfg.preroll_ms,
        )
        if not ok:
            self._error("无法开始录音", "录音线程没有启动，请稍后重试。")
            return
        self._discarding = False
        self._recording = True
        self._set_recording_ui(True)
        self.overlay.set_hotkey_label(describe_combo(self.cfg.hotkey))
        self.overlay.start_display(self.cfg.max_minutes)
        if self.cfg.play_beep:
            _beep("start")

    def finish_recording(self) -> None:
        if not self.recorder.is_recording:
            return
        self._finalizing = True
        self.overlay.stop_display()
        self._set_recording_ui(False)
        self.recorder.stop()

    def cancel_recording(self) -> None:
        if not self.recorder.is_recording:
            return
        self._discarding = True
        self._finalizing = True
        self.overlay.stop_display()
        self._set_recording_ui(False)
        self.recorder.stop()

    def _set_recording_ui(self, recording: bool) -> None:
        self._recording = recording
        self.record_action.setText(self._record_action_text())
        self.tray.setToolTip(self._tooltip_text())
        self.tray.setIcon(theme.make_icon(recording=recording))

    def _on_progress(self, seconds: float, level: float) -> None:
        self.overlay.set_progress(seconds)
        self.overlay.set_level(level)

    def _on_record_finished(self, wav_path: str, meta: dict) -> None:
        duration = float(meta.get("duration") or 0.0)
        live = float(meta.get("live_duration") or duration)
        self._finalizing = False
        discard = self._discarding
        self._discarding = False
        if self.cfg.play_beep and not discard:
            _beep("stop")

        if discard:
            self._safe_unlink(wav_path)
            return
        if live < 0.35:
            self._safe_unlink(wav_path)
            self._notify("录音太短", "这次录音不到 0.35 秒，已丢弃。")
            return

        self._last_wav = wav_path
        self.editor_action.setEnabled(True)
        if self.cfg.open_editor:
            self.open_editor(wav_path)
        else:
            self._auto_save(wav_path, duration)

    def _on_record_failed(self, message: str) -> None:
        self._finalizing = False
        self.overlay.stop_display()
        self._set_recording_ui(False)
        self._discarding = False
        self._error(
            "录音失败",
            f"{message}\n\n常见原因：播放设备被独占、设备被拔出，或未安装 soundcard 依赖。",
        )

    # ------------------------------------------------------------------ 剪辑 / 保存
    def open_editor(self, wav_path: str) -> None:
        if self._editor is not None:
            self._editor.close()
            self._editor = None
        editor = EditorWindow(self.cfg)
        if not editor.load(wav_path):
            editor.deleteLater()
            return
        editor.saved.connect(self._on_saved)
        editor.discardRequested.connect(lambda: self._on_discard(wav_path))
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        editor.destroyed.connect(self._on_editor_destroyed)
        self._editor = editor
        editor.show()
        editor.raise_()
        editor.activateWindow()

    def _on_editor_destroyed(self, *args) -> None:
        self._editor = None

    def open_last_recording(self) -> None:
        if self._last_wav and Path(self._last_wav).exists():
            self.open_editor(self._last_wav)
        else:
            self._notify("没有可剪辑的录音", "先按快捷键录一段试试。")

    def _auto_save(self, wav_path: str, duration: float) -> None:
        target = exporter.unique_path(self.cfg.out_dir, exporter.default_stem(), self.cfg.fmt)
        try:
            exporter.export(
                wav_path,
                target,
                start_s=0.0,
                end_s=duration,
                fmt=self.cfg.fmt,
                bitrate=self.cfg.bitrate,
            )
        except Exception as exc:  # noqa: BLE001
            self._error("保存失败", str(exc))
            return
        self._notify("录音已保存", f"{Path(target).name}（{fmt_time(duration)}）")
        self._safe_unlink(wav_path)
        self._last_wav = None
        self.editor_action.setEnabled(False)

    def _on_saved(self, path: str) -> None:
        self._notify("已保存", Path(path).name)
        if self._last_wav:
            self._safe_unlink(self._last_wav)
            self._last_wav = None
            self.editor_action.setEnabled(False)

    def _on_discard(self, wav_path: str) -> None:
        self._safe_unlink(wav_path)
        if self._last_wav and Path(wav_path) == Path(self._last_wav):
            self._last_wav = None
            self.editor_action.setEnabled(False)

    # ------------------------------------------------------------------ 设置
    def open_settings(self) -> None:
        if self._recording:
            self._notify("正在录音", "请先停止录音，再修改设置。")
            return
        dialog = SettingsDialog(self.cfg)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_cfg = dialog.result_config
        old_hotkey = self.cfg.hotkey
        self.cfg.copy_from(new_cfg)
        self.cfg.save()

        if self.cfg.hotkey != old_hotkey or not self.hotkey.registered:
            if not self._install_hotkey(silent=True):
                self.cfg.hotkey = old_hotkey
                self.cfg.save()
                self._install_hotkey(silent=True)
                QMessageBox.warning(
                    None,
                    "快捷键注册失败",
                    f"{describe_combo(new_cfg.hotkey)} 已被其他程序占用，已保留原来的快捷键。",
                )
                return
        self.recorder.configure(self.cfg.device, self.cfg.samplerate, self.cfg.channels, self.cfg.preroll_ms)
        self.overlay.set_hotkey_label(describe_combo(self.cfg.hotkey))
        self.record_action.setText(self._record_action_text())
        self.tray.setToolTip(self._tooltip_text())
        self._notify("设置已保存", f"快捷键 {describe_combo(self.cfg.hotkey)} · 默认格式 {self.cfg.fmt.upper()}")

    def open_output_dir(self) -> None:
        folder = self.cfg.out_dir
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception:
            try:
                import subprocess

                subprocess.Popen(["explorer", str(folder)])
            except Exception as exc:  # noqa: BLE001
                self._error("打开文件夹失败", str(exc))

    def show_about(self) -> None:
        mp3 = "可用" if exporter.mp3_available() else "不可用（请 pip install lameenc）"
        QMessageBox.information(
            None,
            "关于",
            f"<b>{APP_TITLE}</b><br>版本 {__version__}<br><br>"
            f"快捷键：{describe_combo(self.cfg.hotkey)}<br>"
            f"录音来源：系统正在播放的声音（WASAPI 回环）<br>"
            f"MP3 编码器：{mp3}<br><br>"
            f"配置文件：{Config.path()}<br>缓存目录：{cache_dir()}",
        )

    # ------------------------------------------------------------------ 工具
    def _notify(self, title: str, message: str, ms: int = 4000) -> None:
        if self.testing:
            return
        try:
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, ms)
        except Exception:
            pass

    def _error(self, title: str, message: str) -> None:
        if self.testing:
            print(f"[error] {title}: {message}")
            return
        box = QMessageBox(QMessageBox.Icon.Warning, title, message, QMessageBox.StandardButton.Ok)
        box.setWindowTitle(title)
        box.show()
        box.raise_()
        box.activateWindow()
        self._error_box = box

    @staticmethod
    def _safe_unlink(path: str | Path | None) -> None:
        try:
            if path and Path(path).exists():
                Path(path).unlink()
        except OSError:
            pass

    def _clean_cache(self, keep: str | None = None) -> None:
        folder = cache_dir()
        now = time.time()
        for item in folder.glob("take_*.wav"):
            if keep and str(item) == str(keep):
                continue
            try:
                if now - item.stat().st_mtime > 3600:
                    item.unlink()
            except OSError:
                pass

    def quit(self) -> None:
        try:
            self.cfg.save()
        except Exception:
            pass
        if self.recorder.is_recording:
            self._discarding = True
            self.recorder.stop()
        self.recorder.shutdown()
        self.hotkey.dispose()
        self.overlay.hide()
        self.tray.hide()
        self.app.quit()


class SingleInstanceGuard(QObject):
    """保证只有一个实例在托盘里跑。"""

    def __init__(self, app: QApplication, on_activate, key: str = "") -> None:
        super().__init__(app)
        self.is_primary = False
        self._on_activate = on_activate
        self._key = key or f"QuickAudioCuter_{os.environ.get('USERNAME', 'user')}"

        probe = QLocalSocket()
        probe.connectToServer(self._key)
        if probe.waitForConnected(300):
            probe.write(b"activate")
            probe.flush()
            probe.waitForBytesWritten(300)
            probe.disconnectFromServer()
            return

        QLocalServer.removeServer(self._key)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)
        self.is_primary = self._server.listen(self._key)

    def _on_new_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        socket.readyRead.connect(lambda: self._handle(socket))
        socket.disconnected.connect(socket.deleteLater)

    def _handle(self, socket: QLocalSocket) -> None:
        data = bytes(socket.readAll())
        if b"activate" in data:
            self._on_activate()
        socket.disconnectFromServer()
