# -*- coding: utf-8 -*-
"""照片老师图标：深蓝绿底 + 白色取景框 + 三个结论色点"""
import os
from PIL import Image, ImageDraw
import numpy as np

OUT_DIR = r"D:\projects\photo_teacher\assets"
os.makedirs(OUT_DIR, exist_ok=True)
S = 512


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def build():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 渐变底
    top, bot = np.array([40, 96, 120], dtype=np.float32), np.array([18, 52, 68], dtype=np.float32)
    ys = np.arange(S, dtype=np.float32)[:, None] / (S - 1)
    grad = (top[None, None, :] * (1 - ys[:, :, None]) + bot[None, None, :] * ys[:, :, None])
    grad = np.repeat(grad, S, axis=1).astype(np.uint8)
    base = Image.fromarray(grad, "RGB").convert("RGBA")
    base.putalpha(rounded_mask(S, int(S * 0.22)))
    img.alpha_composite(base)

    d = ImageDraw.Draw(img)

    # 取景框四角
    m = int(S * 0.19)
    arm = int(S * 0.15)
    lw = int(S * 0.052)
    for (x, y, dx, dy) in ((m, m, 1, 1), (S - m, m, -1, 1),
                           (m, S - m, 1, -1), (S - m, S - m, -1, -1)):
        d.line([(x, y), (x + dx * arm, y)], fill=(255, 255, 255, 255), width=lw)
        d.line([(x, y), (x, y + dy * arm)], fill=(255, 255, 255, 255), width=lw)

    # 中间三条横线：代表报告的行
    bx0, bx1 = int(S * 0.28), int(S * 0.72)
    for i, (yy, w) in enumerate(((0.40, 1.0), (0.52, 0.75), (0.64, 0.55))):
        y = int(S * yy)
        d.line([(bx0, y), (bx0 + int((bx1 - bx0) * w), y)],
               fill=(255, 255, 255, 255), width=int(S * 0.035))

    # 三个结论色点：缺陷红、取舍黄、存疑蓝
    dots = [(0.66, (208, 72, 80)), (0.78, (232, 178, 74)), (0.90, (110, 160, 190))]
    for fy, col in dots:
        cx, cy, r = int(S * 0.74), int(S * fy), int(S * 0.042)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (255,))

    png = os.path.join(OUT_DIR, "app.png")
    img.save(png)
    ico = os.path.join(OUT_DIR, "app.ico")
    img.save(ico, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("已生成:", png)
    print("已生成:", ico)


if __name__ == "__main__":
    build()
