from __future__ import annotations

"""
启动图标 / 网页图标 / 桌面 EXE 图标生成脚本。

唯一真源 = ``android/icon-source.png``（1024×1024 RGBA）。
所有下游图标均由该真源单向派生，禁止手工改产物：
  1. Android 各密度：``android/res/mipmap-*/ic_launcher.png``；
  2. 网页 favicon / apple-touch / 页面 logo：``assets/img/app-icon.png``（192×192）；
  3. 桌面端窗口/程序图标：``desktop/exe/seerpeak.ico``（多尺寸 ICO）。

脚本可重复运行（幂等）；更换图标只需替换 ``icon-source.png`` 后重跑本脚本。
"""

from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ANDROID = ROOT / "android"
SRC = ANDROID / "icon-source.png"
RES = ANDROID / "res"
WEB_ICON = ROOT / "assets" / "img" / "app-icon.png"
DESKTOP_ICO = ROOT / "desktop" / "exe" / "seerpeak.ico"
SIZES = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
WEB_ICON_SIZE = 192
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

src = Image.open(SRC).convert("RGBA")
side = min(src.size)
src = src.crop(((src.width - side) // 2, (src.height - side) // 2,
               (src.width + side) // 2, (src.height + side) // 2))
base = src.resize((1024, 1024), Image.Resampling.LANCZOS)

# 1) 手机端桌面图标（Android 各密度 ic_launcher.png）
for folder, size in SIZES.items():
    out_dir = RES / folder
    out_dir.mkdir(parents=True, exist_ok=True)
    icon = base.resize((size, size), Image.Resampling.LANCZOS)
    icon.save(out_dir / "ic_launcher.png", optimize=True)
    print(f"{folder}/ic_launcher.png {size}x{size}")

# 2) 网页 favicon / apple-touch / 页面 logo（index.html 引用，192×192）
WEB_ICON.parent.mkdir(parents=True, exist_ok=True)
web_icon = base.resize((WEB_ICON_SIZE, WEB_ICON_SIZE), Image.Resampling.LANCZOS)
web_icon.save(WEB_ICON, optimize=True)
print(f"assets/img/app-icon.png {WEB_ICON_SIZE}x{WEB_ICON_SIZE}")

# 3) 电脑端窗口/程序图标：与手机端同一张图标（多尺寸 ico）
DESKTOP_ICO.parent.mkdir(parents=True, exist_ok=True)
base.save(DESKTOP_ICO, format="ICO", sizes=ICO_SIZES)
print(f"desktop/exe/seerpeak.ico {', '.join(f'{w}x{h}' for w, h in ICO_SIZES)}")
