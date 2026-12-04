"""视觉规范：正文 HTML、封面图与成稿页共用同一套色板与字体栈。"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

from core.console import safe_print

INK = "#1a1d29"
BODY_TEXT = "#3d4351"
MUTED = "#8b93a3"
HAIRLINE = "#e8eaef"
SURFACE = "#ffffff"
PAPER = "#f5f6f8"
ACCENT = "#0f6f63"
ACCENT_SOFT = "#e7f2f0"

# 行情视频走白底财经风：刻意与 GitHub 深色图卡拉开距离，两个信息源摆在一起
# 不至于像同一个号发的。A 股约定红涨绿跌，与欧美股市正好相反，别照搬配色。
STAGE = "#ffffff"
STAGE_PANEL = "#f4f6f9"
STAGE_INK = "#1a1d29"
STAGE_MUTED = "#8b93a3"
# 白底描边：卡片和白画布之间要一条极淡的界线，否则浅灰卡片会糊进背景。
STAGE_LINE = "#e6e9ef"
RISE = "#e23c3c"
RISE_SOFT = "#fdecec"
FALL = "#0f9d58"
FALL_SOFT = "#e6f5ee"
# 图卡与公众号正文里的星标色。Pillow 画不出 emoji 星，用字形 ★ 着金色。
STAR_GOLD = "#f5a623"

# 人设主题图卡走暖色纸感：GitHub 是深青科技风、行情是白底财经风，三条管线
# 摆在一起不能再像同一个号发的。暖色也更贴「个人在聊天」而非「机构在播报」
# 的调性。
TOPIC_BG = "#f7f1e5"
TOPIC_SURFACE = "#fffdf7"
TOPIC_INK = "#33291f"
TOPIC_BODY = "#5c4f3d"
TOPIC_MUTED = "#a4906f"
TOPIC_ACCENT = "#c05f32"
TOPIC_ACCENT_SOFT = "#f0ddc7"
TOPIC_LINE = "#e6dac4"

FONT = (
    "-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB',"
    "'Microsoft YaHei',sans-serif"
)
MONO = "'SF Mono',SFMono-Regular,Menlo,Consolas,monospace"


# 爆点脚本图卡的色板与版式参数。默认值保留 v2 的像素布局。
@dataclass(frozen=True)
class ScriptTheme:
    name: str
    background: str = "#0d1220"
    ink: str = "#eaf6f2"
    body: str = "#aebfc4"
    muted: str = "#5c6d80"
    accent: str = "#22e6a6"
    accent_dim: str = "#0f6f57"
    panel: str = "#182136"
    zebra: str = "#1c2a42"
    angle: str = "#d8e9e2"
    line: str = "#2a3a55"
    margin: int = 84
    wave_y: int = 96
    wave_amplitude: int = 16
    wave_step: int = 14
    point_top_limit: int = 240
    point_bottom_limit: int = 1240
    heading_max_lines: int = 2
    heading_line_height: int = 88
    heading_body_gap: int = 56
    shot_max_width: int = 900
    shot_body_max_lines: int = 5
    shot_body_font: int = 38
    shot_body_line_height: int = 58
    plain_body_font: int = 46
    plain_body_line_height: int = 72
    plain_body_max_lines: int = 10
    card_heading_font: int = 54
    card_heading_min_font: int = 40
    lede_font: int = 34
    lede_line_height: int = 50
    lede_max_lines: int = 2
    lede_gap: int = 40
    shot_card_caption_font: int = 32
    shot_card_caption_line_height: int = 44
    shot_card_caption_max_lines: int = 3
    shot_caption_gap: int = 36
    cover_image_height: int = 520
    cover_image_bottom: int = 1200
    cover_image_with_title_max_lines: int = 2
    table_cell_font: int = 34
    table_cell_min_font: int = 8
    table_cell_pad_x: int = 24
    table_row_height: int = 62
    table_header_row_height: int = 64
    table_caption_font: int = 32
    table_caption_line_height: int = 44
    table_caption_max_lines: int = 2
    step_circle_radius: int = 26
    step_number_font: int = 30
    step_text_font: int = 36
    step_text_line_height: int = 50
    step_text_max_lines: int = 2
    step_gap: int = 26
    checkbox_size: int = 40
    checkbox_radius: int = 8
    checkbox_outline: int = 3
    item_text_font: int = 36
    item_text_line_height: int = 50
    item_text_max_lines: int = 2
    item_gap: int = 26
    accent2: str = "#22e6a6"
    shadow: str = "#05070d"
    shadows: bool = True
    radius: int = 22
    progress: bool = False
    large_shots: bool = False
    cover_shot_top: int = 170
    cover_title_gap: int = 64
    cover_angle_gap: int = 36
    chip_outline: str = "#0f6f57"
    header_rule_width: int = 2
    title_stroke: int = 0
    image_fit: str = "contain"
    progress_y: int = 72
    progress_height: int = 6
    shot_shell_radius: int = 28
    shot_card_height: int = 720
    shot_card_area_height: int = 1080
    point_heading_font: int = 60
    chip_font: int = 30
    chip_radius: int = 10
    footer_font: int = 26
    footer_label: str = "小红书·脚本"
    page_number_font: int = 28
    identity_font: int = 28
    angle_font: int = 34
    closing_label_font: int = 30
    closing_prompt_font: int = 34
    step_stroke: int = 0
    block_highlights: bool = False
    chip_fill: str = "#182136"
    chip_ink: str = "#22e6a6"
    highlight_ink: str = "#0d1220"
    shot_border: str = "#0f6f57"
    shot_shell_margin: int = 0
    header_fill: str = "#182136"
    header_ink: str = "#22e6a6"
    header_rule: str = "#2a3a55"
    step_ink: str = "#0d1220"
    checkbox_ink: str = "#22e6a6"
    checkmark: bool = False
    title_tiers: tuple[tuple[int, int, int], ...] = ((8, 96, 132), (13, 84, 116), (20, 72, 100))
    closing_tiers: tuple[tuple[int, int, int], ...] = ((12, 80, 112), (20, 68, 96), (30, 58, 84))

    @property
    def content_width(self) -> int:
        return 1080 - self.margin * 2

    @property
    def title_max_size(self) -> int:
        return self.title_tiers[0][1]


DARK = ScriptTheme(name="dark")
DARK2 = replace(
    DARK,
    name="dark2",
    footer_label="AI 工具攻略",
    accent="#48F5BF",
    accent2="#FFCA68",
    muted="#A5B3C5",
    radius=24,
    progress=True,
    large_shots=True,
    cover_shot_top=132,
    cover_title_gap=32,
    cover_angle_gap=20,
    chip_outline="#48F5BF",
    header_rule_width=4,
    title_stroke=1,
    image_fit="cover-top",
    point_heading_font=76,
    plain_body_font=48,
    chip_radius=14,
    block_highlights=True,
    margin=60,
    chip_fill="#48F5BF",
    chip_ink="#0D1220",
    shot_border="#8DAEA9",
    header_fill="#48F5BF",
    header_ink="#0D1220",
    header_rule="#48F5BF",
    checkbox_ink="#48F5BF",
    checkmark=True,
    cover_image_height=720,
    card_heading_font=76,
    card_heading_min_font=48,
    table_cell_pad_x=28,
    table_cell_font=36,
    table_row_height=86,
    table_header_row_height=76,
    step_circle_radius=28,
    step_text_font=40,
    step_text_line_height=54,
    step_gap=36,
    item_text_font=42,
    item_text_line_height=56,
    item_gap=36,
    title_tiers=((10, 112, 132), (14, 104, 124), (20, 92, 110)),
    closing_tiers=((12, 98, 124), (20, 86, 112), (30, 74, 98)),
)
LIGHT = replace(
    DARK2,
    name="light",
    background="#FAF7F2",
    panel="#FFFFFF",
    zebra="#F0F1F2",
    ink="#000000",
    body="#1F2328",
    angle="#1F2328",
    muted="#585C63",
    accent="#2DD4A7",
    accent2="#FFE566",
    line="#D9DBDD",
    shadow="#28251F",
    chip_fill="#FFE566",
    chip_outline="#FFE566",
    chip_ink="#000000",
    highlight_ink="#000000",
    shot_border="#D9DBDD",
    shot_shell_margin=32,
    header_fill="#FFFFFF",
    header_ink="#000000",
    header_rule="#2DD4A7",
    step_ink="#FFFFFF",
    step_stroke=2,
    checkbox_ink="#1F2328",
)

_SCRIPT_THEMES = {theme.name: theme for theme in (DARK, DARK2, LIGHT)}


def select_script_theme() -> ScriptTheme:
    name = os.environ.get("SCRIPT_THEME", DARK2.name).strip().lower()
    if name not in _SCRIPT_THEMES:
        safe_print(f"  SCRIPT_THEME 不支持 {name!r}，使用 dark")
        return DARK
    return _SCRIPT_THEMES[name]
