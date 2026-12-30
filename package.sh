#!/bin/bash
# 轻格短剧 LitheDrama deb 打包脚本（产物管理约定与 lithetv/lithescape 一致）
#
#   · 本仓库是发布仓库，保持「纯源码、零产物」——deb 不落在仓库内。
#   · 版本号单一来源：VERSION 文件；control 由脚本自动写入，避免多处硬编码不同步。
#   · deb 统一输出到开发目录 ../lithedrama/（唯一存放处）；可传参指定其它目录。
#   · 素材唯一来源：source/ 下的上游二进制、wrapper、托盘、更新器、图标。
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

VERSION="$(tr -d '[:space:]' < VERSION)"
[ -n "$VERSION" ] || { echo "VERSION 文件为空"; exit 1; }

SRC=source
DEB=deb
SHARE="$DEB/usr/share/lithedrama"

# 1) 从 source/ 同步素材到 FHS 构建树
cp "$SRC/lithedrama"          "$DEB/usr/bin/lithedrama"
cp "$SRC/lithedrama-bin"      "$SHARE/lithedrama-bin"
cp "$SRC/lithedrama_tray.py"  "$SHARE/"
cp "$SRC/lithedrama_qt_tray.py" "$SHARE/"
cp "$SRC/lithedrama_updater.py" "$SHARE/"
cp "$SRC/lithedrama-icon.png" "$DEB/usr/share/pixmaps/lithedrama.png"
# 程序目录图标副本：控制器 notify 的 image-path hint 指向它，确保 DDE 通知显示红果 logo
cp "$SRC/lithedrama-icon.png" "$SHARE/lithedrama-icon.png"
cp VERSION "$SHARE/VERSION"
cp NOTICE.md "$DEB/usr/share/doc/lithedrama/NOTICE.md"
cp red-favicon-skin.zip SKIN-README.md "$DEB/usr/share/doc/lithedrama/"

# 2) 生成 10 种尺寸 hicolor 图标（红果图标，从 1024 源缩放）
/usr/bin/python3 - <<'PYEOF'
from PIL import Image
import os
src = 'source/lithedrama-icon.png'
im = Image.open(src).convert('RGBA')
for s in [16, 22, 24, 32, 48, 64, 96, 128, 256, 512]:
    d = 'deb/usr/share/icons/hicolor/%dx%d/apps' % (s, s)
    os.makedirs(d, exist_ok=True)
    im.resize((s, s), Image.LANCZOS).save(os.path.join(d, 'lithedrama.png'))
PYEOF

# 3) 权限
chmod 755 "$DEB/usr/bin/lithedrama" "$SHARE/lithedrama-bin" \
          "$SHARE"/*.py "$DEB/DEBIAN/postinst" "$DEB/DEBIAN/prerm"
chmod 644 "$SHARE/lithedrama-icon.png"
chmod 644 "$DEB/usr/share/applications/lithedrama.desktop" \
          "$DEB/usr/share/pixmaps/lithedrama.png" \
          "$DEB/usr/share/doc/lithedrama/NOTICE.md" \
          "$DEB/usr/share/doc/lithedrama/red-favicon-skin.zip" \
          "$DEB/usr/share/doc/lithedrama/SKIN-README.md" \
          "$SHARE/VERSION" "$DEB/usr/share/icons/hicolor/"*/apps/lithedrama.png

# 4) 同步 control 版本号与描述里的版本（桌面版本取 VERSION，服务器版本取上游二进制 status）
SVER="$("$SRC/lithedrama-bin" status | sed -n 's/.*shortDramaCat \([0-9.]*\).*/\1/p')"
sed -i "s/^Version:.*/Version: $VERSION/" "$DEB/DEBIAN/control"
sed -i "s/桌面封装版本 [0-9.]*/桌面封装版本 $VERSION/" "$DEB/DEBIAN/control"
[ -n "$SVER" ] && sed -i "s/服务器版本 [0-9.]*/服务器版本 $SVER/" "$DEB/DEBIAN/control"

# 5) 输出到开发目录
DEV_DIR="$(dirname "$HERE")/lithedrama"
OUT_DIR="${1:-$DEV_DIR}"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
DEB_FILE="$OUT_DIR/lithedrama_${VERSION}_amd64.deb"
dpkg-deb --build --root-owner-group "$DEB" "$DEB_FILE"
echo "==> 已生成 $DEB_FILE"
