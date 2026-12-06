# -*- coding: utf-8 -*-
"""照片老师 · 主界面

布局：
  顶部  添加照片 / 添加文件夹 / 开始检查 / 导出全部
  左侧  列表（缩略图 + 结论 + 关键数字）
  右侧  选中那张的完整报告
  底部  状态

设计取舍：
  · 结论用颜色区分三态：缺陷红、取舍黄、存疑灰蓝
  · 报告就在旁边，不用另开记事本
  · 双击列表项 → 系统看图打开原图
"""
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.facts.measure import measure
from core import thresholds as th_mod
from core.diagnose import Diagnoser, DEFECT, TRADEOFF, UNSURE
from core.report import render
from core import memory as M
from core import mdview

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except Exception:
    HAS_PIL = False

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES      # 可选：支持拖拽
    HAS_DND = True
except Exception:
    HAS_DND = False

EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff")
APP = "照片老师"
C_BAD = "#fdeceb"
C_MID = "#fff7e3"
C_LOW = "#eef3f7"
C_OK = "#ffffff"


class App:
    def __init__(self, root):
        self.root = root
        self.mem = M.load()
        self.paths = []          # 已加入的文件
        self.results = []        # 检查结果
        self.by_path = {}        # path → (facts, diagnoses, text)
        self.q = queue.Queue()
        self.running = False
        self.th = th_mod.load()

        root.title(APP)
        geo = self.mem.get("window") or "1180x720+60+40"
        try:
            root.geometry(geo)
        except Exception:
            root.geometry("1180x720+60+40")
        root.minsize(960, 600)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._build()
        self.root.after(120, self._poll)

    # ---------------- 界面 ----------------
    def _build(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Treeview", rowheight=30, font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))

        top = ttk.Frame(self.root, padding=(10, 8, 10, 4))
        top.pack(fill="x")

        ttk.Button(top, text="＋ 添加照片", command=self.add_files).pack(side="left")
        ttk.Button(top, text="📁 添加文件夹", command=self.add_folder).pack(side="left", padx=(8, 0))
        ttk.Button(top, text="清空", command=self.clear).pack(side="left", padx=(8, 0))

        self.btn_run = ttk.Button(top, text="开始检查", command=self.start)
        self.btn_run.pack(side="right")
        ttk.Button(top, text="导出全部报告", command=self.export_all).pack(side="right", padx=(0, 8))

        hint = "把照片拖进窗口，或点左上角添加" if HAS_DND else "点左上角添加照片；装 tkinterdnd2 后可拖拽"
        ttk.Label(self.root, text=hint, foreground="#777", padding=(12, 0, 0, 4)).pack(anchor="w")

        # 左右分栏（左固定宽，右自适应）
        wrap = ttk.Frame(self.root, padding=(10, 0, 10, 6))
        wrap.pack(fill="both", expand=True)

        left = ttk.Frame(wrap, width=360)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        cols = ("file", "verdict")
        heads = ("文件", "结论 · 关键数字")
        widths = (128, 200)
        self.tree = ttk.Treeview(left, columns=cols, show="tree headings",
                                 selectmode="browse")
        self.tree.heading("#0", text="预览")
        self.tree.column("#0", width=56, stretch=False, anchor="center")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w", stretch=(c == "file"))
        self.tree.tag_configure("bad", background=C_BAD)
        self.tree.tag_configure("mid", background=C_MID)
        self.tree.tag_configure("low", background=C_LOW)
        self.tree.tag_configure("ok", background=C_OK)
        vs = ttk.Scrollbar(left, command=self.tree.yview)
        hs = ttk.Scrollbar(left, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self.open_image)

        # 右：报告
        right = ttk.Frame(wrap)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.txt = tk.Text(right, wrap="none", font=("Microsoft YaHei UI", 10),
                           padx=14, pady=12, background="#fcfcfd",
                           tabs=("78p", "175p", "250p"))
        sb = ttk.Scrollbar(right, command=self.txt.yview)
        hb = ttk.Scrollbar(right, orient="horizontal", command=self.txt.xview)
        self.txt.configure(yscrollcommand=sb.set, xscrollcommand=hb.set)
        sb.pack(side="right", fill="y")
        hb.pack(side="bottom", fill="x")
        self.txt.pack(fill="both", expand=True)
        mdview.setup(self.txt)
        self.txt.configure(state="disabled")

        prog = ttk.Frame(self.root, padding=(10, 0, 10, 4))
        prog.pack(fill="x")
        self.pb = ttk.Progressbar(prog, mode="determinate")
        self.pb.pack(side="left", fill="x", expand=True)
        self.stat = tk.StringVar(value="就绪")
        ttk.Label(prog, textvariable=self.stat, width=40, anchor="e").pack(side="left", padx=(10, 0))

        bar = tk.Label(self.root, text="先测，再判，最后才说人话", anchor="w",
                       bg="#1d4d61", fg="white", padx=12, pady=4,
                       font=("Microsoft YaHei UI", 9))
        bar.pack(fill="x", side="bottom")

        if HAS_DND:
            try:
                self.root.drop_target_register(DND_FILES)
                self.root.dnd_bind("<<Drop>>", self.on_drop)
            except Exception:
                pass

    # ---------------- 添加 ----------------
    def _ok(self, p):
        n = os.path.basename(p).lower()
        return n.endswith(EXTS) and not any(t in n for t in ("_marked", "_boxes"))

    def add_files(self):
        init = M.last_dir_or()
        fs = filedialog.askopenfilenames(title="选择照片", initialdir=init or None,
                                         filetypes=[("照片", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                                                    ("全部", "*.*")])
        if fs:
            self._extend(list(fs))
            M.remember(last_dir=os.path.dirname(fs[0]))

    def add_folder(self):
        d = filedialog.askdirectory(title="选择文件夹", initialdir=M.last_dir_or() or None)
        if not d:
            return
        files = [os.path.join(d, n) for n in sorted(os.listdir(d))
                 if os.path.isfile(os.path.join(d, n)) and self._ok(n)]
        if not files:
            messagebox.showinfo(APP, "这个文件夹里没有图片")
            return
        self._extend(files)
        M.remember(last_dir=d)

    def on_drop(self, event):
        raw = self.root.tk.splitlist(event.data)
        files = []
        for p in raw:
            if os.path.isdir(p):
                files += [os.path.join(p, n) for n in sorted(os.listdir(p))
                          if os.path.isfile(os.path.join(p, n)) and self._ok(n)]
            elif self._ok(p):
                files.append(p)
        if files:
            self._extend(files)

    def _extend(self, files):
        have = set(self.paths)
        new = [f for f in files if f not in have]
        self.paths.extend(new)
        for f in new:
            self.tree.insert("", "end", iid=f, text="", values=(os.path.basename(f), "待检查"))
        self.stat.set(f"已加入 {len(new)} 张，共 {len(self.paths)} 张")

    def clear(self):
        self.paths.clear()
        self.results.clear()
        self.by_path.clear()
        self.tree.delete(*self.tree.get_children())
        self._set_report("")
        self.pb["value"] = 0
        self.stat.set("已清空")

    # ---------------- 检查 ----------------
    def start(self):
        if self.running or not self.paths:
            if not self.paths:
                messagebox.showinfo(APP, "先添加照片")
            return
        self.running = True
        self.results.clear()
        self.by_path.clear()
        self.tree.delete(*self.tree.get_children())
        self.pb["maximum"] = len(self.paths)
        self.pb["value"] = 0
        self.btn_run.state(["disabled"])
        self.stat.set(f"检查 {len(self.paths)} 张……")
        threading.Thread(target=self._work, args=(list(self.paths),), daemon=True).start()

    def _work(self, paths):
        th = self.th
        diag = Diagnoser(th)
        for i, p in enumerate(paths, 1):
            try:
                facts = measure(p)
                if facts is None:
                    self.q.put(("row", {"path": p, "ok": False}))
                else:
                    ds = diag.run(facts)
                    text = render(facts, ds, th)
                    self.q.put(("row", {"path": p, "ok": True, "facts": facts,
                                        "diags": ds, "text": text}))
            except Exception as e:
                self.q.put(("row", {"path": p, "ok": False, "err": str(e)}))
            self.q.put(("prog", (i, len(paths))))
        self.q.put(("done", None))

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "row":
                    self._add_row(data)
                elif kind == "prog":
                    i, n = data
                    self.pb["value"] = i
                    self.stat.set(f"{i}/{n}")
                elif kind == "done":
                    self._finish()
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _add_row(self, d):
        p = d["path"]
        if not d.get("ok"):
            self.tree.insert("", "end", iid=p, text="", tags=("low",),
                             values=(os.path.basename(p), "读不了｜" + d.get("err", "")[:20]))
            return

        facts, ds = d["facts"], d["diags"]
        defects = [x for x in ds if x.state == DEFECT]
        trades = [x for x in ds if x.state == TRADEOFF]
        unsures = [x for x in ds if x.state == UNSURE]

        if defects:
            verdict, tag = "缺陷", "bad"
        elif trades:
            verdict, tag = "取舍", "mid"
        elif unsures:
            verdict, tag = "存疑", "low"
        else:
            verdict, tag = "正常", "ok"

        # 关键数字：优先放最严重那条的第一项证据
        ev = ""
        for x in (defects or trades or unsures):
            for k, v in x.evidence.items():
                ev = f"{k} {v}"
                break
            if ev:
                break

        label = verdict + (f"｜{ev}" if ev else "")
        self.tree.insert("", "end", iid=p, text="", tags=(tag,),
                         values=(os.path.basename(p), label))
        self.by_path[p] = (facts, ds, d["text"])
        self.results.append(d)
        if HAS_PIL:
            self.root.after(10, lambda q=p: self._thumb(q))

    def _thumb(self, path):
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((46, 46), Image.LANCZOS)
                ph = ImageTk.PhotoImage(im)
            self._thumbs = getattr(self, "_thumbs", {})
            self._thumbs[path] = ph
            if self.tree.exists(path):
                self.tree.item(path, image=ph)
        except Exception:
            pass

    def _finish(self):
        self.running = False
        self.btn_run.state(["!disabled"])
        from collections import Counter
        c = Counter()
        for p, (f, ds, _t) in self.by_path.items():
            if any(x.state == DEFECT for x in ds):
                c["缺陷"] += 1
            elif any(x.state == TRADEOFF for x in ds):
                c["取舍"] += 1
            elif ds:
                c["存疑"] += 1
            else:
                c["正常"] += 1
        parts = "　".join(f"{k} {v}" for k, v in c.items())
        self.stat.set(f"完成：{parts}")
        kids = self.tree.get_children()
        if kids:
            self.tree.selection_set(kids[0])
            self.on_select()

    # ---------------- 报告 ----------------
    def on_select(self, _=None):
        sel = self.tree.selection()
        if not sel:
            return
        p = sel[0]
        item = self.by_path.get(p)
        if not item:
            return
        self._set_report(item[2])

    # ---------- 报告渲染 ----------
    def _disp_width(s):
        """中文字符算 2 个宽度，用于等宽对齐"""
        w = 0
        for ch in s:
            w += 2 if ord(ch) > 0x2E7F else 1
        return w

    def _pad(cls, s, width):
        return s + " " * max(0, width - cls._disp_width(s))

    def _format_table(cls, rows):
        """rows: [[cell,...], ...]（第一行是表头）

        用制表符分隔，靠 Text 的 tab 停靠点对齐——中文字宽不一致也不怕。
        """
        if not rows:
            return []
        ncol = max(len(r) for r in rows)
        rows = [r + [""] * (ncol - len(r)) for r in rows]

        out = []
        out.append(("\t".join(rows[0]), "thead"))
        for r in rows[1:]:
            out.append(("\t".join(r), "cell"))
        return out

    def _set_report(self, text):
        mdview.render(self.txt, text)

    def open_image(self, _=None):
        sel = self.tree.selection()
        if not sel:
            return
        try:
            os.startfile(sel[0])
        except Exception as e:
            messagebox.showwarning(APP, f"打不开：{e}")

    # ---------------- 导出 ----------------
    def export_all(self):
        if not self.by_path:
            messagebox.showinfo(APP, "还没有检查结果")
            return
        d = filedialog.askdirectory(title="选择导出目录", initialdir=M.last_dir_or() or None)
        if not d:
            return
        n = 0
        for p, (_f, _d, text) in self.by_path.items():
            name = os.path.splitext(os.path.basename(p))[0] + ".md"
            try:
                with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                    fh.write(text)
                n += 1
            except Exception:
                pass
        self.stat.set(f"已导出 {n} 份报告到 {d}")
        os.startfile(d)

    def on_close(self):
        try:
            M.remember(window=self.root.geometry())
        except Exception:
            pass
        self.root.destroy()


def self_test(path):
    """打包后没有控制台，把自检结果写到临时文件里"""
    import tempfile
    out = os.path.join(tempfile.gettempdir(), "photo_teacher_selftest.txt")
    lines = []
    try:
        lines.append("frozen=%s" % getattr(sys, "frozen", False))
        lines.append("exe=%s" % sys.executable)
        from core import thresholds as _th
        th = _th.load()
        lines.append("阈值条数=%d" % len(th.data.get("thresholds", {})))
        lines.append("阈值版本=%s" % th.data.get("meta", {}).get("version"))
        facts = measure(path)
        if facts is None:
            lines.append("读图失败")
        else:
            lines.append("尺寸=%dx%d" % (facts.width, facts.height))
            lines.append("清晰度=%.1f 亮度=%.2f" % (facts.focus_score, facts.mean_luma))
            lines.append("BRISQUE=%s" % facts.brisque)
            ds = Diagnoser(th).run(facts)
            lines.append("诊断=%d 条" % len(ds))
            for d in ds:
                lines.append("  %s / %s" % (d.issue, d.state))
            text = render(facts, ds, th)
            lines.append("报告长度=%d" % len(text))
            lines.append("报告首行=%s" % text.split("\n")[0])
        lines.append("OK")
    except Exception as e:
        import traceback
        lines.append("EXC: " + traceback.format_exc())
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return 0


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if "--self-test" in sys.argv:
        i = sys.argv.index("--self-test")
        p = sys.argv[i + 1] if len(sys.argv) > i + 1 else ""
        return self_test(p)
    if HAS_DND:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
