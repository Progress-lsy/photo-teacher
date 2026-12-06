# -*- coding: utf-8 -*-
"""批量筛片工具 v2 —— 一个文件夹进，一份全参数表 + 分类结果出

用法：
    python batch_check.py 照片目录
    python batch_check.py 照片目录 --bad-only      只在终端显示有问题的
    python batch_check.py 照片目录 --no-sort       只出报告，不建文件夹
    python batch_check.py 照片目录 --move          分类时移动而非复制（默认复制）

设计原则（每条判断都有理由，写在注释里）：
    1. 清晰度按固定短边归一化，避免"大图天然清晰、小图天然糊"
    2. 过曝要区分"真过曝"和"白底/文档"——后者高光是一片均匀白
    3. 相似分组排除纯色图和宽高比差太多的图，避免把白板凑成一组
    4. 暗图不判清晰度：方差低可能只是没内容
    5. 分类默认复制，绝不擅自删改原文件
"""
import csv
import os
import sys as _sys

# 复用照片老师的测量内核（同一份算法，避免两边数字打架）
_PT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "photo_teacher")
if _PT not in _sys.path:
    _sys.path.insert(0, _PT)
try:
    from core.facts.measure import measure as pt_measure
    from core.facts.measure import read_exif as pt_read_exif
    HAS_PT = True
except Exception as _e:      # 没有内核时退回自带实现
    HAS_PT = False
    print("照片老师内核不可用，使用内置测量：", _e)
import os
import re
import shutil
import sys

import cv2
import numpy as np

try:
    from PIL import Image
    from PIL.ExifTags import TAGS
    HAS_PIL = True
except Exception:
    HAS_PIL = False

# ---------------- 阈值（都是实测标定的，写清楚来源） ----------------
OVER_LEVEL = 250          # 亮度超过它算高光
UNDER_LEVEL = 10          # 低于它算死黑
FOCUS_SIDE = 512          # 清晰度计算统一缩到这个短边，消除尺寸影响
FOCUS_BLUR = 60           # 归一化后，低于它判糊（512 短边下的经验值）
DARK_MEAN = 20            # 平均亮度低于它：太暗，清晰度不可靠
MIN_SIDE = 200            # 短边小于它：图太小，不下清晰度结论
FLAT_STD = 6              # 区域内标准差低于它：纯色/空白
WHITE_DOMINANT = 0.30     # 高光占比超过它 + 高光区均匀 → 判白底而不是过曝
SIM_HAMMING = 8           # 感知哈希差异 ≤ 它算相似（64 位里差 8 位）
SIM_RATIO_TOL = 0.15      # 宽高比允许差 15%

BAD = ("糊了", "过曝", "太暗")
SUSPECT = ("偏暗/夜景", "图太小", "低细节", "夜景(待看)")


# ================= 读写（中文路径兼容） =================
def norm_path(p):
    """兼容 Git Bash 传过来的各种畸形路径：
       /d/PICTURE/x.jpg  →  D:/PICTURE/x.jpg
       D/PICTURE/x.jpg   →  D:/PICTURE/x.jpg
    """
    if not p:
        return p
    p = p.strip().strip('"').strip("'")
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)          # /d/xxx
    if m:
        return m.group(1).upper() + ":/" + m.group(2)
    m = re.match(r"^([a-zA-Z])/(.*)$", p)           # D/xxx（冒号被吃掉）
    if m:
        return m.group(1).upper() + ":/" + m.group(2)
    return p


def imread_cn(path):
    """cv2.imread 在 Windows 读不了中文路径，用 fromfile + imdecode 代替"""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        return None


# ================= EXIF =================
def read_exif(path):
    """读拍摄参数。读不到就留空，不编造"""
    out = {"camera": "", "lens": "", "shot_at": "", "fnum": "",
           "exposure": "", "iso": "", "focal": "", "ev": "", "orient": ""}
    if not HAS_PIL:
        return out
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            if not ex:
                return out
            d = {TAGS.get(k, k): v for k, v in ex.items()}
            out["camera"] = str(d.get("Model", "")).strip()
            out["shot_at"] = str(d.get("DateTime", "")).strip()
            out["fnum"] = d.get("FNumber", "")
            out["exposure"] = d.get("ExposureTime", "")
            out["iso"] = d.get("ISOSpeedRatings", "")
            out["focal"] = d.get("FocalLength", "")
            out["ev"] = d.get("ExposureBiasValue", "")
            out["orient"] = d.get("Orientation", "")
            out["lens"] = str(d.get("LensModel", "")).strip()
            if not out["lens"]:
                try:
                    ifd = ex.get_ifd(0x8769)
                    if ifd.get(42036):
                        out["lens"] = str(ifd[42036]).strip()
                except Exception:
                    pass
    except Exception:
        return out

    # 把原始数值转成人能读的写法
    try:
        out["fnum"] = f"f/{float(out['fnum']):.1f}" if out["fnum"] else ""
    except Exception:
        out["fnum"] = str(out["fnum"])
    try:
        t = float(out["exposure"])
        out["exposure"] = f"1/{round(1/t)}" if 0 < t < 1 else (f"{t:g}s" if t else "")
    except Exception:
        out["exposure"] = str(out["exposure"])
    try:
        out["focal"] = f"{float(out['focal']):.0f}mm" if out["focal"] else ""
    except Exception:
        out["focal"] = str(out["focal"])
    try:
        ev = float(out["ev"])
        out["ev"] = f"{ev:+.1f}" if ev else ""
    except Exception:
        out["ev"] = ""
    om = {1: "正常", 3: "旋转180", 6: "旋转90", 8: "旋转270"}
    try:
        out["orient"] = om.get(int(out["orient"]), "")
    except Exception:
        out["orient"] = ""
    return out


# ================= 清晰度（尺寸归一） =================
def focus_score(gray):
    """在固定短边下算拉普拉斯方差，避免尺寸影响"""
    h, w = gray.shape[:2]
    side = min(h, w)
    if side <= 0:
        return 0.0
    scale = FOCUS_SIDE / side
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    g = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=interp)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


# ================= 单张分析 =================
def check_one(path):
    """测量一张照片，返回一行结果（27 列）

    测量全部交给 core/facts/measure.py，这里只负责：
      · 把事实表翻译成原来的列
      · 按 8 类规则给结论
      · 附加 _facts，供界面做三态诊断（不重复测量）
    """
    if not HAS_PT:
        return _check_one_legacy(path)

    f = pt_measure(path)
    if f is None:
        return None

    ex = f.exif
    total = float(f.width * f.height)
    mean = f.mean_luma
    std = f.std_luma

    # 白底判断：亮且低对比（原实现看高光区方差，这里用整体近似）
    white_flat = mean > 200 and std < 40

    # 放大嫌疑同理：来自事实表
    _same = f.upscale_suspect

    # 色温倾向：只在亮度适中时给
    warmth = ""
    if 30 <= mean <= 230 and f.color_cast:
        warmth = round(float(f.color_cast), 3)

    # 结论（顺序：先排除"没法判"的，再判问题）
    if min(f.width, f.height) < MIN_SIDE:
        verdict = "图太小"
    elif mean < 8:
        # 全黑但里面有亮点 → 夜景
        verdict = "夜景(待看)" if f.bright_ratio > 0.001 else "太暗"
    elif f.clip_ratio > 0.02 and not white_flat:
        verdict = "过曝"
    elif f.focus_score < FOCUS_BLUR:
        if mean > 200 and std < 40:
            verdict = "低细节"
        elif mean >= DARK_MEAN:
            verdict = "糊了"
        else:
            verdict = "偏暗/夜景"
    elif mean < DARK_MEAN:
        verdict = "偏暗/夜景"
    else:
        verdict = "正常"

    # 题材
    if not ex.model:
        if std < 45 and f.clip_ratio > 0.05:
            genre = "截图/白底"
        else:
            genre = "照片(无参数)"
    elif mean > 200 and std < 40:
        genre = "文档/白底"
    elif mean < 45:
        genre = "夜景/弱光"
    elif std > 60:
        genre = "高对比"
    else:
        genre = "常规"

    # 置信度：几个指标是否一致
    signals = 0
    if f.focus_score < FOCUS_BLUR:
        signals += 1
    if isinstance(f.brisque, (int, float)) and f.brisque > 55:
        signals += 1
    if ex.shutter_s and 0 < ex.shutter_s < 1.0 / 60:
        signals += 1
    if verdict in ("糊了", "过曝", "太暗"):
        conf = "高" if signals >= 2 else ("中" if signals == 1 else "低")
    else:
        conf = ""

    # EXIF 显示格式
    def _shutter(v):
        if not v:
            return ""
        return f"1/{round(1 / v)}" if v < 1 else f"{v:g}"

    row = {
        "文件": os.path.basename(path),
        "尺寸": f"{f.width}x{f.height}",
        "MB": round(os.path.getsize(path) / 1024 / 1024, 2),
        "拍摄时间": ex.shot_at or "",
        "相机": ex.model or "",
        "镜头": ex.lens or "",
        "方向": ex.orientation or "",
        "光圈": f"f/{ex.fnumber:g}" if ex.fnumber else "",
        "快门": _shutter(ex.shutter_s),
        "ISO": ex.iso or "",
        "焦距": f"{ex.focal_mm:g}mm" if ex.focal_mm else "",
        "曝光补偿": f"{ex.ev_bias:+g}" if ex.ev_bias else "",
        "平均亮度": round(mean, 1),
        "对比度": round(std, 1),
        "过曝%": round(f.clip_ratio * 100, 2),
        "欠曝%": round(f.shadow_ratio * 100, 2),
        "清晰度": round(f.focus_score, 1),
        "噪点": round(f.noise_sigma, 2),
        "色温倾向": warmth,
        "白底": "是" if white_flat else "",
        "题材": genre,
        "放大嫌疑": f"{_same*100:.0f}%" if _same > 0.30 else "",
        "BRISQUE": f.brisque if f.brisque is not None else "",
        "置信度": conf,
        "批内": "",
        "AI意见": "",
        "结论": verdict,
        "_facts": f,          # 给界面用，不写进 CSV
    }
    return row


def _check_one_legacy(path):
    """内核不可用时的兜底（老实现，只保留最关键的几项）"""
    img = imread_cn(path)
    if img is None:
        return None
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    total = h * w
    mean = float(gray.mean())
    focus = focus_score(gray)
    ex = read_exif(path)
    verdict = "图太小" if min(h, w) < MIN_SIDE else (
        "太暗" if mean < 8 else ("糊了" if focus < FOCUS_BLUR else "正常"))
    return {
        "文件": os.path.basename(path), "尺寸": f"{w}x{h}",
        "MB": round(os.path.getsize(path) / 1024 / 1024, 2),
        "拍摄时间": ex["shot_at"], "相机": ex["camera"], "镜头": ex["lens"],
        "方向": ex["orient"], "光圈": ex["fnum"], "快门": ex["exposure"],
        "ISO": ex["iso"], "焦距": ex["focal"], "曝光补偿": ex["ev"],
        "平均亮度": round(mean, 1), "对比度": round(float(gray.std()), 1),
        "过曝%": round(float((gray > OVER_LEVEL).sum()) / total * 100, 2),
        "欠曝%": round(float((gray < UNDER_LEVEL).sum()) / total * 100, 2),
        "清晰度": round(focus, 1), "噪点": 0.0, "色温倾向": "",
        "白底": "", "题材": "", "放大嫌疑": "", "BRISQUE": "",
        "置信度": "", "批内": "", "AI意见": "", "结论": verdict,
        "_facts": None,
    }


# ================= BRISQUE（无参考画质评分，越低越好） =================
BRISQUE_OBJ = None
try:
    _m = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "brisque_model_live.yml")
    _r = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "brisque_range_live.yml")
    if os.path.exists(_m) and os.path.exists(_r) and hasattr(cv2, "quality"):
        BRISQUE_OBJ = cv2.quality.QualityBRISQUE_create(_m, _r)
except Exception:
    BRISQUE_OBJ = None


def brisque_score(img):
    if BRISQUE_OBJ is None:
        return ""
    try:
        return round(float(BRISQUE_OBJ.compute(img)[0]), 1)
    except Exception:
        return ""


# ================= 相似分组 =================
def dhash(img, size=8):
    """感知哈希：缩到 9x8，比较相邻像素，得到 64 位指纹"""
    try:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, (size + 1, size), interpolation=cv2.INTER_AREA)
        diff = g[:, 1:] > g[:, :-1]
        bits = 0
        for v in diff.flatten():
            bits = (bits << 1) | int(v)
        return bits
    except Exception:
        return None


def hamming(a, b):
    return bin(a ^ b).count("1")


def group_similar(files, thr=SIM_HAMMING):
    """返回 [[(path, ratio, dist), ...], ...]，只含两张以上的组
       规则：纯色图不参加（哈希会趋同）；宽高比差太多的不并组"""
    items = []
    for p in files:
        img = imread_cn(p)
        if img is None:
            continue
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if float(g.std()) < FLAT_STD:      # 纯色/空白，跳过
            continue
        h = dhash(img)
        if h is None:
            continue
        hh, ww = img.shape[:2]
        items.append((p, h, ww / hh if hh else 0.0))

    groups = []
    for p, h, ratio in items:
        best = None
        best_d = 999
        for gi, grp in enumerate(groups):
            d = hamming(h, grp[0][1])
            same_ratio = abs(ratio - grp[0][2]) <= SIM_RATIO_TOL * max(ratio, .01)
            if d <= thr and same_ratio and d < best_d:
                best, best_d = gi, d
        if best is None:
            groups.append([(p, h, ratio, 0)])
        else:
            groups[best].append((p, h, ratio, best_d))
    return [g for g in groups if len(g) > 1]


# ================= 分类落地 =================
def unique_path(folder, name):
    """同名文件不覆盖，自动加序号"""
    dst = os.path.join(folder, name)
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(name)
    i = 2
    while True:
        cand = os.path.join(folder, f"{base}_{i}{ext}")
        if not os.path.exists(cand):
            return cand
        i += 1


def place(src, folder, move=False):
    os.makedirs(folder, exist_ok=True)
    dst = unique_path(folder, os.path.basename(src))
    if move:
        shutil.move(src, dst)
    else:
        shutil.copy2(src, dst)
    return dst


def main():
    plain = [a for a in sys.argv[1:] if not a.startswith("--")]
    bad_only = "--bad-only" in sys.argv
    do_sort = "--no-sort" not in sys.argv
    do_move = "--move" in sys.argv
    use_ai = "--ai" in sys.argv
    ai_provider = None
    for i, a in enumerate(sys.argv):
        if a == "--ai-provider" and i + 1 < len(sys.argv):
            ai_provider = sys.argv[i + 1]
        elif a.startswith("--ai-provider="):
            ai_provider = a.split("=", 1)[1]

    if not plain:
        print(__doc__)
        return 1
    folder = norm_path(plain[0])
    if not os.path.isdir(folder):
        print("不是文件夹：", folder)
        return 1

    exts = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff")
    skip_tags = ("_marked.", "_boxes.", "_对比")
    files = [os.path.join(folder, f) for f in sorted(os.listdir(folder))
             if f.lower().endswith(exts) and os.path.isfile(os.path.join(folder, f))
             and not any(t in f for t in skip_tags)]
    if not files:
        print("这个文件夹里没有图片")
        return 0

    print(f"共 {len(files)} 张，开始检查……\n")
    rows = []
    unreadable = []
    for i, p in enumerate(files, 1):
        r = check_one(p)
        if r is None:
            unreadable.append(os.path.basename(p))
            continue
        rows.append(r)
        if bad_only and r["结论"] in ("正常", "偏暗/夜景", "夜景(待看)"):
            continue
        exif_txt = " ".join(x for x in (r["光圈"], r["快门"], r["ISO"], r["焦距"]) if x)
        print(f"[{i}/{len(files)}] {r['文件'][:22]:24} "
              f"亮度{r['平均亮度']:6.1f} 过曝{r['过曝%']:6.2f}% "
              f"清晰{r['清晰度']:7.1f} 画质{r['BRISQUE']!s:>6} "
              f"{r['题材']:10} {r['结论']:8}{r['置信度']}")

    # ---------- 批内相对判断（不依赖任何人的标定） ----------
    if len(rows) >= 5:
        focus_vals = sorted([r["清晰度"] for r in rows if isinstance(r["清晰度"], (int, float))])
        br_vals = sorted([r["BRISQUE"] for r in rows if isinstance(r["BRISQUE"], (int, float))])
        if focus_vals:
            low = focus_vals[max(0, int(len(focus_vals) * 0.10) - 1)]
            for r in rows:
                if isinstance(r["清晰度"], (int, float)) and r["清晰度"] <= low:
                    r["批内"] = "清晰度最低 10%"
        if br_vals:
            high = br_vals[min(len(br_vals) - 1, int(len(br_vals) * 0.90))]
            for r in rows:
                if isinstance(r["BRISQUE"], (int, float)) and r["BRISQUE"] >= high and not r["批内"]:
                    r["批内"] = "画质分最低 10%"

    # ---------- 汇总 ----------
    print("\n" + "=" * 64)
    from collections import Counter
    cnt = Counter(r["结论"] for r in rows)
    for k in ("正常", "偏暗/夜景", "夜景(待看)", "低细节", "糊了", "过曝", "太暗", "图太小"):
        if cnt.get(k):
            print(f"  {k:6} {cnt[k]:4} 张")
    if unreadable:
        print(f"  读不了 {len(unreadable):4} 张（文件损坏或不是真图片）")

    bad = [r for r in rows if r["结论"] in BAD]
    if bad:
        print("\n需要重拍的：")
        for r in bad:
            print(f"  {r['文件']:30} {r['结论']}")

    # 最差的五张（清晰度最低，且不是纯暗图）
    worst = sorted([r for r in rows if r["结论"] not in ("偏暗/夜景", "图太小")],
                   key=lambda x: x["清晰度"])[:5]
    if worst:
        print("\n清晰度最低的五张：")
        for r in worst:
            print(f"  {r['文件']:30} {r['清晰度']:8.1f}")

    with_exif = sum(1 for r in rows if r["相机"])
    print(f"\n带拍摄参数的：{with_exif} 张")
    if with_exif == 0:
        print("  （截图、微信传输、压缩图都没有 EXIF，只有相机/手机原图才有）")

    # ---------- 相似分组 ----------
    if do_sort:
        groups = group_similar(files)
        if groups:
            print(f"\n发现 {len(groups)} 组相似照片：")
            note = []
            for i, g in enumerate(groups, 1):
                sub = os.path.join(folder, f"_相似_{i:02d}")
                for p, _, _, dist in g:
                    try:
                        place(p, sub)
                    except Exception:
                        pass
                    note.append([f"_相似_{i:02d}", os.path.basename(p), dist])
                maxd = max(x[3] for x in g)
                flag = "  ← 边界，建议人工确认" if maxd >= 7 else ""
                print(f"  第{i}组 {len(g)} 张 → _相似_{i:02d}/（组内差异最大 {maxd} 位）{flag}")
            try:
                np_ = os.path.join(folder, "相似组说明.csv")
                with open(np_, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["组", "文件", "与组内第一张的差异位数"])
                    w.writerows(note)
                print(f"  说明见：{np_}")
            except Exception:
                pass
        else:
            print("\n没有发现相似照片")

    # ---------- AI 复查（只送可疑的，控制花费） ----------
    if use_ai:
        try:
            from ai_review import load_config, review_image
            cfg = load_config()
            prov = ai_provider or cfg.get("provider")
            pc = cfg.get("providers", {}).get(prov, {})
            is_local = prov == "ollama"
            if not is_local and not pc.get("api_key"):
                print(f"\nAI 复查跳过：平台 {prov} 没填 api_key。"
                      f"运行 python ai_review.py --setup 配置，或用 --ai-provider 指定其它平台")
            else:
                print(f"\nAI 平台：{prov}（模型 {pc.get('model', '默认')}）")
                targets = [r for r in rows
                           if r["结论"] in ("糊了", "过曝", "太暗", "夜景(待看)", "低细节")
                           or r["置信度"] == "低" or r["批内"]]
                targets = targets[:int(os.environ.get("AI_LIMIT", "20"))]
                print(f"\nAI 复查：{len(targets)} 张（最多 20 张，省花费）")
                for i, r in enumerate(targets, 1):
                    pth = os.path.join(folder, r["文件"])
                    r["AI意见"] = review_image(pth, cfg, prov)
                    print(f"  [{i}/{len(targets)}] {r['文件'][:24]:26} {r['AI意见']}")
        except Exception as e:
            print("\nAI 复查出错（不影响其它结果）：", e)

    # ---------- 分类 ----------
    if do_sort:
        made = {}
        for r in rows:
            v = r["结论"]
            sub = "_废片" if v in BAD else ("_待复核" if v in SUSPECT else None)
            if not sub:
                continue
            src = os.path.join(folder, r["文件"])
            try:
                place(src, os.path.join(folder, sub), move=do_move)
                made[sub] = made.get(sub, 0) + 1
            except Exception as e:
                print("  分类失败：", r["文件"], e)
        print("\n已整理（%s）：" % ("移动" if do_move else "复制"))
        if made:
            for k, v in made.items():
                print(f"  {k}/  {v} 张")
        else:
            print("  没有需要分出去的")

    # ---------- 报告 ----------
    out = os.path.join(folder, "检查报告.csv")
    fields = ["文件", "尺寸", "MB", "拍摄时间", "相机", "镜头", "方向", "光圈", "快门",
              "ISO", "焦距", "曝光补偿", "平均亮度", "对比度", "过曝%", "欠曝%",
              "清晰度", "噪点", "色温倾向", "白底", "题材", "放大嫌疑", "BRISQUE", "置信度", "批内", "AI意见", "结论"]
    try:
        try:
            fh = open(out, "w", newline="", encoding="utf-8-sig")
        except PermissionError:
            import time as _t
            out = os.path.join(folder, "检查报告_" + _t.strftime("%H%M%S") + ".csv")
            fh = open(out, "w", newline="", encoding="utf-8-sig")
        with fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
            w.writeheader()
            w.writerows(rows)
        print(f"\n全参数表：{out}")
    except Exception as e:
        print("存报告失败：", e)

    return 0


if __name__ == "__main__":
    sys.exit(main())
