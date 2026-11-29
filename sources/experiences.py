"""加载 experiences.md 亲身经历素材库。

素材库是「爆点脚本」管线的根：热点谁都蹭得到，亲身经历才是这个号的
护城河。文件是主人手写的 Markdown，每个条目一个 ``## `` 小节、下面是
``key: value`` 行；只有 ``status: ok`` 的条目会被采用，``示例`` 占位条目
在加载时直接跳过。

**文件缺失不是配置错误**：素材库是要慢慢攒的，空着时管线退化为
「只用热点」，并不虚构亲身经历（那是人设禁区）。
"""

from __future__ import annotations

from pathlib import Path

from core.config import PROJECT_ROOT
from core.console import safe_print
from core.models import Experience

EXPERIENCES_FILENAME = "experiences.md"
# 值按逗号拆成列表的字段。
_LIST_FIELD = "标签"


def experiences_path() -> Path:
    return PROJECT_ROOT / EXPERIENCES_FILENAME


def _parse_entry(lines: list[str]) -> dict[str, str]:
    """把一个小节里的 ``key: value`` 行收进 dict；冒号前是键。"""
    fields: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        if key:
            fields[key] = value.strip()
    return fields


def _as_experience(fields: dict[str, str]) -> Experience:
    tags = [t.strip() for t in fields.get(_LIST_FIELD, "").split(",") if t.strip()]
    return Experience(
        id=fields.get("id", ""),
        日期=fields.get("日期", ""),
        场景=fields.get("场景", ""),
        做了什么=fields.get("做了什么", ""),
        结果=fields.get("结果", ""),
        教训或结论=fields.get("教训或结论", ""),
        截图=fields.get("截图", ""),
        标签=tags,
        status=fields.get("status", ""),
    )


def parse_experiences(text: str) -> list[Experience]:
    """解析素材库全文：``## `` 小节 → Experience，只留 status 为 ok 的条目。"""
    entries: list[Experience] = []
    skipped = 0
    section: list[str] = []

    def _flush() -> None:
        nonlocal skipped
        if not section:
            return
        experience = _as_experience(_parse_entry(section))
        section.clear()
        if experience["id"] and experience["status"] == "ok":
            entries.append(experience)
        else:
            skipped += 1

    for line in text.splitlines():
        if line.startswith("## "):
            _flush()
            continue
        section.append(line)
    _flush()

    if skipped:
        safe_print(f"  素材库跳过 {skipped} 个非 ok 条目（示例或未完成）")
    return entries


def load_experiences(path: Path | None = None) -> list[Experience]:
    """读入素材库。文件不存在返回空列表并提示——这不是配置错误。"""
    path = path or experiences_path()
    if not path.is_file():
        safe_print(f"  素材库不存在（{path}），本期只从热点取材，不虚构亲身经历")
        return []
    text = path.read_text(encoding="utf-8")
    experiences = parse_experiences(text)
    safe_print(f"  素材库加载 {len(experiences)} 条亲身经历")
    return experiences
