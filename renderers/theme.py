"""视觉规范：正文 HTML、封面图与成稿页共用同一套色板与字体栈。"""

from __future__ import annotations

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

# 爆点脚本图卡走「工程师的示波器」：近黑深蓝灰底 + 荧光青绿强调色。
# 第四条管线再换一种可一眼分辨的风格：GitHub 深青、行情白底财经、
# 主题暖色纸感，摆在一起四个栏目四个调性，粗黑体 + 荧光绿是「仪表在读数」，
# 不是「博主在聊天」——恰好贴「用工程师视角拆 AI 热点」的定位。
SCRIPT_BG = "#0d1220"
SCRIPT_PANEL = "#182136"
SCRIPT_ZEBRA = "#1c2a42"   # 表格斑马纹：比 PANEL 亮一档、远看只是隐约的行感
SCRIPT_INK = "#eaf6f2"
SCRIPT_BODY = "#aebfc4"
SCRIPT_ANGLE = "#d8e9e2"   # 封面切入角度行：第二钩子，比正文亮一档
SCRIPT_MUTED = "#5c6d80"
SCRIPT_ACCENT = "#22e6a6"
SCRIPT_ACCENT_DIM = "#0f6f57"
SCRIPT_LINE = "#2a3a55"

FONT = (
    "-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB',"
    "'Microsoft YaHei',sans-serif"
)
MONO = "'SF Mono',SFMono-Regular,Menlo,Consolas,monospace"
