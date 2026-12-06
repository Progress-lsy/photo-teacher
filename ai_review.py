# -*- coding: utf-8 -*-
"""AI 识图复查（多平台版）

支持国内、国际、本地三类平台，用户填自己的 key 即可，不绑定某一家。

用法：
    python ai_review.py --list                列出所有可选平台
    python ai_review.py --setup               交互式配置（选平台、填 key）
    python ai_review.py --show                显示当前配置（key 打码）
    python ai_review.py --test 图片.jpg        用当前平台识别一张，看看效果
    python ai_review.py --test 图片.jpg --provider openai

配置保存在脚本同目录的 ai_config.json（已 .gitignore，不会传到网上）。
"""
import argparse
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request

import numpy as np
from PIL import Image

try:
    import ai_providers
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ai_providers

try:
    import app_paths
    CONFIG_PATH = app_paths.user_file("ai_config.json")
except Exception:      # 极端情况下退回原逻辑
    CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ai_config.json")

DEFAULT_PROMPT = (
    "你是照片质检员。只输出一句不超过 20 字的中文判断，从这些里挑最贴切的："
    "模糊、过曝、太暗、噪点多、被放大、无明显问题。"
    "不要解释原因，不要复述选项，不要用“上述”这类指代。"
)

MAX_SIDE = 1024
JPEG_Q = 85


# ==================== 配置 ====================

def load_config():
    """读配置；兼容旧版（顶层直接放 api_key 的写法，视为智谱）"""
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:
            print(f"配置文件读不了（{e}），将使用默认设置", file=sys.stderr)
            cfg = {}

    if "api_key" in cfg and "providers" not in cfg:
        cfg.setdefault("providers", {})["zhipu"] = {
            "api_key": cfg.pop("api_key"),
            "model": cfg.pop("model", ai_providers.get("zhipu")["model"]),
        }
        cfg.setdefault("provider", "zhipu")

    cfg.setdefault("provider", "zhipu")
    cfg.setdefault("providers", {})
    cfg.setdefault("prompt", DEFAULT_PROMPT)
    cfg.setdefault("max_side", MAX_SIDE)
    cfg.setdefault("temperature", 0.1)
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def resolve(cfg, provider=None):
    """返回 (平台名, 平台定义, 该平台的配置)；配置不全时抛 ValueError"""
    name = provider or cfg.get("provider") or "zhipu"
    spec = ai_providers.get(name)
    if spec is None:
        raise ValueError(f"没有这个平台：{name}（用 --list 查看）")
    pc = dict(cfg.get("providers", {}).get(name, {}))

    is_local = spec["region"] == "local"
    if not is_local and not pc.get("api_key"):
        raise ValueError(f"平台 {name} 还没填 api_key（运行 python ai_review.py --setup）")

    pc.setdefault("model", spec["model"])
    pc.setdefault("base_url", spec["base_url"])
    return name, spec, pc


# ==================== 图片 ====================

def encode_image(path, max_side=MAX_SIDE):
    """转成 base64 JPEG，长边压到 max_side，省流量也省钱"""
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            scale = min(1.0, max_side / max(w, h))
            if scale < 1.0:
                im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=JPEG_Q)
    except Exception as e:
        raise RuntimeError(f"图片读不了：{path}（{e}）")
    return base64.b64encode(buf.getvalue()).decode("ascii")


# ==================== 三个请求格式 ====================

def _post(url, payload, headers, timeout=90):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _build_openai(spec, pc, b64, prompt, cfg):
    payload = {
        "model": pc["model"],
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ],
        }],
        "temperature": cfg.get("temperature", 0.1),
    }
    headers = {
        "Authorization": f"Bearer {pc['api_key']}",
        "Content-Type": "application/json",
    }
    return pc["base_url"], payload, headers


def _build_anthropic(spec, pc, b64, prompt, cfg):
    payload = {
        "model": pc["model"],
        "max_tokens": 200,
        "temperature": cfg.get("temperature", 0.1),
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image",
                 "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                {"type": "text", "text": prompt},
            ],
        }],
    }
    headers = {
        "x-api-key": pc["api_key"],
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    return pc["base_url"], payload, headers


def _build_gemini(spec, pc, b64, prompt, cfg):
    url = f"{pc['base_url'].rstrip('/')}/models/{pc['model']}:generateContent?key={pc['api_key']}"
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
            ],
        }],
        "generationConfig": {"temperature": cfg.get("temperature", 0.1)},
    }
    return url, payload, {"Content-Type": "application/json"}


def _build_ollama(spec, pc, b64, prompt, cfg):
    payload = {
        "model": pc["model"],
        "messages": [{"role": "user", "content": prompt, "images": [b64]}],
        "stream": False,
        "options": {"temperature": cfg.get("temperature", 0.1)},
    }
    return pc["base_url"], payload, {"Content-Type": "application/json"}


BUILDERS = {
    "openai": _build_openai,
    "anthropic": _build_anthropic,
    "gemini": _build_gemini,
    "ollama": _build_ollama,
}


# ==================== 解析回复 ====================

def _extract(spec, data):
    style = spec["api_style"]
    try:
        if style == "openai":
            text = data["choices"][0]["message"]["content"]
            if isinstance(text, list):
                text = "".join(p.get("text", "") for p in text)
        elif style == "anthropic":
            text = "".join(blk.get("text", "") for blk in data.get("content", []))
        elif style == "gemini":
            text = "".join(p.get("text", "") for p in
                           data["candidates"][0]["content"]["parts"])
        elif style == "ollama":
            text = data["message"]["content"]
        else:
            text = str(data)
    except Exception:
        return ""

    text = (text or "").strip()
    for mark in ("```", "**"):
        text = text.replace(mark, "")
    text = " ".join(text.split())
    return text[:60]


# ==================== 对外接口 ====================

def review_image(path, cfg=None, provider=None, prompt=None):
    """识别一张图，返回一句中文意见；失败返回空字符串"""
    cfg = cfg or load_config()
    try:
        name, spec, pc = resolve(cfg, provider)
    except ValueError as e:
        print(f"  AI 跳过：{e}", file=sys.stderr)
        return ""

    # 有些网络/网关对请求体大小很敏感（实测 60KB 就被掐断），
    # 所以失败时自动降分辨率重试，而不是直接放弃
    base_side = int(cfg.get("max_side", MAX_SIDE))
    sides = [base_side]
    s2 = base_side
    while s2 > 256:
        s2 //= 2
        sides.append(s2)

    last_err = None
    for side in sides:
        try:
            b64 = encode_image(path, side)
            url, payload, headers = BUILDERS[spec["api_style"]](
                spec, pc, b64, prompt or cfg.get("prompt", DEFAULT_PROMPT), cfg)
            data = _post(url, payload, headers)
            return _extract(spec, data)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "ignore")[:200]
            except Exception:
                pass
            last_err = f"HTTP {e.code} {body}"
            # 401/403 是 key 的问题，换多小的图都没用，直接退出
            if e.code in (401, 403):
                print(f"  AI 密钥无效（{e.code}）：{body}", file=sys.stderr)
                return ""
            # 413/550/500 之类，降一档再试
            if side != sides[-1]:
                print(f"  AI 请求失败（{last_err}），缩到 {sides[sides.index(side)+1]} 像素重试……",
                      file=sys.stderr)
                continue
            print(f"  AI 请求失败：{last_err}", file=sys.stderr)
            return ""
        except Exception as e:
            last_err = f"{type(e).__name__} {e}"
            if side != sides[-1]:
                print(f"  AI 连接异常（{last_err}），缩图重试……", file=sys.stderr)
                continue
            print(f"  AI 请求失败：{last_err}", file=sys.stderr)
            return ""

    try:
        raise RuntimeError(last_err or "未知错误")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "ignore")[:200]
        except Exception:
            pass
        print(f"  AI 请求失败 HTTP {e.code}：{body}", file=sys.stderr)
        return ""
    except Exception as e:
        print(f"  AI 请求失败：{e}", file=sys.stderr)
        return ""


def review_batch(paths, cfg=None, provider=None, limit=20):
    """批量识别，返回 {文件名: 意见}"""
    cfg = cfg or load_config()
    out = {}
    for i, p in enumerate(paths[:limit], 1):
        txt = review_image(p, cfg, provider)
        out[os.path.basename(p)] = txt
        if txt:
            print(f"  [{i}/{min(len(paths), limit)}] {os.path.basename(p)[:26]:28} {txt}")
    return out


# ==================== 命令行 ====================

def cmd_list():
    print("\n可选平台（用 --provider 名字 或 --setup 选择）\n")
    for region, title in (("cn", "国内"), ("global", "国际"), ("local", "本地")):
        print(f"【{title}】")
        for key, v in ai_providers.PROVIDERS.items():
            if v["region"] != region:
                continue
            print(f"  {key:11} {v['label']}")
            print(f"             默认模型 {v['model']}")
            print(f"             {v['note']}")
            print(f"             申请地址 {v['site']}")
        print()


def cmd_show():
    cfg = load_config()
    cur = cfg.get("provider")
    print(f"当前平台：{cur}")
    print(f"配置文件：{CONFIG_PATH}")
    for name, pc in cfg.get("providers", {}).items():
        key = pc.get("api_key", "")
        masked = (key[:6] + "…" + key[-4:]) if len(key) > 12 else ("已填" if key else "空")
        print(f"  {name:11} key={masked}  model={pc.get('model', '(默认)')}")


def cmd_setup():
    print("\n=== AI 识图配置 ===")
    cmd_list()
    name = input("输入平台名（直接回车 = zhipu）：").strip() or "zhipu"
    spec = ai_providers.get(name)
    if spec is None:
        print("没有这个平台")
        return 1

    cfg = load_config()
    pc = cfg.setdefault("providers", {}).setdefault(name, {})

    if spec["region"] == "local":
        print(f"\n本地平台不需要 key。请确认已安装 Ollama 并执行过：")
        print(f"  ollama pull {spec['model']}")
    else:
        print(f"\n{spec['label']} 的 key 在这里申请：{spec['site']}")
        key = input("粘贴 api key（回车跳过）：").strip()
        if key:
            pc["api_key"] = key

    default_model = spec["model"]
    m = input(f"模型名（回车用默认 {default_model}）：").strip()
    pc["model"] = m or pc.get("model") or default_model

    cfg["provider"] = name
    save_config(cfg)
    print(f"\n已保存到 {CONFIG_PATH}")
    print(f"当前平台：{name}，模型：{pc['model']}")
    print("\n试一张：python ai_review.py --test 你的图片.jpg")
    return 0



def _test_image_b64():
    """造一张 64x64 的灰度小图，压到几 KB，测连通性不费钱"""
    from PIL import Image as _I
    im = _I.new("RGB", (64, 64))
    for y in range(64):
        for x in range(64):
            v = (x * 4 + y * 2) % 256
            im.putpixel((x, y), (v, v, v))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=70)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def cmd_probe():
    """逐个平台测：key 有没有、服务器连不连得上、key 是否有效"""
    cfg = load_config()
    b64 = _test_image_b64()
    print(f"\n自检（用一张 {len(b64)//1024} KB 的小图，认证失败不收费）\n")
    print(f"{'平台':12}{'key':8}{'结果'}")
    print("-" * 62)
    for name, spec in ai_providers.PROVIDERS.items():
        pc = dict(cfg.get("providers", {}).get(name, {}))
        has_key = bool(pc.get("api_key")) or spec["region"] == "local"
        pc.setdefault("model", spec["model"])
        pc.setdefault("base_url", spec["base_url"])
        if not has_key:
            print(f"{name:12}{'无':8}未配置")
            continue
        if not pc.get("api_key"):
            pc["api_key"] = "none"      # 本地模型随便填，占位
        try:
            url, payload, headers = BUILDERS[spec["api_style"]](
                spec, pc, b64, "这是什么颜色", cfg)
            data = _post(url, payload, headers, timeout=25)
            txt = _extract(spec, data)
            print(f"{name:12}{'有':8}可用 → {txt[:28]}")
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "ignore")
            except Exception:
                pass
            if e.code in (401, 403):
                print(f"{name:12}{'有':8}key 无效（{e.code}）")
            elif e.code in (404, 400):
                print(f"{name:12}{'有':8}接口/模型名不对（{e.code}）{body[:60]}")
            else:
                print(f"{name:12}{'有':8}服务端拒绝（{e.code}）{body[:50]}")
        except Exception as e:
            print(f"{name:12}{'有':8}连不上（{type(e).__name__}）")
    print()


def cmd_test(path, provider=None):
    cfg = load_config()
    try:
        name, spec, pc = resolve(cfg, provider)
    except ValueError as e:
        print(e)
        return 1
    print(f"平台：{name}（{spec['label']}）  模型：{pc['model']}")
    print(f"图片：{path}")
    txt = review_image(path, cfg, provider)
    if txt:
        print(f"\n结果：{txt}")
        return 0
    print("\n没拿到结果，看上面的报错信息。")
    return 1


def main():
    ap = argparse.ArgumentParser(description="AI 识图复查（多平台）")
    ap.add_argument("--list", action="store_true", help="列出可选平台")
    ap.add_argument("--setup", action="store_true", help="交互配置")
    ap.add_argument("--show", action="store_true", help="显示当前配置")
    ap.add_argument("--test", metavar="图片", help="用当前平台识别一张图")
    ap.add_argument("--probe", action="store_true", help="逐个平台自检（连通性/密钥/模型名）")
    ap.add_argument("--provider", help="临时指定平台，不写进配置")
    a = ap.parse_args()

    if a.list:
        cmd_list()
        return 0
    if a.setup:
        return cmd_setup()
    if a.show:
        cmd_show()
        return 0
    if a.probe:
        cmd_probe()
        return 0
    if a.test:
        return cmd_test(a.test, a.provider)

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

def list_models(provider=None, cfg=None):
    """列出该平台账号可用的模型（只有部分平台支持 /models 接口）"""
    cfg = cfg or load_config()
    name, spec, pc = resolve(cfg, provider)
    base = pc["base_url"]
    if "/chat/completions" in base:
        url = base.split("/chat/completions")[0] + "/models"
    elif base.endswith("/v1"):
        url = base + "/models"
    else:
        url = base.rstrip("/") + "/models"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {pc['api_key']}",
                      "Content-Type": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    items = data.get("data") or data.get("models") or []
    out = []
    for it in items:
        if isinstance(it, str):
            out.append((it, ""))
        else:
            out.append((it.get("id", ""), it.get("domain", "") or it.get("type", "")))
    return out
