"""LLM 客户端：按 API Base 自动适配 Anthropic 与 OpenAI 两种接口风格。"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import requests

from core.config import env
from core.console import safe_print

# 瞬时故障重试：429（限流）与 5xx。两次实跑死在 429「Token Plan 用量
# 上限」上（2026-10-31 Trending、2026-11-28 Topic），其中不乏刚撞上
# 限流窗口、隔几秒就放行的瞬时 429——硬配额耗尽的 429 重试三次后仍会
# 失败，那本来就该失败。
MAX_ATTEMPTS = 3
BASE_BACKOFF_SECONDS = 2.0
# Retry-After 的上限：上游若给一个天文数字，不能把整趟运行睡死。
MAX_SLEEP_SECONDS = 60.0
# 硬配额耗尽的 429：响应体里带着「用量上限」之类的字样。这种重试毫无意义，
# 立刻抛出可读错误（2026-11-28 的 Topic 运行就是这样连续失败两次才报错的）。
QUOTA_ERROR_MESSAGE = "LLM 额度已用尽，请更换 key 或套餐"
_QUOTA_HINTS = ("用量上限", "额度", "quota", "insufficient")

# 读超时默认 120s。写死的 120s 实测不够用：glm-5.3（智谱 Coding Plan 端点）
# 默认开思考，写一期脚本一次调用约 200s、completion 1.7 万 token（1.6 万是
# reasoning），两次重试全超时。环境变量 LLM_TIMEOUT（秒，正整数）可调大，
# 本地用智谱 GLM 建议 300。
DEFAULT_TIMEOUT_SECONDS = 120
_TIMEOUT_ENV = "LLM_TIMEOUT"

# 最近一次成功响应的 completion tokens（响应里没有就是 None）。complete()
# 的返回值保持纯文本不动，调用方（sources/script.py）在生成前后打耗时与
# 用量，用来判断要不要关思考——纯诊断用途，不参与任何业务逻辑。
last_completion_tokens: int | None = None


def _timeout_seconds() -> int:
    """读 LLM_TIMEOUT（秒，正整数）：未设置或非法值都回退默认 120。"""
    raw = (os.environ.get(_TIMEOUT_ENV) or "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value <= 0:
        safe_print(
            f"  {_TIMEOUT_ENV}={raw} 不是正整数，"
            f"读超时回退默认 {DEFAULT_TIMEOUT_SECONDS}s"
        )
        return DEFAULT_TIMEOUT_SECONDS
    return value


def _thinking_disabled() -> bool:
    """LLM_THINKING=off 时对 OpenAI 兼容分支关思考（智谱 GLM 的参数）。"""
    return (os.environ.get("LLM_THINKING") or "").strip().lower() == "off"


def _completion_tokens(data: dict[str, Any]) -> int | None:
    """从响应 usage 里取 completion tokens：OpenAI 与 Anthropic 字段名都认，
    拿不到就返回 None（有些网关不带 usage）。"""
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None
    for key in ("completion_tokens", "output_tokens"):
        value = usage.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _backoff_seconds(attempt: int, retry_after: str) -> float:
    """第 attempt 次失败（从 0 起）后该睡多久。

    有 ``Retry-After`` 就遵守（封顶），否则指数退避 2s、4s。
    """
    header = (retry_after or "").strip()
    if header:
        try:
            return min(float(header), MAX_SLEEP_SECONDS)
        except ValueError:
            pass
    return min(BASE_BACKOFF_SECONDS * (2 ** attempt), MAX_SLEEP_SECONDS)


def _retryable(status_code: int) -> bool:
    return status_code == 429 or 500 <= status_code < 600


def _quota_exhausted(resp) -> bool:
    """429 且响应体含配额字样：硬配额耗尽，重试只会白等。"""
    if resp.status_code != 429:
        return False
    body = str(resp.text or "").lower()
    return any(hint in body for hint in _QUOTA_HINTS)


def is_anthropic_base(api_base: str) -> bool:
    return "anthropic" in api_base.lower()


def _extract_anthropic_text(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in data.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text") or ""
            if text:
                parts.append(text)
    if not parts:
        raise RuntimeError(f"Anthropic 响应无 text 块: {data}")
    return "\n".join(parts).strip()


def complete(system: str, user: str) -> str:
    api_key = env("LLM_API_KEY")
    api_base = env("LLM_API_BASE").rstrip("/")
    model = env("LLM_MODEL")

    # MiniMax / Anthropic 兼容：POST {base}/v1/messages
    # OpenAI 兼容：POST {base}/chat/completions
    # LLM_THINKING 只作用于 OpenAI 兼容分支：Anthropic 风格接口各家没有统一
    # 的关思考参数，本次不动。
    if is_anthropic_base(api_base):
        url = f"{api_base}/v1/messages"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": 4096,
            "temperature": 0.4,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
    else:
        url = f"{api_base}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": model,
            "temperature": 0.4,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if _thinking_disabled():
            # 智谱 GLM 的关思考参数；只加在 OpenAI 兼容分支的请求体上。
            body["thinking"] = {"type": "disabled"}

    timeout = _timeout_seconds()
    resp = requests.post(url, headers=headers, json=body, timeout=timeout)
    if _quota_exhausted(resp):
        raise RuntimeError(QUOTA_ERROR_MESSAGE)
    attempt = 0
    while _retryable(resp.status_code) and attempt < MAX_ATTEMPTS - 1:
        delay = _backoff_seconds(attempt, resp.headers.get("Retry-After") or "")
        safe_print(
            f"  LLM HTTP {resp.status_code}，{delay:.0f}s 后重试"
            f"（第 {attempt + 2}/{MAX_ATTEMPTS} 次）…"
        )
        time.sleep(delay)
        resp = requests.post(url, headers=headers, json=body, timeout=timeout)
        if _quota_exhausted(resp):
            raise RuntimeError(QUOTA_ERROR_MESSAGE)
        attempt += 1

    if resp.status_code >= 400:
        raise RuntimeError(f"LLM 调用失败 HTTP {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    global last_completion_tokens
    last_completion_tokens = _completion_tokens(data)
    try:
        if is_anthropic_base(api_base):
            return _extract_anthropic_text(data)
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, RuntimeError) as exc:
        raise RuntimeError(f"LLM 响应格式异常: {data}") from exc


def strip_code_fence(text: str) -> str:
    body = text.strip()
    if body.startswith("```"):
        body = re.sub(r"^```[a-zA-Z]*\s*", "", body)
        body = re.sub(r"\s*```$", "", body)
    return body.strip()
