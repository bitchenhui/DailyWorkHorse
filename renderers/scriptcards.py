"""爆点脚本图卡渲染：1080×1440 竖版「封面 + 攻略页 + 互动收尾」。

默认使用深色示波器排版，也可预览新版深色和浅色版式。支持观点、截图、
表格、步骤与清单卡；未知卡型或不完整的载荷按观点卡绘制。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from core.config import PROJECT_ROOT
from core.console import safe_print
from core.models import Experience, ScriptBundle, ScriptPage
from renderers.base import CopyField, ImageAsset, RenderResult
from renderers.fonts import fit_font_size, load_font, sanitize, text_width, wrap
from renderers.theme import DARK, ScriptTheme, select_script_theme

PLATFORM = "xhs_script"
PLATFORM_LABEL = "小红书·脚本"

# persona.md 没填「免责声明」时的默认文案。科技号不说「投资建议」——
# 那是行情管线的口径，这里换成对观点负责的口气。
DEFAULT_DISCLAIMER = "以上是我个人的实践和观点，有问题欢迎评论区指正。"

WIDTH = 1080
HEIGHT = 1440

# 调用方沿用这些默认主题的排版参数。
CONTENT_WIDTH = DARK.content_width
PLAIN_BODY_FONT = DARK.plain_body_font
PLAIN_BODY_MAX_LINES = DARK.plain_body_max_lines
SHOT_BODY_FONT = DARK.shot_body_font
SHOT_BODY_MAX_LINES = DARK.shot_body_max_lines
TABLE_CELL_FONT = DARK.table_cell_font


def _canvas(theme: ScriptTheme = DARK) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (WIDTH, HEIGHT), theme.background)
    return image, ImageDraw.Draw(image)


def _draw_header(draw: ImageDraw.ImageDraw, index: int, total: int, theme: ScriptTheme) -> None:
    if theme.progress:
        y = theme.progress_y
        height = theme.progress_height
        end = theme.margin + round(theme.content_width * index / total)
        draw.rounded_rectangle(
            (theme.margin, y, WIDTH - theme.margin, y + height),
            radius=height // 2, fill=theme.line,
        )
        draw.rounded_rectangle(
            (theme.margin, y, end, y + height),
            radius=height // 2, fill=theme.accent,
        )
        return

    """每页顶部一条「波形 + 刻度」装饰线：示波器扫描线的既视感。"""
    points = []
    x = theme.margin
    while x <= WIDTH - theme.margin:
        # 一段正弦波叠一段平线，像信号在跳。
        phase = (x - theme.margin) / 160.0
        if int((x - theme.margin) / 160.0) % 2 == 0:
            y = theme.wave_y + theme.wave_amplitude * math.sin(phase * 2 * math.pi)
        else:
            y = theme.wave_y
        points.append((x, y))
        x += theme.wave_step
    draw.line(points, fill=theme.accent_dim, width=3)
    # 刻度：波形下方一排短竖线。
    tick_x = theme.margin
    while tick_x <= WIDTH - theme.margin:
        draw.line((tick_x, theme.wave_y + 34, tick_x, theme.wave_y + 44), fill=theme.line, width=2)
        tick_x += 60
    draw.line(
        (theme.margin, theme.wave_y + 40, WIDTH - theme.margin, theme.wave_y + 40), fill=theme.line, width=2
    )


def _is_highlight(char: str) -> bool:
    """标题高亮规则：ASCII 字母与数字用强调色——仓库名、数字天然是关键词。"""
    return ("a" <= char <= "z") or ("A" <= char <= "Z") or ("0" <= char <= "9")


def _draw_mixed_line(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], line: str, font, base: str,
    theme: ScriptTheme = DARK,
) -> None:
    """绘制一行文本，其中 ASCII 字母/数字用强调色。"""
    if theme.block_highlights:
        draw.text(xy, line, font=font, fill=base)
        return
    x, y = xy
    run = ""
    accent = _is_highlight(line[0]) if line else False
    for char in line:
        char_accent = _is_highlight(char)
        if char_accent != accent and run:
            draw.text((x, y), run, font=font, fill=theme.accent if accent else base)
            x += text_width(run, font)
            run = ""
            accent = char_accent
        run += char
    if run:
        draw.text((x, y), run, font=font, fill=theme.accent if accent else base)


def _draw_mixed_lines(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], lines: list[str], font,
    base: str, line_height: int,
    theme: ScriptTheme = DARK,
) -> int:
    """逐行绘制混色文本，返回下一行的 y 坐标。"""
    x, y = xy
    for line in lines:
        _draw_mixed_line(draw, (x, y), line, font, base, theme=theme)
        y += line_height
    return y


def _draw_title_lines(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], lines: list[str],
    text: str, spans: list[tuple[int, int]], font, line_height: int, theme: ScriptTheme,
) -> int:
    if not theme.block_highlights:
        return _draw_mixed_lines(draw, xy, lines, font, theme.ink, line_height, theme)

    # 字体清洗会去掉部分字形，先把原始区间映射到实际绘制的纯文本。
    highlights = [
        (len(sanitize(text[:start] + "X")) - 1, len(sanitize(text[:end])))
        for start, end in spans
    ]
    clean = sanitize(text)
    offset = 0
    x, y = xy
    for line in lines:
        visible = line.removesuffix("…") if not clean.startswith(line, offset) else line
        start = clean.find(visible, offset)
        segments = []
        if start >= 0:
            offset = start + len(visible)
            for index, (left, right) in enumerate(highlights):
                a, b = max(left, start) - start, min(right, offset) - start
                if a >= b:
                    continue
                run_x = x + text_width(line[:a], font)
                keyword = line[a:b]
                end_x = x + text_width(line[:b], font)
                _, top, _, bottom = font.getbbox(line)
                draw.rounded_rectangle(
                    (run_x, y + top - 5, end_x, y + bottom + 5),
                    radius=7, fill=theme.accent if index % 2 == 0 else theme.accent2,
                )
                segments.append((run_x, keyword))
        draw.text((x, y), line, font=font, fill=theme.ink, stroke_width=theme.title_stroke)
        for run_x, keyword in segments:
            draw.text(
                (run_x, y), keyword, font=font, fill=theme.highlight_ink,
                stroke_width=theme.title_stroke,
            )
        y += line_height
    return y


def _page_number(draw: ImageDraw.ImageDraw, index: int, total: int, theme: ScriptTheme = DARK) -> None:
    text = f"{index:02d} / {total:02d}"
    font = load_font(theme.page_number_font, bold=True)
    width = text_width(text, font)
    draw.text((WIDTH - theme.margin - width, 1330), text, font=font, fill=theme.muted)


def _draw_footer(
    draw: ImageDraw.ImageDraw, bundle: ScriptBundle, index: int, total: int, theme: ScriptTheme,
) -> None:
    footer = f"{bundle.date_text} · {theme.footer_label}"
    draw.text((theme.margin, 1330), sanitize(footer), font=load_font(theme.footer_font), fill=theme.muted)
    _page_number(draw, index, total, theme=theme)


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


def _cover_card(bundle: ScriptBundle, total: int, theme: ScriptTheme = DARK) -> Image.Image:
    image, draw = _canvas(theme=theme)
    _draw_header(draw, 1, total, theme)
    script = bundle.script
    cover_shot = _resolve_cover_image(bundle)

    # 热点 chip：先缩字号，仍放不下就折行，完整保留文案。
    chip_text = sanitize(script.hot_ref) or "本期热点"
    chip_font = fit_font_size(
        chip_text, theme.content_width - 64, theme.chip_font, 18, bold=True
    )
    chip_lines = wrap(chip_text, chip_font, theme.content_width - 64)
    chip_width = int(max(text_width(line, chip_font) for line in chip_lines)) + 56
    chip_step = chip_font.size + 6
    chip_height = chip_step * len(chip_lines) + 20

    # 大字钩子标题：自动按字数缩放。带封面图时最多 2 行——下面要给图
    # 留出 ~520px，3 行标题会把图挤到身份行上。
    title = sanitize(bundle.social_title)
    title_font, title_line_height = _big_title_font(
        title, theme.title_tiers
    )
    title_lines = wrap(
        title, title_font, theme.content_width,
        max_lines=(
            theme.cover_image_with_title_max_lines
            if cover_shot
            else 3
        ),
        avoid_line_start=True,
    )

    # 切入角度一句话：第二钩子，比正文亮一档。
    angle_font = load_font(theme.angle_font)
    angle_lines = (
        wrap(
            sanitize(script.angle), angle_font, theme.content_width,
            max_lines=2, avoid_line_start=True,
        )
        if script.angle
        else []
    )

    title_gap = theme.cover_title_gap
    angle_gap = theme.cover_angle_gap
    # 标题、角度和实际展示的图片整体居中。contain 不放大小图。
    block_height = (
        chip_height + title_gap + len(title_lines) * title_line_height
        + (angle_gap + len(angle_lines) * 52 if angle_lines else 0)
    )
    start = theme.cover_shot_top
    end = theme.cover_image_bottom if bundle.identity or cover_shot else 1300
    if cover_shot:
        gap = 26 if theme.large_shots else 36
        frame = 0 if theme.large_shots else 24
        block_height += gap + frame
        shot_height = min(theme.cover_image_height, end - start - block_height)
        if not theme.large_shots or (script.image_fit or theme.image_fit) != "cover-top":
            width = theme.content_width
            if not theme.large_shots:
                width = min(width, theme.shot_max_width)
            with Image.open(cover_shot) as source:
                shot_height = min(shot_height, source.height, int(source.height * width / source.width))
        block_height += shot_height
    top = start + max(0, (end - start - block_height) // 2)

    draw.rounded_rectangle(
        (theme.margin, top, theme.margin + chip_width, top + chip_height),
        radius=theme.chip_radius,
        fill=theme.chip_fill,
        outline=theme.chip_outline,
        width=2,
    )
    _draw_mixed_lines(
        draw, (theme.margin + 28, top + 13), chip_lines, chip_font, theme.chip_ink,
        chip_step, theme=theme,
    )

    title_spans = script.titles[0].get("highlights", []) if script.titles else []
    y = _draw_title_lines(
        draw, (theme.margin, top + chip_height + title_gap), title_lines,
        bundle.social_title, title_spans, title_font, title_line_height, theme,
    )
    if angle_lines:
        _draw_mixed_lines(
            draw, (theme.margin, y + angle_gap), angle_lines, angle_font, theme.angle, 52,
            theme=theme,
        )
        y += angle_gap + len(angle_lines) * 52

    if cover_shot and shot_height > 0:
        if theme.large_shots:
            _paste_feature_shot(image, cover_shot, y + gap, shot_height, script.image_fit, theme)
        else:
            _paste_shot(
                image, cover_shot, y + gap, y + gap + shot_height + frame,
                framed=True, max_h=shot_height, theme=theme,
            )

    # 一行身份小字：来自 persona「我是谁」第一句。固定在 footer 上方，
    # 作为底部锚点，与居中的标题块拉开呼吸感。
    if bundle.identity:
        identity_lines = wrap(
            sanitize(bundle.identity), load_font(theme.identity_font), theme.content_width,
            max_lines=1, avoid_line_start=True,
        )
        _draw_mixed_lines(
            draw, (theme.margin, 1240), identity_lines, load_font(theme.identity_font), theme.muted, 40,
            theme=theme,
        )

    source_label = "实践分享" if bundle.source_note == "手动指定" else bundle.source_note
    footer = f"{bundle.date_text} · {source_label}"
    draw.text((theme.margin, 1330), sanitize(footer), font=load_font(theme.footer_font), fill=theme.muted)
    _page_number(draw, 1, total, theme=theme)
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
    theme: ScriptTheme = DARK,
) -> tuple[int, int, int, int]:
    """截图等比缩放进圆角框，最大宽 900px，上下界内居中。

    ``framed=True`` 是攻略卡型的截图样式：细青绿描边 + 底部一截深色投影，
    让「图」在近黑底上立起来——截图页与封面配图用一个样式。``max_h``
    再叠一个高度上限（封面配图约 520px 用）。返回贴上去的圆角框
    ``(x, y, 宽, 高)``，调用方据此把后续内容排在框底之下。
    """
    shot = Image.open(shot_path).convert("RGB")
    max_w = min(theme.shot_max_width, theme.content_width)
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

    if framed and theme.shadows:
        # 投影感：框下方 10px 一块更深的圆角色块，只露下缘和右缘。
        ImageDraw.Draw(image).rounded_rectangle(
            (x + 6, y + 10, x + frame_w + 6, y + frame_h + 10),
            radius=theme.radius, fill=theme.shadow,
        )

    # 圆角：先在面板色上贴图，再用圆角蒙版整体盖回去。
    panel = Image.new("RGB", (frame_w, frame_h), theme.panel)
    panel.paste(shot, (12, 12))
    mask = Image.new("L", (frame_w, frame_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, frame_w, frame_h), radius=theme.radius, fill=255
    )
    image.paste(panel, (x, y), mask)

    if framed:
        ImageDraw.Draw(image).rounded_rectangle(
            (x, y, x + frame_w, y + frame_h),
            radius=theme.radius, outline=theme.accent_dim, width=2,
        )
    return x, y, frame_w, frame_h


def _cover_top_box(width: int, height: int) -> tuple[int, int, int, int]:
    """截取顶部 4:3，超宽图保持水平居中。"""
    crop_width = min(width, max(1, round(height * 4 / 3)))
    crop_height = min(height, max(1, round(width * 3 / 4)))
    left = (width - crop_width) // 2
    return left, 0, left + crop_width, crop_height


def _paste_feature_shot(
    image: Image.Image, path: Path, top: int, height: int, fit: str, theme: ScriptTheme,
) -> None:
    """新版截图满宽嵌卡，保留顶部内容，浅色主题外加白底卡片。"""
    with Image.open(path) as source:
        shot = source.convert("RGB")
    size = (theme.content_width, height)
    if (fit or theme.image_fit) == "cover-top":
        shot = ImageOps.fit(
            shot.crop(_cover_top_box(*shot.size)), size, Image.Resampling.LANCZOS,
            centering=(0.5, 0.0),
        )
    else:
        shot.thumbnail(size, Image.Resampling.LANCZOS)
        panel = Image.new("RGB", size, theme.panel)
        panel.paste(shot, ((size[0] - shot.width) // 2, (size[1] - shot.height) // 2))
        shot = panel

    x = theme.margin
    shot_box = (x, top, x + size[0] - 1, top + height - 1)
    shell = shot_box
    shell_radius = theme.radius
    if theme.shot_shell_margin:
        shell = (theme.shot_shell_margin, top - 16, WIDTH - theme.shot_shell_margin, top + height + 16)
        shell_radius = theme.shot_shell_radius
    if theme.shadows:
        shadow = Image.new("L", image.size)
        shifted = (shell[0], shell[1] + 12, shell[2], shell[3] + 12)
        ImageDraw.Draw(shadow).rounded_rectangle(shifted, shell_radius, fill=75)
        image.paste(theme.shadow, (0, 0, *image.size), shadow.filter(ImageFilter.GaussianBlur(18)))
    draw = ImageDraw.Draw(image)
    if theme.shot_shell_margin:
        draw.rounded_rectangle(shell, shell_radius, fill=theme.panel, outline=theme.shot_border)
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, height - 1), theme.radius, fill=255)
    image.paste(shot, (x, top), mask)
    draw.rounded_rectangle(shot_box, theme.radius, outline=theme.shot_border, width=2)


def _point_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int,
    theme: ScriptTheme = DARK,
) -> Image.Image:
    image, draw = _canvas(theme=theme)
    _draw_header(draw, index, total, theme)

    heading = sanitize(page["heading"])
    for size in range(theme.point_heading_font, theme.card_heading_min_font - 1, -2):
        heading_font = load_font(size, bold=True)
        heading_lines = wrap(heading, heading_font, theme.content_width, avoid_line_start=True)
        if len(heading_lines) <= theme.heading_max_lines:
            break

    shot_path = _resolve_shot(_experience_for(bundle, page))
    if shot_path:
        # 有截图：正文压缩到上半区（少行数、小字号），下半区留给图。
        # heading 只在这个分支画一次——无截图分支按块居中时自己画。
        y = _draw_title_lines(
            draw, (theme.margin, theme.point_top_limit), heading_lines,
            page["heading"], page.get("heading_highlights", []), heading_font,
            theme.heading_line_height, theme,
        )
        body_font = load_font(theme.shot_body_font)
        body_lines = wrap(
            sanitize(page["body"]), body_font, theme.content_width,
            max_lines=theme.shot_body_max_lines, avoid_line_start=True,
        )
        y = _draw_mixed_lines(
            draw, (theme.margin, y + theme.heading_body_gap), body_lines, body_font, theme.body,
            theme.shot_body_line_height, theme=theme,
        )
        if theme.large_shots:
            shot_top = y + 36
            _paste_feature_shot(
                image, shot_path, shot_top, theme.point_bottom_limit - shot_top,
                page.get("image_fit", ""), theme,
            )
        else:
            _paste_shot(image, shot_path, y + 40, theme.point_bottom_limit + 30, theme=theme)
    else:
        # 没截图：正文放大排版，在上下界之间居中；不画占位框。
        body_font = load_font(theme.plain_body_font)
        body_lines = wrap(
            sanitize(page["body"]), body_font, theme.content_width,
            max_lines=theme.plain_body_max_lines, avoid_line_start=True,
        )
        block_height = (
            len(heading_lines) * theme.heading_line_height
            + theme.heading_body_gap
            + len(body_lines) * theme.plain_body_line_height
        )
        block_y = theme.point_top_limit + max(
            0, (theme.point_bottom_limit - theme.point_top_limit - block_height) // 2
        )
        _draw_title_lines(
            draw, (theme.margin, block_y), heading_lines,
            page["heading"], page.get("heading_highlights", []), heading_font,
            theme.heading_line_height, theme,
        )
        _draw_mixed_lines(
            draw,
            (theme.margin, block_y + len(heading_lines) * theme.heading_line_height + theme.heading_body_gap),
            body_lines,
            body_font,
            theme.body,
            theme.plain_body_line_height, theme=theme,
        )

    _draw_footer(draw, bundle, index, total, theme)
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


def _card_heading_font(page: ScriptPage, theme: ScriptTheme = DARK):
    """攻略卡型统一的小标题字体：1 行、按字数缩字号，只做路标不抢版面。"""
    heading = sanitize(page["heading"]) or "（无标题）"
    return fit_font_size(
        heading, theme.content_width, theme.card_heading_font, theme.card_heading_min_font, bold=True
    )


def _heading_height(page: ScriptPage, theme: ScriptTheme = DARK) -> int:
    """小标题占的行高：字号 + 一截呼吸。计入整块高度才能正确居中。"""
    return int(_card_heading_font(page, theme=theme).size) + 16


def _draw_card_heading(
    draw: ImageDraw.ImageDraw, page: ScriptPage, top: int,
    theme: ScriptTheme = DARK,
) -> int:
    """在 ``top`` 处画小标题，返回标题块底部的 y。"""
    heading = sanitize(page["heading"]) or "（无标题）"
    font = _card_heading_font(page, theme=theme)
    _draw_title_lines(
        draw, (theme.margin, top), [heading], page["heading"],
        page.get("heading_highlights", []), font, _heading_height(page, theme), theme,
    )
    return top + _heading_height(page, theme=theme)


def _centered_block_top(block_h: int, theme: ScriptTheme = DARK) -> int:
    """标题 + 内容整块在内容区垂直居中；块比可用高度还高时贴顶排。"""
    available = theme.point_bottom_limit - theme.point_top_limit
    return theme.point_top_limit + max(0, (available - block_h) // 2)


def _screenshot_card(
    bundle: ScriptBundle, page: ScriptPage, shot_path: Path,
    index: int, total: int,
    theme: ScriptTheme = DARK,
) -> Image.Image:
    """截图页：小标题 + 截图 + 图下说明是一个块，整块在内容区垂直居中。

    截图按扣掉标题、间距、说明之后的剩余高度等比缩放；宽截图缩完高度
    到不了卡面的 60% 也照居中排——不留图与文字之间的悬空带，那比图
    小一点更难看。说明与圆角框底缘留 36px。
    """
    image, draw = _canvas(theme=theme)
    _draw_header(draw, index, total, theme)

    # 图下说明：2–3 行，字号比观点页正文小一档——这页的主角是图。
    caption_font = load_font(theme.shot_card_caption_font)
    caption_lines = wrap(
        sanitize(page["body"]), caption_font, theme.content_width,
        max_lines=theme.shot_card_caption_max_lines, avoid_line_start=True,
    )
    caption_h = len(caption_lines) * theme.shot_card_caption_line_height
    heading_h = _heading_height(page, theme=theme)

    if theme.large_shots:
        frame_h = theme.shot_card_height
        block_h = heading_h + theme.heading_body_gap + frame_h + theme.shot_caption_gap + caption_h
        top = 128 + max(0, (theme.shot_card_area_height - block_h) // 2)
        frame_y = _draw_card_heading(draw, page, top, theme) + theme.heading_body_gap
        _paste_feature_shot(image, shot_path, frame_y, frame_h, page.get("image_fit", ""), theme)
    else:
        with Image.open(shot_path) as probe:
            shot_w, shot_h = probe.width, probe.height
        # 图按剩余高度缩：标题行、间距、说明先扣掉，剩下的全是图的。
        max_img_h = max(
            120,
            (theme.point_bottom_limit - theme.point_top_limit)
            - heading_h - theme.heading_body_gap - theme.shot_caption_gap - caption_h,
        )
        scale = min(
            min(theme.shot_max_width, theme.content_width) / shot_w,
            max_img_h / shot_h,
            1.0,
        )
        frame_h = int(shot_h * scale) + 24
        block_h = heading_h + theme.heading_body_gap + frame_h + theme.shot_caption_gap + caption_h
        top = _centered_block_top(block_h, theme=theme)
        _draw_card_heading(draw, page, top, theme=theme)

        image_top = top + heading_h + theme.heading_body_gap
        _, frame_y, _, frame_h = _paste_shot(
            image, shot_path, image_top, image_top + frame_h, framed=True, theme=theme,
        )
    _draw_mixed_lines(
        draw, (theme.margin, frame_y + frame_h + theme.shot_caption_gap),
        caption_lines, caption_font, theme.body, theme.shot_card_caption_line_height, theme=theme,
    )

    _draw_footer(draw, bundle, index, total, theme)
    return image


def _table_metrics(
    columns: list[str], rows: list[list[str]],
    theme: ScriptTheme = DARK,
) -> tuple[int, list[int]]:
    """挑一个让所有单元格单行放得下的字号，列宽按内容自适应。

    返回 (字号, 各列内容宽度)。列宽按该字号下的自然宽度等比放大到铺满
    内容区——内容长的列分到的空间也多，短列不会被平均主义浪费。
    """
    available = theme.content_width - theme.table_cell_pad_x * 2 * len(columns)
    for size in range(theme.table_cell_font, theme.table_cell_min_font - 1, -2):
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
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int,
    theme: ScriptTheme = DARK,
) -> Image.Image:
    """对比表页：小标题 + 深色表格（青绿表头、行分隔线、极淡斑马纹）。"""
    image, draw = _canvas(theme=theme)
    _draw_header(draw, index, total, theme)

    table = page.get("table") or {}
    columns = [sanitize(c) for c in table.get("columns") or []]
    rows = [[sanitize(c) for c in row] for row in table.get("rows") or []]
    # 手改过的 JSON 列数可能不齐：按表头列数补齐/截断，网格才画得整齐。
    rows = [(row + [""] * len(columns))[: len(columns)] for row in rows]
    size, widths = _table_metrics(columns, rows, theme=theme)
    cell_font = load_font(size)
    header_font = load_font(size, bold=True)

    caption_font = load_font(theme.table_caption_font)
    caption_lines = wrap(
        sanitize(page["body"]), caption_font, theme.content_width,
        max_lines=theme.table_caption_max_lines, avoid_line_start=True,
    )
    # 标题 + 表格 + 说明是一个块，整块居中——标题不再钉在页顶、
    # 表格孤零零悬在中段。
    block_h = (
        _heading_height(page, theme=theme)
        + theme.heading_body_gap
        + theme.table_header_row_height
        + len(rows) * theme.table_row_height
        + (theme.lede_gap + len(caption_lines) * theme.table_caption_line_height
           if caption_lines else 0)
    )
    top = _centered_block_top(block_h, theme=theme)
    _draw_card_heading(draw, page, top, theme=theme)
    table_top = top + _heading_height(page, theme=theme) + theme.heading_body_gap

    # 表头行：面板底 + 青绿粗体字，底下一行分隔线压住与数据区的界线。
    draw.rectangle(
        (theme.margin, table_top, WIDTH - theme.margin, table_top + theme.table_header_row_height),
        fill=theme.header_fill,
    )
    x = theme.margin
    for i, column in enumerate(columns):
        draw.text(
            (x + theme.table_cell_pad_x, table_top + (theme.table_header_row_height - size) // 2),
            column, font=header_font, fill=theme.header_ink,
        )
        x += widths[i] + theme.table_cell_pad_x * 2
    header_bottom = table_top + theme.table_header_row_height
    draw.line(
        (theme.margin, header_bottom, WIDTH - theme.margin, header_bottom),
        fill=theme.header_rule, width=theme.header_rule_width,
    )

    for r, row in enumerate(rows):
        row_top = header_bottom + r * theme.table_row_height
        if r % 2 == 1:
            # 斑马纹极淡：远看只是行感，近看才察觉隔行提亮。
            draw.rectangle(
                (theme.margin, row_top, WIDTH - theme.margin, row_top + theme.table_row_height),
                fill=theme.zebra,
            )
        x = theme.margin
        for i, cell in enumerate(row[: len(columns)]):
            draw.text(
                (x + theme.table_cell_pad_x, row_top + (theme.table_row_height - size) // 2),
                cell, font=cell_font, fill=theme.body,
            )
            x += widths[i] + theme.table_cell_pad_x * 2
        draw.line(
            (theme.margin, row_top + theme.table_row_height, WIDTH - theme.margin,
             row_top + theme.table_row_height),
            fill=theme.line, width=2,
        )

    if caption_lines:
        _draw_mixed_lines(
            draw, (theme.margin, header_bottom + len(rows) * theme.table_row_height + theme.lede_gap),
            caption_lines, caption_font, theme.body, theme.table_caption_line_height, theme=theme,
        )

    _draw_footer(draw, bundle, index, total, theme)
    return image


def _steps_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int,
    theme: ScriptTheme = DARK,
) -> Image.Image:
    """步骤页：竖排步骤，每步左侧青绿圆形序号，步骤间细竖线相连。"""
    image, draw = _canvas(theme=theme)
    _draw_header(draw, index, total, theme)

    steps = [sanitize(s) for s in page.get("steps") or []]
    text_font = load_font(theme.step_text_font)
    text_x = theme.margin + theme.step_circle_radius * 2 + 28
    text_width_avail = WIDTH - theme.margin - text_x
    step_lines = [
        wrap(step, text_font, text_width_avail,
             max_lines=theme.step_text_max_lines, avoid_line_start=True)
        for step in steps
    ]
    slot_heights = [
        len(lines) * theme.step_text_line_height + theme.step_gap for lines in step_lines
    ]

    # 引导正文 + 步骤块整体在内容区垂直居中：步骤少时不悬在顶部。
    lede_font = load_font(theme.lede_font)
    lede_lines = wrap(
        sanitize(page["body"]), lede_font, theme.content_width,
        max_lines=theme.lede_max_lines, avoid_line_start=True,
    )
    block_h = (
        _heading_height(page, theme=theme)
        + theme.heading_body_gap
        + (len(lede_lines) * theme.lede_line_height + theme.lede_gap if lede_lines else 0)
        + sum(slot_heights) - theme.step_gap
    )
    top = _centered_block_top(block_h, theme=theme)
    y = _draw_card_heading(draw, page, top, theme=theme) + theme.heading_body_gap

    if lede_lines:
        y = _draw_mixed_lines(
            draw, (theme.margin, y), lede_lines, lede_font, theme.body, theme.lede_line_height,
            theme=theme,
        ) + theme.lede_gap

    number_font = load_font(theme.step_number_font, bold=True)
    circle_x = theme.margin + theme.step_circle_radius
    for i, (lines, slot) in enumerate(zip(step_lines, slot_heights)):
        circle_y = y + theme.step_circle_radius
        if i < len(steps) - 1:
            # 连接竖线：从本步圆底到下一步圆顶，步骤因此读起来是一条链。
            next_circle_y = y + slot + theme.step_circle_radius
            draw.line(
                (circle_x, circle_y + theme.step_circle_radius + 6,
                 circle_x, next_circle_y - theme.step_circle_radius - 6),
                fill=theme.line, width=2,
            )
        draw.ellipse(
            (circle_x - theme.step_circle_radius, circle_y - theme.step_circle_radius,
             circle_x + theme.step_circle_radius, circle_y + theme.step_circle_radius),
            fill=theme.accent,
        )
        number = f"{i + 1}"
        number_w = text_width(number, number_font)
        draw.text(
            (circle_x - number_w / 2,
             circle_y - theme.step_number_font * 0.62),
            number, font=number_font, fill=theme.step_ink,
            stroke_width=theme.step_stroke, stroke_fill=theme.ink,
        )
        _draw_mixed_lines(
            draw, (text_x, circle_y - theme.step_text_line_height * 0.62),
            lines, text_font, theme.ink, theme.step_text_line_height, theme=theme,
        )
        y += slot

    _draw_footer(draw, bundle, index, total, theme)
    return image


def _checklist_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int,
    theme: ScriptTheme = DARK,
) -> Image.Image:
    """清单页：每条前一个青绿描边的方框（☐ 样式），文字跟在框后。"""
    image, draw = _canvas(theme=theme)
    _draw_header(draw, index, total, theme)

    items = [sanitize(s) for s in page.get("items") or []]
    text_font = load_font(theme.item_text_font)
    text_x = theme.margin + theme.checkbox_size + 24
    text_width_avail = WIDTH - theme.margin - text_x
    item_lines = [
        wrap(item, text_font, text_width_avail,
             max_lines=theme.item_text_max_lines, avoid_line_start=True)
        for item in items
    ]
    slot_heights = [
        len(lines) * theme.item_text_line_height + theme.item_gap for lines in item_lines
    ]

    lede_font = load_font(theme.lede_font)
    lede_lines = wrap(
        sanitize(page["body"]), lede_font, theme.content_width,
        max_lines=theme.lede_max_lines, avoid_line_start=True,
    )
    block_h = (
        _heading_height(page, theme=theme)
        + theme.heading_body_gap
        + (len(lede_lines) * theme.lede_line_height + theme.lede_gap if lede_lines else 0)
        + sum(slot_heights) - theme.item_gap
    )
    top = _centered_block_top(block_h, theme=theme)
    y = _draw_card_heading(draw, page, top, theme=theme) + theme.heading_body_gap

    if lede_lines:
        y = _draw_mixed_lines(
            draw, (theme.margin, y), lede_lines, lede_font, theme.body, theme.lede_line_height,
            theme=theme,
        ) + theme.lede_gap

    for lines, slot in zip(item_lines, slot_heights):
        # 方框与文字的首行基线对齐：框顶比文字行顶略低一档。
        box_y = y + 6
        draw.rounded_rectangle(
            (theme.margin, box_y, theme.margin + theme.checkbox_size, box_y + theme.checkbox_size),
            radius=theme.checkbox_radius, outline=theme.checkbox_ink,
            width=theme.checkbox_outline,
        )
        if theme.checkmark:
            draw.line(
                ((theme.margin + 9, box_y + 21), (theme.margin + 17, box_y + 30),
                 (theme.margin + 32, box_y + 12)),
                fill=theme.accent, width=5, joint="curve",
            )
        _draw_mixed_lines(
            draw, (text_x, y), lines, text_font, theme.ink, theme.item_text_line_height, theme=theme,
        )
        y += slot

    _draw_footer(draw, bundle, index, total, theme)
    return image


def _content_card(
    bundle: ScriptBundle, page: ScriptPage, index: int, total: int,
    theme: ScriptTheme = DARK,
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
            return _screenshot_card(bundle, page, shot, index, total, theme=theme)
        safe_print(
            f"  screenshot 页没有可用截图（image 与素材截图都缺），退化为观点卡"
        )
    elif page_type == "table":
        table = page.get("table") or {}
        if table.get("columns") and table.get("rows"):
            return _table_card(bundle, page, index, total, theme=theme)
        safe_print("  table 页缺 table 载荷，退化为观点卡")
    elif page_type == "steps":
        if page.get("steps"):
            return _steps_card(bundle, page, index, total, theme=theme)
        safe_print("  steps 页缺 steps 载荷，退化为观点卡")
    elif page_type == "checklist":
        if page.get("items"):
            return _checklist_card(bundle, page, index, total, theme=theme)
        safe_print("  checklist 页缺 items 载荷，退化为观点卡")
    return _point_card(bundle, page, index, total, theme=theme)


def _closing_card(bundle: ScriptBundle, total: int, theme: ScriptTheme = DARK) -> Image.Image:
    image, draw = _canvas(theme=theme)
    _draw_header(draw, total, total, theme)

    draw.text((theme.margin, 220), "聊一聊", font=load_font(theme.closing_label_font, bold=True),
              fill=theme.ink if theme.block_highlights else theme.accent)

    closing = sanitize(bundle.script.closing)
    closing_font, closing_line_height = _big_title_font(
        closing, theme.closing_tiers
    )
    closing_lines = wrap(
        closing, closing_font, theme.content_width, max_lines=3, avoid_line_start=True
    )
    y = _draw_mixed_lines(
        draw, (theme.margin, 380), closing_lines, closing_font, theme.ink, closing_line_height,
        theme=theme,
    )
    draw.text((theme.margin, y + 64), "评论区聊聊你的情况", font=load_font(theme.closing_prompt_font, bold=True),
              fill=theme.muted)

    # persona 没写免责声明就用本栏目的默认文案，别落到日期上——
    # 收尾卡常驻一句「对观点负责」，读者信任感比省这一行重要。
    disclaimer = bundle.disclaimer or DEFAULT_DISCLAIMER
    y = 1240
    for line in wrap(
        sanitize(disclaimer), load_font(theme.footer_font), theme.content_width,
        max_lines=2, avoid_line_start=True,
    ):
        draw.text((theme.margin, y), line, font=load_font(theme.footer_font), fill=theme.muted)
        y += 40
    _draw_footer(draw, bundle, total, total, theme)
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


def _restore_highlight_marks(text: str, spans: list[tuple[int, int]]) -> str:
    """存档复原标记，重渲染仍可用同一份脚本。"""
    for start, end in reversed(spans):
        text = text[:start] + "**" + text[start:end] + "**" + text[end:]
    return text


def build_script_json(bundle: ScriptBundle) -> str:
    """把 ScriptCopy 原样序列化成 JSON 文本，另加四个编排字段。

    这是「脚本 / 制卡」两步跑法的交接物：先跑出脚本存 ``script.json``，
    改完（或补完素材截图）再用 ``--script-file`` 只重渲染图卡。
    """
    script = bundle.script
    titles = [dict(title) for title in script.titles]
    for title in titles:
        if spans := title.pop("highlights", []):
            title["text"] = _restore_highlight_marks(title["text"], spans)
    pages = [dict(page) for page in script.pages]
    for page in pages:
        if spans := page.pop("heading_highlights", []):
            page["heading"] = _restore_highlight_marks(page["heading"], spans)
    data = {
        "topic": script.topic,
        "angle": script.angle,
        "hot_ref": script.hot_ref,
        "experience_id": script.experience_id,
        "cover_image": script.cover_image,
        "titles": titles,
        "hook": script.hook,
        "pages": pages,
        "closing": script.closing,
        "tags": script.tags,
        "date": bundle.date_text,
        "topic_override": bundle.topic_override,
        "source_note": bundle.source_note,
        "experiences_used": referenced_experiences(bundle),
    }
    if script.image_fit:
        data["image_fit"] = script.image_fit
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render(bundle: ScriptBundle, *, theme: ScriptTheme | None = None) -> RenderResult:
    if theme is None:
        theme = select_script_theme()
    script = bundle.script
    total = len(script.pages) + 2
    images = [ImageAsset("card_01.png", _cover_card(bundle, total, theme=theme))]
    for index, page in enumerate(script.pages, start=1):
        images.append(
            ImageAsset(
                f"card_{len(images) + 1:02d}.png",
                _content_card(bundle, page, index + 1, total, theme=theme),
            )
        )
    images.append(ImageAsset(f"card_{len(images) + 1:02d}.png", _closing_card(bundle, total, theme=theme)))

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
