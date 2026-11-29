"""测试共用的内容夹具。"""

from __future__ import annotations

from core.models import (
    ContentBundle,
    Experience,
    FlowPoint,
    MarketBundle,
    RepoItem,
    ScriptBundle,
    ScriptCopy,
    Sector,
    Stock,
    TopicBundle,
)


def make_repos(count: int = 10) -> list[RepoItem]:
    return [
        {
            "rank": i,
            "full_name": f"acme/project-{i}",
            "url": f"https://github.com/acme/project-{i}",
            "description": f"An example repository number {i}",
            "language": ["Python", "Rust", "Go", "TypeScript"][i % 4],
            "stars_today": 2000 - i * 137,
            "stars_total": 50000 - i * 3111,
        }
        for i in range(1, count + 1)
    ]


def make_bundle(count: int = 10) -> ContentBundle:
    repos = make_repos(count)
    return ContentBundle(
        slug="2026-08-17-github-trending",
        date_text="2026-08-17",
        title=f"开源升温榜｜近 24 小时增长最快的 {count} 个 GitHub 项目",
        repos=repos,
        editorial={
            repo["rank"]: {
                "summary": f"第 {repo['rank']} 个项目的中文摘要文本",
                "what": "这个项目是什么的说明" if repo["rank"] <= 3 else "",
                "why": "这个项目上涨原因的说明" if repo["rank"] <= 3 else "",
                "who": "这个项目适合关注的人群" if repo["rank"] <= 3 else "",
            }
            for repo in repos
        },
        alt_titles=["近 24h GitHub 涨最快的项目", "备选标题二"],
        lede="每天扒一遍 GitHub Trending，两分钟看完最新的开源风向。",
        tags=["GitHub", "开源项目", "程序员"],
    )


def make_topic_bundle() -> TopicBundle:
    """一期人设主题图文。观点给满 4 条，排版测试才有代表性。"""
    return TopicBundle(
        slug="2026-08-19-xhs-topic",
        date_text="2026-08-19",
        title="年轻人为什么存不下钱",
        topic="年轻人为什么存不下钱",
        alt_titles=["月薪过万还是月光的钱去哪了", "备选标题二"],
        lede="聊一个我们自己每天都在经历的事。",
        tags=["存钱", "消费观", "理财", "年轻人"],
        hook="聊一个我们自己每天都在经历的事。",
        points=[
            {
                "heading": "钱是看不见就没了的",
                "body": "工资到账先租房再点外卖，一个月下来剩下的都是「没被花掉的」而不是「决定要存的」。没有先把存的钱划走，就永远存不下来。",
            },
            {
                "heading": "小额订阅是隐形出血点",
                "body": "视频会员、云盘、健身 App，单看每个都不贵，加起来一个月小几百。它们的特点是自动续费，你不取消它就一直扣。",
            },
            {
                "heading": "情绪消费最经不起盘点",
                "body": "加班晚了打车、烦了点奶茶、开心了下单个手办，单次都不心疼，月底一盘点占掉两成收入。这不是乱花钱，是没给情绪单独定价。",
            },
            {
                "heading": "先存后花才是唯一解",
                "body": "发薪日当天把 10% 划进另一个账户，剩下的随便花也不心虚。存钱靠的不是意志力，是把意志力从流程里删掉。",
            },
        ],
        closing="你上一次成功存下钱，是因为什么？",
        kicker="茶余饭后",
        disclaimer="以上是我个人经验和观点，不构成任何投资建议。",
        source_note="手动指定",
    )


def make_script_copy() -> ScriptCopy:
    """一期爆点脚本的 LLM 产出。页 3 引用素材，页 1/2 不引用。"""
    return ScriptCopy(
        topic="用 agent 写转码脚本，我踩的坑你直接绕开",
        angle="热点都在吹 AI 写代码，我说说真实成功率",
        hot_ref="acme/awesome-agent-framework",
        experience_id="claude-transcode",
        titles=[
            {"text": "让 AI 写脚本，42% 都失败了", "formula": "数字"},
            {"text": "AI 写代码没你想的那么稳", "formula": "反常识"},
            {"text": "试了 2000 个文件后的结论", "formula": "数字"},
        ],
        hook="这周 GitHub 上 agent 框架又刷屏了，我上周刚好让 Claude 重写了我的批量转码脚本，结果有点扎心。",
        pages=[
            {
                "heading": "热点是什么",
                "body": "一个 agent 框架连着三天霸榜，宣传语是「让每个工程师拥有 10 倍产出」。数字很漂亮，但你很难在评论区找到一条真实使用反馈。",
                "visual_hint": "无",
                "experience_id": None,
            },
            {
                "heading": "我实际试了什么",
                "body": "上周我让 Claude 写了条 ffmpeg 批处理脚本，跑 2000 多个旧素材转 AV1。写脚本本身只花了五分钟，看起来省了半天工作量。",
                "visual_hint": "前后对比示意",
                "experience_id": None,
            },
            {
                "heading": "结果与教训",
                "body": "42% 的文件转码失败，错误全在循环里的一个 shell 引号。教训：agent 生成的脚本先拿 10 个文件试跑，再放全量。",
                "visual_hint": "素材截图位",
                "experience_id": "claude-transcode",
            },
            {
                "heading": "怎么用才对",
                "body": "把 agent 当实习生：干得快，但你得 code review。验收环节省不掉，省掉的那次会在生产环境连本带利还回来。",
                "visual_hint": "无",
                "experience_id": None,
            },
        ],
        closing="你让 AI 写的脚本，第一次跑通了吗？",
        tags=["AI编程", "Claude", "agent", "程序员", "效率工具"],
    )


def make_experience(screenshot: str = "") -> Experience:
    """素材库里的一条亲身经历；``screenshot`` 传截图路径（可空）。"""
    return Experience(
        id="claude-transcode",
        日期="2026-11-12",
        场景="周末在家想把一批旧 H.264 素材批量转 AV1",
        做了什么="让 Claude 写了条 ffmpeg 批处理脚本，跑了 2000 多个文件",
        结果="42% 的文件转码失败，错误全在循环里的一个 shell 引号",
        教训或结论="agent 生成的脚本要先拿 10 个文件试跑，再放全量",
        截图=screenshot,
        标签=["AI编程", "ffmpeg", "踩坑"],
        status="ok",
    )


def make_script_bundle(screenshot: str = "") -> ScriptBundle:
    """一期爆点脚本图文：4 页观点（页 3 引用素材），代表性长度。

    ``disclaimer`` 留空，与真实 persona.md 一致——渲染层会落到
    scriptcards 自己的默认文案上，preview 才能审到真实收尾卡。
    """
    copy = make_script_copy()
    return ScriptBundle(
        slug="2026-11-29-xhs-script",
        date_text="2026-11-29",
        title=copy.topic,
        alt_titles=[t["text"] for t in copy.titles],
        lede=copy.hook,
        tags=copy.tags,
        script=copy,
        experiences=[make_experience(screenshot)],
        identity="视频编解码算法工程师，做了 6 年的点播/直播/RTC 画质和 QoS 优化。",
        disclaimer="",
        source_note="热点扫描",
    )


def make_series(
    final: float, minutes: int = 30, shape: float = 1.0
) -> list[FlowPoint]:
    """一条从 0 走到 ``final`` 的累计净流入曲线。

    真实数据是累计值，所以夹具也必须单调累加，否则测不出真实的名次行为。

    ``shape`` 是进度的指数：小于 1 开盘就冲高后走平，大于 1 全天按兵不动、
    尾盘才拉起来。**必须让不同行拿到不同的 shape**，否则所有曲线成比例、
    名次从第一帧起就固定，一切与「名次会变」相关的测试都会变成空转。
    """
    return [
        {
            "time": f"{9 + (index + 31) // 60:02d}:{(index + 31) % 60:02d}",
            "net_inflow": final * ((index + 1) / minutes) ** shape,
        }
        for index in range(minutes)
    ]


# 全部 31 个申万一级行业，按净流入降序——真实采集出来就是这个形状，
# 板块段要让它们同场赛跑，所以夹具也必须给满，否则测不出 31 行的排版。
#
# 煤炭与基础化工的形状是刻意配的：前者全天垫底、最后两分钟才超过后者。
# 这个尾盘反超正是「定格帧停在换位半路上」的复现条件。
SECTORS = (
    ("农林牧渔", 22.5e8, 0.8), ("银行", 12.4e8, 1.2), ("公用事业", 8.7e8, 0.7),
    ("石油石化", 4.1e8, 1.0), ("交通运输", 3.3e8, 1.5), ("房地产", 2.0e8, 0.5),
    ("煤炭", 1.8e8, 27.0), ("基础化工", 0.8e8, 0.4), ("钢铁", 0.5e8, 1.1),
    ("环保", 0.2e8, 0.9), ("综合", -0.3e8, 1.3), ("美容护理", -0.9e8, 0.6),
    ("纺织服饰", -1.4e8, 1.0), ("社会服务", -2.1e8, 1.7), ("建筑材料", -2.8e8, 0.8),
    ("商贸零售", -3.6e8, 1.4), ("轻工制造", -4.5e8, 0.5), ("家用电器", -5.4e8, 1.1),
    ("国防军工", -7.2e8, 2.2), ("建筑装饰", -8.9e8, 0.7), ("传媒", -11.3e8, 1.0),
    ("汽车", -14.6e8, 1.6), ("食品饮料", -18.2e8, 0.9), ("机械设备", -23.5e8, 1.2),
    ("医药生物", -29.4e8, 0.6), ("非银金融", -35.1e8, 1.8), ("有色金属", -44.8e8, 0.6),
    ("电力设备", -45.9e8, 2.0), ("计算机", -66.6e8, 1.1), ("通信", -111.6e8, 0.9),
    ("电子", -172.3e8, 1.4),
)
STOCK_INFLOW = (
    ("京东方Ａ", 5.5e8, 0.7), ("立昂微", 4.1e8, 1.3), ("彩虹股份", 3.7e8, 0.9),
    ("盈新发展", 3.5e8, 1.8), ("金牛化工", 3.5e8, 0.6), ("拓荆科技", 3.2e8, 1.0),
)
STOCK_OUTFLOW = (
    ("中际旭创", -15.8e8, 1.2), ("新易盛", -14.0e8, 0.8), ("工业富联", -12.8e8, 1.6),
    ("长鑫科技", -12.5e8, 0.5), ("紫光股份", -10.9e8, 1.1), ("东山精密", -10.7e8, 0.9),
)


def make_market_bundle(minutes: int = 30) -> MarketBundle:
    """一期行情日报。

    ``minutes`` 是分钟曲线的长度。默认远短于真实的 242 分钟——渲染一帧是
    1080×1920，测试里没必要跑满一整天。
    """

    def sectors(rows, base: int) -> list[Sector]:
        return [
            {
                "code": f"BK{base + index}",
                "name": name,
                "change_pct": 1.2 - index * 0.1,
                "net_inflow": value,
                "net_ratio": 3.1 - index * 0.2,
                "series": make_series(value, minutes, shape),
            }
            for index, (name, value, shape) in enumerate(rows)
        ]

    def stocks(rows, base: int) -> list[Stock]:
        return [
            {
                "code": f"{base + index}",
                "name": name,
                "price": 12.3 + index,
                "change_pct": 2.0 - index * 0.6,
                "net_inflow": value,
                "net_ratio": 1.5 - index * 0.2,
                "series": make_series(value, minutes, shape),
            }
            for index, (name, value, shape) in enumerate(rows)
        ]

    return MarketBundle(
        slug="2026-08-18-market-flow",
        date_text="2026-08-18",
        title="2026-08-18 A股主力资金：农林牧渔净流入 23 亿",
        indexes=[
            {"code": "000001", "name": "上证指数", "price": 3963.2, "change_pct": -0.49},
            {"code": "399001", "name": "深证成指", "price": 14505.0, "change_pct": -1.36},
            {"code": "399006", "name": "创业板指", "price": 3678.0, "change_pct": -1.66},
        ],
        sectors=sectors(SECTORS, 900),
        stock_inflow=stocks(STOCK_INFLOW, 600000),
        stock_outflow=stocks(STOCK_OUTFLOW, 600100),
    )
