# -*- coding: utf-8 -*-
"""参数库 → 报告里的「同场景参考」

做什么：
  1. 读 knowledge/params_library.json（一键导入进来的实拍参数）
  2. 按场景统计最常见的参数组合
  3. 拿这张照片的 EXIF 跟它比，算出差了「几档」

诚实原则：
  · 样本不足（< MIN_SAMPLE）就明说，不硬给建议
  · 只比较能有把握比较的量（快门、ISO、光圈）
"""
import json
import math
import os
from typing import Dict, Any, List, Optional, Tuple

MIN_SAMPLE = 20          # 少于这么多条，只报数不给结论

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_PATH = os.path.join(BASE, "knowledge", "params_library.json")


# ---------------- 读取 ----------------
def load(path: str = LIB_PATH) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"items": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        d.setdefault("items", {})
        return d
    except Exception:
        return {"items": {}}


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


def stats(lib: Dict[str, Any], scene: str = "") -> Dict[str, Any]:
    """统计某个场景（空=全部）的常见组合"""
    items = list((lib.get("items") or {}).values())
    if scene:
        items = [it for it in items if (it.get("scene") or "") == scene]

    n = len(items)
    if n == 0:
        return {"n": 0, "enough": False, "scene": scene, "combos": []}

    from collections import Counter
    c = Counter()
    for it in items:
        key = (round(_num(it.get("fnumber")) or 0, 1),
               str(it.get("shutter") or ""),
               int(_num(it.get("iso")) or 0))
        c[key] += 1

    combos = []
    for (fn, sh, iso), cnt in c.most_common(3):
        combos.append({
            "fnumber": fn, "shutter": sh, "iso": iso,
            "count": cnt, "ratio": round(cnt / n, 3),
        })
    return {"n": n, "enough": n >= MIN_SAMPLE, "scene": scene or "全部", "combos": combos}


# ---------------- 比较 ----------------
def _shutter_sec(s: str) -> Optional[float]:
    if not s:
        return None
    s = str(s).strip()
    try:
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) else None
        return float(s)
    except Exception:
        return None


def _stops(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """a 相对 b 差几档（log2 比）"""
    if not a or not b or a <= 0 or b <= 0:
        return None
    return round(math.log2(a / b), 1)


def compare(facts, combo: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """返回 [(项目, 这张, 常见), ...]，只列能比的"""
    ex = facts.exif
    out = []

    cur_sh = ex.shutter_s
    ref_sh = _shutter_sec(combo.get("shutter"))
    if cur_sh and ref_sh:
        d = _stops(cur_sh, ref_sh)
        if d is not None and abs(d) >= 0.5:
            word = "慢" if d > 0 else "快"
            out.append(("快门", _fmt_sh(cur_sh), f"{combo['shutter']}（你{word} {abs(d):g} 档）"))

    cur_iso = _num(ex.iso)
    ref_iso = _num(combo.get("iso"))
    if cur_iso and ref_iso:
        d = _stops(cur_iso, ref_iso)
        if d is not None and abs(d) >= 0.5:
            word = "高" if d > 0 else "低"
            out.append(("ISO", str(int(cur_iso)), f"{int(ref_iso)}（你{word} {abs(d):g} 档）"))

    cur_fn = _num(ex.fnumber)
    ref_fn = _num(combo.get("fnumber"))
    if cur_fn and ref_fn:
        d = _stops(cur_fn, ref_fn)
        if d is not None and abs(d) >= 0.5:
            word = "大" if d < 0 else "小"
            out.append(("光圈", f"f/{cur_fn:g}", f"f/{ref_fn:g}（你{word} {abs(d):g} 档）"))

    return out


def _fmt_sh(v: float) -> str:
    return f"1/{round(1/v)}s" if v < 1 else f"{v:g}s"


# ---------------- 给报告用的一段 ----------------
def section_lines(facts, lib: Dict[str, Any], scene: str = "") -> List[str]:
    """生成 Markdown 片段；样本不足也如实说明"""
    st = stats(lib, scene)
    if st["n"] == 0:
        return []

    L = ["## 同场景实拍参考", ""]
    L.append(f"样本：{st['n']} 条（场景：{st['scene']}）")
    L.append("")

    if not st["enough"]:
        L.append(f"样本不足（{st['n']}/{MIN_SAMPLE}），暂不给结论。"
                 f"多导入几份参数包后再看这一节。")
        L.append("")
        return L

    top = st["combos"][0]
    L.append(f"最常见组合：**f/{top['fnumber']:g}　{top['shutter']}　ISO {top['iso']}**"
             f"（{top['count']} 条，占 {top['ratio']*100:.0f}%）")
    L.append("")

    diffs = compare(facts, top)
    if diffs:
        L.append("| 项目 | 你这张 | 常见 |")
        L.append("|---|---|---|")
        for name, cur, ref in diffs:
            L.append(f"| {name} | {cur} | {ref} |")
        L.append("")
    else:
        L.append("你这张的参数与常见组合接近，没有明显偏差。")
        L.append("")

    if len(st["combos"]) > 1:
        L.append("其他常见组合：")
        for c in st["combos"][1:]:
            L.append(f"- f/{c['fnumber']:g}　{c['shutter']}　ISO {c['iso']}"
                     f"（{c['count']} 条，{c['ratio']*100:.0f}%）")
        L.append("")

    L.append("> 这组数据来自用户自愿上传的参数包，不含照片本身。")
    L.append("")
    return L
