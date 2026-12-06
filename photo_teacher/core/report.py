# -*- coding: utf-8 -*-
"""报告层：事实表 + 诊断 → Markdown

v0.1 只做一种版式（完整版）；A/B/C 三档在 v0.2。
原则：每个结论后面都要能指回数据；数据缺失要显式写出来。
"""
from typing import List

from .diagnose import Diagnosis, DEFECT, TRADEOFF, UNSURE
from . import prescribe
from . import library


def _fmt_shutter(v: float) -> str:
    """快门显示成人习惯的样子：1/15s 而不是 0.06667s"""
    if v is None:
        return ""
    if v < 1:
        return f"1/{round(1 / v)}s"
    return f"{v:g}s"


def _state_icon(state: str) -> str:
    return {DEFECT: "❌", TRADEOFF: "◐", UNSURE: "❓"}.get(state, "·")




def _plain(d, f) -> str:
    """把诊断翻成一句人话（C 档）"""
    issue = d.issue
    if issue == "虚焦":
        return "这张没对上焦，或者手抖了——画面是「糊」的，不是「虚化」"
    if issue == "偏软":
        return "不算糊，但不够清爽，可能手有点抖，也可能光比太低"
    if issue in ("高光削顶", "过曝"):
        return "亮的地方「爆」了，白成一片，那里的细节已经没了"
    if issue in ("偏暗", "几乎全黑"):
        if getattr(f, "bright_ratio", 0) > 0.001:
            return "整体很暗，但里面有亮点——像是夜景或月亮"
        return "太暗了，暗到看不清东西"
    if issue == "噪点明显":
        return "画面有颗粒感，通常是 ISO 太高或者光不够"
    if issue == "清晰度不可信":
        return "这张图被放大过，本来就软，不能按「糊」算"
    if issue == "图太小":
        return "尺寸太小，判断不了清不清楚"
    return d.note or issue


def _facts_rows(f: "PhotoFacts"):
    """事实表的行（三档都会用到，内容相同）"""
    ex = f.exif
    rows = [
        ("尺寸", f"{f.width}×{f.height}（{f.megapixels} MP）", ""),
        ("平均亮度", f"{f.mean_luma}", "灰度均值 0~255"),
        ("对比度", f"{f.std_luma}", "灰度标准差"),
        ("削顶占比", f"{f.clip_ratio*100:.2f}%", "灰度 ≥254，信息已丢失"),
        ("通道削顶", f"R {getattr(f,'r_clip',0)*100:.1f}% / G {getattr(f,'g_clip',0)*100:.1f}%"
                    f" / B {getattr(f,'b_clip',0)*100:.1f}%", "单通道 ≥250（灰度会平均掉）"),
        ("近高光占比", f"{f.near_clip_ratio*100:.2f}%", "248~253"),
        ("死黑占比", f"{f.shadow_ratio*100:.2f}%", "灰度 <10"),
        ("亮点占比", f"{getattr(f, 'bright_ratio', 0)*100:.2f}%", "灰度 >150"),
        ("清晰度", f"{f.focus_score}", "拉普拉斯方差，短边缩到 512"),
        ("放大嫌疑", f"{f.upscale_suspect*100:.0f}%", "相邻像素完全相同比例"),
        ("噪声", f"{f.noise_sigma}", "中值滤波残差均值"),
        ("色偏", f"{f.color_cast}", "R/B 比，1.0 中性"),
        ("饱和度", f"{f.saturation}", "HSV 的 S 均值"),
    ]
    if f.brisque is not None:
        rows.append(("BRISQUE", f"{f.brisque}", "无参考画质分，越低越好"))
    if ex.model:
        rows.append(("机身", ex.model, ""))
    if ex.lens:
        rows.append(("镜头", ex.lens, ""))
    if ex.shutter_s:
        v = ex.shutter_s
        rows.append(("快门", (f"1/{round(1/v)}s" if v < 1 else f"{v:g}s"), ""))
    if ex.fnumber:
        rows.append(("光圈", f"f/{ex.fnumber:g}", ""))
    if ex.iso:
        rows.append(("ISO", f"{ex.iso}", ""))
    if ex.focal_mm:
        eq = f"（等效 {ex.focal_eq35:.0f}mm）" if ex.focal_eq35 else ""
        rows.append(("焦距", f"{ex.focal_mm:.0f}mm{eq}", ""))
    return rows


def render(facts, diagnoses, th, profile: str = "b", scene: str = "", lib=None) -> str:
    """profile: a=爱好者 b=职业 c=新手"""
    f = facts
    L = []
    L.append("# 照片检查报告")
    L.append("")
    L.append(f"`{f.path}`")
    L.append("")

    defects = [d for d in diagnoses if d.state == DEFECT]
    trades = [d for d in diagnoses if d.state == TRADEOFF]
    unsures = [d for d in diagnoses if d.state == UNSURE]

    # ---------- 结论 ----------
    if not diagnoses:
        L.append("**初步意见：这一张没看出明显问题。**")
    else:
        parts = []
        if defects:
            parts.append("疑似 " + "、".join(d.issue for d in defects))
        if trades:
            parts.append("属于取舍 " + "、".join(d.issue for d in trades))
        if unsures:
            parts.append("待确认 " + "、".join(d.issue for d in unsures))
        L.append("**初步意见：" + "；".join(parts) + "**")
        L.append("")
        L.append("> 这只是工具的看法，最终怎么判由你决定。")
    L.append("")

    # ---------- 诊断 ----------
    if diagnoses:
        L.append("## 观察到的情况" if profile != "c" else "## 这张看着哪里不对")
        L.append("")
        gloss_terms = []
        for d in diagnoses:
            strength = {"high": "证据较强", "medium": "证据中等",
                        "low": "证据较弱"}.get(d.severity, d.severity)
            hint = {"缺陷": "建议核对", "取舍": "风格选择",
                    "存疑": "需要你确认"}.get(d.state, d.state)
            L.append(f"### {_state_icon(d.state)} 疑似{d.issue}（{hint}／{strength}）")
            if profile == "b":
                ev = "　".join(f"{k} `{v}`" for k, v in d.evidence.items())
                L.append(f"- 证据：{ev}")
                if d.threshold_key:
                    meta = th.meta(d.threshold_key)
                    srcs = meta.get("sources") or []
                    src_s = "；".join(f"{s.get('type')}: {s.get('ref')}" for s in srcs[:2])
                    L.append(f"- 阈值：`{th.describe(d.threshold_key)}`"
                             + (f"，依据：{src_s}" if src_s else ""))
                if d.exemption:
                    L.append(f"- 豁免：命中 `{d.exemption}`（{d.note}）")
                elif d.cause:
                    L.append(f"- 成因：{d.cause}")
                elif d.note:
                    L.append(f"- 说明：{d.note}")
                for line in prescribe.fixes_for(d.issue, f, d, th):
                    L.append(f"- 改法：{line}")
            elif profile == "a":
                ev = "　".join(f"{k} {v}" for k, v in d.evidence.items())
                L.append(f"- 数据：{ev}")
                if d.cause:
                    L.append(f"- 原因：{d.cause}")
                elif d.exemption:
                    L.append(f"- 说明：这属于{d.note}，不算错")
                elif d.note:
                    L.append(f"- 说明：{d.note}")
                for line in prescribe.fixes_for(d.issue, f, d, th)[:2]:
                    L.append(f"- 建议：{line}")
            else:   # c
                L.append(f"- 简单说：{_plain(d, f)}")
                if d.exemption:
                    L.append(f"- 这是故意的风格（{d.note}），不是拍坏了")
                for line in prescribe.fixes_for(d.issue, f, d, th)[:2]:
                    L.append(f"- 下次这样做：{line}")
                gloss_terms.append(" ".join(d.evidence.keys()) + " " + (d.cause or ""))
            L.append("")

        # C 档：术语解释
        if profile == "c":
            terms = []
            for t in gloss_terms:
                terms += prescribe.gloss_of(t)
            if not terms:
                terms = prescribe.gloss_of("快门 ISO 安全快门")
            if terms:
                L.append("## 这几个词是什么意思")
                L.append("")
                seen = set()
                for line in terms:
                    if line in seen:
                        continue
                    seen.add(line)
                    L.append(f"- {line}")
                L.append("")

        # C 档：练习
        if profile == "c":
            tasks = []
            for d in diagnoses:
                tasks += prescribe.exercises_for(d.issue)
            if tasks:
                L.append("## 练手")
                L.append("")
                for i, t in enumerate(tasks[:4], 1):
                    L.append(f"{i}. {t}")
                L.append("")

    # ---------- 同场景实拍参考（可选） ----------
    try:
        _lib = lib if lib is not None else library.load()
        ref = library.section_lines(facts, _lib, scene)
        if ref:
            L.extend(ref)
    except Exception:
        pass

    # ---------- 事实表 ----------
    L.append("## 事实表")
    L.append("")
    L.append("| 项 | 值 | 说明 |")
    L.append("|---|---|---|")
    for name, val, note in _facts_rows(f):
        L.append(f"| {name} | {val} | {note} |")
    L.append("")

    # ---------- 缺失 ----------
    if f.unknown:
        L.append("## 数据缺失")
        L.append("")
        L.append("这些项读不到，相关判断已经跳过（不猜）：")
        L.append("")
        for u in f.unknown:
            L.append(f"- `{u}`")
        L.append("")

    L.append("---")
    L.append("> 以上是测量与推测，不是判决。数据是真的，判断是可以商量的。")
    L.append("")
    L.append(f"阈值版本 {th.data.get('meta', {}).get('version', '?')}　"
             f"（{th.data.get('meta', {}).get('updated', '')}）")
    return "\n".join(L)

