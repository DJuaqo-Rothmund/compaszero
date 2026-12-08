"""Ícono de notificación (silueta blanca sobre transparente) a partir del logo de la app."""
import os
import sys

from PIL import Image, ImageFilter

src = Image.open(sys.argv[1] if len(sys.argv) > 1 else "src/assets/icon.png").convert("L")
mask = src.point(lambda v: 255 if v > 60 else 0)
x0, y0, x1, y1 = mask.getbbox()
side = int(max(x1 - x0, y1 - y0) * 1.08)
cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
mask = mask.crop((cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2))
mask = mask.filter(ImageFilter.MaxFilter(25))  # trazos más gruesos: a 24 dp se verían muy finos
out = "extensions/flet-reminder/src/flutter/flet_reminder/android/src/main/res"
for d, px in {"mdpi": 24, "hdpi": 36, "xhdpi": 48, "xxhdpi": 72, "xxxhdpi": 96}.items():
    a = mask.resize((px, px), Image.LANCZOS)
    im = Image.new("RGBA", (px, px), (255, 255, 255, 0))
    im.putalpha(a)
    os.makedirs(f"{out}/drawable-{d}", exist_ok=True)
    im.save(f"{out}/drawable-{d}/ic_stat_cz.png")
print("ok", side)
