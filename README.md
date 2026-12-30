# 轻格短剧 LitheDrama

> 基于上游 `kiroswu/hongguo-shortdramabox` 官方无头二进制 `ShortDramaCat` 的 Linux 桌面封装：
> 无头服务 + 默认浏览器播放，绕开 WebKitGTK 渲染缺陷；PyQt6 原生系统托盘；**双通道自动更新**。
> 来源、署名与免责声明见 [NOTICE.md](NOTICE.md)（随 deb 安装到 `/usr/share/doc/lithedrama/NOTICE.md`）。
> 仅供学习与个人使用，严禁商业用途。

- 当前**桌面封装版本**：**0.1.02**（本仓库发布）
- **服务器版本**：跟随上游 `ShortDramaCat`（当前 0.10.0），两个版本号分开显示

## 功能

- **PyQt6 原生托盘**：开刷短剧（唤醒已开窗口）/ 重启服务 / 服务状态 / 软件更新 / 退出服务；左键唤起播放页。
- **局域网共享**：服务默认 `0.0.0.0:9587` 全内网开放，托盘「服务状态」里显示本机/局域网地址。
- **双通道更新**（统一入口：托盘「软件更新」，一次点击两个通道都走完）：
  - **桌面端**：读本项目 `learcat/lithedrama` 的 Gitee / GitHub releases 双源取高，下载
    `lithedrama_x.y.z_amd64.deb`，提权 `dpkg -i` 安装（`sudo -n` → `pkexec` → 系统安装器兜底）。
  - **服务器**：读上游 `kiroswu/hongguo-shortdramabox` 的 GitHub releases + Gitee tags 双源取高
    （GitHub 为权威源，Gitee tags 可能滞后），下载 `ShortDramaCat-vX.Y.Z-x86_64-linux`，
    校验 ELF + 自检后原子替换二进制、重启服务。
  - 顺序固定为「**先桌面端 deb，再服务器**」，避免 deb 内嵌的旧二进制覆盖已更新的服务器；
    两个通道都无新版才提示「已是最新版本」。启动后 5 秒静默检查一次，有新版才提醒。
- **提醒机制对齐 LitheTV**：三层结构（控制器 `lithedrama_tray.py` / PyQt6 托盘 `lithedrama_qt_tray.py` /
  更新器 `lithedrama_updater.py`）。托盘与更新器的通知、日志全部走控制器——通知用
  `notify-send -i` + `image-path hint` 双保险确保 DDE 显示红果图标（不用 `QSystemTrayIcon.showMessage`，
  它在 Linux 不把图标传给通知中心）；两通道检查后只有确实有新版才在启动 5 秒后弹一条提醒。
- **失败静默 / 多源取高**：任一源 403/限流/不可达一律跳过，不弹烦人报错，只写日志。
- **数据目录沿用 `shortdramacat`**：上游二进制硬编码读写 `~/.config/.shortDramaBox`，
  设备身份、魔法值、观看历史都在那儿，换目录会重演「播放通道繁忙」。

## 安装

从 Releases 下载最新 deb：

```bash
sudo dpkg -i lithedrama_0.1.02_amd64.deb
```

卸载：`sudo dpkg -r lithedrama`（prerm 会自动停服务和托盘）。
运行数据在 `~/.local/share/shortdramacat/`，配置在 `~/.config/.shortDramaBox/`。

## 打包

```bash
cd 本目录
./package.sh                 # 输出到 ../lithedrama/lithedrama_<版本>_amd64.deb
./package.sh /其它/目录      # 指定输出目录
```

脚本从 `source/` 同步素材到 FHS 构建树 `deb/`，生成 10 种尺寸 hicolor 图标，
版本号取自 `VERSION` 文件，最终在上级开发目录生成 deb。

## 目录结构

```
lithedrama-release/
├── VERSION                  # 桌面封装版本号（单一来源）
├── DEBIAN-control-template  # control 模板
├── package.sh               # 唯一打包脚本
├── NOTICE.md / README.md / SKIN-README.md
├── red-favicon-skin.zip     # 标签页红果图标皮肤
└── source/                  # 素材唯一来源
    ├── lithedrama              # 命令入口 wrapper
    ├── lithedrama-bin          # 上游官方 ShortDramaCat 二进制
    ├── lithedrama_tray.py      # 控制器：服务管理 + 统一 notify/log（更新器复用）
    ├── lithedrama_qt_tray.py   # PyQt6 托盘 UI
    ├── lithedrama_updater.py   # 双通道更新器
    └── lithedrama-icon.png     # 红果图标（1024x1024）
```

安装后布局（FHS 标准）：

| 路径 | 内容 |
|---|---|
| `/usr/bin/lithedrama` | 主命令（无参=启服务+托盘+浏览器；子命令 `run\|status\|stop\|skin` 转发本体） |
| `/usr/share/lithedrama/` | 上游二进制 + 控制器、Qt 托盘、更新器、VERSION、图标副本 |
| `/usr/share/icons/hicolor/` | 红果图标 16~512 共 10 种尺寸 |
| `/usr/share/pixmaps/lithedrama.png` | 托盘/通知图标 |
| `/usr/share/applications/lithedrama.desktop` | 桌面入口「轻格短剧」 |

## 日志

- `~/.local/share/shortdramacat/tray.log`：托盘、服务启停与双通道更新（统一日志，对齐 LitheTV）

主要在 deepin V25 上开发和验证。遇到问题附上系统版本、日志片段和复现步骤。
