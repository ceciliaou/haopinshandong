"""图片生成供应商适配层。

定位：图片生成与文案模型完全解耦，可以单独接入任意一家图像服务，
不影响 SILICONFLOW_API_KEY / DeepSeek 的文案链路。

配置项（环境变量或 Streamlit Secrets 同名键）：
    IMAGE_PROVIDER   供应商键名，见 PROVIDERS，默认 siliconflow
    IMAGE_API_KEY    图像服务独立密钥（缺失时才回退 SILICONFLOW_API_KEY）
    IMAGE_BASE_URL   覆盖供应商默认地址（自定义网关时用）
    IMAGE_MODEL      覆盖供应商默认模型
    IMAGE_SIZE       直接指定像素尺寸，如 1024x1536，绕过比例映射

只负责「拿到一张没有文字的图」，图上文字、尺寸裁剪、合规声明由 poster.py 完成。
"""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

PROVIDERS: dict[str, dict[str, Any]] = {
    "siliconflow": {
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "Kwai-Kolors/Kolors",
        "style": "siliconflow",
        "sizes": {"1:1": "1024x1024", "3:4": "960x1280", "9:16": "720x1280", "16:9": "1440x720"},
        # 尺寸按官方「生图模型」页的推荐值，不同模型不能混用
        "model_sizes": {
            "Kwai-Kolors/Kolors": {
                "1:1": "1024x1024",
                "3:4": "960x1280",
                "9:16": "720x1280",
                "16:9": "1440x720",
                "2.35:1": "1440x720",
            },
            "OpenMOSS-Team/MOSS-Image": {
                "1:1": "1024x1024",
                "3:4": "896x1152",
                "9:16": "768x1344",
                "16:9": "1344x768",
                "2.35:1": "1568x672",
            },
            "Qwen/Qwen-Image": {
                "1:1": "1328x1328",
                "3:4": "1472x1140",
                "9:16": "928x1664",
                "16:9": "1664x928",
                "2.35:1": "1664x928",
            },
        },
        # 各模型的专属采样参数；no_negative 表示该模型不接收 negative_prompt
        "model_params": {
            "Kwai-Kolors/Kolors": {"num_inference_steps": 20, "guidance_scale": 7.5},
            "OpenMOSS-Team/MOSS-Image": {"no_negative": True},
            "Qwen/Qwen-Image": {"num_inference_steps": 50, "cfg": 4.0},
            # FLUX 系无 CFG/负面提示词通道，只调步数
            "black-forest-labs/FLUX.1-schnell": {"no_negative": True, "num_inference_steps": 4},
            "black-forest-labs/FLUX.1-dev": {"no_negative": True, "num_inference_steps": 25},
        },
    },
    "ark": {
        "label": "火山方舟 Seedream",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seedream-3-0-t2i-250415",
        "style": "ark",
        "sizes": {"1:1": "1024x1024", "3:4": "864x1152", "9:16": "720x1280", "16:9": "1280x720"},
    },
    "zhipu": {
        "label": "智谱 CogView",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "cogview-3-flash",
        "style": "zhipu",
        "sizes": {"1:1": "1024x1024", "3:4": "864x1152", "9:16": "720x1440", "16:9": "1440x720"},
    },
    "openai": {
        "label": "OpenAI 图像",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-image-1",
        "style": "openai",
        "sizes": {"1:1": "1024x1024", "3:4": "1024x1536", "9:16": "1024x1536", "16:9": "1536x1024"},
    },
    "custom": {
        "label": "自定义（OpenAI 兼容）",
        "base_url": "",
        "model": "",
        "style": "openai",
        "sizes": {"1:1": "1024x1024", "3:4": "1024x1536", "9:16": "1024x1536", "16:9": "1536x1024"},
    },
}

NEGATIVE_PROMPT = (
    "文字, 字母, 水印, Logo, 价格牌, 证书, 奖牌, 低清晰度, 模糊, 变形, 多余物体, 错误产品"
)


class ImageProviderError(RuntimeError):
    """图像服务调用失败，消息可直接展示给用户。"""

    def __init__(self, message: str, *, code: int | None = None, provider: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.provider = provider


def provider_label(key: str) -> str:
    return PROVIDERS.get(key, {}).get("label", key)


def effective_model(provider: str, model: str = "") -> str:
    """实际生效的模型名：显式配置优先，否则用该供应商的默认模型。"""
    return (model or "").strip() or PROVIDERS.get(provider, {}).get("model", "")


def model_options(provider: str) -> list[str]:
    """该供应商在适配层里预置的常用模型，供界面下拉选择。"""
    conf = PROVIDERS.get(provider, {})
    models = list(conf.get("model_sizes", {}).keys())
    params = [m for m in conf.get("model_params", {}) if m not in models]
    default = conf.get("model", "")
    out = [default] if default else []
    for m in models + params:
        if m and m not in out:
            out.append(m)
    return out


def resolve_size(provider: str, ratio: str, override: str = "", model: str = "") -> str:
    """按比例取该供应商的合法尺寸；override 优先，其次看模型专属尺寸表。"""
    if override.strip():
        return override.strip()
    conf = PROVIDERS.get(provider, {})
    table = conf.get("model_sizes", {}).get(model) or conf.get("sizes", {})
    return table.get(ratio) or table.get("1:1") or "1024x1024"


def build_payload(provider: str, prompt: str, size: str, model: str) -> dict[str, Any]:
    style = PROVIDERS.get(provider, {}).get("style", "openai")
    if style == "siliconflow":
        # 官方参数手册：model / prompt / image_size 必填，其余为可选
        params = dict(PROVIDERS.get(provider, {}).get("model_params", {}).get(model, {}))
        payload: dict[str, Any] = {"model": model, "prompt": prompt, "image_size": size}
        if not params.pop("no_negative", False):
            payload["negative_prompt"] = NEGATIVE_PROMPT
        payload.update(params)
        return payload
    if style == "ark":
        return {
            "model": model,
            "prompt": prompt,
            "size": size,
            "response_format": "url",
            "guidance_scale": 3.0,
            "watermark": False,
        }
    if style == "zhipu":
        return {"model": model, "prompt": prompt, "size": size}
    return {"model": model, "prompt": prompt, "size": size, "n": 1}


def _decode_first_image(body: dict[str, Any]) -> tuple[bytes, str]:
    """兼容 images/ data 两种返回结构与 url / b64 两种载荷。"""
    items = body.get("images") or body.get("data") or []
    if not items:
        raise ImageProviderError("图像服务未返回图片数据")
    first = items[0]
    url = ""
    if isinstance(first, str):
        if first.startswith("http"):
            url = first
    elif isinstance(first, dict):
        url = str(first.get("url", "") or "")
    if url:
        try:
            with urlrequest.urlopen(url, timeout=60) as response:
                raw = response.read()
        except Exception as exc:  # noqa: BLE001 - 需要把网络错误统一成可读提示
            raise ImageProviderError(f"图片下载失败：{exc}") from exc
    else:
        b64 = ""
        if isinstance(first, dict):
            b64 = str(first.get("b64_json") or first.get("base64") or "")
        if not b64:
            raise ImageProviderError("图像服务未返回可用图片链接或 base64")
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        raw = base64.b64decode(b64)
    if not raw:
        raise ImageProviderError("图像服务返回空图片")
    return raw, ("image/jpeg" if raw.startswith(b"\xff\xd8") else "image/png")


def generate(
    prompt: str,
    *,
    provider: str = "siliconflow",
    api_key: str,
    base_url: str = "",
    model: str = "",
    ratio: str = "3:4",
    size_override: str = "",
    timeout: int = 120,
) -> dict[str, Any]:
    """调用图像服务，返回图片字节与调用元信息。失败抛 ImageProviderError。"""
    if not api_key.strip():
        raise ImageProviderError(
            f"未配置 IMAGE_API_KEY，无法调用 {provider_label(provider)}", provider=provider
        )
    conf = PROVIDERS.get(provider)
    if conf is None:
        raise ImageProviderError(f"未知的图像供应商：{provider}", provider=provider)
    real_model = (model or conf["model"]).strip()
    if not real_model:
        raise ImageProviderError(
            f"{provider_label(provider)} 未指定模型，请设置 IMAGE_MODEL", provider=provider
        )
    endpoint_base = (base_url or conf["base_url"]).strip().rstrip("/")
    if not endpoint_base:
        raise ImageProviderError(
            f"{provider_label(provider)} 未指定接口地址，请设置 IMAGE_BASE_URL", provider=provider
        )
    size = resolve_size(provider, ratio, size_override, real_model)
    payload = build_payload(provider, prompt, size, real_model)

    request = urlrequest.Request(
        f"{endpoint_base}/images/generations",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlrequest.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urlerror.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="ignore")[:200]
        except Exception:  # noqa: BLE001
            detail = ""
        raise ImageProviderError(
            f"{provider_label(provider)} 返回 HTTP {exc.code}：{detail or exc.reason}",
            code=exc.code,
            provider=provider,
        ) from exc
    except urlerror.URLError as exc:
        raise ImageProviderError(
            f"图像服务（{provider_label(provider)}）连接失败：{exc.reason}", provider=provider
        ) from exc
    except json.JSONDecodeError as exc:
        raise ImageProviderError("图像服务返回内容不是合法 JSON", provider=provider) from exc
    except TimeoutError as exc:
        raise ImageProviderError(f"{provider_label(provider)} 请求超时", provider=provider) from exc

    raw, mime = _decode_first_image(body)
    return {
        "bytes": raw,
        "mime": mime,
        "ext": "jpg" if mime == "image/jpeg" else "png",
        "prompt": prompt,
        "model": real_model,
        "size": size,
        "provider": provider,
        "provider_label": conf["label"],
    }


def build_prompt(product: str, facts: str, extra: str = "") -> str:
    """广告背景图提示词：只出画面，不许出字。"""
    base = (
        f"商业广告摄影画面，产品主体：{product}。"
        f"可参考的真实卖点：{facts}。"
        "自然光、干净构图、真实产品质感、适合社交媒体广告，"
        "画面中不出现任何文字、数字、Logo、认证标志、价格牌、人物正脸；"
        "不要改变产品种类和基本外观，不要编造包装或标签。"
    )
    return f"{base} 画面补充要求：{extra.strip()}" if extra.strip() else base
