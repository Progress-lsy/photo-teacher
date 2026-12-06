# -*- coding: utf-8 -*-
"""事实表的数据结构

设计原则：
1. 只放**可测量的事实**，不放任何形容词
2. 读不到的字段留 None，并在 unknown 里登记，后面各层不许瞎猜
3. 每个字段都能被诊断层引用（evidence）
"""
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any


@dataclass
class ExifInfo:
    """相机参数。读不到就是 None，绝不填默认值冒充。"""
    make: Optional[str] = None            # 品牌
    model: Optional[str] = None           # 机身
    lens: Optional[str] = None            # 镜头
    focal_mm: Optional[float] = None      # 实际焦距
    focal_eq35: Optional[float] = None    # 等效焦距（按画幅换算）
    fnumber: Optional[float] = None       # 光圈
    shutter_s: Optional[float] = None     # 快门，单位秒
    iso: Optional[int] = None
    ev_bias: Optional[float] = None       # 曝光补偿
    shot_at: Optional[str] = None
    orientation: Optional[int] = None
    sensor_crop: Optional[float] = None   # 画幅系数，1.0=全画幅


@dataclass
class PhotoFacts:
    """一张照片的全部事实"""
    path: str
    width: int
    height: int
    megapixels: float

    exif: ExifInfo = field(default_factory=ExifInfo)

    # ---- 亮度 ----
    mean_luma: float = 0.0
    median_luma: float = 0.0
    std_luma: float = 0.0
    clip_ratio: float = 0.0          # 高光削顶比例（>=254）
    near_clip_ratio: float = 0.0     # 近高光（248~253）
    shadow_ratio: float = 0.0        # 死黑比例（<10）
    bright_ratio: float = 0.0        # 亮点比例（>150），用于识别夜景
    flat_ratio: float = 0.0          # 纯色块占比（16px 块内标准差 <3），用于识别截图/素材
    grad_mean: float = 0.0           # 梯度均值（512 归一化后），衡量画面细节多少
    edge_density: float = 0.0        # 强边缘像素占比
    r_clip: float = 0.0              # 红通道削顶比例（>=250）
    g_clip: float = 0.0              # 绿通道削顶比例
    b_clip: float = 0.0              # 蓝通道削顶比例
    zone_hist: List[int] = field(default_factory=list)   # 10 档亮度直方图

    # ---- 清晰度 ----
    focus_score: float = 0.0         # 512 短边归一化后的拉普拉斯方差
    focus_grid: List[List[float]] = field(default_factory=list)  # 3x3 分区
    upscale_suspect: float = 0.0     # 相邻像素完全相同比例

    # ---- 噪声与色彩 ----
    noise_sigma: float = 0.0         # 中值滤波残差均值
    color_cast: float = 1.0          # R/B 比值，1.0 为中性
    saturation: float = 0.0          # 平均饱和度

    # ---- 画质 ----
    brisque: Optional[float] = None

    # ---- 元信息 ----
    unknown: List[str] = field(default_factory=list)
    measured_by: Dict[str, str] = field(default_factory=dict)  # 字段 → 方法说明

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["exif"] = asdict(self.exif)
        return d
