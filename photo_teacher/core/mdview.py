# -*- coding: utf-8 -*-
"""把 Markdown 报告渲染进 Tk Text：认得标题、列表、表格

两个界面（照片老师、筛片助手）共用这一份，样式才不会走偏。
表格用制表位对齐，中英文混排也不会散。
"""
import tkinter as tk

TABS = ("62p", "168p", "250p")


def setup(txt: tk.Text):
    """配好字体与标签（每个 Text 控件调用一次）"""
    txt.configure(tabs=TABS)
    txt.tag_configure("h1", font=("Microsoft YaHei UI", 15, "bold"),
                      spacing1=4, spacing3=10, foreground="#123350")
    txt.tag_configure("h2", font=("Microsoft YaHei UI", 11, "bold"),
                      spacing1=14, spacing3=6, foreground="#123350")
    txt.tag_configure("h3", font=("Microsoft YaHei UI", 10, "bold"),
                      spacing1=8, spacing3=2)
    txt.tag_configure("bad", foreground="#b03a48")
    txt.tag_configure("mid", foreground="#8a6d3b")
    txt.tag_configure("low", foreground="#3a5a6b")
    txt.tag_configure("dim", foreground="#5b5b63", lmargin1=18, lmargin2=18, spacing3=2)
    txt.tag_configure("para", spacing3=4)
    txt.tag_configure("thead", font=("Consolas", 9, "bold"),
                      background="#eef3f7", foreground="#123350")
    txt.tag_configure("cell", font=("Consolas", 9), spacing3=1)
    txt.tag_configure("cell_alt", font=("Consolas", 9), background="#fafbfc", spacing3=1)


def _table_lines(rows):
    """rows: [[cell...], ...]，第一行是表头 → 用 tab 分隔的行"""
    if not rows:
        return []
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    out = [("\t".join(rows[0]), "thead")]
    for r in rows[1:]:
        out.append(("\t".join(r), "cell"))
    return out


def render(txt: tk.Text, text: str):
    """把报告写进 Text（会先清空）"""
    txt.configure(state="normal")
    txt.delete("1.0", "end")

    text = (text or "").replace("**", "").replace("`", "")
    lines = text.split("\n")
    i = 0
    alt = False

    while i < len(lines):
        raw = lines[i].rstrip()
        s = raw.strip()

        # 表格块
        if s.startswith("|") and s.endswith("|"):
            block = []
            while i < len(lines):
                cur = lines[i].strip()
                if not (cur.startswith("|") and cur.endswith("|")):
                    break
                cells = [c.strip() for c in cur.strip("|").split("|")]
                if all(set(c) <= set("-: ") for c in cells):     # |---|---|
                    i += 1
                    continue
                block.append(cells)
                i += 1
            for line, tag in _table_lines(block):
                if tag == "thead":
                    txt.insert("end", line + "\n", "thead")
                else:
                    txt.insert("end", line + "\n", "cell_alt" if alt else "cell")
                    alt = not alt
            txt.insert("end", "\n")
            alt = False
            continue

        if s.startswith("# "):
            txt.insert("end", s[2:] + "\n", "h1")
        elif s.startswith("## "):
            txt.insert("end", s[3:] + "\n", "h2")
        elif s.startswith("### "):
            tag = "bad" if "缺陷" in s else ("mid" if "取舍" in s else "low")
            txt.insert("end", s[4:] + "\n", ("h3", tag))
        elif s.startswith("- "):
            txt.insert("end", "· " + s[2:] + "\n", "dim")
        elif s.startswith("---"):
            txt.insert("end", "\n")
        elif not s:
            txt.insert("end", "\n")
        else:
            txt.insert("end", s + "\n", "para")
        i += 1

    txt.configure(state="disabled")
