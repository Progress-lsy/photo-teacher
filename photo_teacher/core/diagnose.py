# -*- coding: utf-8 -*-
"""诊断层：事实表 → 诊断

三态结论（这是整个项目的核心约定）：
  缺陷  defect   技术指标越界，且没有风格豁免
  取舍  tradeoff 技术指标越界，但符合某个题材的表达惯例（引用豁免条目）
  存疑  unsure   数据不足或场景特殊，不下结论

铁律：evidence 里每个数都必须来自事实表，不许凭空写。
"""
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from .thresholds import Thresholds

DEFECT, TRADEOFF, UNSURE = "缺陷", "取舍", "存疑"


@dataclass
class Diagnosis:
    issue: str                      # 如 "虚焦"、"过曝"
    state: str                      # 缺陷 / 取舍 / 存疑
    severity: str                   # high / medium / low
    evidence: Dict[str, Any] = field(default_factory=dict)   # 全部来自事实表
    threshold_key: str = ""         # 用了哪条阈值
    threshold_value: Optional[float] = None
    exemption: str = ""             # 豁免条目 id
    cause: str = ""                 # 归因（可空）
    note: str = ""

    def to_dict(self):
        return self.__dict__.copy()


def _fmt_ratio(x: float) -> str:
    return f"{x * 100:.2f}%"


class Diagnoser:
    def __init__(self, th: Thresholds):
        self.th = th

    # ---------- 豁免判断 ----------
    def _match_exemption(self, facts, exempt_key: str) -> Optional[Dict[str, Any]]:
        """看是否命中某条豁免（且该豁免覆盖这个指标）"""
        for eid, item in self.th.exemptions().items():
            if exempt_key not in (item.get("exempt") or []):
                continue
            cond = item.get("applies_when") or {}
            ok = True
            for field_name, expr in cond.items():
                val = self._read_fact(facts, field_name)
                if val is None or not self._eval(expr, val):
                    ok = False
                    break
            if ok:
                return {"id": eid, **item}
        return None

    @staticmethod
    def _read_fact(facts, name):
        if name == "mean_luma":
            return facts.mean_luma
        if name == "clip_ratio":
            return facts.clip_ratio
        if name == "shadow_ratio":
            return facts.shadow_ratio
        if name == "focus_score":
            return facts.focus_score
        if name == "noise_sigma":
            return facts.noise_sigma
        return None

    @staticmethod
    def _eval(expr: str, val: float) -> bool:
        expr = str(expr).strip()
        for op in (">=", "<=", ">", "<"):
            if expr.startswith(op):
                try:
                    return eval(f"{val} {op} {float(expr[len(op):])}")
                except Exception:
                    return False
        return False

    # ---------- 主流程 ----------
    def run(self, facts) -> List[Diagnosis]:
        out: List[Diagnosis] = []
        th = self.th

        # 1) 图太小：先排除无法判断的情况
        min_side = th.get("min_side")
        if min_side and min(facts.width, facts.height) < min_side:
            out.append(Diagnosis(
                issue="图太小", state=DEFECT, severity="low",
                evidence={"短边": min(facts.width, facts.height), "阈值": min_side},
                threshold_key="min_side", threshold_value=min_side,
                note="尺寸不足，不判断清晰度"))

        # 2) 死黑
        dead = th.get("mean_luma_dead")
        if dead is not None and facts.mean_luma < dead:
            bright = getattr(facts, "bright_ratio", 0.0)
            state = UNSURE if bright > 0.001 else DEFECT
            out.append(Diagnosis(
                issue="几乎全黑", state=state, severity="high",
                evidence={"平均亮度": facts.mean_luma, "阈值": dead,
                          "死黑占比": _fmt_ratio(facts.shadow_ratio),
                          "亮点占比": _fmt_ratio(bright)},
                threshold_key="mean_luma_dead", threshold_value=dead,
                note="画面里还有亮点，可能是夜景/月亮" if state == UNSURE else ""))

        # 3) 过曝
        clip = th.get("clip_ratio")
        if clip is not None and facts.clip_ratio > clip:
            ex = self._match_exemption(facts, "clip_ratio")
            # 白色物体（白墙、白衣、雪）：削顶不多、整体不缺光 → 存疑，不判缺陷
            mild = facts.clip_ratio < 0.05
            bright_enough = facts.mean_luma > 100
            if mild and bright_enough and not ex:
                state, note = UNSURE, "大面积白色物体（墙/衣/雪）也会削顶，不判缺陷"
            else:
                state, note = (TRADEOFF if ex else DEFECT), (ex["name"] if ex else "")
            out.append(Diagnosis(
                issue="高光削顶", state=state,
                severity="medium" if facts.clip_ratio < clip * 4 else "high",
                evidence={"削顶占比": _fmt_ratio(facts.clip_ratio),
                          "阈值": _fmt_ratio(clip),
                          "近高光占比": _fmt_ratio(facts.near_clip_ratio)},
                threshold_key="clip_ratio", threshold_value=clip,
                exemption=ex["id"] if ex else "",
                note=note))

        # 4) 欠曝
        dark = th.get("mean_luma_dark")
        # 3.5) 可能欠曝（比"偏暗"宽一档，只说可能）
        und = th.get("mean_luma_underexposed")
        if (und is not None and dark is not None and facts.mean_luma < und
                and facts.mean_luma >= dark
                and not self._match_exemption(facts, "mean_luma_dark")):
            no_hi = getattr(facts, "bright_ratio", 1) < 0.005
            out.append(Diagnosis(
                issue="可能欠曝", state=UNSURE, severity="medium" if no_hi else "low",
                evidence={"平均亮度": facts.mean_luma, "提醒线": und,
                          "亮点占比": _fmt_ratio(getattr(facts, "bright_ratio", 0))},
                threshold_key="mean_luma_underexposed", threshold_value=und,
                note=("整幅几乎没有高光，像是整体压暗了" if no_hi
                      else "比常见曝光偏暗，可能是夜景或刻意低调，请核对")))

        if dark is not None and facts.mean_luma < dark and facts.mean_luma >= (dead or 0):
            ex = self._match_exemption(facts, "mean_luma_dark")
            # 真场景总会有高光；整幅图一个亮点都没有，说明整体压暗了
            no_highlight = (facts.mean_luma < 60
                            and getattr(facts, "bright_ratio", 1) < 0.005
                            and not ex)
            out.append(Diagnosis(
                issue="偏暗", state=TRADEOFF if ex else DEFECT,
                severity="medium",
                evidence={"平均亮度": facts.mean_luma, "阈值": dark,
                          "亮点占比": _fmt_ratio(getattr(facts, "bright_ratio", 0))},
                threshold_key="mean_luma_dark", threshold_value=dark,
                exemption=ex["id"] if ex else "",
                note=(ex["name"] if ex else
                      ("整幅几乎没有高光，像是整体压暗了" if no_highlight else ""))))

        # 5) 虚焦
        blur = th.get("focus_blur")
        hard = th.get("focus_blur_hard")
        if blur is not None and min(facts.width, facts.height) >= (min_side or 0):
            # 最锐的那一格如果都不行，说明整张图处处是软的 -> 真糊
            max_block = 0.0
            for row in (facts.focus_grid or []):
                for v in row:
                    max_block = max(max_block, v)
            up_thr = th.get("upscale_suspect") or 1
            blur_level = hard if hard is not None else blur
            really_soft = max_block < blur_level

            # 只有"本来会判糊"的时候，放大嫌疑才有意义；清晰图不必提示
            focus_low = facts.focus_score < blur
            # 哪一格都不锐：整幅图没有任何清晰区域，这是"糊"的铁证
            # （实测：15 张失焦图最锐区块 1.6~3.5；真实照片最低 11.9）
            if max_block < 6:
                out.append(Diagnosis(
                    issue="虚焦", state=DEFECT, severity="high",
                    evidence={"最锐区块": round(max_block, 1),
                              "硬底线": 6,
                              "整图清晰度": facts.focus_score},
                    threshold_key="focus_blur_hard", threshold_value=hard,
                    cause=self._blur_cause(facts)))
                return out

            # 细节太少：平滑画面（皮肤、纯色背景）清晰度天然低，不能判糊
            low_detail = (getattr(facts, "grad_mean", 99) < 15
                          and getattr(facts, "edge_density", 1) < 0.15)
            if low_detail and facts.focus_score < hard:
                out.append(Diagnosis(
                    issue="清晰度待定", state=UNSURE, severity="low",
                    evidence={"清晰度": f"{facts.focus_score:.1f}",
                              "梯度均值": getattr(facts, "grad_mean", 0),
                              "边缘密度": f"{getattr(facts, 'edge_density', 0)*100:.1f}%"},
                    note="画面细节很少（平滑主体），清晰度指标在这种图上不可靠；"
                         "建议自己放大看主体边缘"))
            elif focus_low and facts.upscale_suspect > up_thr and not really_soft:
                out.append(Diagnosis(
                    issue="清晰度不可信", state=UNSURE, severity="low",
                    evidence={"清晰度": facts.focus_score,
                              "相邻像素相同比例": _fmt_ratio(facts.upscale_suspect)},
                    threshold_key="upscale_suspect",
                    threshold_value=th.get("upscale_suspect"),
                    note=("疑似放大图（相邻像素相同 %.0f%%），但最锐区块仍有 %.0f，"
                          "不按拍糊处理" % (facts.upscale_suspect * 100, max_block))))
            elif facts.focus_score < (hard if hard is not None else blur):
                out.append(Diagnosis(
                    issue="虚焦", state=DEFECT, severity="high",
                    evidence={"清晰度": facts.focus_score,
                              "最锐区块": round(max_block, 1),
                              "硬底线": hard, "常规阈值": blur,
                              "放大嫌疑": "%.0f%%" % (facts.upscale_suspect * 100)},
                    threshold_key="focus_blur_hard", threshold_value=hard,
                    cause=self._blur_cause(facts)))
            elif facts.focus_score < blur:
                out.append(Diagnosis(
                    issue="偏软", state=UNSURE, severity="low",
                    evidence={"清晰度": facts.focus_score, "阈值": blur},
                    threshold_key="focus_blur", threshold_value=blur,
                    note="介于硬底线与常规阈值之间，需人工确认"))

        # 5.6) 单通道削顶（灰度看不出来的那种）
        r_clip = getattr(facts, "r_clip", 0)
        g_clip = getattr(facts, "g_clip", 0)
        b_clip = getattr(facts, "b_clip", 0)
        max_ch = max(r_clip, g_clip, b_clip)
        ch_name = ("红", "绿", "蓝")[[r_clip, g_clip, b_clip].index(max_ch)]
        # 只有暖色场景才单独提一句；其余情况记进事实表就够了，
        # 否则每张有暖光的照片都会被念一遍
        if max_ch > 0.03 and facts.clip_ratio <= (clip or 0) and facts.color_cast > 1.12:
            out.append(Diagnosis(
                issue="通道削顶", state=TRADEOFF, severity="low",
                evidence={f"{ch_name}通道削顶": f"{max_ch*100:.2f}%",
                          "灰度削顶": f"{facts.clip_ratio*100:.2f}%",
                          "色偏": facts.color_cast},
                note="强暖色场景（日落/暖光）里红通道先满很常见，不算缺陷"))

        # 6) 噪点
        nh = th.get("noise_high")
        if nh is not None and facts.noise_sigma > nh:
            ex = self._match_exemption(facts, "noise_high")
            out.append(Diagnosis(
                issue="噪点明显", state=TRADEOFF if ex else DEFECT,
                severity="low",
                evidence={"噪声": facts.noise_sigma, "阈值": nh,
                          "ISO": facts.exif.iso},
                threshold_key="noise_high", threshold_value=nh,
                exemption=ex["id"] if ex else ""))

        return out

    # ---------- 归因 ----------
    def _blur_cause(self, facts) -> str:
        ex = facts.exif
        if ex.shutter_s is None:
            return "缺快门数据，无法判断是否手抖"
        focal = ex.focal_eq35 or ex.focal_mm
        safe = (1.0 / focal) if focal else None
        if safe is None:
            return f"快门 {ex.shutter_s:.4f}s，缺焦距数据"
        sh = (f"1/{round(1 / ex.shutter_s)}s" if ex.shutter_s < 1
              else f"{ex.shutter_s:g}s")
        if ex.shutter_s > safe:
            return (f"快门 {sh} 慢于安全快门 1/{focal:.0f}s，符合手抖特征")
        return (f"快门 {sh} 快于安全快门 1/{focal:.0f}s，"
                f"更像对焦没合上，或主体在动")
