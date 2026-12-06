# -*- coding: utf-8 -*-
"""阈值加载与覆盖

优先级：用户自定义 > 内置 core.yaml
用户自定义里没写的项，回落到内置值。
"""
import os
from typing import Any, Dict, Optional

try:
    import yaml
except ImportError:      # 没装 pyyaml 时给出可读的报错
    yaml = None

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE_YAML = os.path.join(BASE, "knowledge", "thresholds", "core.yaml")


class Thresholds:
    def __init__(self, data: Dict[str, Any], overrides: Optional[Dict[str, float]] = None):
        self.data = data
        self.overrides = overrides or {}
        self.used_override = set()

    # ---- 取值 ----
    def get(self, key: str) -> Optional[float]:
        if key in self.overrides:
            self.used_override.add(key)
            return float(self.overrides[key])
        item = self.data.get("thresholds", {}).get(key)
        return None if item is None else item.get("value")

    def meta(self, key: str) -> Dict[str, Any]:
        return self.data.get("thresholds", {}).get(key, {})

    def exemptions(self) -> Dict[str, Any]:
        return self.data.get("exemptions", {})

    def is_overridden(self, key: str) -> bool:
        return key in self.overrides

    def sources_of(self, key: str) -> list:
        return self.meta(key).get("sources", [])

    def describe(self, key: str) -> str:
        """给报告用：带值、区间、是否自定义"""
        m = self.meta(key)
        v = self.get(key)
        tag = "（自定义）" if self.is_overridden(key) else ""
        rng = m.get("range")
        rng_s = f"，合理区间 {rng[0]}~{rng[1]}" if rng else ""
        return f"{key} = {v}{tag}{rng_s}"


def load(overrides: Optional[Dict[str, float]] = None) -> Thresholds:
    if yaml is None:
        raise RuntimeError("需要 pyyaml：pip install pyyaml")
    if not os.path.exists(CORE_YAML):
        raise FileNotFoundError(f"找不到阈值文件：{CORE_YAML}")
    with open(CORE_YAML, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return Thresholds(data, overrides)


def load_user_profile(path: str) -> Dict[str, float]:
    """读取用户自定义阈值（YAML，只有 key: value）"""
    if yaml is None or not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    out = {}
    for k, v in d.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = float(v)
    return out
