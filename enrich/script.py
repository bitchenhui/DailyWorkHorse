"""生成一期「爆点脚本」：1 个 AI 热点 × 0–1 条亲身经历，组合成图文脚本。

与 ``enrich/topic.py`` 同样的纪律：两次尝试失败即抛错，不做无人设兜底。
区别在选题的根——主题管线从人设池子里定题，这条从**当天热点**里找切入
角度，再从素材库里挑一条真实经历做「我试过」的支点：热点给流量，
亲身经历给可信度，两个都来自仓库外的真实输入，缺哪个都不许编。
"""

from __future__ import annotations

import json
import re

from core import llm
from core.console import safe_print
from core.models import Experience, ScriptCopy, ScriptPage, TitleCandidate
from enrich.social import clean_tags, fit_title

HEADING_LIMIT = 18
VISUAL_HINT_LIMIT = 20
BODY_MIN = 20
MIN_PAGES, MAX_PAGES = 3, 5
TITLE_FORMULAS = ("数字", "反常识", "对照", "身份代入", "损失规避")

SYSTEM_PROMPT = (
    "你是一位中文自媒体写手，为小红书写一期「爆点脚本」图文："
    "从当天 AI 热点里找一个切入点，结合主人的亲身经历，写成观点图卡。\\n"
    "要求：\\n"
    "1. 必须选 **1 个热点 × 0–1 条素材库条目** 作为组合；素材库为空时"
    "允许只用热点，此时 experience_id 置 null，且**不得编造亲身经历**\\n"
    "2. topic：本期脚本的一句话主题；angle：切入角度的一句话表述"
    "（为什么从这个热点切入、对读者意味着什么）\\n"
    "3. hot_ref：所选热点的标题，**原样照抄**输入里的热点标题\\n"
    "4. experience_id：所选素材条目的 id，或 null；引用了素材的那一页"
    "在 pages 里也带上相同的 experience_id\\n"
    "5. titles：3 个标题候选，每个 10–20 字（含标点），完整通顺的短句，"
    "有具体信息量；不堆砌 emoji，不用「震惊」「速看」这类标题党用语；"
    "formula 从这些里选：数字｜反常识｜对照｜身份代入｜损失规避\\n"
    f"6. hook：开场导语 40–60 字，口语但不浮夸，把读者带进话题\\n"
    f"7. pages：{MIN_PAGES}–{MAX_PAGES} 页，按递进排列；heading 不超过 "
    f"{HEADING_LIMIT} 字，body 60–130 字——口语化、有具体信息或例子；"
    f"visual_hint 不超过 {VISUAL_HINT_LIMIT} 字，给制卡用的视觉提示"
    "（如「素材截图位」「前后对比示意」，没有就写「无」）\\n"
    "8. closing：结尾抛给读者的互动问题，15–40 字，让人有话可答\\n"
    "9. tags：6–8 个话题词，只写词本身不要 # 号，覆盖热点领域与目标人群\\n"
    "10. 人设说什么就是什么：不编造人设与素材库之外的经历、数据与断言；"
    "热点素材只作引入参考，不得声称其为实时数据\\n"
    "11. 只输出 JSON 对象，不要代码块、不要解释：\\n"
    '{"topic":"...","angle":"...","hot_ref":"...",'
    '"experience_id":"...或null",'
    '"titles":[{"text":"...","formula":"数字"}],'
    '"hook":"...",'
    '"pages":[{"heading":"...","body":"...","visual_hint":"...",'
    '"experience_id":"...或null"}],'
    '"closing":"...","tags":["..."]}'
)


def _load_object(raw: str) -> dict:
    body = llm.strip_code_fence(raw)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", body, re.S)
        if not match:
            raise RuntimeError(f"LLM 未返回可解析 JSON: {body[:500]}")
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise RuntimeError(f"期望 JSON 对象，实际得到 {type(data).__name__}")
    return data


def _clean_titles(raw: object) -> list[TitleCandidate]:
    titles: list[TitleCandidate] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = fit_title(str(item.get("text") or ""))
        if not text:
            continue
        formula = str(item.get("formula") or "").strip()
        if formula not in TITLE_FORMULAS:
            formula = ""
        titles.append({"text": text, "formula": formula})
    return titles


def _clean_id(raw: object, allowed: set[str]) -> str | None:
    """id 不在给定列表里就置 None 并记日志——宁缺毋假。"""
    value = str(raw or "").strip()
    if not value or value.lower() == "null":
        return None
    if value not in allowed:
        if value:
            safe_print(f"  experience_id 不在素材库里，置为 null：{value}")
        return None
    return value


def _clean_pages(raw: object, allowed: set[str]) -> list[ScriptPage]:
    pages: list[ScriptPage] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        heading = " ".join(str(item.get("heading") or "").split())
        body = " ".join(str(item.get("body") or "").split())
        if not heading or len(body) < BODY_MIN:
            continue
        pages.append(
            {
                "heading": heading[:HEADING_LIMIT],
                "body": body,
                "visual_hint": " ".join(
                    str(item.get("visual_hint") or "").split()
                )[:VISUAL_HINT_LIMIT],
                "experience_id": _clean_id(item.get("experience_id"), allowed),
            }
        )
    return pages[:MAX_PAGES]


def parse_script(raw: str, experiences: list[Experience] | None = None) -> ScriptCopy:
    """解析并校验模型返回的一期脚本，任何关键件缺失都算整单失败。"""
    data = _load_object(raw)
    allowed = {exp["id"] for exp in experiences or []}

    topic = " ".join(str(data.get("topic") or "").split())
    angle = " ".join(str(data.get("angle") or "").split())
    hot_ref = " ".join(str(data.get("hot_ref") or "").split())
    experience_id = _clean_id(data.get("experience_id"), allowed)
    titles = _clean_titles(data.get("titles"))
    hook = " ".join(str(data.get("hook") or "").split())
    pages = _clean_pages(data.get("pages"), allowed)
    closing = " ".join(str(data.get("closing") or "").split())
    tags = clean_tags(data.get("tags"))

    problems = []
    if not topic:
        problems.append("缺 topic")
    if not angle:
        problems.append("缺 angle")
    if not hot_ref:
        problems.append("缺 hot_ref")
    if not titles:
        problems.append("缺可用 titles")
    if not hook:
        problems.append("缺 hook")
    if len(pages) < MIN_PAGES:
        problems.append(f"可用页不足 {MIN_PAGES} 页（{len(pages)}）")
    if not closing:
        problems.append("缺 closing")
    if len(tags) < 3:
        problems.append("话题标签不足 3 个")
    if problems:
        raise RuntimeError("LLM 脚本内容不完整：" + "；".join(problems))

    return ScriptCopy(
        topic=topic,
        angle=angle,
        hot_ref=hot_ref,
        experience_id=experience_id,
        titles=titles,
        hook=hook,
        pages=pages,
        closing=closing,
        tags=tags,
    )


def _experience_digest(experiences: list[Experience]) -> str:
    lines = []
    for exp in experiences:
        line = f"- id={exp['id']}｜场景：{exp['场景']}｜结果：{exp['结果']}"
        if exp["教训或结论"]:
            line += f"｜结论：{exp['教训或结论']}"
        lines.append(line)
    return "\n".join(lines)


def _build_user_prompt(
    persona: str, hot_fuel: str, experiences: list[Experience], avoid: str
) -> str:
    sections = [f"=== 人设 ===\n{persona}", "=== 今日安排 ==="]
    if hot_fuel:
        sections.append(f"=== 今日热点素材（从中选 1 个，hot_ref 原样抄其标题） ===\n{hot_fuel}")
    else:
        sections.append("今日热点素材为空：请写一条「热点缺位」的说明性 angle，不得编造热点")
    digest = _experience_digest(experiences)
    if digest:
        sections.append(
            f"=== 素材库（可选 0–1 条，experience_id 用这里的 id） ===\n{digest}"
        )
    else:
        sections.append("=== 素材库 ===\n（空：experience_id 必须为 null，不得编造亲身经历）")
    if avoid:
        sections.append(f"=== 必须避开 ===\n这个主题最近刚发过：{avoid}")
    return "\n\n".join(sections)


def generate(
    persona: str,
    hot_fuel: str,
    experiences: list[Experience],
    avoid: str,
) -> ScriptCopy:
    """按人设 + 热点 + 素材库写一期脚本；两次尝试都失败就抛错，不做兜底。"""
    user = _build_user_prompt(persona, hot_fuel, experiences, avoid)

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            return parse_script(
                llm.complete(SYSTEM_PROMPT, user), experiences
            )
        except Exception as exc:  # noqa: BLE001 — 允许一次重试
            last_error = exc
            safe_print(f"  脚本内容解析失败，重试中（{attempt + 1}/2）: {exc}")

    raise RuntimeError(f"LLM 脚本内容连续失败: {last_error}")
