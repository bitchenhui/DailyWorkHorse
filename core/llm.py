"""LLM 客户端：按 API Base 自动适配 Anthropic 与 OpenAI 两种接口风格。"""

from __future__ import annotations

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

    resp = requests.post(url, headers=headers, json=body, timeout=120)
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
        resp = requests.post(url, headers=headers, json=body, timeout=120)
        if _quota_exhausted(resp):
            raise RuntimeError(QUOTA_ERROR_MESSAGE)
        attempt += 1

    if resp.status_code >= 400:
        raise RuntimeError(f"LLM 调用失败 HTTP {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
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
