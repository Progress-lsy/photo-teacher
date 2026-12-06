# -*- coding: utf-8 -*-
"""参数包：导出与导入

设计要点
1. **只打包参数，不打包照片**，也不抓别人的
2. **导出即脱敏**：去掉 GPS、机身序列号、精确时间（只到月）、原文件名
3. **导入要校验**：版本、字段范围、可疑值，坏数据不进库
4. **去重**：同一条参数组合只留一份

包的格式（JSON）：
{
  "schema": "photo-teacher-params/1",
  "tool_version": "0.1",
  "generated_at": "2026-12",
  "items": [
    {"camera": "...", "lens": "...", "focal_mm": 35, "fnumber": 1.8,
     "shutter": "1/125", "iso": 800, "scene": "人像", "month": "2026-11",
     "hash": "…"}
  ]
}
"""
import hashlib
import json
import os
from datetime import datetime
from typing import List, Dict, Any, Tuple

SCHEMA = "photo-teacher-params/1"
TOOL_VERSION = "0.1"

# 允许的场景标签（固定选项，否则聚合不了）
SCENES = ["人像", "风光", "街拍", "静物", "夜景", "运动", "微距", "纪实", "未分类"]

# 合理范围，超出直接判脏
LIMITS = {
    "iso": (25, 409600),
    "fnumber": (0.6, 64.0),
    "focal_mm": (1.0, 2000.0),
}


# ---------------- 工具 ----------------
def _shutter_str(sec: float) -> str:
    if sec is None:
        return ""
    if sec < 1:
        return f"1/{round(1 / sec)}"
    return f"{sec:g}"


def _parse_shutter(s: str):
    """'1/125' → 0.008；'2' → 2.0；解析失败返回 None"""
    if not s:
        return None
    s = str(s).strip()
    try:
        if "/" in s:
            a, b = s.split("/", 1)
            b = float(b)
            return float(a) / b if b else None
        return float(s)
    except Exception:
        return None


def _hash(item: Dict[str, Any]) -> str:
    key = "|".join(str(item.get(k, "")) for k in
                   ("camera", "lens", "focal_mm", "fnumber", "shutter", "iso", "scene"))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _month_of(shot_at: str) -> str:
    """把拍摄时间降到“年-月”，不留时分秒"""
    if not shot_at:
        return ""
    s = str(shot_at)
    if len(s) >= 7 and s[4] == ":":
        return s[:7].replace(":", "-")
    return s[:7]


# ---------------- 从一张照片提取 ----------------
def item_from_photo(path: str, scene: str = "未分类") -> Tuple[Dict[str, Any], List[str]]:
    """返回 (参数条目, 被丢掉/缺失的字段说明)"""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from core.facts.measure import read_exif

    ex = read_exif(path)
    item = {
        "camera": (ex.model or "").strip(),
        "lens": (ex.lens or "").strip(),
        "focal_mm": ex.focal_mm,
        "fnumber": ex.fnumber,
        "shutter": _shutter_str(ex.shutter_s),
        "iso": ex.iso,
        "scene": scene if scene in SCENES else "未分类",
        "month": _month_of(ex.shot_at),
    }
    dropped = []

    # 脱敏：这些字段根本不进包
    dropped += ["gps", "serial", "exact_time", "filename"]

    # 完整性：缺关键参数就跳过这张
    missing = [k for k in ("camera", "fnumber", "shutter", "iso") if not item.get(k)]
    if missing:
        return {}, missing

    item["hash"] = _hash(item)
    return item, dropped


# ---------------- 导出 ----------------
def export_pack(paths: List[str], out_path: str, scene: str = "未分类") -> Dict[str, Any]:
    items, skipped, dropped_fields = [], [], set()
    for p in paths:
        item, info = item_from_photo(p, scene)
        if item:
            items.append(item)
            dropped_fields.update(info)
        else:
            skipped.append({"file": os.path.basename(p), "missing": info})

    pack = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.now().strftime("%Y-%m"),
        "privacy": "已脱敏：不含 GPS、机身序列号、精确时间、原文件名",
        "count": len(items),
        "items": items,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, indent=2)
    return {"pack": pack, "skipped": skipped, "written": out_path,
            "dropped_fields": sorted(dropped_fields)}


# ---------------- 导入 ----------------
def _check_item(it: Dict[str, Any]) -> Tuple[bool, str]:
    """返回 (是否合格, 原因)"""
    for k in ("camera", "lens", "shutter", "iso", "fnumber"):
        if k in ("camera",):
            continue
        if k not in it:
            return False, f"缺字段 {k}"
    if not str(it.get("camera") or "").strip():
        return False, "缺机身"
    for k, (lo, hi) in LIMITS.items():
        v = it.get(k)
        if v is None:
            continue
        try:
            v = float(v)
        except Exception:
            return False, f"{k} 不是数字"
        if not (lo <= v <= hi):
            return False, f"{k}={v} 超出合理范围 {lo}~{hi}"
    if _parse_shutter(it.get("shutter")) is None:
        return False, "快门无法解析"
    if len(str(it.get("camera", ""))) > 60 or len(str(it.get("lens", ""))) > 60:
        return False, "字段过长"
    return True, ""


def load_library(path: str) -> Dict[str, Any]:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"schema": SCHEMA, "items": {}}


def save_library(lib: Dict[str, Any], path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(lib, f, ensure_ascii=False, indent=1)


def import_pack(pack_path: str, lib_path: str) -> Dict[str, Any]:
    with open(pack_path, "r", encoding="utf-8") as f:
        pack = json.load(f)

    schema = pack.get("schema", "")
    if not schema.startswith("photo-teacher-params/"):
        return {"ok": False, "error": f"不是参数包（schema={schema!r}）"}

    items = pack.get("items") or []
    lib = load_library(lib_path)
    lib.setdefault("items", {})

    added, dup, bad = 0, 0, []
    for it in items:
        good, why = _check_item(it)
        if not good:
            bad.append({"item": {k: it.get(k) for k in ("camera", "focal_mm", "fnumber", "iso")},
                        "reason": why})
            continue
        h = it.get("hash") or _hash(it)
        if h in lib["items"]:
            dup += 1
            continue
        it["hash"] = h
        it["imported_at"] = datetime.now().strftime("%Y-%m")
        lib["items"][h] = it
        added += 1

    save_library(lib, lib_path)
    return {"ok": True, "total": len(items), "added": added, "duplicate": dup,
            "rejected": len(bad), "rejected_detail": bad[:10],
            "library_size": len(lib["items"])}


# ---------------- 统计（给报告用） ----------------
def common_combos(lib: Dict[str, Any], scene: str = "", top: int = 5) -> List[Dict[str, Any]]:
    """按场景统计最常见的参数组合"""
    from collections import Counter
    c = Counter()
    for it in (lib.get("items") or {}).values():
        if scene and it.get("scene") != scene:
            continue
        key = (it.get("fnumber"), it.get("shutter"), it.get("iso"))
        c[key] += 1
    total = sum(c.values()) or 1
    out = []
    for (fn, sh, iso), n in c.most_common(top):
        out.append({"fnumber": fn, "shutter": sh, "iso": iso,
                    "count": n, "ratio": round(n / total, 3)})
    return out
