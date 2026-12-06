# -*- coding: utf-8 -*-
"""标注工具：给 benchmark 造标签

用法：
    python gui_label.py [图片目录]

按键：
    1 糊了   2 过曝   3 太暗   4 正常
    5 放大/插值   6 夜景(待看)   0 跳过
    ← →  上一张 / 下一张      空格 打开原图
    Ctrl+S 保存（也会自动存）

输出：
    目录同级的 labels.csv：file,label,note
    已标过的会跳过，可以中断后继续
"""
import csv
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except Exception:
    HAS_PIL = False

# iPhone 的 HEIC：不注册这个，PIL 会报 "cannot identify image file"
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HAS_HEIF = True
except Exception:
    HAS_HEIF = False

EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".heic", ".heif")
LABELS = {
    "1": "糊了", "2": "过曝", "3": "太暗", "4": "正常",
    "5": "放大", "6": "夜景(待看)",
}
ORDER = ["糊了", "过曝", "太暗", "正常", "放大", "夜景(待看)"]


class Labeler:
    def __init__(self, root, folder):
        self.root = root
        self.folder = folder
        self.csv_path = os.path.join(folder, "labels.csv")
        self.files = [os.path.join(folder, n) for n in sorted(os.listdir(folder))
                      if n.lower().endswith(EXTS) and not n.startswith("labels")]
        self.done = self._load_done()
        self.i = self._first_unlabeled()
        self.ph = None

        root.title("标注工具 · benchmark")
        root.geometry("1080x820+80+40")

        top = ttk.Frame(root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        self.lbl = ttk.Label(top, text="", font=("Microsoft YaHei UI", 11, "bold"))
        self.lbl.pack(side="left")
        ttk.Button(top, text="换目录…", command=self.pick_folder).pack(side="right")
        ttk.Button(top, text="打开原图", command=self.open_cur).pack(side="right", padx=(0, 8))

        self.canvas = tk.Label(root, background="#20232a")
        self.canvas.pack(fill="both", expand=True, padx=12, pady=6)

        btns = ttk.Frame(root, padding=(12, 4, 12, 6))
        btns.pack(fill="x")
        for k, name in LABELS.items():
            ttk.Button(btns, text=f"{k}  {name}", command=lambda n=name: self.mark(n)).pack(
                side="left", padx=(0, 6))
        ttk.Button(btns, text="0  跳过", command=self.skip).pack(side="left", padx=(10, 0))

        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, padding=(12, 0, 12, 10),
                  foreground="#555").pack(anchor="w")

        for k in list(LABELS.keys()) + ["0"]:
            root.bind(k, lambda e, n=k: self._key(n))
        root.bind("<Left>", lambda e: self.step(-1))
        root.bind("<Right>", lambda e: self.step(1))
        root.bind("<space>", lambda e: self.open_cur())
        root.bind("<Control-s>", lambda e: self.save())

        self.show()

    # ---------- 数据 ----------
    def _load_done(self):
        done = {}
        if os.path.exists(self.csv_path):
            try:
                with open(self.csv_path, "r", encoding="utf-8-sig") as f:
                    for row in csv.DictReader(f):
                        done[row["file"]] = row.get("label", "")
            except Exception:
                pass
        return done

    def _first_unlabeled(self):
        for i, p in enumerate(self.files):
            if os.path.basename(p) not in self.done:
                return i
        return 0

    def save(self):
        try:
            with open(self.csv_path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["file", "label", "note"])
                for p in self.files:
                    n = os.path.basename(p)
                    if n in self.done:
                        w.writerow([n, self.done[n], ""])
            self.flash(f"已保存 {len(self.done)} 条 → labels.csv")
        except Exception as e:
            messagebox.showerror("标注", f"保存失败：{e}")

    # ---------- 界面 ----------
    def show(self):
        if not self.files:
            self.lbl.configure(text="这个目录里没有图片")
            return
        p = self.files[self.i]
        n = os.path.basename(p)
        mark = self.done.get(n, "未标")
        self.lbl.configure(text=f"{self.i+1}/{len(self.files)}　{n}　[{mark}]")
        if HAS_PIL:
            try:
                with Image.open(p) as im:
                    im = im.convert("RGB")
                    w, h = im.size
                    scale = min(1.0, 900 / max(w, h))
                    if scale < 1:
                        im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
                    self.ph = ImageTk.PhotoImage(im)
                    self.canvas.configure(image=self.ph, text="")
            except Exception as e:
                self.canvas.configure(image="", text=f"读不了：{e}", foreground="white")
        self.status.set(f"已标 {len(self.done)}/{len(self.files)}　"
                        f"　操作：1 糊 2 过曝 3 太暗 4 正常 5 放大 6 夜景 0 跳过　←→ 翻页")

    def flash(self, msg):
        self.status.set(msg)

    def mark(self, name):
        if not self.files:
            return
        n = os.path.basename(self.files[self.i])
        self.done[n] = name
        self.save()
        self.step(1)

    def skip(self):
        self.step(1)

    def step(self, d):
        if not self.files:
            return
        self.i = max(0, min(len(self.files) - 1, self.i + d))
        self.show()

    def _key(self, k):
        if k == "0":
            self.skip()
        else:
            self.mark(LABELS[k])

    def open_cur(self):
        if self.files:
            try:
                os.startfile(self.files[self.i])
            except Exception:
                pass

    def pick_folder(self):
        d = filedialog.askdirectory()
        if d:
            self.folder = d
            self.csv_path = os.path.join(d, "labels.csv")
            self.files = [os.path.join(d, n) for n in sorted(os.listdir(d))
                          if n.lower().endswith(EXTS) and not n.startswith("labels")]
            self.done = self._load_done()
            self.i = self._first_unlabeled()
            self.show()


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    folder = sys.argv[1] if len(sys.argv) > 1 else ""
    if not folder or not os.path.isdir(folder):
        root = tk.Tk()
        root.withdraw()
        folder = filedialog.askdirectory(title="选择要标注的图片目录")
        root.destroy()
        if not folder:
            return
    root = tk.Tk()
    Labeler(root, folder)
    root.mainloop()


if __name__ == "__main__":
    main()
