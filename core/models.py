"""平台无关的统一内容模型。

`RepoItem` 与 `Editorial` 是 TypedDict：运行时就是普通 dict，因此采集、渲染、
投递各层可以直接互传，无需序列化，同时又有明确的字段契约。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict


class NothingToPublish(RuntimeError):
    """这个信息源今天本来就没有内容，不是故障。

    周末的行情、尚未收盘的半天数据都属于这一类。管线据此把「今天没得发」
    和「抓取挂了」分开：前者安静跳过并正常收工，后者要让这次运行留下失败
    记录。否则行情那条流水线每逢周末都会亮红叉，久了就没人再看告警。
    """


class RepoItem(TypedDict):
    """信息源产出的单条领域对象。"""

    rank: int
    full_name: str
    url: str
    description: str
    language: str
    stars_total: int
    stars_today: int


class Editorial(TypedDict):
    """LLM 为单条内容生成的编辑信息，rank 4 起 what/why/who 为空串。"""

    summary: str
    what: str
    why: str
    who: str


class FlowPoint(TypedDict):
    """资金流分钟序列上的一个点。``net_inflow`` 是**当日累计**净流入（元）。"""

    time: str
    net_inflow: float


class IndexQuote(TypedDict):
    code: str
    name: str
    price: float
    change_pct: float


class Sector(TypedDict):
    """行业板块的当日资金流。``series`` 为空表示曲线没取到。"""

    code: str
    name: str
    change_pct: float
    net_inflow: float
    net_ratio: float
    series: list[FlowPoint]


class Stock(TypedDict):
    code: str
    name: str
    price: float
    change_pct: float
    net_inflow: float
    net_ratio: float
    series: list[FlowPoint]


EMPTY_EDITORIAL: Editorial = {"summary": "", "what": "", "why": "", "who": ""}


@dataclass
class Bundle:
    """所有信息源共有的部分：一期内容的身份与社交平台文案。

    子类补充各自的领域数据。因为基类已有带默认值的字段，
    **子类新增字段必须也带默认值**，否则 dataclass 会拒绝生成 __init__。
    """

    slug: str
    date_text: str
    title: str
    alt_titles: list[str] = field(default_factory=list)
    lede: str = ""
    tags: list[str] = field(default_factory=list)

    @property
    def social_title(self) -> str:
        """社交平台优先用钩子式标题，缺失时退回主标题。"""
        return self.alt_titles[0] if self.alt_titles else self.title


@dataclass
class ContentBundle(Bundle):
    """管线的腰：上游只负责填充它，下游所有平台只依赖它。"""

    repos: list[RepoItem] = field(default_factory=list)
    editorial: dict[int, Editorial] = field(default_factory=dict)

    def editorial_for(self, rank: int) -> Editorial | None:
        return self.editorial.get(rank)

    def summary_for(self, repo: RepoItem) -> str:
        item = self.editorial_for(repo["rank"]) or {}
        return item.get("summary") or repo.get("description") or "暂无简介"

    @property
    def social_title(self) -> str:
        """社交平台优先用钩子式标题，缺失时退回公众号主标题。"""
        return self.alt_titles[0] if self.alt_titles else self.title


# 封面与文案在行业两端各取几名。视频的板块段跑满全部行业，
# 但封面放不下 31 行，文案列全了也没人读。
SECTOR_EDGE = 5


@dataclass
class MarketBundle(Bundle):
    """行情日报的领域数据：指数快照、行业资金流全表与个股资金流两端。

    行业存的是**全集**而非两端，因为视频要让 31 个申万一级行业同场赛跑；
    个股反过来存两端，因为全 A 五千多只跑不动，只能各取榜首若干。
    """

    indexes: list[IndexQuote] = field(default_factory=list)
    sectors: list[Sector] = field(default_factory=list)
    stock_inflow: list[Stock] = field(default_factory=list)
    stock_outflow: list[Stock] = field(default_factory=list)

    @property
    def sector_inflow(self) -> list[Sector]:
        """净流入榜首若干。``sectors`` 已按净流入降序，取头即可。"""
        return self.sectors[:SECTOR_EDGE]

    @property
    def sector_outflow(self) -> list[Sector]:
        """净流出榜首若干，流出最多的排在最前。"""
        return self.sectors[: -SECTOR_EDGE - 1 : -1]

    @property
    def stocks(self) -> list[Stock]:
        return self.stock_inflow + self.stock_outflow


class TopicPoint(TypedDict):
    """主题图卡里的一页观点：小标题 + 展开正文。"""

    heading: str
    body: str


class Experience(TypedDict):
    """素材库里的一条亲身经历（``experiences.md``，见 ``sources/experiences.py``）。

    字段名与 Markdown 文件里的 ``key: value`` 行一一对应。``标签`` 已按逗号
    拆成列表；``截图`` 是相对仓库根的图片路径，可为空串；只有 ``status``
    为 ``ok`` 的条目会被加载进列表（``示例`` 占位条目在加载时就被跳过）。
    """

    id: str
    日期: str
    场景: str
    做了什么: str
    结果: str
    教训或结论: str
    截图: str
    标签: list[str]
    status: str


class HotItem(TypedDict):
    """热点扫描里的一条（GitHub Trending / Hacker News，见 ``sources/hot.py``）。"""

    title: str
    url: str
    source: str            # 来源名，如 "GitHub Trending" / "Hacker News"
    heat: int              # 热度数值（日增 stars / HN 分数），取不到就为 0
    heat_label: str        # 给人看的热度标签，如「日增 1367⭐」「HN 342 分」
    why: str               # 一句话说明为什么热，可空


class ScriptTable(TypedDict):
    """``type=table`` 页的对比表：表头 + 行。列 2–4、行 3–6、单元格 ≤14 字。"""

    columns: list[str]
    rows: list[list[str]]


class _ScriptPageBase(TypedDict):
    """爆点脚本图卡里的一页的必有字段：小标题 + 正文 + 制卡用的视觉提示。

    ``experience_id`` 为该页引用的素材库条目 id（或 None）：渲染层据此决定
    是否把对应素材的截图放进卡片。
    """

    heading: str
    body: str
    visual_hint: str
    experience_id: str | None


class ScriptPage(_ScriptPageBase, total=False):
    """攻略形态的一页：在观点页之上多了 4 种「带具体物」的卡型。

    ``type`` 取 ``point``（默认，兼容没有该字段的旧 script.json）/
    ``screenshot`` / ``table`` / ``steps`` / ``checklist``。各卡型对应的
    载荷字段（``image`` / ``table`` / ``steps`` / ``items``）只在有实值时
    出现在 dict 里——解析层保持稀疏，旧 JSON 往返才逐字节不变。
    """

    type: str             # 卡型，缺省视为 point
    image: str            # 截图路径（相对仓库根，放 assets/screenshots/），可空
    image_fit: str        # contain / cover-top
    heading_highlights: list[tuple[int, int]]
    table: ScriptTable    # type=table 必填
    steps: list[str]      # type=steps 必填，3–5 步
    items: list[str]      # type=checklist 必填，3–5 条


@dataclass
class TopicBundle(Bundle):
    """人设主题图文的领域数据：今天聊什么、按什么顺序聊、怎么收尾。

    与前两条管线不同，这里没有外部数据可采集——内容本身就是按 ``persona.md``
    的人设写出来的编辑产物，渲染层只负责排版，不做任何事实加工。
    """

    topic: str = ""          # 本期主题（手动指定的原文，或自动选题的定题）
    hook: str = ""           # 开场导语，封面与正文都从它进入
    points: list[TopicPoint] = field(default_factory=list)
    closing: str = ""        # 结尾抛给读者的互动问题
    kicker: str = ""         # 封面栏目名，取自 persona.md 的「固定栏目名」
    disclaimer: str = ""     # 免责声明，取自 persona.md，结尾卡与正文末尾共用
    source_note: str = ""    # 主题来源备注（手动指定 / 自动选题），进封面小字


class _TitleCandidateBase(TypedDict):
    """一个标题候选：文案 + 起作用的钩子公式。"""

    text: str
    formula: str          # 数字 / 反常识 / 对照 / 身份代入 / 损失规避


class TitleCandidate(_TitleCandidateBase, total=False):
    highlights: list[tuple[int, int]]


@dataclass
class ScriptCopy:
    """LLM 产出的一期爆点脚本，字段与输出 JSON 一一对应。"""

    topic: str = ""
    angle: str = ""
    hot_ref: str = ""
    experience_id: str | None = None
    titles: list[TitleCandidate] = field(default_factory=list)
    hook: str = ""
    pages: list[ScriptPage] = field(default_factory=list)
    closing: str = ""
    tags: list[str] = field(default_factory=list)
    cover_image: str = ""      # 封面配图路径（相对仓库根，放 assets/screenshots/），可空
    image_fit: str = ""        # 封面配图的缩放方式


@dataclass
class ScriptBundle(Bundle):
    """爆点脚本图文的领域数据：一期脚本 + 它引用的素材库条目。

    与 TopicBundle 一样没有采集层可言——内容是大模型按人设 + 热点素材 +
    亲身经历素材库写出来的编辑产物。渲染层额外要拿 ``experiences``，因为
    引用了素材的页要把对应截图放进卡片。
    """

    script: ScriptCopy = field(default_factory=ScriptCopy)
    experiences: list[Experience] = field(default_factory=list)
    identity: str = ""            # persona「我是谁」第一句，封面身份小字用
    disclaimer: str = ""          # 免责声明，取自 persona.md，缺省沿用 topiccards 文案
    source_note: str = ""         # 选题来源备注（手动指定 / 热点扫描），进封面小字
    topic_override: str = ""      # 手动指定的热点/角度原文（自动选题时为空），进 script.json


def as_editorial(raw: dict[str, Any]) -> Editorial:
    """把任意 dict 规整成 Editorial，缺失字段补空串。"""
    return {
        "summary": str(raw.get("summary") or "").strip(),
        "what": str(raw.get("what") or "").strip(),
        "why": str(raw.get("why") or "").strip(),
        "who": str(raw.get("who") or "").strip(),
    }
