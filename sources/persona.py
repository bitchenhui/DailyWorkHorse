"""persona.md 的读取与解析，以及 gh-pages 上一期标题的回读。

这些原本住在 ``sources/topic.py``；新增 ``xhs_script`` 管线后两条线都要用，
挪到这个公共位置，``topic.py`` 改为从这里 import，行为不变。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from core.config import DIST_DIR, PROJECT_ROOT

PERSONA_FILENAME = "persona.md"


def persona_path() -> Path:
    return PROJECT_ROOT / PERSONA_FILENAME


def load_persona(path: Path | None = None) -> str:
    """读入人设全文。这是内容管线的配置项，缺失属于配置错误，要当场炸出来。"""
    path = path or persona_path()
    if not path.is_file():
        raise SystemExit(
            f"人设文件不存在：{path}\n"
            f"先照仓库里的 {PERSONA_FILENAME} 模板填写你自己的信息，再启用这条管线"
        )
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise SystemExit(f"人设文件是空的：{path} —— 至少写一句「我是谁」")
    return text


def extract_section(text: str, name: str) -> str:
    """取 persona.md 里 ``## name`` 小节的正文；模板没写就返回空串。"""
    match = re.search(
        rf"^##\s*{re.escape(name)}\s*$\n(.*?)(?=^##\s|\Z)", text, re.M | re.S
    )
    return match.group(1).strip() if match else ""


def first_line(text: str) -> str:
    """小节正文的第一行实值，跳过说明性质的行：模板占位（「（示例…）」）
    与 Markdown 引用（作者笔记）。"""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith(">"):
            continue
        line = line.lstrip(">").strip()
        if line and not line.startswith("（示例"):
            return line
    return ""


def previous_title(platform: str, dist_root: Path | None = None) -> str:
    """gh-pages 上某个平台上一期的标题，用于自动选题避重。

    CI 会先把线上站点取回 dist，各平台的 ``meta.json`` 就在那里。按平台 key
    读各自的目录，topic 与 script 各自避开各自上一期。本地首跑没有站点、
    meta 读坏、或老站点只有 ``note.txt`` 时都返回空串——避重只是锦上添花。
    """
    sub = (dist_root or DIST_DIR) / platform
    try:
        meta = json.loads((sub / "meta.json").read_text(encoding="utf-8"))
        title = str((meta or {}).get("title") or "").strip()
        if title:
            return title
    except (OSError, ValueError):
        pass
    # 兼容只有 note.txt 的旧站点：第一行就是上一期标题。
    try:
        return (sub / "note.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""
