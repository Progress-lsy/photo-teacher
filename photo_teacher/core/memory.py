# -*- coding: utf-8 -*-
"""记忆模块：记住用户上次干了什么

存在哪里：
  Windows  %APPDATA%\\photo_teacher\\memory.json
  其它     ~/.photo_teacher/memory.json

为什么不放项目目录：
  用户升级/重装代码时不该丢记忆；而且项目目录可能只读。

记住什么（只存路径和偏好，不存照片内容）：
  last_dir        上次选照片的文件夹
  last_pack_dir   上次导出参数包的文件夹
  last_scene      上次选的场景
  last_profile    上次的档位（a/b/c）
  recent_dirs     最近用过的文件夹（最多 8 个）
  window          窗口大小与位置
  thresholds_file 上次用的自定义阈值文件
"""
import json
import os
import sys
import tempfile
from typing import Any, Dict, List

APP = "photo_teacher"
MAX_RECENT = 8

DEFAULTS: Dict[str, Any] = {
    "last_dir": "",
    "last_pack_dir": "",
    "last_scene": "人像",
    "last_profile": "b",
    "recent_dirs": [],
    "window": "",
    "thresholds_file": "",
}


def store_path() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.path.expanduser("~")
    d = os.path.join(base, APP)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "memory.json")


def load() -> Dict[str, Any]:
    p = store_path()
    data = dict(DEFAULTS)
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data.update(json.load(f) or {})
        except Exception:
            pass
    return data


def save(data: Dict[str, Any]) -> bool:
    """原子写：先写临时文件再替换，断电也不会写坏"""
    p = store_path()
    try:
        d = os.path.dirname(p)
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def remember(**kw) -> Dict[str, Any]:
    """记一笔并立刻落盘：remember(last_dir=r"D:\\照片")"""
    data = load()
    for k, v in kw.items():
        if v is None:
            continue
        data[k] = v
        if k == "last_dir" and v:
            rec = [x for x in data.get("recent_dirs", []) if x != v]
            rec.insert(0, v)
            data["recent_dirs"] = rec[:MAX_RECENT]
    save(data)
    return data


def recent_dirs() -> List[str]:
    """最近目录，过滤掉已经删掉的"""
    return [d for d in load().get("recent_dirs", []) if os.path.isdir(d)]


def last_dir_or(default: str = "") -> str:
    d = load().get("last_dir") or ""
    return d if os.path.isdir(d) else default


def clear():
    p = store_path()
    if os.path.exists(p):
        try:
            os.remove(p)
            return True
        except Exception:
            return False
    return False
