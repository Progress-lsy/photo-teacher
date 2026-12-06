# -*- coding: utf-8 -*-
"""AI 识图的可选平台清单

每家只需要三样东西：接口地址、请求格式（api_style）、默认模型。
用户填自己的 key 就能用，不绑定任何一家。

注意：模型名会过期，写在这里只是默认值，用户可以在 ai_config.json 里改。
"""
from collections import OrderedDict

# api_style:
#   openai    OpenAI 兼容的 /chat/completions（国内大部分厂商、以及 Groq / DeepSeek 都支持）
#   anthropic Anthropic Messages API
#   gemini    Google Generative Language API
#   ollama    本地 Ollama（免费、离线）
PROVIDERS = OrderedDict([
    # ---------------- 国内 ----------------
    ("zhipu", {
        "label": "智谱 AI（GLM）",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        "model": "glm-4v-flash",
        "note": "有免费额度，最便宜，中文界面友好",
        "site": "https://open.bigmodel.cn",
        "keys_url": "https://open.bigmodel.cn/usercenter/proj-mgmt/apikeys",
        "billing_url": "https://open.bigmodel.cn/usercenter/financial/overview",
        "label_cn": "智谱 AI（GLM）",
        "desc": "国内。有免费额度，一张几分钱，中文认得好，新手先用它。",
    }),
    ("dashscope", {
        "label": "阿里通义千问（Qwen-VL）",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        "model": "qwen-vl-plus",
        "note": "新用户有免费额度",
        "site": "https://dashscope.console.aliyun.com",
        "keys_url": "https://bailian.console.aliyun.com/?apiKey=1",
        "billing_url": "https://bailian.console.aliyun.com/?tab=model",
        "label_cn": "阿里通义千问（Qwen-VL）",
        "desc": "国内。新用户有免费额度，识图能力不错。",
    }),
    ("moonshot", {
        "label": "月之暗面 Kimi",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://api.moonshot.cn/v1/chat/completions",
        "model": "moonshot-v1-8k-vision-preview",
        "note": "模型名可能变动，以官方文档为准",
        "site": "https://platform.moonshot.cn",
        "keys_url": "https://platform.moonshot.cn/console/api-keys",
        "billing_url": "https://platform.moonshot.cn/console/account",
        "label_cn": "月之暗面 Kimi",
        "desc": "国内。Kimi 的识图模型，模型名会变，以官网为准。",
    }),
    ("ark", {
        "label": "火山方舟（豆包）",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
        "model": "doubao-seed-2-1-lite-260915",
        "note": "模型名可以用模型 ID，也可以用 ep- 接入点编号；账号要先开通该模型",
        "site": "https://console.volcengine.com/ark",
        "keys_url": "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey",
        "billing_url": "https://console.volcengine.com/finance/",
        "label_cn": "火山方舟（豆包）",
        "desc": "国内。用 doubao-seed-2-1-lite-260915（便宜、能识图），账号要先在方舟开通该模型。",
    }),
    ("hunyuan", {
        "label": "腾讯混元",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1/chat/completions",
        "model": "hunyuan-vision",
        "note": "需要开通混元大模型服务",
        "site": "https://cloud.tencent.com/product/hunyuan",
        "keys_url": "https://console.cloud.tencent.com/hunyuan/api-key",
        "billing_url": "https://console.cloud.tencent.com/hunyuan",
        "label_cn": "腾讯混元",
        "desc": "国内。要先在腾讯云开通混元大模型服务。",
    }),
    ("baidu", {
        "label": "百度文心（千帆）",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://qianfan.baidubce.com/v2/chat/completions",
        "model": "ernie-4.5-turbo-vl",
        "note": "千帆 v2 兼容 OpenAI 格式",
        "site": "https://console.bce.baidu.com/qianfan",
        "keys_url": "https://console.bce.baidu.com/qianfan/ais/console/apiKey",
        "billing_url": "https://console.bce.baidu.com/qianfan/overview",
        "label_cn": "百度文心（千帆）",
        "desc": "国内。千帆平台，接口兼容 OpenAI 格式。",
    }),

    # ---------------- 国际 ----------------
    ("openai", {
        "label": "OpenAI（GPT-4o mini）",
        "region": "global",
        "api_style": "openai",
        "base_url": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o-mini",
        "note": "国内需代理；按张计费，比智谱贵",
        "site": "https://platform.openai.com",
        "keys_url": "https://platform.openai.com/api-keys",
        "billing_url": "https://platform.openai.com/settings/organization/billing/overview",
        "label_cn": "OpenAI（GPT-4o 迷你）",
        "desc": "国外。识图最稳，价格中等，国内要开代理。",
    }),
    ("anthropic", {
        "label": "Anthropic（Claude Haiku）",
        "region": "global",
        "api_style": "anthropic",
        "base_url": "https://api.anthropic.com/v1/messages",
        "model": "claude-3-5-haiku-latest",
        "note": "判图很准，价格中等；国内需代理",
        "site": "https://console.anthropic.com",
        "keys_url": "https://console.anthropic.com/settings/keys",
        "billing_url": "https://console.anthropic.com/settings/billing",
        "label_cn": "Anthropic（Claude Haiku）",
        "desc": "国外。判图很准，价格中等，国内要开代理。",
    }),
    ("gemini", {
        "label": "Google Gemini Flash",
        "region": "global",
        "api_style": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-2.0-flash",
        "note": "有免费额度；国内需代理",
        "site": "https://aistudio.google.com",
        "keys_url": "https://aistudio.google.com/apikey",
        "billing_url": "https://aistudio.google.com/apikey",
        "label_cn": "谷歌 Gemini Flash",
        "desc": "国外。有免费额度，国内要开代理。",
    }),
    ("groq", {
        "label": "Groq（Llama 视觉）",
        "region": "global",
        "api_style": "openai",
        "base_url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "meta-llama/llama-4-scout-17b-16e-instruct",
        "note": "速度快、有免费额度；国内需代理",
        "site": "https://console.groq.com",
        "keys_url": "https://console.groq.com/keys",
        "billing_url": "https://console.groq.com/settings/billing",
        "label_cn": "Groq（Llama 视觉）",
        "desc": "国外。速度最快，有免费额度，国内要开代理。",
    }),
    ("deepseek", {
        "label": "DeepSeek（deepseek-flash）",
        "region": "cn",
        "api_style": "openai",
        "base_url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-flash",
        "vision": True,
        "note": "识图要用 deepseek-flash；deepseek-chat 是纯文本模型，传图会失败",
        "site": "https://platform.deepseek.com",
        "keys_url": "https://platform.deepseek.com/api_keys",
        "billing_url": "https://platform.deepseek.com/top_up",
        "label_cn": "深度求索 DeepSeek",
        "desc": "国内。识图必须用 deepseek-flash，写 deepseek-chat 会失败。",
    }),

    # ---------------- 本地 ----------------
    ("ollama", {
        "label": "本地 Ollama（离线、免费）",
        "region": "local",
        "api_style": "ollama",
        "base_url": "http://localhost:11434/api/chat",
        "model": "llava:7b",
        "note": "需要先装 Ollama 并 ollama pull llava；不联网、不花钱，但判断质量一般",
        "site": "https://ollama.com",
        "keys_url": "https://ollama.com/library",
        "billing_url": "https://ollama.com/download",
        "label_cn": "本地 Ollama（离线免费）",
        "desc": "装在自己电脑上，不联网不花钱，判断质量一般。",
    }),
])


def get(name):
    return PROVIDERS.get(name)


def list_by_region():
    out = {"cn": [], "global": [], "local": []}
    for k, v in PROVIDERS.items():
        out.setdefault(v["region"], []).append((k, v))
    return out
