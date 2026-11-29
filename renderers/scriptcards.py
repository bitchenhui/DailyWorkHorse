"""爆点脚本图卡渲染：1080×1440 竖版「封面 + 观点页 + 互动收尾」。

视觉走「工程师的示波器」：近黑深蓝灰底、荧光青绿强调色、粗黑体标题、
每页顶部一条波形刻度线、右下角页码。与 ``topiccards`` 的暖色纸感刻意
拉开——读者一眼能分清「茶余饭后的聊天」和「仪表盘上的读数」是两个栏目。

标题与热点 chip 里的英文/数字自动用强调色高亮（仓库名、数字天然是
「关键词」），这是确定性规则，不依赖猜关键词。版式纪律与其它渲染器
一致：所有绘制文本先 ``sanitize``，内容高度先测量再落位，留白落在
版面结构之外而不是卡片内部。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

from core.config import PROJECT_ROOT
from core.models import Experience, ScriptBundle, ScriptPage
from renderers.base import CopyField, ImageAsset, RenderResult
from renderers.fonts import fit_font_size, load_font, sanitize, text_width, wrap
from renderers.theme import (
    SCRIPT_ACCENT,
    SCRIPT_ACCENT_DIM,
    SCRIPT_ANGLE,
    SCRIPT_BG,
    SCRIPT_BODY,
    SCRIPT_INK,
    SCRIPT_LINE,
    SCRIPT_MUTED,
    SCRIPT_PANEL,
)

PLATFORM = "xhs_script"
PLATFORM_LABEL = "小红书·脚本"

# persona.md 没填「免责声明」时的默认文案。科技号不说「投资建议」——
# 那是行情管线的口径，这里换成对观点负责的口气。
DEFAULT_DISCLAIMER = "以上是我个人的实践和观点，有问题欢迎评论区指正。"

WIDTH = 1080
HEIGHT = 1440
MARGIN = 84
CONTENT_WIDTH = WIDTH - MARGIN * 2

# 顶部波形装饰线。
WAVE_Y = 96
WAVE_AMPLITUDE = 16
WAVE_STEP = 14

# 观点页内容块的上下界：波形线和页码占掉两头，中间留给正文。
POINT_TOP_LIMIT = 240
POINT_BOTTOM_LIMIT = HEIGHT - 200

HEADING_MAX_LINES = 2
HEADING_LINE_HEIGHT = 88
BODY_LINE_HEIGHT = 64
HEADING_BODY_GAP = 56

# 有截图的页：正文压缩到上半区，下半区给图。
SHOT_MAX_WIDTH = 900
SHOT_BODY_MAX_LINES = 5
SHOT_BODY_FONT = 38
SHOT_BODY_LINE_HEIGHT = 58

# 没截图的页：正文放大排版撑满中段。行数上限按内容区高度反推：
# 2 行小标题(176) + 间距(56) + N 行正文(72N) ≤ 上下界之间的 1000px → N ≤ 10。
PLAIN_BODY_FONT = 46
PLAIN_BODY_LINE_HEIGHT = 72
PLAIN_BODY_MAX_LINES = 10


def _canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (WIDTH, HEIGHT), SCRIPT_BG)
    return image, ImageDraw.Draw(image)


def _draw_wave(draw: ImageDraw.ImageDraw) -> None:
    """每页顶部一条「波形 + 刻度」装饰线：示波器扫描线的既视感。"""
    points = []
    x = MARGIN
    while x <= WIDTH - MARGIN:
        # 一段正弦波叠一段平线，像信号在跳。
        phase = (x - MARGIN) / 160.0
        if int((x - MARGIN) / 160.0) % 2 == 0:
            y = WAVE_Y + WAVE_AMPLITUDE * math.sin(phase * 2 * math.pi)
        else:
            y = WAVE_Y
        points.append((x, y))
        x += WAVE_STEP
    draw.line(points, fill=SCRIPT_ACCENT_DIM, width=3)
    # 刻度：波形下方一排短竖线。
    tick_x = MARGIN
    while tick_x <= WIDTH - MARGIN:
        draw.line((tick_x, WAVE_Y + 34, tick_x, WAVE_Y + 44), fill=SCRIPT_LINE, width=2)
        tick_x += 60
    draw.line(
        (MARGIN, WAVE_Y + 40, WIDTH - MARGIN, WAVE_Y + 40), fill=SCRIPT_LINE, width=2
    )


def _is_highlight(char: str) -> bool:
    """标题高亮规则：ASCII 字母与数字用强调色——仓库名、数字天然是关键词。"""
    return ("a" <= char <= "z") or ("A" <= char <= "Z") or ("0" <= char <= "9")


def _draw_mixed_line(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], line: str, font, base: str
) -> None:
    """绘制一行文本，其中 ASCII 字母/数字用强调色。"""
    x, y = xy
    run = ""
    accent = _is_highlight(line[0]) if line else False
    for char in line:
        char_accent = _is_highlight(char)
        if char_accent != accent and run:
            draw.text((x, y), run, font=font, fill=SCRIPT_ACCENT if accent else base)
            x += text_width(run, font)
            run = ""
            accent = char_accent
        run += char
    if run:
        draw.text((x, y), run, font=font, fill=SCRIPT_ACCENT if accent else base)


def _draw_mixed_lines(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], lines: list[str], font,
    base: str, line_height: int,
) -> int:
    """逐行绘制混色文本，返回下一行的 y 坐标。"""
    x, y = xy
    for line in lines:
        _draw_mixed_line(draw, (x, y), line, font, base)
        y += line_height
    return y


def _page_number(draw: ImageDraw.ImageDraw, index: int, total: int) -> None:
    text = f"{index:02d} / {total:02d}"
    font = load_font(28, bold=True)
    width = text_width(text, font)
    draw.text((WIDTH - MARGIN - width, 1330), text, font=font, fill=SCRIPT_MUTED)


def _big_title_font(text: str, tiers: tuple[tuple[int, int, int], ...]):
    """按长度分档字号：短句放大号才撑得起封面，长句缩小避免三行装不下。"""
    for max_len, size, line_height in tiers:
        if len(text) <= max_len:
            return load_font(size, bold=True), line_height
    return load_font(tiers[-1][1], bold=True), tiers[-1][2]


def _cover_card(bundle: ScriptBundle, total: int) -> Image.Image:
    image, draw = _canvas()
    _draw_wave(draw)
    script = bundle.script

    # 热点 chip：hot_ref 截断到一行，放不下就缩字号，绝不顶出画布。
    chip_text = sanitize(script.hot_ref) or "本期热点"
    chip_font = fit_font_size(
        chip_text, CONTENT_WIDTH - 64, 30, 18, bold=True
    )
    chip_width = int(text_width(chip_text, chip_font)) + 56
    chip_height = chip_font.size + 26

    # 大字钩子标题：自动按字数缩放，最多 3 行。
    title = sanitize(bundle.social_title)
    title_font, title_line_height = _big_title_font(
        title, ((8, 96, 132), (13, 84, 116), (20, 72, 100))
    )
    title_lines = wrap(
        title, title_font, CONTENT_WIDTH, max_lines=3, avoid_line_start=True
    )

    # 切入角度一句话：第二钩子，比正文亮一档。
    angle_font = load_font(34)
    angle_lines = (
        wrap(
            sanitize(script.angle), angle_font, CONTENT_WIDTH,
            max_lines=2, avoid_line_start=True,
        )
        if script.angle
        else []
    )

    # chip + 标题 + 角度是一整块，在 170–1180 之间垂直居中：块短时上下留白
    # 对称（而不是全部堆在顶部、下半张卡空着），块长时贴顶。
    TITLE_GAP = 64
    ANGLE_GAP = 36
    block_height = (
        chip_height
        + TITLE_GAP
        + len(title_lines) * title_line_height
        + (ANGLE_GAP + len(angle_lines) * 52 if angle_lines else 0)
    )
    top = 170 + max(0, (1180 - 170 - block_height) // 2)

    draw.rounded_rectangle(
        (MARGIN, top, MARGIN + chip_width, top + chip_height),
        radius=10,
        fill=SCRIPT_PANEL,
        outline=SCRIPT_ACCENT_DIM,
        width=2,
    )
    _draw_mixed_line(draw, (MARGIN + 28, top + 13), chip_text, chip_font, SCRIPT_ACCENT)

    y = _draw_mixed_lines(
        draw, (MARGIN, top + chip_height + TITLE_GAP),
        title_lines, title_font, SCRIPT_INK, title_line_height,
    )
    if angle_lines:
        _draw_mixed_lines(
            draw, (MARGIN, y + ANGLE_GAP), angle_lines, angle_font, SCRIPT_ANGLE, 52
        )

    # 一行身份小字：来自 persona「我是谁」第一句。固定在 footer 上方，
    # 作为底部锚点，与居中的标题块拉开呼吸感。
    if bundle.identity:
        identity_lines = wrap(
            sanitize(bundle.identity), load_font(28), CONTENT_WIDTH,
            max_lines=1, avoid_line_start=True,
        )
        _draw_mixed_lines(
            draw, (MARGIN, 1240), identity_lines, load_font(28), SCRIPT_MUTED, 40
        )

    footer = f"{bundle.date_text} · {bundle.source_note}"
    draw.text((MARGIN, 1330), sanitize(footer), font=load_font(26), fill=SCRIPT_MUTED)
    _page_number(draw, 1, total)
    return image


def _resolve_shot(experience: Experience | None) -> Path | None:
    """该页素材的截图路径；素材没有、路径为空或文件不存在都返回 None。"""
    if not experience or not experience["截图"]:
        return None
    path = Path(experience["截图"])
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path if path.is_file() else None


def _experience_for(
    bundle: ScriptBundle, page: ScriptPage
) -> Experience | None:
    """该页引用的素材条目。只认页级 ``experience_id``：整期选中的素材若没
    被任何页引用，就不硬塞截图——放错页的截图比没有截图更误导。"""
    wanted = page.get("experience_id")
    if not wanted:
        return None
    for experience in bundle.experiences:
        if experience["id"] == wanted:
            return experience
    return None


def _paste_shot(
    image: Image.Image, shot_path: Path, top: int, bottom: int
) -> None:
    """截图等比缩放进圆角框，最大宽 900px，上下界内居中。"""
    shot = Image.open(shot_path).convert("RGB")
    max_w = min(SHOT_MAX_WIDTH, CONTENT_WIDTH)
    max_h = max(120, bottom - top)
    scale = min(max_w / shot.width, max_h / shot.height, 1.0)
    shot = shot.resize(
        (max(1, int(shot.width * scale)), max(1, int(shot.height * scale))),
        Image.LANCZOS,
    )
    frame_w, frame_h = shot.width + 24, shot.height + 24
    x = (WIDTH - frame_w) // 2
    y = top + max(0, (bottom - top - frame_h) // 2)

    # 圆角：先在面板色上贴图，再用圆角蒙版整体盖回去。
    panel = Image.new("RGB", (frame_w, frame_h), SCRIPT_PANEL)
    panel.paste(shot, (12, 12))
    mask = Image.new("L", (frame_w, frame_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, frame_w, frame_h), radius=22, fill=255
    )
    image.paste(panel, (x, y), mask)


def _point_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int
) -> Image.Image:
    image, draw = _canvas()
    _draw_wave(draw)

    heading_font = load_font(60, bold=True)
    heading_lines = wrap(
        sanitize(page["heading"]), heading_font, CONTENT_WIDTH,
        max_lines=HEADING_MAX_LINES, avoid_line_start=True,
    )

    shot_path = _resolve_shot(_experience_for(bundle, page))
    if shot_path:
        # 有截图：正文压缩到上半区（少行数、小字号），下半区留给图。
        # heading 只在这个分支画一次——无截图分支按块居中时自己画。
        y = _draw_mixed_lines(
            draw, (MARGIN, POINT_TOP_LIMIT), heading_lines, heading_font, SCRIPT_INK,
            HEADING_LINE_HEIGHT,
        )
        body_font = load_font(SHOT_BODY_FONT)
        body_lines = wrap(
            sanitize(page["body"]), body_font, CONTENT_WIDTH,
            max_lines=SHOT_BODY_MAX_LINES, avoid_line_start=True,
        )
        y = _draw_mixed_lines(
            draw, (MARGIN, y + HEADING_BODY_GAP), body_lines, body_font, SCRIPT_BODY,
            SHOT_BODY_LINE_HEIGHT,
        )
        _paste_shot(image, shot_path, y + 40, POINT_BOTTOM_LIMIT + 30)
    else:
        # 没截图：正文放大排版，在上下界之间居中；不画占位框。
        body_font = load_font(PLAIN_BODY_FONT)
        body_lines = wrap(
            sanitize(page["body"]), body_font, CONTENT_WIDTH,
            max_lines=PLAIN_BODY_MAX_LINES, avoid_line_start=True,
        )
        block_height = (
            len(heading_lines) * HEADING_LINE_HEIGHT
            + HEADING_BODY_GAP
            + len(body_lines) * PLAIN_BODY_LINE_HEIGHT
        )
        block_y = POINT_TOP_LIMIT + max(
            0, (POINT_BOTTOM_LIMIT - POINT_TOP_LIMIT - block_height) // 2
        )
        _draw_mixed_lines(
            draw, (MARGIN, block_y), heading_lines, heading_font, SCRIPT_INK,
            HEADING_LINE_HEIGHT,
        )
        _draw_mixed_lines(
            draw,
            (MARGIN, block_y + len(heading_lines) * HEADING_LINE_HEIGHT + HEADING_BODY_GAP),
            body_lines,
            body_font,
            SCRIPT_BODY,
            PLAIN_BODY_LINE_HEIGHT,
        )

    footer = f"{bundle.date_text} · {PLATFORM_LABEL}"
    draw.text((MARGIN, 1330), sanitize(footer), font=load_font(26), fill=SCRIPT_MUTED)
    _page_number(draw, index, total)
    return image


def _closing_card(bundle: ScriptBundle, total: int) -> Image.Image:
    image, draw = _canvas()
    _draw_wave(draw)

    draw.text((MARGIN, 220), "聊一聊", font=load_font(30, bold=True), fill=SCRIPT_ACCENT)

    closing = sanitize(bundle.script.closing)
    closing_font, closing_line_height = _big_title_font(
        closing, ((12, 80, 112), (20, 68, 96), (30, 58, 84))
    )
    closing_lines = wrap(
        closing, closing_font, CONTENT_WIDTH, max_lines=3, avoid_line_start=True
    )
    y = _draw_mixed_lines(
        draw, (MARGIN, 380), closing_lines, closing_font, SCRIPT_INK, closing_line_height
    )
    draw.text((MARGIN, y + 64), "评论区聊聊你的情况", font=load_font(34, bold=True),
              fill=SCRIPT_MUTED)

    # persona 没写免责声明就用本栏目的默认文案，别落到日期上——
    # 收尾卡常驻一句「对观点负责」，读者信任感比省这一行重要。
    disclaimer = bundle.disclaimer or DEFAULT_DISCLAIMER
    y = 1240
    for line in wrap(
        sanitize(disclaimer), load_font(26), CONTENT_WIDTH,
        max_lines=2, avoid_line_start=True,
    ):
        draw.text((MARGIN, y), line, font=load_font(26), fill=SCRIPT_MUTED)
        y += 40
    _page_number(draw, total, total)
    return image


def effective_disclaimer(bundle: ScriptBundle) -> str:
    """实际使用的免责声明：persona 优先，缺省用本栏目默认文案。"""
    return bundle.disclaimer or DEFAULT_DISCLAIMER


def build_note_body(bundle: ScriptBundle) -> str:
    """笔记正文，不含标题与话题——这两样在小红书是独立输入框。"""
    script = bundle.script
    lines: list[str] = []
    if script.hook:
        lines.extend([script.hook, ""])
    if script.angle and script.angle != bundle.social_title:
        lines.extend([f"切入点：{script.angle}", ""])
    for index, page in enumerate(script.pages, start=1):
        lines.append(f"{index:02d}｜{page['heading']}")
        lines.append(page["body"])
        lines.append("")
    if script.closing:
        lines.extend([f"💬 {script.closing}", ""])
    disclaimer = effective_disclaimer(bundle)
    if disclaimer:
        lines.append(disclaimer)
    return "\n".join(lines).strip()


def build_note(bundle: ScriptBundle) -> str:
    """存档用的完整笔记：标题、正文、话题拼成一份，便于事后回看。"""
    parts = [bundle.social_title, "", build_note_body(bundle)]
    if bundle.tags:
        parts.extend(["", " ".join(f"#{tag}" for tag in bundle.tags)])
    return "\n".join(parts).strip() + "\n"


def referenced_experiences(bundle: ScriptBundle) -> list[Experience]:
    """被页面引用的素材条目（按页序去重）。

    渲染与 ``script.json`` 共用同一口径：只有页级 ``experience_id`` 引用
    的条目会被序列化/加载——没被任何页引用的素材对渲染没有意义。
    """
    seen: set[str] = set()
    out: list[Experience] = []
    for page in bundle.script.pages:
        wanted = page.get("experience_id")
        if not wanted or wanted in seen:
            continue
        for experience in bundle.experiences:
            if experience["id"] == wanted:
                out.append(experience)
                seen.add(wanted)
                break
    return out


def build_script_json(bundle: ScriptBundle) -> str:
    """把 ScriptCopy 原样序列化成 JSON 文本，另加四个编排字段。

    这是「脚本 / 制卡」两步跑法的交接物：先跑出脚本存 ``script.json``，
    改完（或补完素材截图）再用 ``--script-file`` 只重渲染图卡。
    """
    script = bundle.script
    data = {
        "topic": script.topic,
        "angle": script.angle,
        "hot_ref": script.hot_ref,
        "experience_id": script.experience_id,
        "titles": script.titles,
        "hook": script.hook,
        "pages": script.pages,
        "closing": script.closing,
        "tags": script.tags,
        "date": bundle.date_text,
        "topic_override": bundle.topic_override,
        "source_note": bundle.source_note,
        "experiences_used": referenced_experiences(bundle),
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render(bundle: ScriptBundle) -> RenderResult:
    script = bundle.script
    total = len(script.pages) + 2
    images = [ImageAsset("card_01.png", _cover_card(bundle, total))]
    for index, page in enumerate(script.pages, start=1):
        images.append(
            ImageAsset(f"card_{len(images) + 1:02d}.png", _point_card(bundle, page, index + 1, total))
        )
    images.append(ImageAsset(f"card_{len(images) + 1:02d}.png", _closing_card(bundle, total)))

    note = build_note(bundle)
    hint = f"共 {len(images)} 张图卡，按序号顺序上传，第 1 张即封面。"
    if len(bundle.alt_titles) > 1:
        hint += "\n备选标题：" + " / ".join(bundle.alt_titles[1:])

    copy_fields = [
        CopyField("标题", bundle.social_title, "小红书标题上限 20 字", rows=2),
        CopyField("正文", build_note_body(bundle), rows=14),
    ]
    if bundle.tags:
        copy_fields.append(
            CopyField(
                "话题标签",
                " ".join(f"#{tag}" for tag in bundle.tags),
                "粘贴过去只是普通文字；想进话题页得在正文末尾逐个敲 # 再从下拉里选。",
                rows=2,
            )
        )

    return RenderResult(
        platform=PLATFORM,
        platform_label=PLATFORM_LABEL,
        title=bundle.social_title,
        copy_fields=copy_fields,
        images=images,
        text_files={"note.txt": note, "script.json": build_script_json(bundle)},
        hint=hint,
        target_label="打开小红书创作服务平台",
        target_url="https://creator.xiaohongshu.com/publish/publish",
    )
