"""生成一期「爆点脚本」：1 个 AI 热点 × 0–1 条亲身经历，组合成攻略图文。

与 ``enrich/topic.py`` 同样的纪律：两次尝试失败即抛错，不做无人设兜底。
区别在选题的根——主题管线从人设池子里定题，这条从**当天热点**里找切入
角度，再从素材库里挑一条真实经历做「我试过」的支点：热点给流量，
亲身经历给可信度，两个都来自仓库外的真实输入，缺哪个都不许编。

第一期复盘的结论写进了 prompt：文案注水没干货、图全是文字，不符合小红书
爆款标准。所以脚本从「观点卡」升级成「攻略」——**每页必须带一个具体物**
（工具名 / 命令 / 数字 / 步骤 / 截图 / 对比表），渲染层也据此新增 4 种
卡型，截图为主、字为辅。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import llm
from core.config import PROJECT_ROOT
from core.console import safe_print
from core.models import Experience, ScriptCopy, ScriptPage, ScriptTable, TitleCandidate
from enrich.social import clean_tags, fit_title

HEADING_LIMIT = 28
VISUAL_HINT_LIMIT = 20
BODY_MIN = 20
MIN_PAGES, MAX_PAGES = 3, 5
MAX_SCRIPT_FILE_PAGES = 12
HOT_REF_LIMIT = 20
TITLE_FORMULAS = ("数字", "反常识", "对照", "身份代入", "损失规避")

# 攻略形态的页类型。旧 script.json 没有 type 字段，一律按 point 处理。
PAGE_TYPES = ("point", "screenshot", "table", "steps", "checklist")

ANGLE_LIMIT = 50           # 封面 angle 块只有两行容量
TABLE_MIN_COLUMNS, TABLE_MAX_COLUMNS = 2, 4
TABLE_MIN_ROWS, TABLE_MAX_ROWS = 3, 6
TABLE_CELL_LIMIT = 20
STEPS_MIN, STEPS_MAX = 3, 5
STEP_LIMIT = 40
ITEMS_MIN, ITEMS_MAX = 3, 5
ITEM_LIMIT = 30

# 各卡型正文的字数上限（prompt 里同款约束，解析层兜底截断）。
BODY_MAX_BY_TYPE = {
    "point": 130,
    "screenshot": 80,
    "table": 80,
    "steps": 80,
    "checklist": 80,
}

SYSTEM_PROMPT = (
    "你是一位中文自媒体写手，为小红书写一期「爆点攻略」图文："
    "从当天 AI 热点里找一个切入点，结合主人的亲身经历，写成能照着做的攻略。\\n"
    "这是攻略不是观点文：**每一页必须带一个具体物**——工具名、命令、数字、"
    "步骤、截图或对比表；禁止纯观点页。写完自检：没有具体物的页删掉重写。\\n"
    "命令、按钮名、设置项、价格、数字、模型名只能来自 experiences.md 或 "
    "SCRIPT_EXTRA_NUMBERS（「主人给定的补充数字」）。素材库没有的具体物，"
    "用动作描述代替，例如「在 CC Switch 里切到对应供应商」。\\n"
    "输出前自检：逐条检查 steps、items 和 table 的每个单元格，"
    "发现没有素材依据的命令或数字就改成动作描述。\\n"
    "素材库条目里标「待补」或「待主人补」的字段视为没有信息，不能据此写结论。\\n"
    "要求：\\n"
    "1. 必须选 **1 个热点 × 0–1 条素材库条目** 作为组合；素材库为空时"
    "允许只用热点，此时 experience_id 置 null，且**不得编造亲身经历**\\n"
    f"2. topic：本期脚本的一句话主题；angle：切入角度的一句话表述"
    "（为什么从这个热点切入、对读者意味着什么），不超过 "
    f"{ANGLE_LIMIT} 字（封面只有两行容量）\\n"
    "3. hot_ref：所选热点的标题，不超过 20 字，短标题照抄，超过时提炼核心信息\\n"
    "4. experience_id：所选素材条目的 id，或 null；引用了素材的那一页"
    "在 pages 里也带上相同的 experience_id\\n"
    "5. cover_image：封面配图路径，仅当主人给定或素材截图适合当封面时填"
    "（相对仓库的路径，如 assets/screenshots/xxx.png），没有就置 null\\n"
    "6. titles：3 个标题候选，每个 10–20 字（含标点），完整通顺的短句，"
    "有具体信息量；不堆砌 emoji，不用「震惊」「速看」这类标题党用语；"
    "formula 从这些里选：数字｜反常识｜对照｜身份代入｜损失规避\\n"
    f"7. hook：开场导语 40–60 字，口语但不浮夸，把读者带进话题\\n"
    f"8. pages：{MIN_PAGES}–{MAX_PAGES} 页，按递进排列，结构上至少 1 页"
    " type=screenshot 或 table、至少 1 页 type=steps 或 checklist。"
    f"每页 heading 不超过 {HEADING_LIMIT} 字，另按 type 给出载荷：\\n"
    "   - type=point：纯观点页，body 60–130 字，口语化、有具体信息或例子"
    "（能用别的卡型就别用 point）\\n"
    "   - type=screenshot：截图页，body 不超过 80 字；"
    "image 填截图路径（相对仓库，如 assets/screenshots/xxx.png），该页"
    " experience_id 对应素材有截图时可以不填 image（自动使用），页级 image 优先\\n"
    "   - type=table：对比表页，body 不超过 80 字；table 给"
    f" columns（{TABLE_MIN_COLUMNS}–{TABLE_MAX_COLUMNS} 列）与"
    f" rows（{TABLE_MIN_ROWS}–{TABLE_MAX_ROWS} 行），每个单元格不超过"
    f" {TABLE_CELL_LIMIT} 字\\n"
    f"   - type=steps：步骤页，body 不超过 80 字；steps 给 {STEPS_MIN}–"
    f"{STEPS_MAX} 步，每步不超过 {STEP_LIMIT} 字，写清可执行的动作；"
    "有素材依据时可写具体命令、按钮名或设置项\\n"
    f"   - type=checklist：清单页，body 不超过 80 字；items 给 {ITEMS_MIN}–"
    f"{ITEMS_MAX} 条，每条不超过 {ITEM_LIMIT} 字\\n"
    "   各页只带自己 type 需要的字段，别的全删掉。visual_hint 不超过 "
    f"{VISUAL_HINT_LIMIT} 字，给制卡用的视觉提示：用哪个卡型、配哪张图"
    "（引用素材 id 或 assets 路径），没有就写「无」\\n"
    "9. closing：结尾抛给读者的互动问题，15–40 字，让人有话可答\\n"
    "10. tags：6–8 个话题词，只写词本身不要 # 号，覆盖热点领域与目标人群\\n"
    "11. 文风纪律：禁用空话词——「很多人」「越来越」「不难发现」「值得思考」"
    "「在我看来」「或许」「一定程度上」一个都不许出现；每页形容词不超过 2 个\\n"
    "12. 数字纪律：正文里的数字只能来自素材库或「主人给定的补充数字」一节，"
    "那两处没有的数字一律不写\\n"
    "13. 人设说什么就是什么：不编造人设与素材库之外的经历、数据与断言；"
    "热点素材只作引入参考，不得声称其为实时数据\\n"
    "14. 只输出 JSON 对象，不要代码块、不要解释：\\n"
    '{"topic":"...","angle":"...","hot_ref":"...",'
    '"experience_id":"...或null","cover_image":"...或null",'
    '"titles":[{"text":"...","formula":"数字"}],'
    '"hook":"...",'
    '"pages":[{"type":"screenshot","heading":"...","body":"...",'
    '"image":"...或null","table":{"columns":["..."],"rows":[["..."]]},'
    '"steps":["..."],"items":["..."],'
    '"visual_hint":"...","experience_id":"...或null"}],'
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


_HIGHLIGHT = re.compile(r"\*\*([^*]+)\*\*")


def _parse_highlights(text: str) -> tuple[str, list[tuple[int, int]]]:
    """剥掉成对标记，区间以折叠空白后的纯文本为准。"""
    marked = " ".join(text.split())
    plain = ""
    spans = []
    offset = 0
    for match in _HIGHLIGHT.finditer(marked):
        plain += marked[offset:match.start()]
        keyword = match[1].strip()
        # 哨兵保留关键词前面的分隔空格，左边的空白仍按正文规则去除。
        if keyword:
            leading = match[1][:len(match[1]) - len(match[1].lstrip())]
            start = len(" ".join((plain + leading + "X").split())) - 1
            spans.append((start, start + len(keyword)))
        plain += match[1]
        offset = match.end()
    plain += marked[offset:]
    return " ".join(plain.split()), spans


def _clip_highlights(spans: list[tuple[int, int]], length: int) -> list[tuple[int, int]]:
    return [(start, min(end, length)) for start, end in spans if start < length]


def _clean_image_fit(raw: object) -> str:
    return raw if isinstance(raw, str) and raw in ("contain", "cover-top") else ""


def _clean_titles(raw: object) -> list[TitleCandidate]:
    titles: list[TitleCandidate] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        plain, highlights = _parse_highlights(str(item.get("text") or ""))
        text = fit_title(plain)
        if not text:
            continue
        formula = str(item.get("formula") or "").strip()
        if formula not in TITLE_FORMULAS:
            formula = ""
        title: TitleCandidate = {"text": text, "formula": formula}
        if not titles and (spans := _clip_highlights(highlights, len(text))):
            title["highlights"] = spans
        titles.append(title)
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


def _clean_image(raw: object) -> str:
    """页级/封面图片路径：文件不存在就置空并记日志，不算失败。

    图片是主人后补的素材（放 ``assets/screenshots/``）：LLM 抄错路径、或
    图还没放进去，都不该让整期脚本作废——渲染层按无图排版即可。路径存在
    与否在这里一次判完，渲染层不再猜。
    """
    value = " ".join(str(raw or "").split())
    if not value or value.lower() == "null":
        return ""
    path = Path(value)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not path.is_file():
        safe_print(f"  image 路径不存在，置空：{value}")
        return ""
    return value


def _clean_table(raw: object) -> tuple[ScriptTable | None, str | None]:
    """规整对比表：结构缺到没法画（缺 columns/rows、条数不足）返回问题描述。

    可就地修正的越界（列超 4、行超 6、单元格超字）直接截断——表是模型
    排的，列宽渲染层自己算，没必要为多一列重试一整单。
    """
    if not isinstance(raw, dict):
        return None, "table 不是对象"
    columns = [
        " ".join(str(c or "").split())
        for c in (raw.get("columns") or [])
        if str(c or "").strip()
    ]
    columns = [c[:TABLE_CELL_LIMIT] for c in columns]
    rows_raw = raw.get("rows")
    if not isinstance(rows_raw, list):
        return None, "table 缺 rows"
    rows: list[list[str]] = []
    for row in rows_raw:
        if not isinstance(row, list):
            return None, "table 的行不是数组"
        cells = [
            " ".join(str(c or "").split())[:TABLE_CELL_LIMIT]
            for c in row[: len(columns) or None]
        ]
        # 列数不齐的行按列数补齐/截断，画出来才是整齐的网格。
        cells = (cells + [""] * len(columns))[: len(columns)]
        rows.append(cells)
    if len(columns) < TABLE_MIN_COLUMNS:
        return None, f"table 列数不足 {TABLE_MIN_COLUMNS}"
    if len(rows) < TABLE_MIN_ROWS:
        return None, f"table 行数不足 {TABLE_MIN_ROWS}"
    return (
        {"columns": columns[:TABLE_MAX_COLUMNS], "rows": rows[:TABLE_MAX_ROWS]},
        None,
    )


def _clean_lines(
    raw: object, minimum: int, maximum: int, per_line_limit: int
) -> tuple[list[str] | None, str | None]:
    """steps / items 共用的清洗：非列表或条数不足返回问题描述，
    超上限截断、超字数截断——都是可就地修正的越界，不必重试整单。"""
    if not isinstance(raw, list):
        return None, "字段不是数组"
    lines = [" ".join(str(s or "").split()) for s in raw]
    lines = [line for line in lines if line]
    lines = [line[:per_line_limit] for line in lines]
    if len(lines) < minimum:
        return None, f"条数不足 {minimum}"
    return lines[:maximum], None


def _clip_body(body: str, limit: int) -> str:
    if len(body) <= limit:
        return body
    prefix = body[:limit - 1].rstrip()
    ends = list(re.finditer(r'[。！？!?]|\.(?=\s)', prefix))
    if ends:
        prefix = prefix[:ends[-1].end()]
    return prefix.rstrip("，、；：,;:") + "…"


def _clean_pages(
    raw: object, allowed: set[str], max_pages: int,
) -> tuple[list[ScriptPage], list[str]]:
    pages: list[ScriptPage] = []
    problems: list[str] = []
    for position, item in enumerate(raw if isinstance(raw, list) else [], start=1):
        if not isinstance(item, dict):
            continue
        heading, highlights = _parse_highlights(str(item.get("heading") or ""))
        body = " ".join(str(item.get("body") or "").split())
        page_type = str(item.get("type") or "point").strip().lower()
        if page_type not in PAGE_TYPES:
            safe_print(f"  未知页类型 {page_type}，按 point 处理")
            page_type = "point"
        # 观点页的正文就是内容本身，20 字下限拦的是空话页；攻略卡型的
        # 内容在载荷（表/步骤/清单/截图）里，正文只是引导，非空即可。
        body_min = BODY_MIN if page_type == "point" else 1
        if not heading or len(body) < body_min:
            continue

        page: ScriptPage = {
            "heading": heading[:HEADING_LIMIT],
            "body": _clip_body(body, BODY_MAX_BY_TYPE[page_type]),
            "visual_hint": " ".join(
                str(item.get("visual_hint") or "").split()
            )[:VISUAL_HINT_LIMIT],
            "experience_id": _clean_id(item.get("experience_id"), allowed),
        }
        # 稀疏存储：point 页不写 type，空载荷不写字段——旧 JSON 往返逐字节
        # 不变，script.json 里也不挂渲染层不认的空键。
        if page_type != "point":
            page["type"] = page_type

        if spans := _clip_highlights(highlights, len(page["heading"])):
            page["heading_highlights"] = spans
        if image_fit := _clean_image_fit(item.get("image_fit")):
            page["image_fit"] = image_fit
        image = _clean_image(item.get("image"))
        if image:
            if page_type == "screenshot":
                page["image"] = image
            else:
                # 别的卡型带 image 是模型笔误：丢弃并记日志。
                safe_print(
                    f"  第 {position} 页不是 screenshot 型，忽略其 image 字段"
                )

        if page_type == "table":
            table, problem = _clean_table(item.get("table"))
            if problem:
                problems.append(f"第 {position} 页 type=table 的 {problem}")
            else:
                page["table"] = table
        elif page_type in ("steps", "checklist"):
            minimum = STEPS_MIN if page_type == "steps" else ITEMS_MIN
            maximum = STEPS_MAX if page_type == "steps" else ITEMS_MAX
            limit = STEP_LIMIT if page_type == "steps" else ITEM_LIMIT
            lines, problem = _clean_lines(
                item.get("steps" if page_type == "steps" else "items"),
                minimum,
                maximum,
                limit,
            )
            if problem:
                problems.append(f"第 {position} 页 type={page_type} 的 {problem}")
            else:
                page["steps" if page_type == "steps" else "items"] = lines

        pages.append(page)
    if len(pages) > max_pages:
        safe_print(f"WARNING: 脚本正文共 {len(pages)} 页，超过上限，仅保留前 {max_pages} 页")
    return pages[:max_pages], problems


def parse_script(
    raw: str, experiences: list[Experience] | None = None, topic_override: str = "",
    *, max_pages: int = MAX_PAGES,
) -> ScriptCopy:
    """解析并校验模型返回的一期脚本，任何关键件缺失都算整单失败。"""
    data = _load_object(raw)
    allowed = {exp["id"] for exp in experiences or []}

    topic = " ".join(str(data.get("topic") or "").split())
    angle = " ".join(str(data.get("angle") or "").split())
    hot_ref = " ".join(str(data.get("hot_ref") or "").split()) or topic_override
    experience_id = _clean_id(data.get("experience_id"), allowed)
    cover_image = _clean_image(data.get("cover_image"))
    titles = _clean_titles(data.get("titles"))
    hook = " ".join(str(data.get("hook") or "").split())
    pages, page_problems = _clean_pages(data.get("pages"), allowed, max_pages)
    closing = " ".join(str(data.get("closing") or "").split())
    tags = clean_tags(data.get("tags"))

    problems = list(page_problems)
    if not topic:
        problems.append("缺 topic")
    if not angle:
        problems.append("缺 angle")
    if not hot_ref:
        problems.append("缺 hot_ref")
    elif len(hot_ref) > HOT_REF_LIMIT:
        problems.append(f"hot_ref 超过 {HOT_REF_LIMIT} 字")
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
        angle=angle[:ANGLE_LIMIT],
        hot_ref=hot_ref,
        experience_id=experience_id,
        titles=titles,
        hook=hook,
        pages=pages,
        closing=closing,
        tags=tags,
        cover_image=cover_image,
        image_fit=_clean_image_fit(data.get("image_fit")),
    )


def _experience_digest(experiences: list[Experience]) -> str:
    lines = []
    for exp in experiences:
        line = f"- id={exp['id']}｜场景：{exp['场景']}｜结果：{exp['结果']}"
        if exp["教训或结论"]:
            line += f"｜结论：{exp['教训或结论']}"
        lines.append(line)
    return "\n".join(lines)


def _numbers_from_experiences(experiences: list[Experience]) -> str:
    """素材库里可写进正文的数字：从结果与结论里原样摘出来。

    数字纪律的另一半：素材库之外的数字（热点热度标签除外，那只是引入
    参考）一律不写。给模型一份「可用数字」清单，比只给一条禁令可执行。
    """
    numbers: list[str] = []
    for exp in experiences:
        for field in (exp["结果"], exp["教训或结论"]):
            for match in re.findall(r"[0-9]+(?:\.[0-9]+)?%?", field or ""):
                if match not in numbers:
                    numbers.append(match)
    return "、".join(numbers)


def _build_user_prompt(
    persona: str,
    hot_fuel: str,
    experiences: list[Experience],
    avoid: str,
    extra_numbers: str = "",
    topic_override: str = "",
) -> str:
    sections = [f"=== 人设 ===\n{persona}", "=== 今日安排 ==="]
    if topic_override:
        sections.append(
            f"=== 主人指定的热点/角度 ===\n{topic_override}\n"
            "以主人指定的内容为本期热点或切入角度，20 字以内时 hot_ref 照抄这句话；不要写热点缺位，超长时概括到 20 字以内。"
        )
    elif hot_fuel:
        sections.append(f"=== 今日热点素材（从中选 1 个，短标题照抄，超长时概括到 20 字以内） ===\n{hot_fuel}")
    else:
        sections.append("今日热点素材为空：请写一条「热点缺位」的说明性 angle，不得编造热点")
    digest = _experience_digest(experiences)
    if digest:
        sections.append(
            f"=== 素材库（可选 0–1 条，experience_id 用这里的 id） ===\n{digest}"
        )
    else:
        sections.append("=== 素材库 ===\n（空：experience_id 必须为 null，不得编造亲身经历）")
    sections.append(
        "=== 数字纪律 ===\n"
        f"素材库可用数字：{_numbers_from_experiences(experiences) or '（无）'}\n"
        f"主人给定的补充数字：{' '.join(extra_numbers.split()) or '（无）'}"
        "（没有就不写数字）"
    )
    if avoid:
        sections.append(f"=== 必须避开 ===\n这个主题最近刚发过：{avoid}")
    return "\n\n".join(sections)


def generate(
    persona: str,
    hot_fuel: str,
    experiences: list[Experience],
    avoid: str,
    extra_numbers: str = "",
    topic_override: str = "",
    pages: int | None = None,
) -> ScriptCopy:
    """按人设 + 热点 + 素材库写一期攻略脚本；两次尝试都失败就抛错。"""
    system = SYSTEM_PROMPT
    if pages is not None:
        if not MIN_PAGES <= pages <= MAX_SCRIPT_FILE_PAGES:
            raise ValueError(f"pages 应为 {MIN_PAGES}–{MAX_SCRIPT_FILE_PAGES}")
        system = system.replace(f"pages：{MIN_PAGES}–{MAX_PAGES} 页", f"pages：{pages} 页")
    user = _build_user_prompt(
        persona, hot_fuel, experiences, avoid, extra_numbers, topic_override=topic_override
    )

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            copy = parse_script(
                llm.complete(system, user), experiences, topic_override=topic_override,
                max_pages=pages or MAX_PAGES,
            )
            if pages is not None and len(copy.pages) != pages:
                raise ValueError(f"要求 {pages} 页，实际生成 {len(copy.pages)} 页")
            return copy
        except Exception as exc:  # noqa: BLE001 — 允许一次重试
            last_error = exc
            safe_print(f"  脚本内容解析失败，重试中（{attempt + 1}/2）: {exc}")

    raise RuntimeError(f"LLM 脚本内容连续失败: {last_error}")
