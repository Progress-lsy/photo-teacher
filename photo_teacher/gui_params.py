# -*- coding: utf-8 -*-
"""参数包：一键分享 / 一键导入（图形窗口）

两个按钮，各干一件事：
  一键分享  选照片（或文件夹）→ 生成 .json 参数包 → 脱敏 + 校验
  一键导入  选 .json 参数包 → 校验 → 合并进本地库（去重）

不联网，不上传。分享包由用户自己发出去（GitHub Discussions 等）。
"""
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import params as P
from core import memory as M

BASE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(BASE, "knowledge", "params_library.json")
EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".dng", ".cr2", ".nef", ".arw")


class App:
    def __init__(self, root):
        self.root = root
        root.title("参数包 · 分享与导入")
        self.mem = M.load()
        geo = self.mem.get("window") or "660x520+200+120"
        try:
            root.geometry(geo)
        except Exception:
            root.geometry("660x520+200+120")
        root.minsize(620, 480)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        pad = {"padx": 14, "pady": 6}

        ttk.Label(root, text="照片参数包", font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w", **pad)
        ttk.Label(root, foreground="#555", wraplength=610, justify="left",
                  text="只打包参数（机身、镜头、光圈、快门、ISO、焦距），不打包照片。\n"
                       "导出时自动脱敏：去掉 GPS、机身序列号、精确时间、原文件名。").pack(anchor="w", padx=14)

        # ---- 分享 ----
        box1 = ttk.LabelFrame(root, text=" 一键分享 ", padding=10)
        box1.pack(fill="x", padx=14, pady=(12, 6))
        row = ttk.Frame(box1)
        row.pack(fill="x")
        ttk.Button(row, text="选照片…", command=self.pick_files).pack(side="left")
        ttk.Button(row, text="选文件夹…", command=self.pick_folder).pack(side="left", padx=(8, 0))
        self.lbl_pick = ttk.Label(row, text="未选择", foreground="#666")
        self.lbl_pick.pack(side="left", padx=(10, 0))

        row1b = ttk.Frame(box1)
        row1b.pack(fill="x", pady=(6, 0))
        ttk.Label(row1b, text="最近：").pack(side="left")
        self.var_recent = tk.StringVar()
        self.cb_recent = ttk.Combobox(row1b, textvariable=self.var_recent, width=46,
                                      state="readonly")
        self.cb_recent.pack(side="left", padx=(2, 0))
        self.cb_recent.bind("<<ComboboxSelected>>", self._on_recent)
        self._refresh_recent()

        row2 = ttk.Frame(box1)
        row2.pack(fill="x", pady=(8, 0))
        ttk.Label(row2, text="场景：").pack(side="left")
        default_scene = self.mem.get("last_scene") or "人像"
        if default_scene not in P.SCENES:
            default_scene = "人像"
        self.var_scene = tk.StringVar(value=default_scene)
        ttk.Combobox(row2, textvariable=self.var_scene, width=10, state="readonly",
                     values=P.SCENES).pack(side="left")
        ttk.Button(row2, text="生成参数包…", command=self.do_export).pack(side="right")

        # ---- 导入 ----
        box2 = ttk.LabelFrame(root, text=" 一键导入 ", padding=10)
        box2.pack(fill="x", padx=14, pady=(6, 6))
        ttk.Button(box2, text="选择参数包 .json 并导入", command=self.do_import).pack(anchor="w")
        ttk.Label(box2, text=f"本地参数库：{LIB}", foreground="#666",
                  wraplength=590, justify="left").pack(anchor="w", pady=(6, 0))

        # ---- 日志 ----
        box3 = ttk.LabelFrame(root, text=" 结果 ", padding=8)
        box3.pack(fill="both", expand=True, padx=14, pady=(6, 12))
        self.txt = tk.Text(box3, height=10, wrap="word", font=("Microsoft YaHei UI", 9))
        sb = ttk.Scrollbar(box3, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)

        self.paths = []
        self.log("就绪。先选照片，再生成参数包。")

    # ---------- 工具 ----------
    def log(self, msg):
        self.txt.insert("end", msg + "\n")
        self.txt.see("end")

    def _collect(self, folder, recursive=True):
        out = []
        if recursive:
            for dirpath, _, files in os.walk(folder):
                for n in files:
                    if n.lower().endswith(EXTS):
                        out.append(os.path.join(dirpath, n))
        else:
            for n in os.listdir(folder):
                p = os.path.join(folder, n)
                if os.path.isfile(p) and n.lower().endswith(EXTS):
                    out.append(p)
        return sorted(out)

    def _refresh_recent(self):
        dirs = M.recent_dirs()
        self._recent_map = {os.path.basename(d) or d: d for d in dirs}
        self.cb_recent["values"] = list(self._recent_map.keys())
        if dirs and not self.var_recent.get():
            self.var_recent.set(list(self._recent_map.keys())[0])

    def _on_recent(self, _=None):
        d = self._recent_map.get(self.var_recent.get())
        if not d:
            return
        self.paths = self._collect(d)
        self.lbl_pick.configure(text=f"{d}（{len(self.paths)} 张）")
        self.log(f"已载入最近文件夹：{d}　{len(self.paths)} 张")

    # ---------- 选图 ----------
    def pick_files(self):
        init = M.last_dir_or()
        fs = filedialog.askopenfilenames(title="选择照片", initialdir=init or None,
                                         filetypes=[("照片", "*.jpg *.jpeg *.png *.tif *.tiff"), ("全部", "*.*")])
        if fs:
            self.paths = list(fs)
            self.lbl_pick.configure(text=f"已选 {len(self.paths)} 张")
            M.remember(last_dir=os.path.dirname(fs[0]))

    def pick_folder(self):
        d = filedialog.askdirectory(title="选择文件夹", initialdir=M.last_dir_or() or None)
        if not d:
            return
        self.paths = self._collect(d)
        self.lbl_pick.configure(text=f"{d}（{len(self.paths)} 张）")
        M.remember(last_dir=d)

    # ---------- 导出 ----------
    def do_export(self):
        if not self.paths:
            messagebox.showinfo("参数包", "先选照片或文件夹")
            return
        out = filedialog.asksaveasfilename(
            title="保存参数包", defaultextension=".json",
            initialdir=self.mem.get("last_pack_dir") or M.last_dir_or() or None,
            initialfile="my_photo_params.json",
            filetypes=[("参数包", "*.json")])
        if not out:
            return
        try:
            res = P.export_pack(self.paths, out, self.var_scene.get())
        except Exception as e:
            messagebox.showerror("参数包", f"生成失败：{e}")
            return

        pack = res["pack"]
        M.remember(last_scene=self.var_scene.get(),
                   last_pack_dir=os.path.dirname(out))
        self.log("")
        self.log(f"已生成：{out}")
        self.log(f"  收入 {pack['count']} 条参数")
        self.log(f"  已脱敏：{pack['privacy']}")
        if res["skipped"]:
            self.log(f"  跳过 {len(res['skipped'])} 张（缺关键参数，通常是截图或微信传图）：")
            for s in res["skipped"][:5]:
                self.log(f"    · {s['file']}　缺 {', '.join(s['missing'])}")
        if pack["count"] == 0:
            self.log("  提示：这些照片没有 EXIF。手机原图（未经微信转发）才有参数。")
        else:
            self.log("  下一步：把这个 json 发到 GitHub Discussions 或直接发给别人。")

    # ---------- 导入 ----------
    def do_import(self):
        f = filedialog.askopenfilename(title="选择参数包", filetypes=[("参数包", "*.json")])
        if not f:
            return
        try:
            res = P.import_pack(f, LIB)
        except Exception as e:
            messagebox.showerror("参数包", f"导入失败：{e}")
            return

        self.log("")
        if not res.get("ok"):
            self.log(f"导入失败：{res.get('error')}")
            return
        self.log(f"导入 {os.path.basename(f)}")
        self.log(f"  共 {res['total']} 条 → 新增 {res['added']}，重复 {res['duplicate']}，"
                 f"不合格 {res['rejected']}")
        for b in res.get("rejected_detail", [])[:5]:
            self.log(f"    ✗ {b['reason']}")
        self.log(f"  本地库现有 {res['library_size']} 条")

        # 顺手show一下最常见的组合
        lib = P.load_library(LIB)
        combos = P.common_combos(lib, top=3)
        if combos:
            self.log("  库里最常见的组合：")
            for c in combos:
                self.log(f"    f/{c['fnumber']}　{c['shutter']}s　ISO {c['iso']}"
                         f"　({c['count']} 条，{c['ratio']*100:.0f}%)")


    def on_close(self):
        try:
            M.remember(window=self.root.geometry())
        except Exception:
            pass
        self.root.destroy()


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
