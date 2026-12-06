# -*- coding: utf-8 -*-
"""跑分：拿人工标签当答案，算工具的准确率

用法：
    python run.py [基准目录]

基准目录里需要：
    images/      待测图片
    labels.csv   人工标签（gui_label.py 生成）：file,label,note

输出：
    混淆矩阵、每个类别的准召、总体准确率、错判清单
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from core.facts.measure import measure            # noqa: E402
from core import thresholds as th_mod             # noqa: E402
from core.diagnose import Diagnoser, DEFECT, TRADEOFF, UNSURE   # noqa: E402


def tool_state(ds) -> str:
    """工具的态度：明确意见 / 待确认 / 没意见"""
    states = {d.state for d in ds}
    if DEFECT in states:
        return "意见"
    if UNSURE in states or TRADEOFF in states:
        return "待确认"
    return "正常"


def tool_label(facts, ds) -> str:
    """工具的判定，映射到与人工标签同一套词"""
    issues = [d.issue for d in ds]
    states = [d.state for d in ds]

    # 主标签的优先级：图太小 > 夜景 > 放大 > 糊 > 过曝 > 正常
    # 夜景优先，因为黑画面里"虚焦"往往只是连带判断
    if "图太小" in issues:
        return "图太小"
    if "几乎全黑" in issues and UNSURE in states:
        return "夜景(待看)"
    if "清晰度不可信" in issues:
        return "放大"
    if "虚焦" in issues and DEFECT in states:
        return "糊了"
    if "高光削顶" in issues:
        return "过曝" if DEFECT in states else "正常"
    if "几乎全黑" in issues:
        return "夜景(待看)" if UNSURE in states else "太暗"
    if "偏暗" in issues:
        return "太暗" if DEFECT in states else "正常"
    if "噪点明显" in issues:
        return "噪点"
    return "正常"


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else HERE
    img_dir = os.path.join(base, "images")
    if not os.path.isdir(img_dir):
        img_dir = base
    labels_path = os.path.join(base, "labels.csv")
    if not os.path.exists(labels_path):
        print(f"找不到 {labels_path}，先用 gui_label.py 标注")
        return 1

    truth = {}
    with open(labels_path, "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("label"):
                truth[row["file"]] = row["label"]

    th = th_mod.load()
    diag = Diagnoser(th)
    pairs = []
    for name, lab in truth.items():
        p = os.path.join(img_dir, name)
        if not os.path.exists(p):
            continue
        facts = measure(p)
        if facts is None:
            continue
        ds = diag.run(facts)
        pairs.append((name, lab, tool_label(facts, ds), facts, ds))

    if not pairs:
        print("没有可比对的数据")
        return 1

    states = [(t, p, tool_state(ds)) for _, t, p, _, ds in pairs]
    hit = sum(1 for t, p, st in states if t == p and st != "正常")
    pending = sum(1 for t, p, st in states if st == "待确认" and t != p)
    miss = sum(1 for t, p, st in states if st == "正常" and t != "正常")
    good = sum(1 for t, p, st in states if t == "正常" and st == "正常")
    false_alarm = sum(1 for t, p, st in states if t == "正常" and st != "正常")
    print(f"\n按工具态度统计（{len(pairs)} 张）：")
    print(f"  判对且给了意见      {hit}")
    print(f"  没把握但提醒了      {pending}   ← 提醒到了，不算判对")
    print(f"  该提醒却没提醒      {miss}   ← 漏判")
    print(f"  好片说没问题        {good}")
    print(f"  好片被误报          {false_alarm}   ← 误判")
    print(f"  漏判率 {miss/len(pairs)*100:.1f}%   误判率 {false_alarm/max(1,sum(1 for t,_,_ in states if t==chr(34)+chr(27491)+chr(24120)+chr(34)))}%")

    cat = sorted({t for _, t, _, _, _ in pairs} | {p for _, _, p, _, _ in pairs})
    correct = sum(1 for _, t, p, _, _ in pairs if t == p)
    print(f"\n样本 {len(pairs)} 张　总体准确率 {correct/len(pairs)*100:.1f}%\n")

    print("混淆矩阵（行=人工，列=工具）")
    w = max(6, max(len(c) for c in cat) + 2)
    print(" " * (w) + "".join(f"{c:>{w}}" for c in cat))
    for t in cat:
        row = f"{t:<{w}}"
        for p in cat:
            n = sum(1 for _, tt, pp, _, _ in pairs if tt == t and pp == p)
            row += f"{(n or ''):>{w}}"
        print(row)

    print("\n每类表现")
    print(f"{'类别':<10}{'数量':>6}{'判对':>6}{'召回':>8}")
    for t in cat:
        tot = sum(1 for _, tt, _, _, _ in pairs if tt == t)
        ok = sum(1 for _, tt, pp, _, _ in pairs if tt == t and pp == t)
        if tot:
            print(f"{t:<10}{tot:>6}{ok:>6}{ok/tot*100:>7.0f}%")

    bad = [(n, t, p) for n, t, p, _, _ in pairs if t != p]
    if bad:
        print(f"\n判错的 {len(bad)} 张")
        for n, t, p in bad[:20]:
            print(f"  {n:<28} 人工={t:<8} 工具={p}")

    # 顺便报一下覆盖率：事实表里有多少项是缺失的
    miss = sum(len(f.unknown) for _, _, _, f, _ in pairs)
    print(f"\n数据缺失项合计 {miss} 处（缺 EXIF 时归因会跳过）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
