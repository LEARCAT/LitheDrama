# 项目来源说明

## 上游项目

本项目的核心程序（无头服务二进制 `ShortDramaCat`）来自：

- **项目名称**：短剧盒 · ShortDramaBox（含无头基站「短剧猫 / ShortDramaCat」）
- **作者**：kiroswu
- **仓库**：https://github.com/kiroswu/hongguo-shortdramabox （Gitee 同步：https://gitee.com/kiroswu/hongguo-shortdramabox ）
- **版本来源**：上游 Releases 的 `ShortDramaCat-vX.Y.Z-x86_64-linux` 官方产物

上游项目是个人开源学习项目，官方声明：仅供学习与技术交流使用，严禁用于任何商业用途；
软件本身不存储、不上传、不分发任何视频内容，所有内容均来源于网络公开接口，
版权归原作者及原平台所有。完整声明见上游仓库 README「七、免责声明」。

## 本项目做了什么

本项目是在上游官方二进制的基础上做的**桌面集成封装**，未修改上游核心程序的代码：

1. **系统托盘**：PyQt6 的 `QSystemTrayIcon` 原生托盘，提供
   「开刷短剧 / 重启服务 / 服务状态 / 软件更新 / 退出服务」菜单。
   方案参考 LibreTV 项目的托盘实现。
2. **双通道更新器**（区别于轻格壁纸的单通道更新）：
   - **桌面通道**：读本项目 `learcat/lithedrama` 的 Gitee / GitHub releases 双源取高，
     下载 `lithedrama_X.Y.Z_amd64.deb` 并提权 `dpkg -i` 安装（封装层版本，如 0.1.00）。
   - **服务器通道**：读上游 `kiroswu/hongguo-shortdramabox` 的 releases / tags，
     下载官方 `ShortDramaCat` 二进制，校验 ELF + 自检后原子替换（程序本体版本，如 0.9.8）。
   - 两个版本号分开显示；点一次「软件更新」先装桌面端 deb 再更新服务器，避免覆盖。
3. **deb 打包**：Debian FHS 标准布局封装，产物管理方式参考轻格系列 release 仓库。
4. **命令入口**：`/usr/bin/lithedrama` 一条命令完成「起服务 + 托盘 + 开浏览器」。

一句话概括：**用上游官方的无头服务二进制 + 自研的托盘/双通道更新/打包外围，
做成符合 Linux 桌面习惯的 deb 安装包。**

## 版权与责任

- 上游 `ShortDramaCat` 二进制版权归原作者 kiroswu 及上游项目所有。
- 本项目的托盘、更新器、打包脚本等外围代码为本项目自行编写。
- 本项目同样**仅供学习与个人使用，严禁商业用途**；播放内容版权归原作者及原平台所有。
- 使用本项目即表示已阅读并同意上游项目的免责声明。
