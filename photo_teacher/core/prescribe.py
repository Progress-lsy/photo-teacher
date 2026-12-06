# -*- coding: utf-8 -*-
"""处方与讲解：把诊断变成「怎么改」

三档共用同一份事实与诊断，只是说法不同：
  A 爱好者   给方向 + 参考
  B 职业     给参数、给依据、不要废话
  C 新手     口语 + 术语解释 + 练习
"""
from typing import List, Dict, Any

# 术语解释（C 档用；A 档只在必要时提一句）
GLOSSARY = {
    "快门": "快门就是相机帘子打开的时间。时间越长，手一抖画面就拖影。1/125 表示 125 分之一秒。",
    "光圈": "光圈是镜头通光孔的大小。f/1.8 比 f/8 大很多，孔大进光多，背景也更虚。",
    "ISO": "ISO 是感光灵敏度。调高能在暗处拍亮，但噪点会变多。",
    "安全快门": "手持拍摄时，快门要不慢于「焦距的倒数」。50mm 就要 1/50 秒以上，留点余量更保险。",
    "拉普拉斯方差": "一种判断清晰度的算法，数值越高边缘越锐。低于阈值通常意味着糊了。",
    "削顶": "画面里亮到 255 的像素，信息已经丢失，后期拉不回来。",
    "景深": "画面里清楚的范围。光圈越大，清楚的范围越窄。",
    "等效焦距": "把不同画幅换算到 35mm 全画幅后的焦距，方便比较视角。",
}


def _shutter_str(v):
    if not v:
        return ""
    return f"1/{round(1/v)}s" if v < 1 else f"{v:g}s"


def _safe_shutter(facts) -> float:
    """安全快门（秒）：等效焦距的倒数，未知时按 50mm 估"""
    ex = facts.exif
    f = ex.focal_eq35 or ex.focal_mm or 50
    return 1.0 / float(f)


def fixes_for(issue: str, facts, d, th) -> List[str]:
    """返回该问题的改法（字符串列表），B 档直接用，A/C 档再加工"""
    ex = facts.exif
    out: List[str] = []

    if issue == "虚焦":
        safe = _safe_shutter(facts)
        cur = ex.shutter_s
        target = safe / 2              # 理想值：安全快门再快一档
        if cur and cur > target:
            # 当前确实慢，给具体目标
            out.append(f"快门从 {_shutter_str(cur)} 提到 ≥ {_shutter_str(target)}"
                       f"（等效焦距 {ex.focal_eq35 or ex.focal_mm or 50:.0f}mm，"
                       f"安全快门 {_shutter_str(safe)}，再快一档）")
        elif cur:
            # 快门已经够快：糊多半不是手抖
            out.append(f"快门 {_shutter_str(cur)} 已快于安全快门 {_shutter_str(safe)}，"
                       f"糊更可能来自对焦没合上，或主体本身在动")
            out.append("先半按对焦锁定主体，再按快门；移动的主体需要更高的快门（1/250 以上）")
        else:
            out.append(f"快门提到 ≥ {_shutter_str(target)}（缺 EXIF，按 50mm 估算）")
        if ex.iso and ex.iso > 800:
            out.append(f"ISO 从 {ex.iso} 降到 800 以内，补回快门损失")
        elif ex.iso:
            out.append("ISO 保持，优先用快门和进光量解决")
        out.append("若主体静止：三脚架 + 2 秒延时，比手稳更可靠")

    elif issue in ("高光削顶", "过曝"):
        out.append("曝光补偿 -0.7 EV 起步，先保住高光")
        if ex.fnumber and ex.fnumber <= 2.0:
            out.append(f"光圈从 f/{ex.fnumber:g} 收到 f/4~f/5.6，减少进光")
        out.append("逆光场景改用点测光，或对高光区域锁定曝光")

    elif issue in ("偏暗", "几乎全黑"):
        if facts.bright_ratio > 0.001:
            out.append("画面里有亮点，属夜景：保持暗调，只提亮主体（局部蒙版 +1 EV）")
        else:
            out.append("曝光补偿 +1.0 EV 起步，或延长时间")
        if ex.iso and ex.iso < 400:
            out.append(f"ISO 从 {ex.iso} 提到 800~1600，换取可用快门")
        out.append("拍前看直方图，右侧不要留大片空白")

    elif issue == "噪点明显":
        if ex.iso:
            out.append(f"ISO 从 {ex.iso} 降到 {max(100, ex.iso // 2)}，用更大的进光量补回来")
        out.append("后期降噪优先于锐化，否则噪点会被锐化成颗粒")

    elif issue == "清晰度不可信":
        out.append("这张图疑似被放大过，像素层面本身就软：")
        out.append("找回原始文件再评；若只有这张，别用它做交付")

    elif issue == "图太小":
        out.append("短边不足 200 像素，无法判断清晰度；换原图或重拍")

    return out


EXERCISES = {
    "虚焦": [
        "用同一台机、同一焦段，分别在 1/60、1/125、1/250 各拍 3 张静物，对比清晰度",
        "把防抖关掉再做一次，体会「手稳」和「防抖」各值多少",
        "拍完看 EXIF 快门，确认都在安全快门以上",
    ],
    "高光削顶": [
        "找一处逆光窗，用 0 EV、-1 EV、-2 EV 各拍一张，看高光细节能救回多少",
        "同一场景换点测光再拍一次，比较直方图",
    ],
    "过曝": [
        "正午拍白墙，分别用 -0.7 EV 和 -1.3 EV，选高光有细节的那张",
    ],
    "偏暗": [
        "拍一次夜景：先用自动曝光，再手动 +1 EV，比较噪点与细节",
        "用直方图判断「暗得有细节」还是「暗成死黑」",
    ],
    "几乎全黑": [
        "拍月亮：快门 1/125、ISO 100、光圈 f/8，先固定参数再对焦",
    ],
}


def exercises_for(issue: str) -> List[str]:
    for k, v in EXERCISES.items():
        if issue == k or (k in issue):
            return v
    return []


def gloss_of(text: str) -> List[str]:
    """C 档：把出现过的术语挑出来解释"""
    out = []
    for term, exp in GLOSSARY.items():
        if term in text:
            out.append(f"{term}：{exp}")
    return out
