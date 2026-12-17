"""爆点脚本选题：加载人设与素材库、扫当天 AI 热点、组装 ScriptBundle。

选题优先级：显式指定（``--topic`` / workflow 手动输入框，视为「主人指定的
热点或角度」，此时不再扫热点）→ 热点扫描 + 素材库组合。无论哪条路，上一期
发过的主题都要避开——CI 会先把 gh-pages 取回 dist，各平台自己的
``meta.json`` 就在那里。

另有「两步跑法」的入口：``--script-file``（经 ``SCRIPT_FILE`` 环境变量传
进来）时不扫热点、不调 LLM，直接从 ``dist/xhs_script/script.json`` 反序列
化脚本重渲染图卡——「写脚本」和「制卡」可以交给两个 agent 分头做。
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

from core import llm
from core.config import CST, DIST_DIR
from core.console import safe_print
from core.models import Experience, ScriptBundle
from enrich import script as script_enricher
from sources import hot as hot_source
from sources.experiences import load_experiences
from sources.persona import extract_section, first_line, load_persona, previous_title

PLATFORM = "xhs_script"
FUEL_LIMIT = 8
SCRIPT_FILE_ENV = "SCRIPT_FILE"
EXTRA_NUMBERS_ENV = "SCRIPT_EXTRA_NUMBERS"


def resolve_topic() -> tuple[str, str]:
    """显式指定的热点/角度优先；没有就扫热点。返回 (指定原文, 来源备注)。"""
    override = os.environ.get("TOPIC_OVERRIDE", "").strip()
    if override:
        return override, "手动指定"
    return "", "热点扫描"


def previous_script() -> str:
    """上一期脚本的主题，用于避重；本地首跑没有站点就是空串。"""
    return previous_title(PLATFORM, DIST_DIR)


def script_file_override() -> str:
    """``--script-file`` 传入的脚本文件路径（空串表示走正常生成流程）。"""
    return os.environ.get(SCRIPT_FILE_ENV, "").strip()


def cover_identity(persona: str) -> str:
    """封面身份小字：「封面身份」小节（可选，一行、≤30 字）有实值就用它，
    否则沿用「我是谁」第一句。「我是谁」整句常超长，在封面上会被截成
    「…」，短句才是这个位置的本来用途。"""
    explicit = first_line(extract_section(persona, "封面身份"))
    return explicit or first_line(extract_section(persona, "我是谁"))


def build_script_bundle() -> ScriptBundle:
    script_file = script_file_override()
    if script_file:
        safe_print(f"从 script 文件加载脚本（不扫热点、不调 LLM）：{script_file}")
        return build_script_bundle_from_file(Path(script_file))

    safe_print("加载人设 …")
    persona = load_persona()
    identity = cover_identity(persona)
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
    started = time.monotonic()
    copy = script_enricher.generate(
        persona=persona,
        hot_fuel=hot_fuel,
        experiences=experiences,
        avoid=avoid,
        # 主人给定的补充数字（数字纪律白名单），不给就是空串。
        extra_numbers=os.environ.get(EXTRA_NUMBERS_ENV, "").strip(),
        topic_override=topic,
        pages=int(os.environ["SCRIPT_PAGES"]) if os.environ.get("SCRIPT_PAGES") else None,
    )
    # 耗时与 completion tokens（generate 内部可能重试，tokens 是最后一次
    # 响应的）：拿到这两个数，才好判断要不要用 LLM_THINKING=off 关思考。
    elapsed = time.monotonic() - started
    tokens = llm.last_completion_tokens
    usage_note = f"，completion tokens {tokens}" if tokens is not None else ""
    safe_print(f"  脚本生成完成：耗时 {elapsed:.0f}s{usage_note}")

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
        topic_override=topic,
    )


def _referenced_ids(data: dict) -> list[str]:
    """脚本数据里引用的素材 id：页面级优先（渲染实际用的就是它们），
    整期选中的那条也带上——不然反序列化校验会误把它清成 null。"""
    ids: list[str] = []

    def _add(value: object) -> None:
        text = str(value or "").strip()
        if text and text.lower() != "null" and text not in ids:
            ids.append(text)

    for page in data.get("pages") or []:
        if isinstance(page, dict):
            _add(page.get("experience_id"))
    _add(data.get("experience_id"))
    return ids


def _as_experience(raw: object) -> Experience | None:
    """把 JSON 里的素材条目规整成 Experience，缺字段补空。"""
    if not isinstance(raw, dict) or not str(raw.get("id") or "").strip():
        return None
    tags = raw.get("标签")
    return Experience(
        id=str(raw.get("id") or ""),
        日期=str(raw.get("日期") or ""),
        场景=str(raw.get("场景") or ""),
        做了什么=str(raw.get("做了什么") or ""),
        结果=str(raw.get("结果") or ""),
        教训或结论=str(raw.get("教训或结论") or ""),
        截图=str(raw.get("截图") or ""),
        标签=[t for t in (tags if isinstance(tags, list) else []) if str(t).strip()],
        status=str(raw.get("status") or "ok"),
    )


def resolve_experiences(data: dict) -> list[Experience]:
    """按脚本引用的 id 找素材条目。

    先查 ``experiences.md``——主人补了截图路径后**不用重跑脚本**，重渲染
    就能带上新截图；库里查不到的 id 再从 JSON 的 ``experiences_used``
    兜底（条目可能已被主人删改，但当时确实用过）。两边都没有的 id 交给
    反序列化校验置 null 并记日志。
    """
    fresh = load_experiences()
    by_id = {exp["id"]: exp for exp in fresh}
    fallback = [
        exp
        for exp in (_as_experience(raw) for raw in data.get("experiences_used") or [])
        if exp is not None
    ]
    resolved: list[Experience] = []
    for wanted in _referenced_ids(data):
        if wanted in by_id:
            resolved.append(by_id[wanted])
            continue
        from_json = next((exp for exp in fallback if exp["id"] == wanted), None)
        if from_json is not None:
            safe_print(f"  素材 {wanted} 已不在 experiences.md 里，用 script.json 里的快照")
            resolved.append(from_json)
        else:
            safe_print(f"  素材库里找不到 {wanted}，该页按无截图排版")
    return resolved


def bundle_from_script_data(
    data: dict, persona: str, experiences: list[Experience]
) -> ScriptBundle:
    """从 script.json 的数据重建 ScriptBundle。

    走 ``enrich/script.py`` 同一套清洗与校验：缺字段、页数不足、标题超长
    都按生成时同样的规则处理——重渲染拿到的内容与当时生成的一样干净。
    """
    raw = json.dumps(data, ensure_ascii=False)
    copy = script_enricher.parse_script(
        raw, experiences, max_pages=script_enricher.MAX_SCRIPT_FILE_PAGES,
    )
    date_text = str(data.get("date") or "").strip() or datetime.now(CST).strftime("%Y-%m-%d")
    return ScriptBundle(
        slug=f"{date_text}-xhs-script",
        date_text=date_text,
        title=copy.topic,
        alt_titles=[t["text"] for t in copy.titles],
        lede=copy.hook,
        tags=copy.tags,
        script=copy,
        experiences=experiences,
        identity=cover_identity(persona),
        disclaimer=" ".join(extract_section(persona, "免责声明").split()),
        source_note=str(data.get("source_note") or "本地重渲染"),
        topic_override=str(data.get("topic_override") or ""),
    )


def build_script_bundle_from_file(path: Path) -> ScriptBundle:
    """``--script-file`` 的落地实现：读 JSON → 重查素材 → 校验重建。"""
    if not path.is_file():
        raise SystemExit(f"script 文件不存在：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SystemExit(f"script.json 不是合法 JSON（{path}）：{exc}")
    if not isinstance(data, dict):
        raise SystemExit(f"script.json 应为 JSON 对象，实际是 {type(data).__name__}（{path}）")

    safe_print("加载人设 …")
    persona = load_persona()
    experiences = resolve_experiences(data)
    try:
        bundle = bundle_from_script_data(data, persona, experiences)
    except RuntimeError as exc:
        raise SystemExit(f"script.json 校验失败（{path}）：{exc}")
    safe_print(f"脚本已从 {path} 加载：{bundle.title}")
    return bundle
