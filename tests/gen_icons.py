"""生成应用启动图标（蓝底白色时钟），供 Android 工程使用。"""
from pathlib import Path

from PIL import Image, ImageDraw

RES = Path(__file__).resolve().parent.parent / "android" / "app" / "src" / "main" / "res"
SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def draw(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 192
    d.ellipse((8 * s, 8 * s, 184 * s, 184 * s), fill=(37, 99, 235, 255))
    d.arc((44 * s, 44 * s, 148 * s, 148 * s), 0, 360, fill=(255, 255, 255, 255), width=max(2, int(10 * s)))
    w = max(2, int(10 * s))
    d.line((96 * s, 96 * s, 96 * s, 56 * s), fill=(255, 255, 255, 255), width=w)
    d.line((96 * s, 96 * s, 128 * s, 108 * s), fill=(255, 255, 255, 255), width=w)
    return img


for density, px in SIZES.items():
    target = RES / f"mipmap-{density}"
    target.mkdir(parents=True, exist_ok=True)
    draw(px).save(target / "ic_launcher.png")
    print(f"written {target / 'ic_launcher.png'}")
