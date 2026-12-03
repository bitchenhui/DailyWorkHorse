"""爆点脚本图卡渲染：1080×1440 竖版「封面 + 攻略页 + 互动收尾」。

视觉走「工程师的示波器」：近黑深蓝灰底、荧光青绿强调色、粗黑体标题、
每页顶部一条波形刻度线、右下角页码。与 ``topiccards`` 的暖色纸感刻意
拉开——读者一眼能分清「茶余饭后的聊天」和「仪表盘上的读数」是两个栏目。

攻略形态的页面按 ``type`` 分五种卡型：``point``（观点）、``screenshot``
（截图为主、字为辅）、``table``（深色对比表）、``steps``（竖排步骤）、
``checklist``（青绿方框清单）；封面可带 ``cover_image`` 配图。载荷不完整
的页一律退回观点卡并记日志——降级但完整，好过整期渲染失败。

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
from core.console import safe_print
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
    SCRIPT_ZEBRA,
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

# ==== 攻略卡型（screenshot / table / steps / checklist）的排版参数 ====
# 顶部小标题统一 1 行、按字数缩字号：这些卡的信息主体是图/表/清单，
# 标题只做路标，不抢版面。
CARD_HEADING_FONT = 54
CARD_HEADING_MIN_FONT = 40
# 引导正文（表格页的下方说明、步骤/清单页的引入行）。
LEDE_FONT = 34
LEDE_LINE_HEIGHT = 50
LEDE_MAX_LINES = 2
LEDE_GAP = 40

# screenshot 卡：标题 + 截图 + 图下说明整块居中；图下说明与圆角框底缘的间距。
SHOT_CARD_CAPTION_FONT = 32
SHOT_CARD_CAPTION_LINE_HEIGHT = 44
SHOT_CARD_CAPTION_MAX_LINES = 3
SHOT_CAPTION_GAP = 36

# 封面配图：标题块下方的圆角框，高度约 520px（放不下时收缩）。
COVER_IMAGE_HEIGHT = 520
COVER_IMAGE_BOTTOM = 1200
COVER_IMAGE_WITH_TITLE_MAX_LINES = 2

# table 卡。
TABLE_HEADER_FONT = 34
TABLE_CELL_FONT = 34
TABLE_CELL_MIN_FONT = 8
TABLE_CELL_PAD_X = 24
TABLE_ROW_HEIGHT = 62
TABLE_HEADER_ROW_HEIGHT = 64
TABLE_CAPTION_FONT = 32
TABLE_CAPTION_LINE_HEIGHT = 44
TABLE_CAPTION_MAX_LINES = 2
TABLE_MIN_COL_WIDTH = 120

# steps / checklist 卡。
STEP_CIRCLE_RADIUS = 26
STEP_NUMBER_FONT = 30
STEP_TEXT_FONT = 36
STEP_TEXT_LINE_HEIGHT = 50
STEP_TEXT_MAX_LINES = 2
STEP_GAP = 26
CHECKBOX_SIZE = 40
CHECKBOX_RADIUS = 8
CHECKBOX_OUTLINE = 3
ITEM_TEXT_FONT = 36
ITEM_TEXT_LINE_HEIGHT = 50
ITEM_TEXT_MAX_LINES = 2
ITEM_GAP = 26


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


def _resolve_cover_image(bundle: ScriptBundle) -> Path | None:
    """封面配图路径；脚本没给、路径为空或文件不存在都返回 None。

    解析层（``enrich/script.py``）已把不存在的路径置空，这里再判一次是
    给手改过的 script.json 兜底——渲染层不信任上游的文件系统判断。
    """
    raw = str(bundle.script.cover_image or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not path.is_file():
        safe_print(f"  cover_image 路径不存在，封面按无图排版：{raw}")
        return None
    return path


def _cover_card(bundle: ScriptBundle, total: int) -> Image.Image:
    image, draw = _canvas()
    _draw_wave(draw)
    script = bundle.script
    cover_shot = _resolve_cover_image(bundle)

    # 热点 chip：hot_ref 截断到一行，放不下就缩字号，绝不顶出画布。
    chip_text = sanitize(script.hot_ref) or "本期热点"
    chip_font = fit_font_size(
        chip_text, CONTENT_WIDTH - 64, 30, 18, bold=True
    )
    chip_width = int(text_width(chip_text, chip_font)) + 56
    chip_height = chip_font.size + 26

    # 大字钩子标题：自动按字数缩放。带封面图时最多 2 行——下面要给图
    # 留出 ~520px，3 行标题会把图挤到身份行上。
    title = sanitize(bundle.social_title)
    title_font, title_line_height = _big_title_font(
        title, ((8, 96, 132), (13, 84, 116), (20, 72, 100))
    )
    title_lines = wrap(
        title, title_font, CONTENT_WIDTH,
        max_lines=(
            COVER_IMAGE_WITH_TITLE_MAX_LINES
            if cover_shot
            else 3
        ),
        avoid_line_start=True,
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

    if cover_shot:
        # 有封面图：标题块贴顶（170），把整段竖直空间让给图。
        top = 170
    else:
        # chip + 标题 + 角度是一整块，在 170–1180 之间垂直居中：块短时上下
        # 留白对称（而不是全部堆在顶部、下半张卡空着），块长时贴顶。
        TITLE_GAP = 64
        ANGLE_GAP = 36
        block_height = (
            chip_height
            + TITLE_GAP
            + len(title_lines) * title_line_height
            + (ANGLE_GAP + len(angle_lines) * 52 if angle_lines else 0)
        )
        top = 170 + max(0, (1180 - 170 - block_height) // 2)
    TITLE_GAP = 64
    ANGLE_GAP = 36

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
        y += ANGLE_GAP + len(angle_lines) * 52

    if cover_shot:
        # 截图放在标题块下方的圆角框里：等比缩放居中，高度约 520px，
        # 标题块太长放不下时收缩高度，绝不压到身份行。
        _paste_shot(
            image, cover_shot,
            int(y) + 36, COVER_IMAGE_BOTTOM,
            framed=True,
            max_h=COVER_IMAGE_HEIGHT,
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

    source_label = "实践分享" if bundle.source_note == "手动指定" else bundle.source_note
    footer = f"{bundle.date_text} · {source_label}"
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
    image: Image.Image,
    shot_path: Path,
    top: int,
    bottom: int,
    framed: bool = False,
    max_h: int | None = None,
) -> tuple[int, int, int, int]:
    """截图等比缩放进圆角框，最大宽 900px，上下界内居中。

    ``framed=True`` 是攻略卡型的截图样式：细青绿描边 + 底部一截深色投影，
    让「图」在近黑底上立起来——截图页与封面配图用一个样式。``max_h``
    再叠一个高度上限（封面配图约 520px 用）。返回贴上去的圆角框
    ``(x, y, 宽, 高)``，调用方据此把后续内容排在框底之下。
    """
    shot = Image.open(shot_path).convert("RGB")
    max_w = min(SHOT_MAX_WIDTH, CONTENT_WIDTH)
    limit_h = max(120, bottom - top)
    if max_h is not None:
        limit_h = min(limit_h, max_h)
    scale = min(max_w / shot.width, limit_h / shot.height, 1.0)
    shot = shot.resize(
        (max(1, int(shot.width * scale)), max(1, int(shot.height * scale))),
        Image.LANCZOS,
    )
    frame_w, frame_h = shot.width + 24, shot.height + 24
    x = (WIDTH - frame_w) // 2
    y = top + max(0, (bottom - top - frame_h) // 2)

    if framed:
        # 投影感：框下方 10px 一块更深的圆角色块，只露下缘和右缘。
        ImageDraw.Draw(image).rounded_rectangle(
            (x + 6, y + 10, x + frame_w + 6, y + frame_h + 10),
            radius=22, fill="#05070d",
        )

    # 圆角：先在面板色上贴图，再用圆角蒙版整体盖回去。
    panel = Image.new("RGB", (frame_w, frame_h), SCRIPT_PANEL)
    panel.paste(shot, (12, 12))
    mask = Image.new("L", (frame_w, frame_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, frame_w, frame_h), radius=22, fill=255
    )
    image.paste(panel, (x, y), mask)

    if framed:
        ImageDraw.Draw(image).rounded_rectangle(
            (x, y, x + frame_w, y + frame_h),
            radius=22, outline=SCRIPT_ACCENT_DIM, width=2,
        )
    return x, y, frame_w, frame_h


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


def _resolve_page_image(page: ScriptPage) -> Path | None:
    """页级截图路径：``image`` 字段给了且文件存在才生效。"""
    raw = str(page.get("image") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path if path.is_file() else None


def _card_heading_font(page: ScriptPage):
    """攻略卡型统一的小标题字体：1 行、按字数缩字号，只做路标不抢版面。"""
    heading = sanitize(page["heading"]) or "（无标题）"
    return fit_font_size(
        heading, CONTENT_WIDTH, CARD_HEADING_FONT, CARD_HEADING_MIN_FONT, bold=True
    )


def _heading_height(page: ScriptPage) -> int:
    """小标题占的行高：字号 + 一截呼吸。计入整块高度才能正确居中。"""
    return int(_card_heading_font(page).size) + 16


def _draw_card_heading(
    draw: ImageDraw.ImageDraw, page: ScriptPage, top: int
) -> int:
    """在 ``top`` 处画小标题，返回标题块底部的 y。"""
    heading = sanitize(page["heading"]) or "（无标题）"
    font = _card_heading_font(page)
    _draw_mixed_line(draw, (MARGIN, top), heading, font, SCRIPT_INK)
    return top + _heading_height(page)


def _centered_block_top(block_h: int) -> int:
    """标题 + 内容整块在内容区垂直居中；块比可用高度还高时贴顶排。"""
    available = POINT_BOTTOM_LIMIT - POINT_TOP_LIMIT
    return POINT_TOP_LIMIT + max(0, (available - block_h) // 2)


def _screenshot_card(
    bundle: ScriptBundle, page: ScriptPage, shot_path: Path,
    index: int, total: int,
) -> Image.Image:
    """截图页：小标题 + 截图 + 图下说明是一个块，整块在内容区垂直居中。

    截图按扣掉标题、间距、说明之后的剩余高度等比缩放；宽截图缩完高度
    到不了卡面的 60% 也照居中排——不留图与文字之间的悬空带，那比图
    小一点更难看。说明与圆角框底缘留 36px。
    """
    image, draw = _canvas()
    _draw_wave(draw)

    # 图下说明：2–3 行，字号比观点页正文小一档——这页的主角是图。
    caption_font = load_font(SHOT_CARD_CAPTION_FONT)
    caption_lines = wrap(
        sanitize(page["body"]), caption_font, CONTENT_WIDTH,
        max_lines=SHOT_CARD_CAPTION_MAX_LINES, avoid_line_start=True,
    )
    caption_h = len(caption_lines) * SHOT_CARD_CAPTION_LINE_HEIGHT
    heading_h = _heading_height(page)

    with Image.open(shot_path) as probe:
        shot_w, shot_h = probe.width, probe.height
    # 图按剩余高度缩：标题行、间距、说明先扣掉，剩下的全是图的。
    max_img_h = max(
        120,
        (POINT_BOTTOM_LIMIT - POINT_TOP_LIMIT)
        - heading_h - HEADING_BODY_GAP - SHOT_CAPTION_GAP - caption_h,
    )
    scale = min(
        min(SHOT_MAX_WIDTH, CONTENT_WIDTH) / shot_w,
        max_img_h / shot_h,
        1.0,
    )
    frame_h = int(shot_h * scale) + 24
    block_h = heading_h + HEADING_BODY_GAP + frame_h + SHOT_CAPTION_GAP + caption_h
    top = _centered_block_top(block_h)
    _draw_card_heading(draw, page, top)

    image_top = top + heading_h + HEADING_BODY_GAP
    _, frame_y, _, frame_h = _paste_shot(
        image, shot_path, image_top, image_top + frame_h, framed=True,
    )
    _draw_mixed_lines(
        draw, (MARGIN, frame_y + frame_h + SHOT_CAPTION_GAP),
        caption_lines, caption_font, SCRIPT_BODY, SHOT_CARD_CAPTION_LINE_HEIGHT,
    )

    footer = f"{bundle.date_text} · {PLATFORM_LABEL}"
    draw.text((MARGIN, 1330), sanitize(footer), font=load_font(26), fill=SCRIPT_MUTED)
    _page_number(draw, index, total)
    return image


def _table_metrics(
    columns: list[str], rows: list[list[str]]
) -> tuple[int, list[int]]:
    """挑一个让所有单元格单行放得下的字号，列宽按内容自适应。

    返回 (字号, 各列内容宽度)。列宽按该字号下的自然宽度等比放大到铺满
    内容区——内容长的列分到的空间也多，短列不会被平均主义浪费。
    """
    available = CONTENT_WIDTH - TABLE_CELL_PAD_X * 2 * len(columns)
    for size in range(TABLE_CELL_FONT, TABLE_CELL_MIN_FONT - 1, -2):
        font = load_font(size)
        header_font = load_font(size, bold=True)
        natural = [
            math.ceil(
                max(
                    [text_width(cell, font) for cell in column_cells]
                    + [text_width(columns[i], header_font)]
                )
            )
            for i, column_cells in enumerate(zip(*rows))
        ]
        if sum(natural) <= available:
            break
    total = sum(natural)
    if not total:
        return size, [available // len(columns)] * len(columns)
    return size, [w * available // total for w in natural]


def _table_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int
) -> Image.Image:
    """对比表页：小标题 + 深色表格（青绿表头、行分隔线、极淡斑马纹）。"""
    image, draw = _canvas()
    _draw_wave(draw)

    table = page.get("table") or {}
    columns = [sanitize(c) for c in table.get("columns") or []]
    rows = [[sanitize(c) for c in row] for row in table.get("rows") or []]
    # 手改过的 JSON 列数可能不齐：按表头列数补齐/截断，网格才画得整齐。
    rows = [(row + [""] * len(columns))[: len(columns)] for row in rows]
    size, widths = _table_metrics(columns, rows)
    cell_font = load_font(size)
    header_font = load_font(size, bold=True)

    caption_font = load_font(TABLE_CAPTION_FONT)
    caption_lines = wrap(
        sanitize(page["body"]), caption_font, CONTENT_WIDTH,
        max_lines=TABLE_CAPTION_MAX_LINES, avoid_line_start=True,
    )
    # 标题 + 表格 + 说明是一个块，整块居中——标题不再钉在页顶、
    # 表格孤零零悬在中段。
    block_h = (
        _heading_height(page)
        + HEADING_BODY_GAP
        + TABLE_HEADER_ROW_HEIGHT
        + len(rows) * TABLE_ROW_HEIGHT
        + (LEDE_GAP + len(caption_lines) * TABLE_CAPTION_LINE_HEIGHT
           if caption_lines else 0)
    )
    top = _centered_block_top(block_h)
    _draw_card_heading(draw, page, top)
    table_top = top + _heading_height(page) + HEADING_BODY_GAP

    # 表头行：面板底 + 青绿粗体字，底下一行分隔线压住与数据区的界线。
    draw.rectangle(
        (MARGIN, table_top, WIDTH - MARGIN, table_top + TABLE_HEADER_ROW_HEIGHT),
        fill=SCRIPT_PANEL,
    )
    x = MARGIN
    for i, column in enumerate(columns):
        draw.text(
            (x + TABLE_CELL_PAD_X, table_top + (TABLE_HEADER_ROW_HEIGHT - size) // 2),
            column, font=header_font, fill=SCRIPT_ACCENT,
        )
        x += widths[i] + TABLE_CELL_PAD_X * 2
    header_bottom = table_top + TABLE_HEADER_ROW_HEIGHT
    draw.line(
        (MARGIN, header_bottom, WIDTH - MARGIN, header_bottom),
        fill=SCRIPT_LINE, width=2,
    )

    for r, row in enumerate(rows):
        row_top = header_bottom + r * TABLE_ROW_HEIGHT
        if r % 2 == 1:
            # 斑马纹极淡：远看只是行感，近看才察觉隔行提亮。
            draw.rectangle(
                (MARGIN, row_top, WIDTH - MARGIN, row_top + TABLE_ROW_HEIGHT),
                fill=SCRIPT_ZEBRA,
            )
        x = MARGIN
        for i, cell in enumerate(row[: len(columns)]):
            draw.text(
                (x + TABLE_CELL_PAD_X, row_top + (TABLE_ROW_HEIGHT - size) // 2),
                cell, font=cell_font, fill=SCRIPT_BODY,
            )
            x += widths[i] + TABLE_CELL_PAD_X * 2
        draw.line(
            (MARGIN, row_top + TABLE_ROW_HEIGHT, WIDTH - MARGIN,
             row_top + TABLE_ROW_HEIGHT),
            fill=SCRIPT_LINE, width=2,
        )

    if caption_lines:
        _draw_mixed_lines(
            draw, (MARGIN, header_bottom + len(rows) * TABLE_ROW_HEIGHT + LEDE_GAP),
            caption_lines, caption_font, SCRIPT_BODY, TABLE_CAPTION_LINE_HEIGHT,
        )

    footer = f"{bundle.date_text} · {PLATFORM_LABEL}"
    draw.text((MARGIN, 1330), sanitize(footer), font=load_font(26), fill=SCRIPT_MUTED)
    _page_number(draw, index, total)
    return image


def _steps_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int
) -> Image.Image:
    """步骤页：竖排步骤，每步左侧青绿圆形序号，步骤间细竖线相连。"""
    image, draw = _canvas()
    _draw_wave(draw)

    steps = [sanitize(s) for s in page.get("steps") or []]
    text_font = load_font(STEP_TEXT_FONT)
    text_x = MARGIN + STEP_CIRCLE_RADIUS * 2 + 28
    text_width_avail = WIDTH - MARGIN - text_x
    step_lines = [
        wrap(step, text_font, text_width_avail,
             max_lines=STEP_TEXT_MAX_LINES, avoid_line_start=True)
        for step in steps
    ]
    slot_heights = [
        len(lines) * STEP_TEXT_LINE_HEIGHT + STEP_GAP for lines in step_lines
    ]

    # 引导正文 + 步骤块整体在内容区垂直居中：步骤少时不悬在顶部。
    lede_font = load_font(LEDE_FONT)
    lede_lines = wrap(
        sanitize(page["body"]), lede_font, CONTENT_WIDTH,
        max_lines=LEDE_MAX_LINES, avoid_line_start=True,
    )
    block_h = (
        _heading_height(page)
        + HEADING_BODY_GAP
        + (len(lede_lines) * LEDE_LINE_HEIGHT + LEDE_GAP if lede_lines else 0)
        + sum(slot_heights) - STEP_GAP
    )
    top = _centered_block_top(block_h)
    y = _draw_card_heading(draw, page, top) + HEADING_BODY_GAP

    if lede_lines:
        y = _draw_mixed_lines(
            draw, (MARGIN, y), lede_lines, lede_font, SCRIPT_BODY, LEDE_LINE_HEIGHT
        ) + LEDE_GAP

    number_font = load_font(STEP_NUMBER_FONT, bold=True)
    circle_x = MARGIN + STEP_CIRCLE_RADIUS
    for i, (lines, slot) in enumerate(zip(step_lines, slot_heights)):
        circle_y = y + STEP_CIRCLE_RADIUS
        if i < len(steps) - 1:
            # 连接竖线：从本步圆底到下一步圆顶，步骤因此读起来是一条链。
            next_circle_y = y + slot + STEP_CIRCLE_RADIUS
            draw.line(
                (circle_x, circle_y + STEP_CIRCLE_RADIUS + 6,
                 circle_x, next_circle_y - STEP_CIRCLE_RADIUS - 6),
                fill=SCRIPT_LINE, width=2,
            )
        draw.ellipse(
            (circle_x - STEP_CIRCLE_RADIUS, circle_y - STEP_CIRCLE_RADIUS,
             circle_x + STEP_CIRCLE_RADIUS, circle_y + STEP_CIRCLE_RADIUS),
            fill=SCRIPT_ACCENT,
        )
        number = f"{i + 1}"
        number_w = text_width(number, number_font)
        draw.text(
            (circle_x - number_w / 2,
             circle_y - STEP_NUMBER_FONT * 0.62),
            number, font=number_font, fill=SCRIPT_BG,
        )
        _draw_mixed_lines(
            draw, (text_x, circle_y - STEP_TEXT_LINE_HEIGHT * 0.62),
            lines, text_font, SCRIPT_INK, STEP_TEXT_LINE_HEIGHT,
        )
        y += slot

    footer = f"{bundle.date_text} · {PLATFORM_LABEL}"
    draw.text((MARGIN, 1330), sanitize(footer), font=load_font(26), fill=SCRIPT_MUTED)
    _page_number(draw, index, total)
    return image


def _checklist_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int
) -> Image.Image:
    """清单页：每条前一个青绿描边的方框（☐ 样式），文字跟在框后。"""
    image, draw = _canvas()
    _draw_wave(draw)

    items = [sanitize(s) for s in page.get("items") or []]
    text_font = load_font(ITEM_TEXT_FONT)
    text_x = MARGIN + CHECKBOX_SIZE + 24
    text_width_avail = WIDTH - MARGIN - text_x
    item_lines = [
        wrap(item, text_font, text_width_avail,
             max_lines=ITEM_TEXT_MAX_LINES, avoid_line_start=True)
        for item in items
    ]
    slot_heights = [
        len(lines) * ITEM_TEXT_LINE_HEIGHT + ITEM_GAP for lines in item_lines
    ]

    lede_font = load_font(LEDE_FONT)
    lede_lines = wrap(
        sanitize(page["body"]), lede_font, CONTENT_WIDTH,
        max_lines=LEDE_MAX_LINES, avoid_line_start=True,
    )
    block_h = (
        _heading_height(page)
        + HEADING_BODY_GAP
        + (len(lede_lines) * LEDE_LINE_HEIGHT + LEDE_GAP if lede_lines else 0)
        + sum(slot_heights) - ITEM_GAP
    )
    top = _centered_block_top(block_h)
    y = _draw_card_heading(draw, page, top) + HEADING_BODY_GAP

    if lede_lines:
        y = _draw_mixed_lines(
            draw, (MARGIN, y), lede_lines, lede_font, SCRIPT_BODY, LEDE_LINE_HEIGHT
        ) + LEDE_GAP

    for lines, slot in zip(item_lines, slot_heights):
        # 方框与文字的首行基线对齐：框顶比文字行顶略低一档。
        box_y = y + 6
        draw.rounded_rectangle(
            (MARGIN, box_y, MARGIN + CHECKBOX_SIZE, box_y + CHECKBOX_SIZE),
            radius=CHECKBOX_RADIUS, outline=SCRIPT_ACCENT,
            width=CHECKBOX_OUTLINE,
        )
        _draw_mixed_lines(
            draw, (text_x, y), lines, text_font, SCRIPT_INK, ITEM_TEXT_LINE_HEIGHT,
        )
        y += slot

    footer = f"{bundle.date_text} · {PLATFORM_LABEL}"
    draw.text((MARGIN, 1330), sanitize(footer), font=load_font(26), fill=SCRIPT_MUTED)
    _page_number(draw, index, total)
    return image


def _content_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int
) -> Image.Image:
    """按页 type 分发到对应卡型；载荷不完整的一律退回观点卡。

    解析层已保证载荷完整，这里的退路是给手改过的 script.json 兜底：
    画一张降级但完整的卡，好过抛错让整期出不来。
    """
    page_type = str(page.get("type") or "point").strip().lower()
    if page_type == "screenshot":
        # 页级 image 优先；没有就回退到页级素材的截图。
        shot = _resolve_page_image(page) or _resolve_shot(_experience_for(bundle, page))
        if shot:
            return _screenshot_card(bundle, page, shot, index, total)
        safe_print(
            f"  screenshot 页没有可用截图（image 与素材截图都缺），退化为观点卡"
        )
    elif page_type == "table":
        table = page.get("table") or {}
        if table.get("columns") and table.get("rows"):
            return _table_card(bundle, page, index, total)
        safe_print("  table 页缺 table 载荷，退化为观点卡")
    elif page_type == "steps":
        if page.get("steps"):
            return _steps_card(bundle, page, index, total)
        safe_print("  steps 页缺 steps 载荷，退化为观点卡")
    elif page_type == "checklist":
        if page.get("items"):
            return _checklist_card(bundle, page, index, total)
        safe_print("  checklist 页缺 items 载荷，退化为观点卡")
    return _point_card(bundle, page, index, total)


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
    """笔记正文，不含标题与话题——这两样在小红书是独立输入框。

    angle 是正文的第一段（不带任何前缀标签），自然带出「为什么聊这个」，
    hook 随后把读者拉进话题。
    """
    script = bundle.script
    lines: list[str] = []
    if script.angle and script.angle != bundle.social_title:
        lines.extend([script.angle, ""])
    if script.hook:
        lines.extend([script.hook, ""])
    for index, page in enumerate(script.pages, start=1):
        lines.append(f"{index:02d}｜{page['heading']}")
        lines.append(page["body"])
        if page.get("type") == "table":
            table = page.get("table") or {}
            lines.extend("- " + "｜".join(row) for row in table.get("rows", []))
        elif page.get("type") == "steps":
            lines.extend(f"{i}. {step}" for i, step in enumerate(page.get("steps", []), 1))
        elif page.get("type") == "checklist":
            lines.extend(f"- {item}" for item in page.get("items", []))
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
        "cover_image": script.cover_image,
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
            ImageAsset(
                f"card_{len(images) + 1:02d}.png",
                _content_card(bundle, page, index + 1, total),
            )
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
