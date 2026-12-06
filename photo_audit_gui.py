# -*- coding: utf-8 -*-
"""筛片助手 —— 图形界面

把已有的分析引擎（batch_check.check_one）包成窗口程序：
    添加照片 / 添加文件夹 → 开始检查 → 看结论 → 导出 / 分类 / AI 复查 / 联系表

不改变引擎的判定逻辑，界面只负责方便地看和操作。
"""
import csv
import io
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import batch_check as engine
import i18n
import gui_settings
import ai_providers
import app_paths

# 复用照片老师的诊断内核（同目录下的 photo_teacher）
_PT_DIR = os.path.join(app_paths.res_dir(), "photo_teacher")
if _PT_DIR not in sys.path:
    sys.path.insert(0, _PT_DIR)
try:
    from core.facts.measure import measure as pt_measure
    from core.diagnose import Diagnoser as PTDiagnoser, DEFECT, TRADEOFF, UNSURE
    from core import thresholds as pt_thresholds
    from core.report import render as pt_render
    from core import mdview
    HAS_TEACHER = True
except Exception as _e:      # 没装内核也能筛片，只是没有诊断面板
    HAS_TEACHER = False
    print("诊断内核不可用:", _e)
from i18n import t

try:
    from PIL import Image, ImageDraw, ImageFont, ImageTk
    HAS_PIL = True
except Exception:
    HAS_PIL = False

import traceback

LOG_PATH = app_paths.user_file("gui_error.log")

# pythonw 下 sys.stdout / sys.stderr 是 None，任何 print 或异常都会静默丢失
# 先把它们接到日志文件，后面出错才有痕迹
if sys.stdout is None or sys.stderr is None:
    try:
        _logf = open(LOG_PATH, "a", buffering=1, encoding="utf-8")
        sys.stdout = _logf
        sys.stderr = _logf
    except Exception:
        pass


def log(msg):
    """pythonw 没有控制台，出错只能写文件"""
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


APP_NAME = i18n.t("app_name")
FILTER_KEYS = ("f_all", "f_bad", "f_scrap", "f_review", "f_ok")
BASE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(app_paths.res_dir(), "assets", "app.ico")
EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".heic", ".heif")

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_DND = True
except Exception:
    HAS_DND = False
SKIP = ("_marked.", "_boxes.", "_对比", "联系表")

C_BAD = "#fde8e6"      # 废片
C_CHECK = "#fff5e0"    # 待复核
C_OK = "#ffffff"
C_HEAD = "#1d4d61"

VERDICT_ORDER = ["糊了", "过曝", "太暗", "低细节", "偏暗/夜景", "夜景(待看)", "图太小", "正常"]


class App:
    def __init__(self, root):
        self.root = root
        self.paths = []                 # 待检查的文件
        self.rows = []                  # 检查结果
        self.thumbs = {}                # 缩略图缓存
        self.q = queue.Queue()
        self.running = False
        self.folder = ""                # 最近一次添加的文件夹
        self.settings = gui_settings.load_settings()
        self.profile = self.settings.get("profile", "b")
        self.scene = self.settings.get("scene", "自动")
        i18n.set_lang(self.settings.get("lang", "zh"))
        self.ai_provider_id = "zhipu"     # 内部编号，程序用
        self.ai_display = tk.StringVar()  # 界面上显示的中文名
        self._ai_label_to_id = {}
        self.filter = tk.StringVar()
        self.filter_key = self.settings.get("_filter_key", "f_all")
        self.recursive = tk.BooleanVar(value=self.settings.get("recursive", False))
        self.auto_check = tk.BooleanVar(value=self.settings.get("auto_check", True))
        self.status = tk.StringVar(value=i18n.t("ready"))
        self.stat = tk.StringVar(value="")

        self._build_ui()
        self.settings = gui_settings.load_settings()
        self.auto_check.set(self.settings.get("auto_check", True))
        self.recursive.set(self.settings.get("recursive", False))
        self.root.after(120, self._poll)

    # ==================== 界面 ====================
    def _build_ui(self):
        r = self.root
        r.title(APP_NAME)
        r.minsize(980, 620)
        # 按屏幕大小定尺寸并居中，避免跑到屏幕外
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        w = min(1320, max(1040, sw - 220))
        h = min(680, max(600, sh - 320))
        x = max(20, (sw - w) // 2)
        y = 40
        geo = (self.settings.get("window") or "") if hasattr(self, "settings") else ""
        if geo:
            try:
                r.geometry(geo)
            except Exception:
                r.geometry(f"{w}x{h}+{x}+{y}")
        else:
            r.geometry(f"{w}x{h}+{x}+{y}")
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        if HAS_PIL and os.path.exists(ICON):
            try:
                r.iconbitmap(ICON)
            except Exception:
                pass

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Treeview", rowheight=56, font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("TButton", font=("Microsoft YaHei UI", 9))
        style.configure("Accent.TButton", font=("Microsoft YaHei UI", 10, "bold"))

        # ---------- 顶部工具条 ----------
        top = ttk.Frame(r, padding=(10, 8, 10, 4))
        top.pack(fill="x")

        ttk.Button(top, text=t("add_photo"), command=self.add_files).pack(side="left")
        ttk.Button(top, text=t("add_folder"), command=self.add_folder).pack(side="left", padx=(8, 0))
        ttk.Button(top, text=t("clear"), command=self.clear).pack(side="left", padx=(8, 0))

        ttk.Checkbutton(top, text=t("recursive"), variable=self.recursive).pack(side="left", padx=(16, 0))
        ttk.Checkbutton(top, text=t("auto_check"), variable=self.auto_check).pack(side="left", padx=(10, 0))

        ttk.Label(top, text="   " + t("profile")).pack(side="left")
        self._prof_labels = [t("prof_a"), t("prof_b"), t("prof_c")]
        self._prof_map = dict(zip(self._prof_labels, ("a", "b", "c")))
        self.var_prof = tk.StringVar(
            value={v: k for k, v in self._prof_map.items()}.get(self.profile, t("prof_b")))
        self.cb_prof = ttk.Combobox(top, textvariable=self.var_prof, width=11, state="readonly",
                                    values=self._prof_labels)
        self.cb_prof.pack(side="left")
        self.cb_prof.bind("<<ComboboxSelected>>", self._on_profile)

        ttk.Label(top, text="   场景：").pack(side="left")
        self._scene_values = ["自动", "人像", "风光", "街拍", "静物", "夜景", "纪实"]
        self.var_scene = tk.StringVar(value=self.scene if self.scene in self._scene_values else "自动")
        self.cb_scene = ttk.Combobox(top, textvariable=self.var_scene, width=7, state="readonly",
                                     values=self._scene_values)
        self.cb_scene.pack(side="left")
        self.cb_scene.bind("<<ComboboxSelected>>", self._on_scene)

        if HAS_DND:
            ttk.Label(top, text="（可拖拽照片进来）", foreground="#777").pack(side="left", padx=(10, 0))
        ttk.Label(top, text="   " + t("show")).pack(side="left")
        self._filter_labels = [t(k) for k in FILTER_KEYS]
        self._label_to_key = dict(zip(self._filter_labels, FILTER_KEYS))
        self.filter.set(t(self.filter_key))
        cb = ttk.Combobox(top, textvariable=self.filter, width=12, state="readonly",
                          values=self._filter_labels)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", self._on_filter_change)

        self.btn_run = ttk.Button(top, text=t("start"), style="Accent.TButton",
                                  command=self.start_check)
        self.btn_run.pack(side="right")
        ttk.Button(top, text=t("settings"), command=self.open_settings).pack(
            side="right", padx=(0, 8))

        # ---------- 表格 ----------
        mid = ttk.Frame(r, padding=(10, 0, 10, 0))
        # 先不 pack：底部按钮要优先占位，否则窗口偏矮时会被挤到屏幕外

        cols = ("file", "judge", "size", "mean", "over", "focus", "verdict", "conf", "ai")
        heads = (t("col_file"), "意见", t("col_size"), t("col_mean"), t("col_over"),
                 t("col_focus"), t("col_verdict"), t("col_conf"), t("col_ai"))
        widths = (196, 54, 78, 46, 52, 56, 64, 46, 150)
        # show 里必须有 tree，否则 #0 列被隐藏，缩略图无处可放
        left = ttk.Frame(mid)
        right = ttk.Frame(mid, width=540)
        right.pack_propagate(False)

        self.tree = ttk.Treeview(left, columns=cols, show="tree headings",
                                 selectmode="extended")
        self.tree.heading("#0", text=t("col_preview"))
        self.tree.column("#0", width=58, minwidth=58, stretch=False, anchor="center")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="center" if c != "file" and c != "ai" else "w",
                             stretch=(c == "ai"))
        self.tree.tag_configure("bad", background=C_BAD)
        self.tree.tag_configure("check", background=C_CHECK)
        self.tree.tag_configure("ok", background=C_OK)
        self.tree.tag_configure("new", background="#eef4f8")

        vs = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        hs = ttk.Scrollbar(left, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self.open_selected)
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)

        # 右：诊断报告
        self.report = tk.Text(right, wrap="none", font=("Microsoft YaHei UI", 9),
                              padx=10, pady=8, background="#fcfcfd",
                              state="disabled", width=64)
        rs = ttk.Scrollbar(right, orient="vertical", command=self.report.yview)
        rh = ttk.Scrollbar(right, orient="horizontal", command=self.report.xview)
        self.report.configure(yscrollcommand=rs.set, xscrollcommand=rh.set)
        rs.pack(side="right", fill="y")
        rh.pack(side="bottom", fill="x")
        self.report.pack(fill="both", expand=True)
        if HAS_TEACHER:
            mdview.setup(self.report)
            self.report.configure(tabs=("62p", "168p", "250p"))

        # 先放固定宽度的右侧，再让左侧吃剩余空间（顺序反了右侧会被挤没）
        right.pack(side="right", fill="y", padx=(6, 0))
        left.pack(side="left", fill="both", expand=True)

        # ---------- 进度 ----------
        prog = ttk.Frame(r, padding=(10, 6, 10, 0))
        prog.pack(side="bottom", fill="x")
        self.pb = ttk.Progressbar(prog, mode="determinate")
        self.pb.pack(side="left", fill="x", expand=True)
        ttk.Label(prog, textvariable=self.stat, width=42, anchor="e").pack(side="left", padx=(10, 0))

        # ---------- 底部按钮 ----------
        bot = ttk.Frame(r, padding=(10, 8, 10, 4))
        bot.pack(side="bottom", fill="x")

        ttk.Button(bot, text=t("export"), command=self.export_csv).pack(side="left")
        ttk.Button(bot, text=t("copy_to"), command=lambda: self.organize(False)).pack(side="left", padx=(8, 0))
        ttk.Button(bot, text=t("move_to"), command=lambda: self.organize(True)).pack(side="left", padx=(8, 0))
        ttk.Button(bot, text=t("sheet"), command=self.contact_sheet).pack(side="left", padx=(8, 0))

        ttk.Label(bot, text="   " + t("ai_platform")).pack(side="left")
        self.cb_ai = ttk.Combobox(bot, textvariable=self.ai_display, width=18, state="readonly")
        self.cb_ai.pack(side="left")
        self._fill_providers()
        ttk.Button(bot, text=t("ai_review"), command=self.ai_review).pack(side="left", padx=(6, 0))

        # ---------- 状态栏 ----------
        self._setup_dnd()

        bar = tk.Label(r, textvariable=self.status, anchor="w", bg=C_HEAD, fg="white",
                       font=("Microsoft YaHei UI", 9), padx=10, pady=4)
        bar.pack(fill="x", side="bottom")
        mid.pack(side="top", fill="both", expand=True)

    def open_settings(self):
        log("打开设置")
        gui_settings.SettingsDialog(self).show()

    def apply_settings(self, reload_ui=False):
        """设置保存后调用：重建界面但保留已加载的文件和结果"""
        global APP_NAME
        self.settings = gui_settings.load_settings()
        i18n.set_lang(self.settings.get("lang", "zh"))
        APP_NAME = i18n.t("app_name")
        self.auto_check.set(self.settings.get("auto_check", True))
        self.recursive.set(self.settings.get("recursive", False))
        self.filter_key = self.settings.get("_filter_key", "f_all")
        if reload_ui:
            for w in self.root.winfo_children():
                w.destroy()
            self.root.title(APP_NAME)
            self._build_ui()
            self.refresh()
            if not self.running and not self.rows:
                self.status.set(t("ready"))

    def _ai_label(self, name):
        """内部编号 → 界面显示名"""
        spec = ai_providers.PROVIDERS.get(name) or {}
        if i18n.get_lang() == "en":
            return spec.get("label", name)
        return spec.get("label_cn") or spec.get("label") or name

    def on_close(self):
        try:
            gui_settings.save_settings({**self.settings, "window": self.root.geometry()})
        except Exception:
            pass
        self.root.destroy()

    def _fill_providers(self):
        """下拉框显示中文名，内部仍用编号"""
        try:
            self._ai_label_to_id = {self._ai_label(k): k for k in ai_providers.PROVIDERS}
            self.cb_ai["values"] = list(self._ai_label_to_id.keys())
            # 默认选配置里那家
            try:
                import ai_review as _ar
                cur = (_ar.load_config() or {}).get("provider") or "zhipu"
            except Exception:
                cur = "zhipu"
            self.ai_provider_id = cur
            self.ai_display.set(self._ai_label(cur))
            self.cb_ai.bind("<<ComboboxSelected>>", self._on_ai_picked)
        except Exception:
            self.cb_ai["values"] = ["智谱 AI（GLM）"]
            self.ai_display.set("智谱 AI（GLM）")

    def _on_ai_picked(self, _=None):
        self.ai_provider_id = self._ai_label_to_id.get(self.ai_display.get(), "zhipu")

    # ==================== 添加文件 ====================
    def _prepare_dialog(self):
        """对话框可能弹到别的窗口后面，先把主窗口提到最前"""
        try:
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(400, lambda: self.root.attributes("-topmost", False))
            self.root.update()
        except Exception:
            pass

    def add_files(self):
        log("点击：添加照片")
        self._prepare_dialog()
        try:
            fs = filedialog.askopenfilenames(
                parent=self.root, title=t("dlg_add_title"),
                filetypes=[(t("dlg_img_filter"), "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"), (t("dlg_all_filter"), "*.*")])
        except Exception as e:
            log(f"文件对话框出错：{e}")
            messagebox.showerror(APP_NAME, f"打开文件对话框失败：{e}")
            return
        log(f"选中 {len(fs)} 个文件")
        if not fs:
            return
        gui_settings.remember_dir(os.path.dirname(fs[0]))
        self._extend([f for f in fs if self._ok(f)])
        if not self.folder:
            self.folder = os.path.dirname(fs[0])

    def add_folder(self):
        log("点击：添加文件夹")
        self._prepare_dialog()
        try:
            d = filedialog.askdirectory(parent=self.root, title=t("dlg_folder_title"),
                                        initialdir=gui_settings.last_dir() or None)
        except Exception as e:
            log(f"文件夹对话框出错：{e}")
            messagebox.showerror(APP_NAME, f"打开文件夹对话框失败：{e}")
            return
        log(f"选中文件夹 {d}")
        if not d:
            return
        self.folder = d
        gui_settings.remember_dir(d)
        found = []
        if self.recursive.get():
            for root, _, names in os.walk(d):
                for n in names:
                    p = os.path.join(root, n)
                    if self._ok(p):
                        found.append(p)
        else:
            for n in sorted(os.listdir(d)):
                p = os.path.join(d, n)
                if os.path.isfile(p) and self._ok(p):
                    found.append(p)
        if not found:
            messagebox.showinfo(APP_NAME, t("no_images"))
            return
        self._extend(found)

    def _ok(self, p):
        n = os.path.basename(p).lower()
        return n.endswith(EXTS) and not any(t in n for t in SKIP)

    def _setup_dnd(self):
        """注册拖放：文件或文件夹都能接"""
        if not HAS_DND:
            return
        try:
            self.tree.drop_target_register(DND_FILES)
            self.tree.dnd_bind("<<Drop>>", self.on_drop)
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self.on_drop)
        except Exception as e:
            log(f"拖放注册失败：{e}")

    def on_drop(self, event):
        """从资源管理器拖进来的路径（可能带空格和花括号）"""
        data = event.data or ""
        # tk 的 splitlist 会把反斜杠当转义吃掉（D:\PICTURE 变成 D:PICTURE），
        # 所以先看原串本身是不是有效路径
        if os.path.exists(data):
            raw = [data]
        else:
            try:
                raw = list(self.root.tk.splitlist(data))
            except Exception:
                raw = [data]
            if not raw:
                raw = [data]
        files = []
        for p in raw:
            if os.path.isdir(p):
                files += [os.path.join(p, n) for n in sorted(os.listdir(p))
                          if os.path.isfile(os.path.join(p, n)) and self._ok(n)]
            elif os.path.isfile(p) and self._ok(p):
                files.append(p)
        if not files:
            self.status.set("拖进来的不像是图片")
            return
        log(f"拖入 {len(files)} 张")
        if files:
            self.folder = os.path.dirname(files[0])
        self._extend(files)

    def _extend(self, files):
        have = set(self.paths)
        new = [f for f in files if f not in have]
        self.paths.extend(new)

        # 立刻在表格里占一行，让人看到"东西进来了"
        for f in new:
            if self.tree.exists(f):
                continue
            self.tree.insert("", "end", iid=f, text="", tags=("new",), values=(
                os.path.basename(f), "—", "", "", "", "", t("pending"), "", ""))
            if HAS_PIL:
                self.root.after(10, lambda p=f: self._thumb(p))

        self.status.set(t("status_added", n=len(new), total=len(self.paths)))
        if new and self.auto_check.get() and not self.running:
            self.root.after(60, self.start_check)

    def clear(self):
        self.paths.clear()
        self.rows.clear()
        self.thumbs.clear()
        self.tree.delete(*self.tree.get_children())
        self.pb["value"] = 0
        self.stat.set("")
        self.status.set(t("status_cleared"))


    def load_any(self, path):
        """命令行传进来的路径：文件或文件夹"""
        if os.path.isdir(path):
            self.folder = path
            found = []
            for n in sorted(os.listdir(path)):
                p = os.path.join(path, n)
                if os.path.isfile(p) and self._ok(p):
                    found.append(p)
            if found:
                self._extend(found)
            return len(found)
        if os.path.isfile(path) and self._ok(path):
            self._extend([path])
            if not self.folder:
                self.folder = os.path.dirname(path)
            return 1
        return 0

    # ==================== 检查 ====================
    def start_check(self):
        if self.running:
            return
        if not self.paths:
            messagebox.showinfo(APP_NAME, t("need_files"))
            return
        self.running = True
        self.rows.clear()
        self.thumbs.clear()
        self.tree.delete(*self.tree.get_children())
        self.pb["maximum"] = len(self.paths)
        self.pb["value"] = 0
        self.btn_run.state(["disabled"])
        self.status.set(t("status_start", n=len(self.paths)))
        threading.Thread(target=self._worker, args=(list(self.paths),), daemon=True).start()

    def _worker(self, paths):
        t0 = time.time()
        for i, p in enumerate(paths, 1):
            try:
                r = engine.check_one(p)
            except Exception as e:
                r = None
                self.q.put(("err", (p, str(e))))
            if r is not None:
                r["_path"] = p
                self.q.put(("row", r))
            self.q.put(("prog", (i, len(paths), time.time() - t0)))
        self.q.put(("done", None))

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "row":
                    self.rows.append(data)
                    self._insert(data)
                elif kind == "prog":
                    i, n, el = data
                    self.pb["value"] = i
                    self.stat.set(t("status_progress", i=i, n=n, s=el))
                elif kind == "err":
                    p, msg = data
                    print("检查失败:", p, msg)
                elif kind == "ai":
                    self._handle_extra("ai", data)
                elif kind == "msg":
                    self._handle_extra("msg", data)
                elif kind == "done":
                    self._finish()
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _finish(self):
        self.running = False
        self.btn_run.state(["!disabled"])
        from collections import Counter
        c = Counter(r["结论"] for r in self.rows)
        parts = [f"{k} {c[k]}" for k in VERDICT_ORDER if c.get(k)]
        self.status.set(f"初步意见：{'　'.join(parts)}　（共 {len(self.rows)} 张）")
        self.refresh()

    def _insert(self, r):
        if not self._visible(r):
            return
        tag = ("bad" if r["结论"] in engine.BAD
               else "check" if r["结论"] in engine.SUSPECT else "ok")
        judge = self._judge_of(r)
        self.tree.insert("", "end", iid=r["_path"], tags=(tag,), text="", values=(
            r["文件"], judge, r["尺寸"], f"{r['平均亮度']:.1f}",
            f"{r['过曝%']:.2f}", f"{r['清晰度']:.0f}",
            r["结论"], r["置信度"] or "", r.get("AI意见", "")))
        if HAS_PIL:
            self.root.after(10, lambda: self._thumb(r["_path"]))

    def _thumb(self, path):
        if path in self.thumbs or not HAS_PIL:
            return
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((46, 46), Image.LANCZOS)
                ph = ImageTk.PhotoImage(im)
            self.thumbs[path] = ph
            if self.tree.exists(path):
                self.tree.item(path, image=ph)
        except Exception:
            pass

    # ==================== 过滤 / 刷新 ====================
    def _on_filter_change(self, _=None):
        self.filter_key = self._label_to_key.get(self.filter.get(), "f_all")
        self.refresh()

    def _visible(self, r):
        f = self.filter_key
        v = r["结论"]
        if f == "f_all":
            return True
        if f == "f_bad":
            return v in engine.BAD or v in engine.SUSPECT
        if f == "f_scrap":
            return v in engine.BAD
        if f == "f_review":
            return v in engine.SUSPECT
        return v == "正常"

    def _judge_of(self, r):
        """三态判定：缺陷 / 取舍 / 存疑 / 正常（有事实表才算得准）"""
        f = r.get("_facts")
        if HAS_TEACHER and f is not None:
            try:
                th = getattr(self, "_th_cache", None)
                if th is None:
                    th = self._th_cache = pt_thresholds.load()
                ds = PTDiagnoser(th).run(f)
                if any(d.state == DEFECT for d in ds):
                    return "疑似"
                if any(d.state == TRADEOFF for d in ds):
                    return "取舍"
                if ds:
                    return "待确认"
                return "未见异常"
            except Exception:
                pass
        # 兜底：按筛片结论映射
        if r["结论"] in engine.BAD:
            return "疑似"
        if r["结论"] in engine.SUSPECT:
            return "待确认"
        return "未见异常"

    def _on_scene(self, _=None):
        self.scene = self.var_scene.get()
        try:
            cfg = gui_settings.load_settings()
            cfg["scene"] = self.scene
            gui_settings.save_settings(cfg)
        except Exception:
            pass
        cache = getattr(self, "_rep_cache", None)
        if cache:
            cache.clear()
        self.on_pick()

    def _scene_for(self, facts):
        """自动：暗且亮点极少 → 夜景，否则不限场景"""
        if self.scene and self.scene != "自动":
            return self.scene
        try:
            if facts.mean_luma < 45 and getattr(facts, "bright_ratio", 1) < 0.05:
                return "夜景"
        except Exception:
            pass
        return ""

    def _on_profile(self, _=None):
        self.profile = self._prof_map.get(self.var_prof.get(), "b")
        try:
            cfg = gui_settings.load_settings()
            cfg["profile"] = self.profile
            gui_settings.save_settings(cfg)
        except Exception:
            pass
        cache = getattr(self, "_rep_cache", None)
        if cache:
            cache.clear()
        self.on_pick()

    # ---------- 诊断报告 ----------
    def on_pick(self, _=None):
        if not HAS_TEACHER:
            return
        sel = self.tree.selection()
        if not sel:
            return
        path = sel[0]
        cache = getattr(self, "_rep_cache", None)
        if cache is None:
            cache = self._rep_cache = {}
        if (path, self.profile, self.scene) in cache:
            mdview.render(self.report, cache[(path, self.profile, self.scene)])
            return
        try:
            facts = None
            for row in self.rows:
                if row.get("_path") == path:
                    facts = row.get("_facts")
                    break
            if facts is None:
                facts = pt_measure(path)
            if facts is None:
                mdview.render(self.report, "这张图读不出来。\n")
                return
            th = pt_thresholds.load()
            ds = PTDiagnoser(th).run(facts)
            text = pt_render(facts, ds, th, self.profile, self._scene_for(facts))
        except Exception as e:
            text = f"生成报告失败：{e}\n"
        cache[(path, self.profile, self.scene)] = text
        mdview.render(self.report, text)

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for r in self.rows:
            self._insert(r)
        self.stat.set(f"{len(self.rows)} 张")

    def open_selected(self, _=None):
        sel = self.tree.selection()
        if not sel:
            return
        try:
            os.startfile(sel[0])
        except Exception as e:
            messagebox.showwarning(APP_NAME, t("open_failed", e=e))

    # ==================== 导出 ====================
    def export_csv(self):
        if not self.rows:
            messagebox.showinfo(APP_NAME, t("no_result"))
            return
        base = self.folder or os.path.dirname(self.paths[0])
        out = os.path.join(base, "检查报告.csv")
        fields = ["文件", "尺寸", "MB", "拍摄时间", "相机", "镜头", "方向", "光圈", "快门",
                  "ISO", "焦距", "曝光补偿", "平均亮度", "对比度", "过曝%", "欠曝%",
                  "清晰度", "噪点", "色温倾向", "白底", "题材", "放大嫌疑", "BRISQUE",
                  "置信度", "批内", "AI意见", "结论"]
        try:
            with open(out, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                w.writeheader()
                w.writerows(self.rows)
            self.status.set(t("status_exported", path=out))
            if messagebox.askyesno(APP_NAME, f"已导出到\n{out}\n\n打开所在文件夹？"):
                os.startfile(base)
        except PermissionError:
            messagebox.showwarning(APP_NAME, t("export_busy"))
        except Exception as e:
            messagebox.showerror(APP_NAME, f"导出失败：{e}")

    # ==================== 分类 ====================
    def organize(self, move=False):
        if not self.rows:
            messagebox.showinfo(APP_NAME, t("no_result"))
            return
        base = self.folder or os.path.dirname(self.paths[0])
        act = "移动" if move else "复制"
        n = sum(1 for r in self.rows if r["结论"] in engine.BAD or r["结论"] in engine.SUSPECT)
        if n == 0:
            messagebox.showinfo(APP_NAME, t("nothing_to_org"))
            return
        if not messagebox.askyesno(APP_NAME, f"将把 {n} 张有问题的照片{act}到\n{base}\\_废片、_待复核\n\n继续？"):
            return
        made = {}
        for r in self.rows:
            v = r["结论"]
            sub = "_废片" if v in engine.BAD else ("_待复核" if v in engine.SUSPECT else None)
            if not sub:
                continue
            try:
                engine.place(r["_path"], os.path.join(base, sub), move=move)
                made[sub] = made.get(sub, 0) + 1
            except Exception as e:
                print("分类失败:", r["文件"], e)
        txt = "，".join(f"{k} {v} 张" for k, v in made.items()) or "无"
        self.status.set(f"已{act}：{txt}")

    # ==================== AI ====================
    def ai_review(self):
        if getattr(self, "_ai_running", False):
            self.status.set("AI 复查正在进行，别重复点（会重复花钱）")
            return
        if not self.rows:
            messagebox.showinfo(APP_NAME, t("no_result"))
            return
        targets = [r for r in self.rows
                   if r["结论"] in ("糊了", "过曝", "太暗", "夜景(待看)", "低细节")
                   or r["置信度"] == "低" or r["批内"]]
        if not targets:
            messagebox.showinfo(APP_NAME, t("nothing_to_ai"))
            return
        targets = targets[:20]
        prov = self.ai_provider_id

        # 没填 key 就直接说清楚，别让人以为是空壳
        try:
            import ai_review
            cfg = ai_review.load_config()
            pc = cfg.get("providers", {}).get(prov, {})
            if prov != "ollama" and not pc.get("api_key"):
                log(f"AI 复查中止：{prov} 没有 api_key")
                messagebox.showwarning(
                    APP_NAME,
                    f"平台「{prov}」还没有填 API Key。\n\n"
                    f"在命令行运行：\n    python ai_review.py --setup\n\n"
                    f"选平台、粘 key，再回到这里点 AI 复查。")
                return
        except Exception as e:
            log(f"AI 配置检查失败：{e}")
        if not messagebox.askyesno(
                APP_NAME,
                f"将用 {prov} 复查 {len(targets)} 张（上限 20）。\n\n"
                f"会产生少量费用（智谱约几分钱一张）。继续？"):
            return
        self.status.set(t("status_ai_running", prov=self._ai_label(prov), n=len(targets)))
        self._ai_running = True
        threading.Thread(target=self._ai_worker, args=(targets, prov), daemon=True).start()

    def _ai_worker(self, targets, prov):
        import contextlib
        buf = io.StringIO()
        log(f"AI 复查开始：{prov}，{len(targets)} 张")
        try:
            import ai_review
            cfg = ai_review.load_config()
        except Exception as e:
            log(f"AI 模块加载失败：{e}")
            self.q.put(("msg", f"AI 模块加载失败：{e}"))
            return
        ok = 0
        for i, r in enumerate(targets, 1):
            try:
                # 让 ai_review 的 stderr 也进日志，否则看不见失败原因
                with contextlib.redirect_stderr(buf):
                    txt = ai_review.review_image(r["_path"], cfg, prov)
            except Exception as e:
                txt = ""
                log(f"AI 调用异常：{e}")
            if txt:
                ok += 1
                r["AI意见"] = txt
                self.q.put(("ai", (r["_path"], txt, i, len(targets))))
                log(f"AI [{i}/{len(targets)}] {r['文件']} → {txt}")
            else:
                log(f"AI [{i}/{len(targets)}] {r['文件']} → 无结果")
        extra = buf.getvalue().strip()
        if extra:
            log("AI 内部输出：\n" + extra[:1500])
        log(f"AI 复查结束：成功 {ok}/{len(targets)}")
        self._ai_running = False
        self.q.put(("msg", f"AI 复查完成：成功 {ok}/{len(targets)} 张"))
        return

    def _ai_worker_old(self, targets, prov):
        try:
            import ai_review
            cfg = ai_review.load_config()
        except Exception as e:
            self.q.put(("msg", f"AI 模块加载失败：{e}"))
            return
        for i, r in enumerate(targets, 1):
            txt = ai_review.review_image(r["_path"], cfg, prov)
            if txt:
                r["AI意见"] = txt
                self.q.put(("ai", (r["_path"], txt, i, len(targets))))
        self.q.put(("msg", f"AI 复查完成，{len(targets)} 张"))

    # ==================== 联系表 ====================
    def contact_sheet(self):
        if not self.rows:
            messagebox.showinfo(APP_NAME, t("no_result"))
            return
        if not HAS_PIL:
            messagebox.showwarning(APP_NAME, t("pillow_needed"))
            return
        base = self.folder or os.path.dirname(self.paths[0])
        out = os.path.join(base, "联系表.jpg")
        try:
            self._make_sheet(out)
            self.status.set(t("status_sheet", path=out))
            os.startfile(out)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"生成失败：{e}")

    def _make_sheet(self, out, cols=8, cell=200, pad=8, label_h=26):
        rows = self.rows
        n = len(rows)
        ncol = min(cols, max(1, n))
        nrow = (n + ncol - 1) // ncol
        W = ncol * (cell + pad) + pad
        H = nrow * (cell + pad + label_h) + pad
        sheet = Image.new("RGB", (W, H), (250, 250, 252))
        d = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 13)
        except Exception:
            font = ImageFont.load_default()
        for i, r in enumerate(rows):
            cx = pad + (i % ncol) * (cell + pad)
            cy = pad + (i // ncol) * (cell + pad + label_h)
            try:
                with Image.open(r["_path"]) as im:
                    im = im.convert("RGB")
                    im.thumbnail((cell, cell), Image.LANCZOS)
                    ox = cx + (cell - im.width) // 2
                    oy = cy + (cell - im.height) // 2
                    sheet.paste(im, (ox, oy))
            except Exception:
                d.rectangle([cx, cy, cx + cell, cy + cell], outline=(200, 200, 200))
            v = r["结论"]
            col = (200, 50, 40) if v in engine.BAD else (
                  (200, 130, 20) if v in engine.SUSPECT else (60, 120, 70))
            d.rectangle([cx, cy, cx + cell, cy + cell], outline=col, width=2)
            name = r["文件"]
            short = name if len(name) <= 22 else name[:19] + "…"
            d.text((cx + 2, cy + cell + 4), short, fill=(40, 40, 40), font=font)
            d.text((cx + cell - 58, cy + cell + 4), v, fill=col, font=font)
        sheet.save(out, quality=88)

    # ==================== 队列里的其它消息 ====================
    def _handle_extra(self, kind, data):
        if kind == "ai":
            path, txt, i, n = data
            if self.tree.exists(path):
                vals = list(self.tree.item(path, "values"))
                vals[-1] = txt
                self.tree.item(path, values=vals)
            self.status.set(f"AI 复查 {i}/{n}：{txt}")
        elif kind == "msg":
            self.status.set(str(data))


def self_test(path):
    """打包后验证：没有控制台，结果写到临时文件"""
    import tempfile
    out = os.path.join(tempfile.gettempdir(), "photo_audit_selftest.txt")
    L = []
    try:
        L.append("frozen=%s" % app_paths.is_frozen())
        L.append("app_dir=%s" % app_paths.app_dir())
        L.append("res_dir=%s" % app_paths.res_dir())
        L.append("内核可用=%s" % HAS_TEACHER)
        L.append("HAS_DND=%s" % HAS_DND)
        L.append("PT目录存在=%s" % os.path.isdir(_PT_DIR))
        r = engine.check_one(path)
        if r is None:
            L.append("测量失败")
        else:
            L.append("清晰度=%s 亮度=%s 过曝%%=%s 结论=%s"
                     % (r["清晰度"], r["平均亮度"], r["过曝%"], r["结论"]))
            f = r.get("_facts")
            L.append("事实表=%s" % ("有" if f is not None else "无"))
            if f is not None:
                th = pt_thresholds.load()
                ds = PTDiagnoser(th).run(f)
                L.append("诊断=" + ",".join("%s/%s" % (d.issue, d.state) for d in ds))
                L.append("报告长度=%d" % len(pt_render(f, ds, th)))
        import ai_review
        L.append("配置文件=%s" % ai_review.CONFIG_PATH)
        L.append("OK")
    except Exception:
        import traceback
        L.append("EXC:\n" + traceback.format_exc())
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    return 0


def main():
    if "--self-test" in sys.argv:
        i = sys.argv.index("--self-test")
        p = sys.argv[i + 1] if len(sys.argv) > i + 1 else ""
        return self_test(p)

    log("=== 程序启动 ===")
    # 高分屏：告诉系统按真实像素画，否则窗口会被放大到超出屏幕
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    app = App(root)

    # 带参数启动：python photo_audit_gui.py "D:\\照片" [--auto]
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args and os.path.exists(args[0]):
        n = app.load_any(args[0])
        if n:
            app.status.set(f"已加载 {n} 张，点『开始检查』")
            if "--auto" in sys.argv:
                root.after(300, app.start_check)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log("崩溃：\n" + traceback.format_exc())
        try:
            import tkinter.messagebox as mb
            mb.showerror("筛片助手", "启动失败，详情见 D:\\projects\\gui_error.log")
        except Exception:
            pass
        raise
