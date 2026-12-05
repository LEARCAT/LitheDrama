#!/usr/bin/env python3
"""轻格短剧 LitheDrama 系统托盘（PyQt6 原生 QSystemTrayIcon）。

对齐 LitheTV 的三层结构：本文件只负责托盘 UI，服务管理/通知/日志都走
lithedrama_tray 控制器（import 为 ctl），保证托盘与更新器的提醒风格一致。

- 左键 -> 播放窗口（切换已开窗口，没有则用默认浏览器打开）
- 右键 -> 播放窗口 / 重启服务 / 服务状态 / 软件更新 / 退出服务
- 启动静默检查更新：延迟 5 秒后台跑，无新版完全不打扰
- 单实例文件锁防止出现两个托盘图标

必须用系统 python3 运行（PyQt6 装在系统里）：/usr/bin/python3
"""

import fcntl
import os
import subprocess
import sys

from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from PyQt6.QtGui import QIcon
from PyQt6.QtCore import QTimer

import lithedrama_tray as ctl

_lock_handle = None


def acquire_single_instance_lock():
    """获取独占文件锁；拿不到说明已有托盘在跑，本进程立即退出。"""
    global _lock_handle
    try:
        handle = open(ctl.LOCK_FILE, "w")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        handle.write(str(os.getpid()))
        handle.flush()
        _lock_handle = handle
        return True
    except (OSError, BlockingIOError):
        ctl.log("已有托盘实例在运行，本进程退出（防止重复图标）")
        return False


class LitheDramaTray:
    def __init__(self, app):
        self.app = app
        # 优先用 hicolor 主题图标：QIcon 按托盘实际尺寸选原生 PNG，
        # 避免把 64px 大图缩到 22px 边缘发虚。
        theme_icon = QIcon.fromTheme("lithedrama")
        self.icon = theme_icon if not theme_icon.isNull() else QIcon(str(ctl.ICON_FILE))
        if self.icon.isNull() and ctl.APP_ICON.exists():
            self.icon = QIcon(str(ctl.APP_ICON))
        self.tray = QSystemTrayIcon(self.icon)
        self.tray.setToolTip("轻格短剧 服务")

        menu = QMenu()
        menu.addAction("播放窗口", self.on_play)
        menu.addAction("重启服务", self.on_restart)
        menu.addAction("服务状态", self.on_status)
        # 软件更新一次走完两个通道：先桌面端 deb（自己仓库），再服务器（上游）。
        menu.addAction("软件更新", self.on_update)
        menu.addAction("退出服务", self.on_quit)
        self.tray.setContextMenu(menu)

        self.tray.activated.connect(self.on_activated)
        try:
            ctl.PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass
        self.tray.show()
        ctl.log("Qt 托盘已显示（左键=播放窗口，右键=菜单，单实例锁已生效）")

        # 启动静默检查更新（对齐 LitheTV：延迟 5 秒后台跑，无新版完全不打扰）
        QTimer.singleShot(5000, self._startup_update_check)

    def _startup_update_check(self):
        """后台静默查一次更新；只有确实有新版才弹一条提醒。"""
        updater = ctl.APP_DIR / "lithedrama_updater.py"
        if not updater.exists():
            return
        subprocess.Popen(
            [sys.executable, str(updater), "--startup"],
            cwd=str(ctl.APP_DIR), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
            start_new_session=True)

    def on_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.MiddleClick,
        ):
            ctl.log("托盘点击 -> 播放窗口")
            self.on_play()

    def on_play(self):
        ctl.toggle_player()

    def on_restart(self):
        ctl.restart_service()

    def on_status(self):
        ctl.show_status()

    def _run_updater(self, mode, label):
        """独立进程执行更新器，不阻塞托盘主循环。"""
        updater = ctl.APP_DIR / "lithedrama_updater.py"
        if not updater.exists():
            ctl.log("更新器脚本不存在: %s" % updater)
            ctl.notify("轻格短剧", "更新组件缺失，请查看 tray.log")
            return
        ctl.log("启动%s（独立进程, %s）" % (label, mode))
        try:
            subprocess.Popen(
                [sys.executable, str(updater), mode],
                cwd=str(ctl.APP_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except Exception as exc:
            ctl.log("启动更新器失败: %s" % exc)
            ctl.notify("轻格短剧", "启动更新失败，请查看 tray.log")

    def on_update(self):
        """软件更新：桌面端 deb + 服务器二进制一起更新（一次点击两个通道）。"""
        self._run_updater("--update", "软件更新")

    def on_quit(self):
        ctl.log("Qt 托盘退出服务")
        QTimer.singleShot(0, self._quit)

    def _quit(self):
        ctl.stop_service()
        ctl.notify("轻格短剧", "服务已退出")
        try:
            ctl.PID_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        self.tray.hide()


def main():
    if not acquire_single_instance_lock():
        sys.exit(0)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        ctl.log("错误：系统托盘不可用")
        sys.exit(1)
    tray = LitheDramaTray(app)  # noqa: F841 保持引用
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
