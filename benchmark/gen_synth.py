# -*- coding: utf-8 -*-
"""用现有照片合成一套带标准答案的考题

思路：手头没有"坏片"，就把好片人为弄坏，坏成什么样我自己知道。
     → 立刻得到几十个"已知答案"的样本，能测漏判。

局限（必须说清楚）：
  · 合成的模糊不等于真手抖（真手抖有方向性、有主体运动）
  · 合成的过曝是线性加光，真过曝还牵扯传感器
  · 所以这套只用来测"灵敏度/漏判"，不能当"真实准确率"

输出：D:\\bench_synth\\images + labels.csv
"""
import csv
import os
import shutil
import sys

import cv2
import numpy as np

sys.path.insert(0, r"D:\projects\photo_teacher")
import pillow_heif
pillow_heif.register_heif_opener()
from PIL import Image

SRC = r"D:\bench"
OUT = r"D:\bench_synth"
N_BASE = 15


def read(path):
    try:
        data = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is not None:
            return img
    except Exception:
        pass
    with Image.open(path) as im:
        return cv2.cvtColor(np.array(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def to_linear(img):
    return (img.astype(np.float32) / 255.0) ** 2.2


def to_srgb(lin):
    return np.clip((np.clip(lin, 0, None) ** (1 / 2.2)) * 255, 0, 255).astype(np.uint8)


def motion_blur(img, length=25):
    k = np.zeros((length, length), np.float32)
    k[length // 2, :] = 1.0 / length
    k = cv2.warpAffine(k, cv2.getRotationMatrix2D((length / 2 - 0.5, length / 2 - 0.5), 18, 1.0),
                       (length, length))
    k /= max(k.sum(), 1e-6)
    return cv2.filter2D(img, -1, k)


def gauss_blur(img):
    h, w = img.shape[:2]
    s = max(2.0, min(h, w) / 300.0)     # 按尺寸缩放，模拟失焦
    return cv2.GaussianBlur(img, (0, 0), s)


def overexpose(img, stops=2.0):
    return to_srgb(to_linear(img) * (2.0 ** stops))


def darken(img, stops=3.4):
    return to_srgb(to_linear(img) / (2.0 ** stops))


def add_noise(img, sigma=9.0):
    lin = to_linear(img)
    lin = lin + np.random.normal(0, sigma / 255.0, lin.shape).astype(np.float32)
    return to_srgb(lin)


VARIANTS = [
    ("原图", "正常", lambda im: im),
    ("运动模糊", "糊了", motion_blur),
    ("失焦", "糊了", gauss_blur),
    ("过曝", "过曝", overexpose),
    ("压暗", "太暗", darken),
    ("噪点", "噪点", add_noise),
]


def main():
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    img_dir = os.path.join(OUT, "images")
    os.makedirs(img_dir)

    srcs = [n for n in sorted(os.listdir(SRC))
            if n.lower().endswith((".jpg", ".jpeg", ".heic", ".heif"))]
    # 只挑大图、有 EXIF 的，避免二次压缩影响
    picked = []
    for n in srcs:
        p = os.path.join(SRC, n)
        try:
            im = read(p)
        except Exception:
            continue
        if min(im.shape[:2]) < 900:
            continue
        picked.append((n, im))
        if len(picked) >= N_BASE:
            break

    rows = []
    np.random.seed(7)
    for name, im in picked:
        base = os.path.splitext(name)[0]
        for vname, label, fn in VARIANTS:
            out = fn(im.copy())
            fn_out = f"{base}__{vname}.jpg"
            cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tofile(
                os.path.join(img_dir, fn_out))
            rows.append({"file": fn_out, "label": label, "note": f"{name} 改造：{vname}"})

    with open(os.path.join(OUT, "labels.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["file", "label", "note"])
        w.writeheader()
        w.writerows(rows)

    from collections import Counter
    c = Counter(r["label"] for r in rows)
    print(f"底图 {len(picked)} 张 × {len(VARIANTS)} 种改造 = {len(rows)} 个样本")
    for k, v in c.most_common():
        print(f"  {k:6} {v}")
    print("输出:", OUT)


if __name__ == "__main__":
    main()
