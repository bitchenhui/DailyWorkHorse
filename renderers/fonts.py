"""图片渲染共用的字体加载与中英混排排版工具。"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from PIL import ImageDraw, ImageFont

# 连续的 ASCII 单词（含常见标识符字符）视为不可断开的最小单元，
# 避免把 owner/repo-name 这类项目名从中间截断。
_CJK_WORDS = (
    "它背后", "订阅", "公司", "模型", "背后", "工具", "用户", "账号", "付费", "免费",
    "价格", "额度", "服务", "团队", "个人", "数据", "文件", "截图", "代码", "项目",
    "设置", "选择", "使用", "生成", "输入", "输出", "任务", "步骤", "配置", "自动",
    "平台", "应用", "功能", "接口", "调用", "问题", "结果", "工作", "学习", "分享",
)
_WORD = re.compile(r"[A-Za-z0-9]+(?:[._\-+/][A-Za-z0-9]+)*|" + "|".join(_CJK_WORDS))

# 中文字体没有 emoji 字形，直接绘制会出现豆腐块。这里剥离 emoji 区段，
# 但避开自己在用的 ★(U+2605)、→(U+2192)、·(U+00B7) 等符号。
_EMOJI = re.compile(
    "[\U0001f000-\U0001ffff"
    "\ufe00-\ufe0f\u200d"
    "\u2600-\u2604\u2606-\u27bf"
    "\u2b00-\u2bff]"
)


def sanitize(text: str) -> str:
    """剥离无法渲染的字符并折叠空白，供图片渲染使用。"""
    return " ".join(_EMOJI.sub("", text or "").split())


# 候选字体按优先级排列，每项是 (路径, ttc 字面索引)。
# macOS 的冬青黑体把粗体 W6 收在同一个 ttc 的 2 号字面里；本机没有 CJK 字体时
# 一路回落到 PIL 内置位图字体，排版断言会全盘失真——所以候选链必须覆盖三平台。
def _candidates(bold: bool) -> list[tuple[str, int]]:
    windows = os.environ.get("WINDIR", r"C:\Windows")
    if bold:
        return [
            (str(Path(windows) / "Fonts" / "msyhbd.ttc"), 0),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0),
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
        ]
    return [
        (str(Path(windows) / "Fonts" / "msyh.ttc"), 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.otf", 0),
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
    ]


@lru_cache(maxsize=64)
def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for candidate, index in _candidates(bold):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size, index=index)
    return ImageFont.load_default()


def text_width(text: str, font: ImageFont.ImageFont) -> float:
    return font.getlength(text)


def center_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: str,
) -> None:
    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    height = box[3] - box[1]
    draw.text((xy[0] - width / 2, xy[1] - height / 2), text, font=font, fill=fill)


def _tokenize(text: str) -> list[str]:
    """切成最小换行单元：英文单词整体保留，中文优先保留常用词。"""
    tokens: list[str] = []
    index = 0
    for match in _WORD.finditer(text):
        tokens.extend(text[index : match.start()])
        tokens.append(match.group(0))
        index = match.end()
    tokens.extend(text[index:])
    return tokens


def _break_oversized(
    token: str, font: ImageFont.ImageFont, max_width: float
) -> list[str]:
    """强行按字符切开比整行还宽的 token，例如超长的 owner/repo-name。"""
    pieces: list[str] = []
    current = ""
    for char in token:
        if current and text_width(current + char, font) > max_width:
            pieces.append(current)
            current = char
        else:
            current += char
    if current:
        pieces.append(current)
    return pieces


def wrap(
    text: str,
    font: ImageFont.ImageFont,
    max_width: float,
    max_lines: int | None = None,
    avoid_line_start: bool = False,
) -> list[str]:
    """按像素宽度折行，超出 ``max_lines`` 时在末行加省略号。

    ``avoid_line_start=True`` 时避免折出的行以中文标点（，。、；：！？）」』%
    等）开头：行首是这类标点就把上一行末尾一个词挪下来；挪下来会超宽的
    话改为把标点挤回上一行末尾——上一行因此超宽一个标点的宽度是可接受的，
    悬挂标点比行首标点好看。默认 False，既有调用方的折行结果逐字节不变。
    """
    lines: list[str] = []
    current = ""
    for token in _tokenize(sanitize(text)):
        if token == "\n":
            lines.append(current.rstrip())
            current = ""
            continue
        if text_width(token, font) > max_width:
            if current.strip():
                lines.append(current.rstrip())
            pieces = _break_oversized(token, font, max_width)
            lines.extend(pieces[:-1])
            current = pieces[-1]
            continue
        candidate = current + token
        if current and text_width(candidate, font) > max_width:
            lines.append(current.rstrip())
            current = token.lstrip() if token.strip() else ""
        else:
            current = candidate
    if current.strip():
        lines.append(current.rstrip())

    if avoid_line_start:
        _avoid_punct_line_starts(lines, font, max_width)

    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and text_width(last + "…", font) > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


# 行首不该出现的标点：悬挂在上一行末尾比顶在行首好看。
_LINE_START_PUNCT = "，。、；：！？）」』%"


def _avoid_punct_line_starts(
    lines: list[str], font: ImageFont.ImageFont, max_width: float
) -> None:
    """就地修正行首标点，见 ``wrap`` 的 ``avoid_line_start``。"""
    for index in range(1, len(lines)):
        line = lines[index]
        if not line or line[0] not in _LINE_START_PUNCT:
            continue
        previous = lines[index - 1]
        if not previous:
            continue
        tail = _tokenize(previous)[-1]
        moved = tail + line
        if (tail != previous and previous[-1] not in _LINE_START_PUNCT
                and text_width(moved, font) <= max_width):
            # 上一行末尾一个词挪下来，行首标点随之有了陪伴。
            lines[index - 1] = previous[:-len(tail)]
            lines[index] = moved
        else:
            # 挪不动就把标点挤回上一行末尾，允许上一行超宽一个标点的宽度。
            lines[index - 1] = previous + line[0]
            lines[index] = line[1:]


def fit_font_size(
    text: str, max_width: float, start: int, minimum: int, bold: bool = False
) -> ImageFont.FreeTypeFont:
    """单行不折行场景：从 ``start`` 逐级缩小字号直到放得下。"""
    size = start
    while size > minimum:
        font = load_font(size, bold=bold)
        if text_width(text, font) <= max_width:
            return font
        size -= 2
    return load_font(minimum, bold=bold)
