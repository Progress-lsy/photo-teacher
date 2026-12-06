# -*- coding: utf-8 -*-
"""设置窗口：语言、行为、AI 平台与 Key、输出、关于

单独一个模块，主界面只管调 SettingsDialog(app).show()。
"""
import json
import os
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import i18n
import ai_providers
import ai_review

import app_paths

BASE = app_paths.app_dir()          # 用户数据目录（可写）
RES = app_paths.res_dir()           # 只读资源目录
SETTINGS_PATH = os.path.join(BASE, "settings.json")
VERSION = "1.0"

DEFAULTS = {
    "lang": "zh",
    "auto_check": True,
    "recursive": False,
    "default_filter": "全部",
    "out_dir": "",
    "sheet_cols": 8,
    "last_dir": "",
    "recent_dirs": [],
    "window": "",
}


def load_settings():
    cfg = dict(DEFAULTS)
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    # 用 "全部" 这种中文值做默认，切到英文时映射成内部键
    cfg["_filter_key"] = {"全部": "f_all", "只看问题": "f_bad", "废片": "f_scrap",
                          "待复核": "f_review", "正常": "f_ok"}.get(
        cfg.get("default_filter", "全部"), "f_all")
    return cfg


def remember_dir(d: str):
    """记住最近用的文件夹"""
    try:
        cfg = load_settings()
        cfg["last_dir"] = d
        rec = [x for x in cfg.get("recent_dirs", []) if x != d]
        rec.insert(0, d)
        cfg["recent_dirs"] = rec[:8]
        save_settings(cfg)
    except Exception:
        pass


def last_dir() -> str:
    """上次的文件夹，不存在就返回空"""
    try:
        d = load_settings().get("last_dir") or ""
        return d if os.path.isdir(d) else ""
    except Exception:
        return ""


def save_settings(cfg):
    data = {k: v for k, v in cfg.items() if not k.startswith("_")}
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class SettingsDialog:
    def __init__(self, app):
        self.app = app
        self.cfg = load_settings()
        self.ai = ai_review.load_config()
        self.cur_provider = self.ai.get("provider") or "zhipu"
        self._test_thread = None
        self._tq = queue.Queue()

        self.win = tk.Toplevel(app.root)
        self.win.title(i18n.t("set_title"))
        self.win.transient(app.root)
        self.win.resizable(False, False)
        try:
            self.win.iconbitmap(os.path.join(RES, "assets", "app.ico"))
        except Exception:
            pass

        nb = ttk.Notebook(self.win)
        nb.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        self.tab_general = ttk.Frame(nb, padding=14)
        self.tab_ai = ttk.Frame(nb, padding=14)
        self.tab_out = ttk.Frame(nb, padding=14)
        self.tab_about = ttk.Frame(nb, padding=14)
        nb.add(self.tab_general, text=i18n.t("tab_general"))
        nb.add(self.tab_ai, text=i18n.t("tab_ai"))
        nb.add(self.tab_out, text=i18n.t("tab_output"))
        nb.add(self.tab_about, text=i18n.t("tab_about"))

        self._build_general()
        self._build_ai()
        self._build_output()
        self._build_about()

        bar = ttk.Frame(self.win, padding=(10, 0, 10, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text=i18n.t("save"), command=self.on_save).pack(side="right")
        ttk.Button(bar, text=i18n.t("cancel"), command=self.win.destroy).pack(side="right", padx=(0, 8))

        self._center()

    # ---------- 位置 ----------
    def _center(self):
        self.win.update_idletasks()
        w, h = self.win.winfo_width(), self.win.winfo_height()
        x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - w) // 2
        y = self.app.root.winfo_rooty() + 60
        self.win.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ---------- 通用 ----------
    def _build_general(self):
        f = self.tab_general
        ttk.Label(f, text=i18n.t("lang"), font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, sticky="w")
        # 语言：显示本地名，内部存代码
        self._lang_pairs = i18n.available()                  # [(code, 本地名)]
        self._lang_name2code = {name: code for code, name in self._lang_pairs}
        cur_code = self.cfg.get("lang", "zh")
        cur_name = dict(self._lang_pairs).get(cur_code, self._lang_pairs[0][1])
        self.var_lang = tk.StringVar(value=cur_name)
        cb = ttk.Combobox(f, textvariable=self.var_lang, width=22, state="readonly",
                          values=[name for _, name in self._lang_pairs])
        cb.grid(row=1, column=0, sticky="w", pady=(2, 2))
        ttk.Label(f, text=i18n.t("lang_hint"), foreground="#666").grid(
            row=2, column=0, sticky="w", pady=(0, 14))

        ttk.Label(f, text=i18n.t("behavior"), font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=3, column=0, sticky="w")
        self.var_auto = tk.BooleanVar(value=self.cfg.get("auto_check", True))
        ttk.Checkbutton(f, text=i18n.t("auto_check"), variable=self.var_auto).grid(
            row=4, column=0, sticky="w", pady=2)
        self.var_rec = tk.BooleanVar(value=self.cfg.get("recursive", False))
        ttk.Checkbutton(f, text=i18n.t("recursive"), variable=self.var_rec).grid(
            row=5, column=0, sticky="w", pady=2)

        ttk.Label(f, text=i18n.t("default_filter")).grid(row=6, column=0, sticky="w", pady=(10, 0))
        filters = [i18n.t(k) for k in ("f_all", "f_bad", "f_scrap", "f_review", "f_ok")]
        self.var_filter = tk.StringVar(value=i18n.t(self.cfg.get("_filter_key", "f_all")))
        ttk.Combobox(f, textvariable=self.var_filter, width=18, state="readonly",
                     values=filters).grid(row=7, column=0, sticky="w")

    # ---------- AI ----------
    def _build_ai(self):
        f = self.tab_ai
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky="ns")
        ttk.Label(left, text=i18n.t("ai_provider"), font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")

        self.prov_list = tk.Listbox(left, height=13, width=26, exportselection=False,
                                    font=("Microsoft YaHei UI", 9))
        self.prov_list.pack(fill="y", expand=True, pady=(2, 0))
        self._prov_names = []
        region_title = {"cn": "— 国内 —", "global": "— 国际 —", "local": "— 本地 —"}
        # 按 国内 → 国际 → 本地 分组，同组内保持清单顺序
        for region in ("cn", "global", "local"):
            group = [(k, v) for k, v in ai_providers.PROVIDERS.items()
                     if v["region"] == region]
            if not group:
                continue
            self.prov_list.insert("end", region_title.get(region, ""))
            self._prov_names.append(None)
            for name, spec in group:
                shown = spec.get("label_cn") or spec["label"]
                if i18n.get_lang() == "en":
                    shown = spec["label"]
                self.prov_list.insert("end", f"  {shown}")
                self._prov_names.append(name)
        self.prov_list.bind("<<ListboxSelect>>", self._on_pick_provider)
        self.lbl_desc = ttk.Label(left, text="", wraplength=250, justify="left",
                                  foreground="#2c4a5a", font=("Microsoft YaHei UI", 9))
        self.lbl_desc.pack(anchor="w", pady=(6, 0))

        right = ttk.Frame(f)
        right.grid(row=0, column=1, sticky="nsew", padx=(16, 0))
        f.columnconfigure(1, weight=1)

        ttk.Label(right, text=i18n.t("ai_model"), font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.var_model = tk.StringVar()
        ttk.Entry(right, textvariable=self.var_model, width=34).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(2, 1))
        ttk.Label(right, text="一般不用改；提示“模型名不对”时再照官网改",
                  foreground="#888", font=("Microsoft YaHei UI", 8)).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(0, 12))

        ttk.Label(right, text=i18n.t("ai_key"), font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=3, column=0, columnspan=3, sticky="w")
        self.var_key = tk.StringVar()
        self.ent_key = ttk.Entry(right, textvariable=self.var_key, width=34, show="•")
        self.ent_key.grid(row=4, column=0, sticky="w", pady=(2, 2))
        self.var_show = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text=i18n.t("show_key"), variable=self.var_show,
                        command=self._toggle_key).grid(row=4, column=1, sticky="w", padx=(6, 0))

        self.lbl_key_state = ttk.Label(right, text="", foreground="#666")
        self.lbl_key_state.grid(row=5, column=0, columnspan=3, sticky="w")

        links = ttk.Frame(right)
        links.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(links, text=i18n.t("keys_page"),
                   command=lambda: self._open_url("keys_url")).pack(side="left")
        ttk.Button(links, text=i18n.t("billing_page"),
                   command=lambda: self._open_url("billing_url")).pack(side="left", padx=(8, 0))
        ttk.Button(links, text="查可用模型", command=self._list_models).pack(side="left", padx=(8, 0))

        # 一键自检单独一行
        self.btn_selftest = ttk.Button(right, text="一键自检（全部平台）", command=self._selftest)
        self.btn_selftest.grid(row=9, column=0, sticky="w", pady=(10, 0))

        self.btn_test = ttk.Button(right, text=i18n.t("test_conn"), command=self._test_conn)
        self.btn_test.grid(row=7, column=0, sticky="w", pady=(12, 0))

        self.lbl_test = ttk.Label(right, text="", wraplength=380, justify="left")
        self.lbl_test.grid(row=8, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # 选中当前平台
        try:
            idx = self._prov_names.index(self.cur_provider)
        except ValueError:
            idx = 1
        self.prov_list.selection_clear(0, "end")
        self.prov_list.selection_set(idx)
        self.prov_list.see(idx)
        self._on_pick_provider(None)

    def _toggle_key(self):
        self.ent_key.configure(show="" if self.var_show.get() else "•")

    def _open_url(self, field):
        spec = ai_providers.get(self.cur_provider) or {}
        url = spec.get(field) or spec.get("site")
        if url:
            webbrowser.open(url)

    def _on_pick_provider(self, _):
        sel = self.prov_list.curselection()
        if not sel:
            return
        name = self._prov_names[sel[0]]
        if not name:
            return
        self.cur_provider = name
        spec = ai_providers.get(name)
        pc = self.ai.get("providers", {}).get(name, {})
        self.var_model.set(pc.get("model") or spec["model"])
        self.var_key.set(pc.get("api_key", ""))
        self.lbl_test.configure(text="")
        if pc.get("api_key"):
            k = pc["api_key"]
            masked = (k[:6] + "…" + k[-4:]) if len(k) > 12 else "已填写"
            self.lbl_key_state.configure(text=i18n.t("ai_filled", masked=masked))
        else:
            self.lbl_key_state.configure(text=i18n.t("ai_empty"))
        self.btn_test.state(["!disabled"] if (pc.get("api_key") or spec["region"] == "local")
                            else ["disabled"])
        desc = spec.get("desc", "")
        self.lbl_desc.configure(text=desc)
        # 火山方舟：模型 ID 和 ep- 编号都行，但账号必须先开通
        m = (self.var_model.get() or "").strip()
        if name == "ark" and ("doubao-1.5" in m or not m):
            self.lbl_test.configure(
                text="提示：豆包建议用 doubao-seed-2-1-lite-260915，\n"
                     "并先在方舟控制台「模型广场」开通该模型。",
                foreground="#8a6d3b")
        else:
            self.lbl_test.configure(text="")

    def _toggle_key(self):
        self.ent_key.configure(show="" if self.var_show.get() else "•")

    def _open_url(self, field):
        spec = ai_providers.get(self.cur_provider) or {}
        url = spec.get(field) or spec.get("site")
        if url:
            webbrowser.open(url)

    def _on_pick_provider(self, _):
        sel = self.prov_list.curselection()
        if not sel:
            return
        name = self._prov_names[sel[0]]
        if not name:
            return
        self.cur_provider = name
        spec = ai_providers.get(name)
        pc = self.ai.get("providers", {}).get(name, {})
        self.var_model.set(pc.get("model") or spec["model"])
        self.var_key.set(pc.get("api_key", ""))
        self.lbl_test.configure(text="")
        if pc.get("api_key"):
            k = pc["api_key"]
            masked = (k[:6] + "…" + k[-4:]) if len(k) > 12 else "已填写"
            self.lbl_key_state.configure(text=i18n.t("ai_filled", masked=masked))
        else:
            self.lbl_key_state.configure(text=i18n.t("ai_empty"))
        self.btn_test.state(["!disabled"] if (pc.get("api_key") or spec["region"] == "local")
                            else ["disabled"])
        desc = spec.get("desc", "")
        self.lbl_desc.configure(text=desc)
        # 火山方舟特别提醒：模型名必须是 ep- 接入点编号
        m = (self.var_model.get() or "").strip()
        if name == "ark" and not m.startswith("ep-"):
            self.lbl_test.configure(
                text="⚠ 火山方舟要填「ep- 开头的接入点编号」，不是模型名。\n"
                     "去控制台：在线推理 → 接入点 → 复制编号，粘到上面模型名里。",
                foreground="#b03a48")
        else:
            self.lbl_test.configure(text="")

    def _test_conn(self):
        self.btn_test.state(["disabled"])
        self.lbl_test.configure(text=i18n.t("testing"), foreground="#666")

        key = self.var_key.get().strip()
        model = self.var_model.get().strip()
        name = self.cur_provider

        def work():
            try:
                b64 = ai_review._test_image_b64()
                spec = ai_providers.get(name)
                pc = {"api_key": key or "none", "model": model, "base_url": spec["base_url"]}
                cfg = {"temperature": 0.1}
                url, payload, headers = ai_review.BUILDERS[spec["api_style"]](
                    spec, pc, b64, "这张图是什么颜色", cfg)
                data = ai_review._post(url, payload, headers, timeout=30)
                txt = ai_review._extract(spec, data)
                self._tq.put((True, txt))
            except Exception as e:
                import urllib.error
                if isinstance(e, urllib.error.HTTPError):
                    code = e.code
                    body = ""
                    try:
                        body = e.read().decode("utf-8", "ignore")[:120]
                    except Exception:
                        pass
                    if code in (401, 403):
                        msg = f"key 无效 / invalid key（HTTP {code}）"
                    elif code in (400, 404):
                        if "ModelNotOpen" in body:
                            msg = ("这个模型你账号还没开通（ModelNotOpen）。\n"
                                   "去控制台「模型广场」点『开通服务』，开通后再试。")
                        elif name == "ark":
                            msg = ("火山方舟找不到这个模型/接入点。\n"
                                   "模型名可以用模型 ID（点『查可用模型』看），也可以用 ep- 接入点编号。")
                        else:
                            msg = f"模型名可能不对（HTTP {code}）{body}"
                    elif code == 550:
                        msg = "被网关拦了（HTTP 550），通常是网络或请求体过大"
                    else:
                        msg = f"HTTP {code} {body}"
                else:
                    msg = f"{type(e).__name__}: {e}"
                self._tq.put((False, msg))

        threading.Thread(target=work, daemon=True).start()
        self.win.after(120, self._poll_test)

    def _selftest(self):
        """挨家发一张 1 KB 小图：认证失败不收费，只看能不能通"""
        import ai_providers as ap
        win = tk.Toplevel(self.win)
        win.title("一键自检")
        win.transient(self.win)
        win.geometry("860x430")
        ttk.Label(win, padding=(12, 10, 12, 4),
                  text="每家发一张 1 KB 小图。认证失败不收费，通了也只花几厘钱。\n"
                       "双击一行可切到那家。").pack(anchor="w")

        cols = ("platform", "key", "status", "detail")
        tree = ttk.Treeview(win, columns=cols, show="headings", height=14)
        for c, h, w in zip(cols, ("平台", "Key", "结果", "说明"), (200, 55, 110, 430)):
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor="w" if c in ("platform", "detail") else "center")
        tree.tag_configure("ok", background="#e8f5ec")
        tree.tag_configure("warn", background="#fff6e0")
        tree.tag_configure("bad", background="#fde8e6")
        tree.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        pq = queue.Queue()
        results = {}

        def work():
            b64 = ai_review._test_image_b64()
            for name, spec in ap.PROVIDERS.items():
                pc = dict(self.ai.get("providers", {}).get(name, {}))
                has = bool(pc.get("api_key")) or spec["region"] == "local"
                if not has:
                    pq.put((name, "—", "未配置", "还没填 key"))
                    continue
                pc.setdefault("model", spec["model"])
                pc.setdefault("base_url", spec["base_url"])
                if not pc.get("api_key"):
                    pc["api_key"] = "none"
                try:
                    url, payload, headers = ai_review.BUILDERS[spec["api_style"]](
                        spec, pc, b64, "这是什么颜色", {"temperature": 0.1})
                    data = ai_review._post(url, payload, headers, timeout=30)
                    txt = ai_review._extract(spec, data)
                    pq.put((name, "有", "可用", txt[:46]))
                except Exception as e:
                    import urllib.error
                    if isinstance(e, urllib.error.HTTPError):
                        code = e.code
                        body = ""
                        try:
                            body = e.read().decode("utf-8", "ignore")
                        except Exception:
                            pass
                        if code in (401, 403):
                            pq.put((name, "有", "key 无效", f"HTTP {code}"))
                        elif "ModelNotOpen" in body:
                            pq.put((name, "有", "模型未开通", "去控制台开通该模型"))
                        elif code in (400, 404):
                            pq.put((name, "有", "模型名不对", f"HTTP {code}"))
                        else:
                            pq.put((name, "有", f"HTTP {code}", body[:60]))
                    else:
                        pq.put((name, "有", "连不上", type(e).__name__))
            pq.put(None)

        def poll():
            try:
                item = pq.get_nowait()
            except queue.Empty:
                win.after(150, poll)
                return
            if item is None:
                self.btn_selftest.state(["!disabled"])
                tree.yview_moveto(0)          # 结束后回到顶部，先看能用的
                return
            name, key, status, detail = item
            label = (ap.get(name) or {}).get("label_cn", name)
            tag = "ok" if status == "可用" else ("warn" if status == "未配置" else "bad")
            iid = tree.insert("", "end", values=(label, key, status, detail), tags=(tag,))
            results[iid] = name
            win.after(120, poll)

        def pick(_=None):
            sel = tree.selection()
            if not sel:
                return
            name = results.get(sel[0])
            if not name:
                return
            self.cur_provider = name
            self._on_pick_provider_by_name(name)
            win.destroy()

        def _pick_by_name(name):
            try:
                idx = self._prov_names.index(name)
            except ValueError:
                return
            self.prov_list.selection_clear(0, "end")
            self.prov_list.selection_set(idx)
            self.prov_list.see(idx)
            self._on_pick_provider(None)

        self._on_pick_provider_by_name = _pick_by_name
        tree.bind("<Double-Button-1>", pick)

        self.btn_selftest.state(["disabled"])
        threading.Thread(target=work, daemon=True).start()
        win.after(150, poll)

    def _list_models(self):
        """列出该账号可用模型，点一条就填进模型名"""
        win = tk.Toplevel(self.win)
        win.title("可用模型")
        win.transient(self.win)
        ttk.Label(win, text=f"平台：{ai_providers.get(self.cur_provider)['label_cn']}\n"
                            f"（这里列的是账号可见的模型；没开通的会报 ModelNotOpen）",
                  justify="left", padding=10).pack(anchor="w")
        lb = tk.Listbox(win, width=44, height=16, font=("Consolas", 10))
        lb.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        status = ttk.Label(win, text="正在查询……", padding=(10, 0, 10, 10))
        status.pack(anchor="w")
        items = []

        def work():
            try:
                res = ai_review.list_models(self.cur_provider, self.ai)
                self._tq.put(("models", res))
            except Exception as e:
                self._tq.put(("models_err", str(e)))

        def fill(res):
            nonlocal items
            items = res
            lb.delete(0, "end")
            for mid, dom in res:
                lb.insert("end", f"{mid}" + (f"   [{dom}]" if dom else ""))
            status.configure(text=f"共 {len(res)} 个（点一条填入）")

        def pick(_=None):
            sel = lb.curselection()
            if sel and items:
                self.var_model.set(items[sel[0]][0])
                win.destroy()

        lb.bind("<Double-Button-1>", pick)
        ttk.Button(win, text="用这个", command=pick).pack(pady=(0, 10))

        def poll():
            try:
                kind, res = self._tq.get_nowait()
            except queue.Empty:
                win.after(150, poll)
                return
            if kind == "models":
                fill(res)
            else:
                status.configure(text=f"查不到：{res}")

        threading.Thread(target=work, daemon=True).start()
        win.after(150, poll)

    def _poll_test(self):
        """后台线程只往队列放结果，界面更新在主线程做"""
        try:
            ok, text = self._tq.get_nowait()
        except queue.Empty:
            self.win.after(120, self._poll_test)
            return
        self._test_done(ok, text)

    def _test_done(self, ok, text):
        self.btn_test.state(["!disabled"])
        if ok:
            self.lbl_test.configure(text=i18n.t("test_ok", text=text[:40]), foreground="#1a7f37")
        else:
            self.lbl_test.configure(text=i18n.t("test_fail", err=text), foreground="#b03a48")

    # ---------- 输出 ----------
    def _build_output(self):
        f = self.tab_out
        ttk.Label(f, text=i18n.t("out_dir"), font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.var_out = tk.StringVar(value=self.cfg.get("out_dir", ""))
        ttk.Entry(f, textvariable=self.var_out, width=46).grid(row=1, column=0, columnspan=2,
                                                              sticky="w", pady=(2, 2))
        ttk.Button(f, text=i18n.t("browse"), command=self._pick_dir).grid(row=1, column=2, padx=(6, 0))
        ttk.Label(f, text=i18n.t("out_hint"), foreground="#666").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(0, 14))

        ttk.Label(f, text=i18n.t("sheet_cols")).grid(row=3, column=0, sticky="w")
        self.var_cols = tk.IntVar(value=int(self.cfg.get("sheet_cols", 8)))
        ttk.Spinbox(f, from_=3, to=16, textvariable=self.var_cols, width=6).grid(
            row=4, column=0, sticky="w", pady=(2, 0))

    def _pick_dir(self):
        d = filedialog.askdirectory(parent=self.win)
        if d:
            self.var_out.set(d)

    # ---------- 关于 ----------
    def _build_about(self):
        f = self.tab_about
        ttk.Label(f, text="筛片助手 / Photo Auditor", font=("Microsoft YaHei UI", 13, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        logp = os.path.join(BASE, "gui_error.log")
        ttk.Label(f, text=i18n.t("ver_hint", ver=VERSION, log=logp),
                  foreground="#666", wraplength=420, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 14))
        ttk.Button(f, text=i18n.t("open_log"),
                   command=lambda: self._open_path(logp)).grid(row=2, column=0, sticky="w")
        ttk.Button(f, text=i18n.t("open_readme"),
                   command=lambda: self._open_path(os.path.join(BASE, "README.md"))).grid(
            row=2, column=1, sticky="w", padx=(8, 0))

    def _open_path(self, p):
        try:
            os.startfile(p)
        except Exception as e:
            messagebox.showwarning(i18n.t("set_title"), str(e))

    # ---------- 保存 ----------
    def on_save(self):
        # 语言
        self.cfg["lang"] = self._lang_name2code.get(self.var_lang.get(), "zh")
        self.cfg["auto_check"] = bool(self.var_auto.get())
        self.cfg["recursive"] = bool(self.var_rec.get())
        rev = {i18n.LANGS["zh"][k]: k for k in ("f_all", "f_bad", "f_scrap", "f_review", "f_ok")}
        rev.update({i18n.LANGS["en"][k]: k for k in ("f_all", "f_bad", "f_scrap", "f_review", "f_ok")})
        self.cfg["default_filter"] = rev.get(self.var_filter.get(), "全部")
        self.cfg["out_dir"] = self.var_out.get().strip()
        try:
            self.cfg["sheet_cols"] = int(self.var_cols.get())
        except Exception:
            self.cfg["sheet_cols"] = 8
        save_settings(self.cfg)

        # AI
        name = self.cur_provider
        pc = self.ai.setdefault("providers", {}).setdefault(name, {})
        key = self.var_key.get().strip()
        if key:
            pc["api_key"] = key
        pc["model"] = self.var_model.get().strip() or (ai_providers.get(name) or {}).get("model", "")
        self.ai["provider"] = name
        ai_review.save_config(self.ai)

        i18n.set_lang(self.cfg["lang"])
        self.win.destroy()
        self.app.apply_settings(reload_ui=True)

    def show(self):
        self.win.grab_set()
        self.win.wait_window()
