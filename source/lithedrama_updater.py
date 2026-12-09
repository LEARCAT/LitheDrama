#!/usr/bin/env python3
"""LitheDrama（轻格短剧）更新器 —— 双通道架构（对齐 LitheTV）。

两条独立更新通道（与"参考轻格壁纸"的单通道更新器的本质区别）：
  · 服务器通道（程序本体，上游 ShortDramaCat）：读上游
    kiroswu/hongguo-shortdramabox 的 GitHub releases + Gitee tags 双源取高，
    下载 ShortDramaCat-vX.Y.Z-x86_64-linux，校验 ELF + 自检后提权原子替换
    lithedrama-bin，重启服务。上游版本如 0.9.8。
  · 桌面通道（封装层，我们自己的）：读 learcar/lithedrama 的 Gitee / GitHub
    releases 双源取高，从 assets 找 .deb，下载后提权 dpkg -i 安装。
    桌面版本如 0.1.00，与服务器版本分开显示。

通知与日志统一走控制器 lithedrama_tray（对齐 LitheTV 三层结构）：所有提醒
都经 ctl.notify（带红果图标 + image-path hint 双保险），日志写同一个 tray.log，
与托盘风格完全一致。

设计要点（对齐 LitheTV / 轻格系列）：
  · 多源取高：任一源 403/限流/不可达一律静默跳过，不算错误。
  · 失败静默：网络不通、版本解析失败不弹烦人报错，只写日志。
  · 简洁通知：只写日志 + 开始/结束各一条通知，不做逐字节进度条
    （逐字节读 curl stderr 并同步弹 gdbus 会堵管道导致下载卡死）。
  · 下载断点续传：curl -sS 分段下载，每段失败从已下载字节续接，最多 8 段。
  · 顺序：点「软件更新」一次走完两通道——先装桌面端 deb，再更新服务器，
    避免 deb 内嵌的旧二进制覆盖已更新的服务器。两个通道都无新版才报最新。
  · 提权：sudo -n 静默优先 → pkexec 弹框兜底；deb 再退 xdg-open 系统安装器。
  · 无备份：原子替换，不留 .bak，升级多次不堆积垃圾。

用法：
  lithedrama_updater.py --startup        启动静默检查（托盘启动时调用）
  lithedrama_updater.py --check          手动检查两个通道（明确告知结果）
  lithedrama_updater.py --update         桌面端 + 服务器一起更新（菜单「软件更新」）
  lithedrama_updater.py --update-server  仅服务器原子替换（内部/手动备用，无菜单项）

必须用系统 python3 运行：/usr/bin/python3
"""

import fcntl
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import lithedrama_tray as ctl

# 复用控制器常量（FHS 布局：程序目录只读，数据目录在 XDG）
APP_DIR = ctl.APP_DIR
BASE = ctl.BASE
BIN = ctl.BIN
PID_FILE = BASE / "cat.pid"
LOCK_FILE = BASE / "updater.lock"

# ---- 服务器通道：上游 ShortDramaCat（GitHub 权威 + Gitee 镜像兜底）----
UP_REPO = "kiroswu/hongguo-shortdramabox"
UP_GH_API = "https://api.github.com/repos/%s/releases?per_page=100" % UP_REPO
UP_GITEE_API = "https://gitee.com/api/v5/repos/%s/tags?per_page=100" % UP_REPO
UP_GH_DL = "https://github.com/%s/releases/download" % UP_REPO
UP_GITEE_DL = "https://gitee.com/%s/releases/download" % UP_REPO

# ---- 桌面通道：我们自己的 learcar/lithedrama（Gitee + GitHub 双源取高）----
DESKTOP_REPO = "learcat/lithedrama"
DESKTOP_GH_API = "https://api.github.com/repos/%s/releases/latest" % DESKTOP_REPO
DESKTOP_GITEE_API = "https://gitee.com/api/v5/repos/%s/releases/latest" % DESKTOP_REPO
DESKTOP_GH_DL = "https://github.com/%s/releases/download" % DESKTOP_REPO
DESKTOP_GITEE_DL = "https://gitee.com/%s/releases/download" % DESKTOP_REPO

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
_lock_handle = None


def log(msg):
    """统一写控制器日志（tray.log），加 [更新] 前缀便于区分。"""
    ctl.log("[更新] " + str(msg))


def notify(title, body):
    """统一走控制器通知（红果图标 + image-path hint 双保险）。"""
    ctl.notify(title, body)


def server_version():
    return ctl.service_version()


def desktop_version():
    return ctl.desktop_version()


def version_label():
    return "桌面端 v%s · 服务器 v%s" % (desktop_version() or "?", server_version() or "?")


def acquire_lock():
    """防止并发更新（多通道 + 托盘启动检查可能同时触发）。"""
    global _lock_handle
    try:
        BASE.mkdir(parents=True, exist_ok=True)
        h = open(LOCK_FILE, "w")
        fcntl.flock(h.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        _lock_handle = h
        return True
    except (OSError, BlockingIOError):
        log("已有更新任务在运行，本次退出")
        return False


def http_get(url, timeout=20):
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def parse_version(text):
    """0.9.8 / v0.1.00 -> (0,9,8)；兼容非数字后缀。无法解析返回 None（保守不更新）。"""
    nums = re.findall(r"\d+", str(text).lstrip("v").strip())
    return tuple(int(n) for n in nums[:3]) if nums else None


def is_newer(latest, cur):
    a, b = parse_version(latest), parse_version(cur)
    return a is not None and b is not None and a > b


# ============ 服务器通道：上游二进制 ============

def server_latest_version():
    """GitHub releases + Gitee tags 双源取高，返回规范版本号；全失败 None（静默）。"""
    versions = []
    try:
        with http_get(UP_GH_API) as resp:
            releases = json.load(resp)
        for r in releases if isinstance(releases, list) else [releases]:
            tag = r.get("tag_name", "")
            v = parse_version(tag)
            if v:
                versions.append(("github", v))
        log("上游 GitHub releases: 读到 %d 个版本" % len(versions))
    except Exception as exc:
        log("上游 GitHub 探测失败（静默跳过）: %s" % exc)
    try:
        with http_get(UP_GITEE_API) as resp:
            tags = json.load(resp)
        n = 0
        for t in tags if isinstance(tags, list) else [tags]:
            v = parse_version(t.get("name", ""))
            if v:
                versions.append(("gitee", v))
                n += 1
        log("上游 Gitee tags: 读到 %d 个版本" % n)
    except Exception as exc:
        log("上游 Gitee 探测失败（静默跳过）: %s" % exc)
    if not versions:
        return None
    src, ver = max(versions, key=lambda x: x[1])
    log("服务器版本源: %s → %d.%d.%d" % (src, *ver))
    return "%d.%d.%d" % ver


def download(urls, dest, min_size=1):
    """多源 + 断点续传下载：成功返回 True。不逐字节读 stderr（避免堵管道）。"""
    if isinstance(dest, str):
        dest = Path(dest)
    for url in urls:
        try:
            log("下载: %s" % url)
            if dest.exists():
                dest.unlink()
            ok = False
            for seg in range(1, 9):
                have = dest.stat().st_size if dest.exists() else 0
                cmd = ["curl", "-fL", "-sS", "--connect-timeout", "10",
                       "--max-time", "180"]
                if have > 0:
                    cmd += ["-C", "-"]
                cmd += ["-o", str(dest), url]
                r = subprocess.run(cmd, capture_output=True, text=True)
                now = dest.stat().st_size if dest.exists() else 0
                log("下载第 %d 段: rc=%s, 累计 %d 字节" % (seg, r.returncode, now))
                if r.returncode == 0 and now >= min_size:
                    ok = True
                    break
                if r.returncode == 0 or now == have:
                    break
            if ok:
                log("下载成功: %s (%d 字节)" % (dest.name, dest.stat().st_size))
                return True
            log("该源未下完整，尝试下一个")
        except Exception as exc:
            log("下载异常: %s" % exc)
    return False


def verify_binary(path):
    """ELF 魔数 + 体积 + 自检，返回是否可用。"""
    if isinstance(path, str):
        path = Path(path)
    try:
        if path.stat().st_size < 1024 * 1024:
            log("新二进制体积异常: %d" % path.stat().st_size)
            return False
        with open(path, "rb") as f:
            if f.read(4) != b"\x7fELF":
                log("下载文件不是 ELF")
                return False
        os.chmod(path, 0o755)
        r = subprocess.run([str(path), "status"], capture_output=True,
                           text=True, timeout=30)
        if "shortDramaCat" not in (r.stdout or ""):
            log("新二进制自检失败: %s" % (r.stdout or r.stderr or "")[:200])
            return False
        return True
    except Exception as exc:
        log("校验异常: %s" % exc)
        return False


def privileged_replace_binary(src, expected):
    """把新二进制原子替换到只读系统目录 BIN（deepin immutable 三路径）。

    deepin 25 的 /usr 是只读 overlay，pkexec 拿 root 直接 install/cp 也会报
    "只读文件系统"。照 LitheTV 的做法按优先级试三条路径，每条执行后都校验
    BIN 版本真的变成 expected（不依赖"解锁后改动是否保留"的假设）：

      1) deepin-immutable-ctl admin exec：系统 dpkg 适配器的事务入口，
         提权执行会把 overlay 改动合并进持久层。
      2) deepin-immutable-writable enable/disable：临时把 /usr 变可写后替换。
      3) 直接写：普通发行版 /usr 可写时。

    原子替换：先写 BIN.new，再 mv BIN → BIN.old、BIN.new → BIN，
    成功删 BIN.old，失败回滚，不留 .bak。
    """
    dst = str(BIN)
    base = (
        "rm -f '{dst}.new' '{dst}.old'; "
        "cp '{src}' '{dst}.new' || {{ rm -f '{dst}.new'; exit 1; }}; "
        "chmod 755 '{dst}.new'; "
        "mv '{dst}' '{dst}.old' || {{ rm -f '{dst}.new'; exit 1; }}; "
        "if mv '{dst}.new' '{dst}'; then rm -f '{dst}.old'; "
        "else mv '{dst}.old' '{dst}' || true; rm -f '{dst}.new'; exit 1; fi"
    ).format(src=str(src), dst=dst)

    admin_script = "command -v deepin-immutable-ctl >/dev/null 2>&1 && " \
                   "deepin-immutable-ctl admin exec -- sh -c " \
                   + json.dumps(base) + " || sh -c " + json.dumps(base)
    writable_script = (
        "W=deepin-immutable-writable; ENABLED=0; "
        "if command -v $W >/dev/null 2>&1 && $W status -j 2>/dev/null | grep -q '\"enable\":false'; then "
        "$W enable -y >/dev/null 2>&1 && ENABLED=1; fi; "
        "sh -c " + json.dumps(base) + "; RC=$?; "
        "if [ \"$ENABLED\" = 1 ]; then $W disable -y >/dev/null 2>&1; fi; exit $RC"
    )
    attempts = [
        ("immutable-admin-exec", admin_script),
        ("immutable-writable", writable_script),
        ("direct", base),
    ]
    for prefix in (["sudo", "-n"], ["pkexec"]):
        for name, script in attempts:
            try:
                r = subprocess.run(prefix + ["sh", "-c", script],
                                   capture_output=True, text=True, timeout=240)
            except FileNotFoundError:
                break  # 该提权程序不存在，换下一种提权方式
            except subprocess.SubprocessError as exc:
                log("替换路径 %s/%s 异常: %s" % (prefix[0], name, exc))
                continue
            got = server_version()
            ok = r.returncode == 0 and parse_version(got) == parse_version(expected)
            log("替换路径 %s/%s: rc=%s, 落地版本=%s, 结果=%s" %
                (prefix[0], name, r.returncode, got or "(无)",
                 "成功" if ok else "未落地"))
            if ok:
                log("提权原子替换成功: → v%s (%s/%s)" % (expected, prefix[0], name))
                return True
            if r.stderr:
                log("  错误: %s" % (r.stderr or "").strip()[:200])
    return False


def do_server_update():
    """服务器通道：上游取版本 → 下载 → 校验 → 原子替换 → 重启。返回是否实际更新。"""
    log("===== 服务器通道检查开始 =====")
    cur = server_version()
    latest = server_latest_version()
    if not cur:
        log("无法读取服务器版本，跳过服务器通道")
        return False
    if not latest:
        log("上游版本探测失败，跳过服务器通道（静默）")
        return False
    if not is_newer(latest, cur):
        log("服务器已是最新 v%s" % cur)
        return False

    notify("软件更新",
           "服务器 v%s → v%s，正在后台更新，完成后会通知你（%s）" % (cur, latest, version_label()))
    log("服务器 v%s → v%s，开始更新" % (cur, latest))

    tmp = tempfile.mkdtemp(prefix=".update-server-", dir=str(BASE))
    try:
        new_bin = os.path.join(tmp, "lithedrama-bin")
        name = "ShortDramaCat-v%s-x86_64-linux" % latest
        urls = ["%s/v%s/%s" % (UP_GH_DL, latest, name),
                "%s/v%s/%s" % (UP_GITEE_DL, latest, name)]
        if not download(urls, new_bin, min_size=1024 * 1024):
            notify("软件更新失败", "服务器更新包下载失败，请检查网络（详见 tray.log）")
            return False
        if not verify_binary(new_bin):
            notify("软件更新失败", "服务器更新包校验失败，已放弃安装")
            return False
        log("===== 停止服务，准备替换二进制 =====")
        ctl.stop_service()
        # deepin immutable 的 /usr 只读，需走 immutable 事务/临时可写路径原子替换
        replaced = privileged_replace_binary(new_bin, latest)
        if not replaced:
            notify("软件更新失败", "无权限替换系统文件，请手动重装 deb（详见 tray.log）")
            log("提权替换失败，重启原服务")
            ctl.start_service()
            return False
        if not ctl.start_service():
            notify("软件更新失败", "服务器已替换但重启失败，请重新打开轻格短剧")
            return False
        notify("软件更新", "服务器已更新到 v%s，服务运行正常" % latest)
        log("===== 服务器更新成功 v%s → v%s =====" % (cur, latest))
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ============ 桌面通道：自己的仓库，下载 deb + dpkg -i ============

def _deb_url_from_release(text, version):
    """从 release JSON 的 assets 里找 .deb 地址，找不到返回标准路径。"""
    try:
        data = json.loads(text)
        for a in data.get("assets", []) or []:
            name = str(a.get("name", ""))
            url = a.get("browser_download_url") or a.get("download_url") or ""
            if name.endswith(".deb") and url:
                log("找到桌面 deb 资产: %s" % name)
                return url
    except Exception as exc:
        log("解析 release assets 失败: %s" % exc)
    return "%s/v%s/lithedrama_%s_amd64.deb" % (DESKTOP_GITEE_DL, version, version)


def desktop_latest_release():
    """Gitee + GitHub releases/latest 双源取高，返回 (版本, deb_url)；全失败 None。"""
    candidates = []
    for name, url in (("gitee", DESKTOP_GITEE_API), ("github", DESKTOP_GH_API)):
        try:
            with http_get(url) as resp:
                text = resp.read().decode("utf-8")
            data = json.loads(text)
            tag = str(data.get("tag_name", "")).lstrip("v").strip()
            if tag:
                candidates.append((parse_version(tag) or (0, 0, 0), tag, text, name))
                log("桌面通道 %s release: v%s" % (name, tag))
        except Exception as exc:
            log("桌面通道 %s 探测失败（静默跳过）: %s" % (name, exc))
    if not candidates:
        return None
    _, ver, text, name = max(candidates, key=lambda x: x[0])
    deb_url = _deb_url_from_release(text, ver)
    log("桌面通道取高: %s → v%s, deb=%s" % (name, ver, deb_url))
    return ver, deb_url


def install_deb(path, version):
    """提权安装 deb：sudo -n → pkexec → xdg-open 兜底。返回 (是否装上, 提示)。"""
    deb = str(path)
    for prefix in (["sudo", "-n"], ["pkexec"]):
        try:
            r = subprocess.run(prefix + ["dpkg", "-i", deb],
                               capture_output=True, text=True, timeout=300)
            if r.returncode == 0:
                log("dpkg -i 成功（%s），桌面版本=%s" % (prefix[0], desktop_version() or "?"))
                return True, "桌面端 v%s 已安装" % version
            log("dpkg -i 失败（%s）: %s" % (prefix[0], (r.stderr or "").strip()[:200]))
        except FileNotFoundError:
            continue
        except subprocess.SubprocessError as exc:
            log("dpkg -i 异常（%s）: %s" % (prefix[0], exc))
    for opener in (["xdg-open"], ["deepin-deb-installer"]):
        try:
            r = subprocess.run(opener + [deb], capture_output=True, text=True, timeout=30)
            if r.returncode == 0:
                log("已交给系统安装器: %s" % opener[0])
                return False, "已打开系统安装器，请在弹窗完成安装后重启托盘"
        except (FileNotFoundError, subprocess.SubprocessError):
            continue
    return False, "deb 已下载但无法自动安装，请手动安装后重启托盘"


def do_desktop_update():
    """桌面通道：查自己仓库 → 下载 deb → dpkg -i。

    返回 (状态, 提示)：'updated' 已装上 / 'blocked' 有新版没装上（须跳过服务器）
    / 'current' 已是最新或探测失败。
    """
    log("===== 桌面通道检查开始 =====")
    cur = desktop_version()
    release = desktop_latest_release()
    if not release:
        log("桌面通道探测失败，跳过（静默）")
        return "current", ""
    latest, deb_url = release
    if not cur or not is_newer(latest, cur):
        log("桌面端已是最新 v%s（最新 %s）" % (cur or "?", latest))
        return "current", ""
    notify("软件更新",
           "桌面端 v%s → v%s，正在后台安装，完成后会通知你" % (cur, latest))
    log("桌面端 v%s → v%s，开始更新" % (cur, latest))
    deb = BASE / ("lithedrama_%s_amd64.deb" % latest)
    urls = [deb_url,
            "%s/v%s/lithedrama_%s_amd64.deb" % (DESKTOP_GITEE_DL, latest, latest),
            "%s/v%s/lithedrama_%s_amd64.deb" % (DESKTOP_GH_DL, latest, latest)]
    seen = set()
    urls = [u for u in urls if not (u in seen or seen.add(u))]
    if not download(urls, deb, min_size=500000):
        notify("软件更新失败", "桌面端更新包下载失败，请检查网络（详见 tray.log）")
        return "blocked", "桌面端更新包下载失败"
    installed, msg = install_deb(deb, latest)
    if installed:
        log("桌面端更新完成: %s → %s" % (cur, latest))
        return "updated", msg
    return "blocked", msg


# ============ 统一入口 ============

def do_update():
    """菜单「软件更新」：先桌面端 deb，再服务器。顺序不可颠倒。"""
    log("===== 软件更新开始（桌面端 → 服务器）=====")
    state, msg = do_desktop_update()
    if state == "blocked":
        notify("软件更新", msg)
        log("桌面端未直接装上，跳过服务器更新（避免被安装器覆盖）: %s" % msg)
        return
    server_updated = do_server_update()
    if state == "updated" and not server_updated:
        notify("软件更新", "已更新到桌面端 v%s（%s）" % (desktop_version(), version_label()))
    elif state == "current" and not server_updated:
        notify("软件更新", "已是最新版本（%s）" % version_label())


def check_channels():
    """检查两个通道，返回 (桌面最新, 服务器最新, 当前桌面, 当前服务器)。"""
    d_cur, s_cur = desktop_version(), server_version()
    d_new = s_new = None
    try:
        r = desktop_latest_release()
        d_new = r[0] if r else None
    except Exception as exc:
        log("桌面通道检查异常（静默）: %s" % exc)
    try:
        s_new = server_latest_version()
    except Exception as exc:
        log("服务器通道检查异常（静默）: %s" % exc)
    return d_new, s_new, d_cur, s_cur


def startup_check():
    """启动静默检查：两通道都查，只有确实有新版才弹一条提醒。"""
    d_new, s_new, d_cur, s_cur = check_channels()
    has_d = bool(d_new and d_cur and is_newer(d_new, d_cur))
    has_s = bool(s_new and s_cur and is_newer(s_new, s_cur))
    if not has_d and not has_s:
        return 0
    parts = []
    if has_d:
        parts.append("桌面端 v%s → v%s" % (d_cur, d_new))
    if has_s:
        parts.append("服务器 v%s → v%s" % (s_cur, s_new))
    log("启动检查发现新版本: %s（%s）" % ("；".join(parts), version_label()))
    notify("轻格短剧 有新版本",
           "；".join(parts) + "。右键托盘菜单「软件更新」安装。")
    return 0


def manual_check():
    """手动检查：明确告知两通道结果（不可达也只写日志 + 温和提示）。"""
    d_new, s_new, d_cur, s_cur = check_channels()
    has_d = bool(d_new and d_cur and is_newer(d_new, d_cur))
    has_s = bool(s_new and s_cur and is_newer(s_new, s_cur))
    if not d_new and not s_new:
        notify("轻格短剧 更新", "暂时无法连接更新服务器（详见 tray.log）")
        return 0
    if has_d or has_s:
        parts = []
        if has_d:
            parts.append("桌面端 v%s → v%s" % (d_cur, d_new))
        if has_s:
            parts.append("服务器 v%s → v%s" % (s_cur, s_new))
        notify("轻格短剧 发现新版本", "；".join(parts) + "。右键托盘菜单安装。")
    else:
        notify("轻格短剧", "已是最新版本（%s）" % version_label())
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--update"
    if not acquire_lock():
        return
    if mode == "--startup":
        startup_check()
    elif mode == "--check":
        manual_check()
    elif mode == "--update-server":
        do_server_update()
    else:
        do_update()


if __name__ == "__main__":
    main()
