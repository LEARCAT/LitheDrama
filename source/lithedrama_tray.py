#!/usr/bin/env python3
"""轻格短剧 LitheDrama 控制器：服务管理 + 通知 + 日志 + 状态/重启。

本模块是托盘（lithedrama_qt_tray.py）和更新器（lithedrama_updater.py）的公共层，
对齐 LitheTV 的三层结构：控制器 / PyQt6 托盘 / 更新器。托盘和更新器的所有通知、
日志都走这里的 notify / log，保证图标与风格统一。

通知用 notify-send -i 显式传图标（不用 QSystemTrayIcon.showMessage——它在 Linux
不会把 QIcon 传给 D-Bus 通知服务，DDE 会退回默认齿轮图标）。图标做双保险：
app 名 + icon 名走 Notify() 参数，image-path hint 指向程序目录的图标副本。

只用标准库，不 import PyQt6，供更新器在纯 python3 下安全 import。
"""

import os
import re
import socket
import subprocess
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
HOME = os.path.expanduser("~")
DATA_HOME = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share")
# 数据目录沿用 shortdramacat：上游二进制硬编码读写 ~/.config/.shortDramaBox，
# 设备身份、魔法值、观看历史都在那儿，换目录会重演"播放通道繁忙"。
BASE = Path(DATA_HOME) / "shortdramacat"
BIN = APP_DIR / "lithedrama-bin"
VERSION_FILE = APP_DIR / "VERSION"
ICON_FILE = Path("/usr/share/pixmaps/lithedrama.png")  # deb 安装的系统图标
APP_ICON = APP_DIR / "lithedrama-icon.png"              # 程序目录图标副本（image-path 双保险）
PID_FILE = BASE / "tray.pid"
LOG_FILE = BASE / "tray.log"                            # 托盘 + 更新器共用的日志
LOCK_FILE = BASE / "tray.lock"
URL = "http://127.0.0.1:9587"
PORT = 9587
WINDOW_NAME = "短剧盒"  # 上游页面标题

try:
    BASE.mkdir(parents=True, exist_ok=True)
except OSError:
    pass


def log(message):
    """托盘与更新器共用日志（对齐 LitheTV：都写 tray.log）。"""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + str(message) + "\n")
    except OSError:
        pass


def notify(title, message):
    """带轻格短剧图标的一次性通知（image-path hint 双保险，对齐 LitheTV）。"""
    cmd = ["notify-send", "-a", "轻格短剧", "-i", "lithedrama"]
    icon_path = APP_ICON if APP_ICON.exists() else ICON_FILE
    if icon_path.exists():
        cmd += ["-h", "string:image-path:" + str(icon_path)]
    cmd += [title, message]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def port_open():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1.5):
            return True
    except OSError:
        return False


def service_running():
    try:
        r = subprocess.run([str(BIN), "status"], capture_output=True,
                           text=True, timeout=10)
        return "运行中" in (r.stdout + r.stderr) or port_open()
    except (OSError, subprocess.SubprocessError):
        return port_open()


def start_service():
    if port_open():
        return True
    log("启动服务…")
    try:
        subprocess.Popen(
            [str(BIN), "run",
             "--pid-file", str(BASE / "cat.pid"),
             "--log", str(BASE / "cat.log")],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        log("启动服务失败: %s" % exc)
        return False
    for _ in range(30):  # 轮询就绪即走（0.25s 间隔，最多 7.5s）
        time.sleep(0.25)
        if port_open():
            log("服务已就绪")
            return True
    log("服务启动超时")
    return False


def stop_service():
    try:
        subprocess.run([str(BIN), "stop"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass
    for _ in range(20):
        if not port_open():
            return True
        time.sleep(0.25)
    return not port_open()


def restart_service():
    """重启完整流程：停 → 确认停 → 起 → 确认起 → 通知（对齐 LitheTV）。"""
    log("===== 重启服务：步骤 1/4 关闭服务 =====")
    if not stop_service():
        notify("轻格短剧", "重启失败：旧服务未能停止")
        log("重启中止：无法确认旧服务已停止")
        return
    log("===== 重启服务：步骤 2/4 确认已停止 =====")
    if port_open():
        notify("轻格短剧", "重启失败：端口仍被占用")
        log("重启中止：端口 9587 仍有响应")
        return
    log("===== 重启服务：步骤 3/4 启动服务 =====")
    if not start_service():
        notify("轻格短剧", "重启失败：服务未能启动")
        log("重启失败：服务启动超时")
        return
    log("===== 重启服务：步骤 4/4 确认运行状态 =====")
    if port_open():
        ver = service_version()
        log("重启完成，服务运行中 v%s" % ver)
        notify("轻格短剧", "服务已重启并确认运行中 · v%s\n%s" % (ver or "未知版本", URL))
        windows = find_player_windows()
        if windows:
            subprocess.run(["xdotool", "key", "--window", windows[-1], "F5"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        notify("轻格短剧", "重启后状态异常，请查看 tray.log")
        log("重启后端口无响应")


def service_version():
    """服务器版本（上游二进制 shortDramaCat X.Y.Z）。"""
    try:
        r = subprocess.run([str(BIN), "status"], capture_output=True,
                           text=True, timeout=10)
        m = re.search(r"shortDramaCat\s+([\d.]+)", r.stdout or "")
        return m.group(1) if m else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def desktop_version():
    """桌面封装版本（VERSION 文件，如 0.1.00）。"""
    for cand in (VERSION_FILE, Path("/usr/share/lithedrama/VERSION")):
        try:
            v = cand.read_text(encoding="utf-8").strip().lstrip("v")
            if v:
                return v
        except OSError:
            continue
    return ""


def local_ip():
    """取局域网 IP（不发包，仅查路由）。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return ""


def lan_open(ip):
    """探测局域网地址是否真的可访问（服务以 0.0.0.0 启动时才开放）。"""
    if not ip:
        return False
    try:
        with socket.create_connection((ip, PORT), timeout=1.5):
            return True
    except OSError:
        return False


def find_player_windows():
    """按上游页面标题精确匹配播放窗口（排除托盘）。"""
    try:
        r = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", WINDOW_NAME],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           text=True, timeout=5)
        ids = [x for x in r.stdout.split() if x.isdigit()]
        result = []
        for wid in reversed(ids):
            name = subprocess.run(["xdotool", "getwindowname", wid],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, timeout=3).stdout.strip()
            if WINDOW_NAME in name:
                result.append(wid)
        return result
    except (OSError, subprocess.SubprocessError):
        return []


def activate_window(window_id):
    subprocess.run(["xdotool", "windowmap", window_id],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["xdotool", "windowactivate", "--sync", window_id],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def toggle_player():
    """有已打开的「短剧盒」窗口就唤醒，没有才用默认浏览器打开新页面。"""
    ensure_service()
    windows = find_player_windows()
    if windows:
        activate_window(windows[-1])
        log("切换到已有播放窗口: %s" % windows[-1])
    else:
        log("未发现播放窗口，启动新页面")
        try:
            subprocess.Popen(["xdg-open", URL], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError as exc:
            log("打开页面失败: %s" % exc)
            notify("轻格短剧", "打开页面失败: %s" % exc)


def ensure_service():
    if not start_service():
        notify("轻格短剧", "服务启动失败，请查看 tray.log")
        return False
    return True


def show_status():
    """状态通知：运行状态 · 服务器/桌面版本 · 本机/局域网地址。"""
    if not port_open():
        notify("轻格短剧 服务状态", "服务未运行")
        log("状态查询: 未运行")
        return
    s_ver = service_version()
    d_ver = desktop_version()
    ip = local_ip()
    lan = "%s:%d" % (ip, PORT) if ip else ""
    ver_line = "服务器 v%s · 桌面端 v%s" % (s_ver or "未知", d_ver or "未知")
    if ip and lan_open(ip):
        msg = "运行中 · %s\n本机：%s\n局域网：http://%s" % (ver_line, URL, lan)
        log("状态查询: %s, 局域网 %s" % (ver_line, lan))
    else:
        msg = ("运行中 · %s\n本机：%s\n局域网：未开放"
               "（当前仅本机可看，需去掉启动器 --bind 参数）" % (ver_line, URL))
        log("状态查询: %s, 局域网未开放" % ver_line)
    notify("轻格短剧 服务状态", msg)


def quit_service():
    log("收到退出服务请求")
    stop_service()
    notify("轻格短剧", "服务已退出")
    try:
        PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass
