# 红果图标皮肤（favicon）

浏览器标签页「短剧盒」默认没有图标。这个皮肤包给内置页面加上红果短剧的
favicon——**界面、功能与官方完全一致**，只是在 `<head>` 里多了一行
`<link rel="icon" href="./favicon.png">`，用的就是启动器那张红果图标。

## 文件

- `red-favicon-skin.zip` — 皮肤包（含 index.html + favicon.png + skin.json + 官方 JS/CSS）
- 皮肤包随 deb 安装到 `/usr/share/doc/lithedrama/`

## 安装（装完 deb、服务运行后执行）

```bash
/usr/share/lithedrama/lithedrama-bin skin install \
  /usr/share/doc/lithedrama/red-favicon-skin.zip
```

> 注意：服务器二进制由上游更新通道替换后，皮肤可能需要重装一次
> （更新器替换二进制不影响已装皮肤，但若上游页面结构变化则以官方为准）。
