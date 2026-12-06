# -*- coding: utf-8 -*-
"""测量层：把一张照片变成一张事实表

规矩：
- 只输出数字和布尔值
- 读不到就 None + 登记到 unknown
- 每个指标的算法写在 measured_by 里，方便别人质疑和复现
"""
import os
import sys
from typing import Optional

import cv2
import numpy as np

try:                      # iPhone 的 HEIC
    import pillow_heif
    pillow_heif.register_heif_opener()
    HAS_HEIF = True
except Exception:
    HAS_HEIF = False

from .schema import PhotoFacts, ExifInfo

FOCUS_SIDE = 512          # 清晰度统一缩到这个短边，消除尺寸影响
CLIP_LEVEL = 254          # 削顶
NEAR_LEVEL = 248          # 近高光
SHADOW_LEVEL = 10         # 死黑
BRIGHT_LEVEL = 150        # 亮点（夜景里那点亮的东西）
CH_CLIP_LEVEL = 250       # 单通道削顶（比灰度阈值严格些，避免把近白算成爆）


# ---------------- 读写（中文路径） ----------------
def imread_cn(path: str) -> Optional[np.ndarray]:
    """读图。cv2 优先；HEIC 等格式用 PIL 兜底。"""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is not None:
            return img
    except Exception:
        pass
    # 兜底：PIL（支持 HEIC/HEIF，需 pillow-heif）
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            # PIL 是 RGB，cv2 是 BGR
            return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


# ---------------- EXIF ----------------
def _ratio(v) -> Optional[float]:
    try:
        return float(v)
    except Exception:
        try:
            return v[0] / v[1]
        except Exception:
            return None


def read_exif(img_path: str) -> ExifInfo:
    """读 EXIF。顶层 + Exif 子目录都读一遍（iPhone 大部分参数在子目录）"""
    ex = ExifInfo()
    try:
        from PIL import Image
        from PIL.ExifTags import TAGS
        with Image.open(img_path) as im:
            raw = im.getexif()
            if not raw:
                return ex
            top = {TAGS.get(k, k): v for k, v in raw.items()}
            sub = {}
            try:
                # 0x8769 = ExifOffset，快门/ISO/光圈/焦距都在这里
                ifd = raw.get_ifd(0x8769)
                sub = {TAGS.get(k, k): v for k, v in (ifd or {}).items()}
            except Exception:
                pass
    except Exception:
        return ex

    def f(*names):
        for src in (sub, top):          # 子目录优先
            for n in names:
                v = src.get(n)
                if v not in (None, "", 0):
                    return v
        return None

    ex.make = f("Make")
    ex.model = f("Model")
    ex.lens = f("LensModel", "Lens", "LensInfo")
    ex.focal_mm = _ratio(f("FocalLength"))
    ex.fnumber = _ratio(f("FNumber", "ApertureValue"))
    ex.shutter_s = _ratio(f("ExposureTime"))
    iso = f("ISOSpeedRatings", "PhotographicSensitivity", "ISOSpeed")
    try:
        ex.iso = int(iso) if iso is not None else None
    except Exception:
        ex.iso = None
    ex.ev_bias = _ratio(f("ExposureBiasValue"))
    ex.shot_at = str(f("DateTimeOriginal", "DateTime") or "") or None
    ex.orientation = f("Orientation")
    feq = _ratio(f("FocalLengthIn35mmFilm"))
    if feq:
        ex.focal_eq35 = float(feq)
    return ex


# ---------------- 清晰度 ----------------
def focus_norm(gray: np.ndarray, side: int = FOCUS_SIDE) -> float:
    """拉普拉斯方差。只缩小不放大——放大等于伪造细节。"""
    h, w = gray.shape[:2]
    m = min(h, w)
    if m > side:
        s = side / m
        gray = cv2.resize(gray, (max(1, int(w * s)), max(1, int(h * s))),
                          interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def upscale_hint(gray: np.ndarray) -> float:
    """相邻像素完全相同的比例。放大/插值过的图这个值很高。"""
    g = gray.astype(np.int16)
    if g.shape[0] < 2 or g.shape[1] < 2:
        return 0.0
    dx = float((np.abs(np.diff(g, axis=1)) == 0).mean())
    dy = float((np.abs(np.diff(g, axis=0)) == 0).mean())
    return (dx + dy) / 2.0


def grid_focus(gray: np.ndarray) -> list:
    h, w = gray.shape[:2]
    h3, w3 = h // 3, w // 3
    out = []
    for r in range(3):
        row = []
        for c in range(3):
            block = gray[r * h3:(r + 1) * h3 if r < 2 else h, c * w3:(c + 1) * w3 if c < 2 else w]
            row.append(round(focus_norm(block), 1))
        out.append(row)
    return out




def flat_block_ratio(gray, block=16, std_thr=3.0):
    """纯色块占比：把图切成 block×block，统计标准差很小的块

    照片总有纹理和噪点；截图、动漫、纯色背景的块会大面积"平"。
    """
    h, w = gray.shape[:2]
    bh, bw = h // block, w // block
    if bh < 1 or bw < 1:
        return 0.0
    g = gray[:bh * block, :bw * block].astype(np.float32)
    g = g.reshape(bh, block, bw, block).mean(axis=(1, 3))
    g2 = (gray[:bh * block, :bw * block].astype(np.float32) ** 2)
    g2 = g2.reshape(bh, block, bw, block).mean(axis=(1, 3))
    std = np.sqrt(np.maximum(g2 - g * g, 0))
    return float((std < std_thr).mean())




def gradient_stats(gray):
    """梯度均值 + 强边缘占比：衡量画面里到底有多少细节

    清晰度（拉普拉斯方差）对"细节少的画面"天然不友好：
    一块平滑的皮肤，哪怕对焦完美，方差也很低。
    """
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    mean = float(mag.mean())
    thr = max(20.0, float(np.percentile(mag, 99)) * 0.25)
    return mean, float((mag > thr).mean())


# ---------------- 主入口 ----------------
def measure(img_path: str) -> Optional[PhotoFacts]:
    img = imread_cn(img_path)
    if img is None:
        return None

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    total = float(h * w)

    facts = PhotoFacts(path=os.path.abspath(img_path), width=w, height=h,
                       megapixels=round(w * h / 1e6, 2))
    facts.exif = read_exif(img_path)

    # 亮度
    facts.mean_luma = round(float(gray.mean()), 2)
    facts.median_luma = round(float(np.median(gray)), 2)
    facts.std_luma = round(float(gray.std()), 2)
    facts.clip_ratio = round(float((gray >= CLIP_LEVEL).sum()) / total, 5)
    facts.near_clip_ratio = round(float(((gray >= NEAR_LEVEL) & (gray < CLIP_LEVEL)).sum()) / total, 5)
    facts.shadow_ratio = round(float((gray < SHADOW_LEVEL).sum()) / total, 5)
    facts.bright_ratio = round(float((gray > BRIGHT_LEVEL).sum()) / total, 5)
    facts.flat_ratio = round(flat_block_ratio(gray), 4)
    # 三通道削顶：单通道爆了会被灰度平均掉，所以分开算
    for _i, _attr in ((2, "r_clip"), (1, "g_clip"), (0, "b_clip")):
        _ch = img[:, :, _i]
        setattr(facts, _attr, round(float((_ch >= CH_CLIP_LEVEL).sum()) / total, 5))
    hist, _ = np.histogram(gray, bins=10, range=(0, 256))
    facts.zone_hist = [int(x) for x in hist]

    # 清晰度
    facts.focus_score = round(focus_norm(gray), 1)
    _gm, _ed = gradient_stats(gray)
    facts.grad_mean = round(_gm, 2)
    facts.edge_density = round(_ed, 4)
    facts.focus_grid = grid_focus(gray)
    facts.upscale_suspect = round(upscale_hint(gray), 3)

    # 噪声：核大小随尺寸走，避免大图低估
    m = min(h, w)
    k = 3 if m < 800 else (5 if m < 2000 else 7)
    try:
        med = cv2.medianBlur(gray, k)
        facts.noise_sigma = round(float(np.abs(gray.astype(np.int16) -
                                              med.astype(np.int16)).mean()), 2)
    except Exception:
        facts.unknown.append("noise_sigma")

    # 色彩
    b, g_, r = [float(img[:, :, i].mean()) for i in range(3)]
    facts.color_cast = round(r / b, 3) if b > 1 else 1.0
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    facts.saturation = round(float(hsv[:, :, 1].mean()), 1)

    # BRISQUE（可选，模型文件在 models/ 下）
    facts.brisque = _brisque(img)
    if facts.brisque is None:
        facts.unknown.append("brisque")

    # 登记算法，方便复现
    facts.measured_by = {
        "mean_luma": "灰度均值",
        "clip_ratio": f"灰度 >= {CLIP_LEVEL} 的像素占比",
        "near_clip_ratio": f"灰度 {NEAR_LEVEL}~{CLIP_LEVEL - 1} 的像素占比",
        "shadow_ratio": f"灰度 < {SHADOW_LEVEL} 的像素占比",
        "focus_score": f"拉普拉斯方差，短边缩到 {FOCUS_SIDE} 后计算",
        "upscale_suspect": "相邻像素完全相同的比例",
        "noise_sigma": f"中值滤波(k={k})残差绝对值均值",
        "color_cast": "R 均值 / B 均值，1.0 为中性",
        "saturation": "HSV 的 S 通道均值（0~255）",
        "flat_ratio": "16 像素块内标准差 <3 的占比（高 = 截图/素材）",
        "brisque": "无参考画质评分，越低越好",
    }

    # 缺失登记
    if facts.exif.focal_mm is None:
        facts.unknown.append("exif.focal_mm")
    if facts.exif.fnumber is None:
        facts.unknown.append("exif.fnumber")
    if facts.exif.shutter_s is None:
        facts.unknown.append("exif.shutter_s")
    if facts.exif.iso is None:
        facts.unknown.append("exif.iso")
    if facts.exif.model is None:
        facts.unknown.append("exif.model")

    return facts


_BRISQUE = None


def _brisque(img) -> Optional[float]:
    """有模型文件才算，没有就返回 None（不编数）"""
    global _BRISQUE
    try:
        if _BRISQUE is None:
            # PyInstaller 打包后资源在 sys._MEIPASS 下
            if getattr(sys, "frozen", False):
                base = sys._MEIPASS
            else:
                base = os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__))))
            model = os.path.join(base, "models", "brisque_model_live.yml")
            rng = os.path.join(base, "models", "brisque_range_live.yml")
            if not (os.path.exists(model) and os.path.exists(rng)):
                return None
            _BRISQUE = cv2.quality.QualityBRISQUE_create(model, rng)
        return round(float(_BRISQUE.compute(img)[0]), 1)
    except Exception:
        return None
