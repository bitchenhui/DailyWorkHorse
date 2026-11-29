"""爆点脚本选题：加载人设与素材库、扫当天 AI 热点、组装 ScriptBundle。

选题优先级：显式指定（``--topic`` / workflow 手动输入框，视为「主人指定的
热点或角度」，此时不再扫热点）→ 热点扫描 + 素材库组合。无论哪条路，上一期
发过的主题都要避开——CI 会先把 gh-pages 取回 dist，各平台自己的
``meta.json`` 就在那里。
"""

from __future__ import annotations

import os
from datetime import datetime

from core.config import CST, DIST_DIR
from core.console import safe_print
from core.models import ScriptBundle
from enrich import script as script_enricher
from sources import hot as hot_source
from sources.experiences import load_experiences
from sources.persona import extract_section, first_line, load_persona, previous_title

PLATFORM = "xhs_script"
FUEL_LIMIT = 8


def resolve_topic() -> tuple[str, str]:
    """显式指定的热点/角度优先；没有就扫热点。返回 (指定原文, 来源备注)。"""
    override = os.environ.get("TOPIC_OVERRIDE", "").strip()
    if override:
        return override, "手动指定"
    return "", "热点扫描"


def previous_script() -> str:
    """上一期脚本的主题，用于避重；本地首跑没有站点就是空串。"""
    return previous_title(PLATFORM, DIST_DIR)


def build_script_bundle() -> ScriptBundle:
    safe_print("加载人设 …")
    persona = load_persona()
    identity = first_line(extract_section(persona, "我是谁"))
    disclaimer = " ".join(extract_section(persona, "免责声明").split())

    safe_print("加载亲身经历素材库 …")
    experiences = load_experiences()

    topic, source_note = resolve_topic()
    if topic:
        safe_print(f"本期热点/角度（手动指定）：{topic}")
        hot_fuel = ""
    else:
        safe_print("未指定热点，扫描当日 AI 热点 …")
        hot_fuel = hot_source.format_fuel(hot_source.collect(), limit=FUEL_LIMIT)
        if not hot_fuel:
            safe_print("  当日没有可用热点素材，脚本仅由人设与素材库支撑")

    avoid = previous_script()
    if avoid:
        safe_print(f"本期脚本将避开上一期主题：{avoid}")

    safe_print("生成爆点脚本 …")
    copy = script_enricher.generate(
        persona=persona, hot_fuel=hot_fuel, experiences=experiences, avoid=avoid
    )

    date_text = datetime.now(CST).strftime("%Y-%m-%d")
    return ScriptBundle(
        slug=f"{date_text}-xhs-script",
        date_text=date_text,
        title=copy.topic,
        alt_titles=[t["text"] for t in copy.titles],
        lede=copy.hook,
        tags=copy.tags,
        script=copy,
        experiences=experiences,
        identity=identity,
        disclaimer=disclaimer,
        source_note=source_note,
    )
