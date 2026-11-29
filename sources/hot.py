"""AI 热点扫描：GitHub Trending + Hacker News，给「爆点脚本」当选题素材。

两个来源各自 try/except 隔离：一个挂了不影响另一个，都挂了也只是少了
「蹭今天正在发生的事」的机会——热点素材是锦上添花，不是必需品。
"""

from __future__ import annotations

import re
from typing import Any

import requests

from core.console import safe_print
from core.models import HotItem, RepoItem
from sources import github_trending

HN_API = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30"
HN_TIMEOUT = 20

# AI 相关关键词，大小写不敏感。多数词做子串匹配（要命中 ChatGPT、agentic、
# mcp-server、大模型这类复合词/中文词），但 ``ai`` 和 ``rag`` 例外：它们做
# 子串会把 ``chair``、``storage``、``average`` 全捞进来，只能按词边界匹配。
AI_KEYWORDS = (
    "ai", "llm", "agent", "gpt", "claude", "gemini", "rag", "diffusion",
    "transformer", "model", "mcp", "copilot", "cursor", "vllm", "whisper",
    "openai", "anthropic", "llama", "sora", "aigc",
    "大模型", "人工智能", "机器学习", "深度学习", "智能体", "多模态",
)
_WORD_BOUNDARY_KEYWORDS = ("ai", "rag")

_SUBSTR_RE = re.compile(
    "|".join(
        re.escape(word)
        for word in AI_KEYWORDS
        if word not in _WORD_BOUNDARY_KEYWORDS
    ),
    re.IGNORECASE,
)
_WORD_RE = re.compile(
    r"\b(?:"
    + "|".join(re.escape(word) for word in _WORD_BOUNDARY_KEYWORDS)
    + r")\b",
    re.IGNORECASE,
)


def is_ai_related(*texts: str) -> bool:
    """任一段文本命中关键词即算 AI 相关。"""
    for text in texts:
        if not text:
            continue
        if _SUBSTR_RE.search(text) or _WORD_RE.search(text):
            return True
    return False


def from_trending(repos: list[RepoItem]) -> list[HotItem]:
    """从 GitHub Trending 结果里筛出 AI 相关的条目，按日增 stars 降序。"""
    items: list[HotItem] = [
        {
            "title": repo["full_name"],
            "url": repo["url"],
            "source": "GitHub Trending",
            "heat": repo["stars_today"],
            "heat_label": f"日增 {repo['stars_today']}⭐",
            "why": repo["description"],
        }
        for repo in repos
        if is_ai_related(repo["full_name"], repo["description"], repo["language"])
    ]
    items.sort(key=lambda item: item["heat"], reverse=True)
    return items


def from_hn(hits: list[dict[str, Any]]) -> list[HotItem]:
    """从 HN Algolia 的 hits 里筛出 AI 相关的条目，按 points 降序。"""
    items: list[HotItem] = []
    for hit in hits:
        title = str(hit.get("title") or "").strip()
        if not title:
            continue
        summary = str(hit.get("story_text") or hit.get("comment_text") or "")
        if not is_ai_related(title, summary):
            continue
        points = hit.get("points") or 0
        url = str(hit.get("url") or "").strip() or (
            f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        )
        items.append(
            {
                "title": title,
                "url": url,
                "source": "Hacker News",
                "heat": points,
                "heat_label": f"HN {points} 分",
                "why": "",
            }
        )
    items.sort(key=lambda item: item["heat"], reverse=True)
    return items


def fetch_github(limit: int = 30) -> list[HotItem]:
    """复用 Trending 采集，再按关键词过滤。"""
    repos: list[RepoItem] = github_trending.fetch(limit)
    return from_trending(repos)


def fetch_hn() -> list[HotItem]:
    resp = requests.get(HN_API, timeout=HN_TIMEOUT)
    resp.raise_for_status()
    return from_hn(resp.json().get("hits") or [])


def collect() -> list[HotItem]:
    """两个来源都扫一遍，各自隔离失败，合并后按热度降序。"""
    items: list[HotItem] = []
    try:
        github_items = fetch_github()
        safe_print(f"  GitHub Trending 命中 AI 相关 {len(github_items)} 条")
        items.extend(github_items)
    except Exception as exc:  # noqa: BLE001 — 一个来源挂了不影响另一个
        safe_print(f"  GitHub Trending 抓取失败：{exc}")
    try:
        hn_items = fetch_hn()
        safe_print(f"  Hacker News 命中 AI 相关 {len(hn_items)} 条")
        items.extend(hn_items)
    except Exception as exc:  # noqa: BLE001
        safe_print(f"  Hacker News 抓取失败：{exc}")
    items.sort(key=lambda item: item["heat"], reverse=True)
    return items


def format_fuel(items: list[HotItem], limit: int = 8) -> str:
    """把热点排成给 prompt 用的素材文本。"""
    lines = []
    for item in items[:limit]:
        line = f"- {item['title']}（{item['source']}，{item['heat_label']}）"
        if item["why"]:
            line += f"：{item['why']}"
        lines.append(line)
    return "\n".join(lines)
