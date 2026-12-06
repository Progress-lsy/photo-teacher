# -*- coding: utf-8 -*-
"""照片老师 · 命令行入口

用法：
    python cli.py 照片.jpg                  输出 Markdown 报告
    python cli.py 照片.jpg --json           输出事实表 JSON
    python cli.py 照片.jpg --out 报告.md     写到文件
    python cli.py 照片.jpg --thresholds 我的.yaml   用自定义阈值
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.facts.measure import measure
from core import thresholds as th_mod
from core.diagnose import Diagnoser
from core.report import render


def main():
    ap = argparse.ArgumentParser(description="照片老师 v0.1 —— 先给事实，再下结论")
    ap.add_argument("image", help="照片路径")
    ap.add_argument("--json", action="store_true", help="输出事实表 JSON")
    ap.add_argument("--out", help="把报告写到文件")
    ap.add_argument("--thresholds", help="自定义阈值 YAML")
    ap.add_argument("--profile", default="b", choices=["a", "b", "c"],
                    help="输出档位（v0.1 暂未区分，预留）")
    a = ap.parse_args()

    if not os.path.exists(a.image):
        print(f"找不到文件：{a.image}", file=sys.stderr)
        return 1

    overrides = th_mod.load_user_profile(a.thresholds) if a.thresholds else {}
    th = th_mod.load(overrides)

    facts = measure(a.image)
    if facts is None:
        print("这张图读不出来（文件损坏或不是图片）", file=sys.stderr)
        return 1

    if a.json:
        print(json.dumps(facts.to_dict(), ensure_ascii=False, indent=2))
        return 0

    diagnoses = Diagnoser(th).run(facts)
    text = render(facts, diagnoses, th, a.profile)

    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"报告已写入 {a.out}")
    else:
        print(text)

    # 自定义阈值用了哪些，提醒一句
    if th.used_override:
        print(f"\n（本次使用了自定义阈值：{', '.join(sorted(th.used_override))}）",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
