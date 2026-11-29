"""本次运行的自述（``dist/last-run.json``），以及据此拼出的推送内容。

为什么不复用总览页：总览页扫的是磁盘，列的是**站点上现有的一切**；推送要说
的却是「这一趟干了什么」。上午那趟的成品原样留在站点上，下午这趟的推送把它
算成自己的产出就成了误报。所以本次运行的平台清单必须单独留一份。

推送文案只依赖标准库，不碰 Pillow、不碰 requests：Actions 在装依赖失败时
也得推得出去——那恰恰是最需要被通知的一次运行。
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

RECORD = "last-run.json"

# 静默断流守卫：行情视频连续多少个**工作日**没有产出就告警。
# 真周末不算——周末本来就没片子；工作日连续空跑只可能是长假或故障，
# 两者都值得一条失败级的通知（2026-11 曾静默断流 10 个交易日没人发现，
# 每天的推送都读成「今天没有可发布的内容」）。
STALL_ALERT_WEEKDAYS = 3
MARKET_VIDEO_DIR = "xhs_video"


def _last_market_video_date(root: Path) -> date | None:
    """行情视频最近一期的落款日期（总览页扫描的就是这份 meta.json）。

    文件不存在（站点还没有过行情视频）或读坏了都返回 None，由调用方
    按「从未发布」处理。
    """
    try:
        meta = json.loads(
            (root / MARKET_VIDEO_DIR / "meta.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    try:
        return date.fromisoformat(str((meta or {}).get("date") or ""))
    except ValueError:
        return None


def _weekdays_between(start: date, end: date) -> int:
    """(start, end] 闭区间内的工作日数。"""
    count = 0
    current = start + timedelta(days=1)
    while current <= end:
        if current.weekday() < 5:
            count += 1
        current += timedelta(days=1)
    return count


def market_stall_weekdays(root: Path, today: date, market_idled: bool) -> int:
    """行情源已经连续多少个工作日没有产出（今天算在内）。

    判据是工作日本该出片：从最近一期视频的落款日到今天的工作日数，
    就是「应有产出却空跑」的天数。今天行情源有产出（或根本没启用）、
    以及站点上从来没有过行情视频（无从判定历史）时返回 0。
    """
    if not market_idled:
        return 0
    last = _last_market_video_date(root)
    if last is None or last >= today:
        return 0
    return _weekdays_between(last, today)


def write_record(
    root: Path,
    date_text: str,
    platforms: list[dict],
    idle: list[str],
    failed: list[str],
) -> Path:
    """把这一趟的结果落到 ``dist/last-run.json``。"""
    root.mkdir(parents=True, exist_ok=True)
    path = root / RECORD
    path.write_text(
        json.dumps(
            {
                "date": date_text,
                "platforms": platforms,
                "idle": idle,
                "failed": failed,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def read_record(root: Path) -> dict | None:
    """读回运行记录；文件不在或读坏了都当作「没跑到收尾」。"""
    try:
        record = json.loads((root / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def subject_for(record: dict | None) -> str:
    """标题一眼说清这趟的结论，正文才有人点开。"""
    if record is None:
        return "DailyWorkHorse · 生成失败"

    prefix = f"DailyWorkHorse {record.get('date') or ''}".strip()
    platforms = record.get("platforms") or []
    failed = record.get("failed") or []

    if platforms and failed:
        return f"{prefix} · {len(platforms)} 项就绪，{len(failed)} 项失败"
    if platforms:
        labels = "、".join(
            str(item.get("label") or item.get("platform")) for item in platforms
        )
        return f"{prefix} · {labels} 已就绪"
    if failed:
        return f"{prefix} · 生成失败"
    return f"{prefix} · 今天没有可发布的内容"


def body_for(record: dict | None) -> str:
    """推送正文：成稿各一行，没得发与失败分开列，下一步动作各不相同。"""
    if record is None:
        return "本次运行在收尾之前就中断了（依赖安装、测试或采集阶段），点开查看日志。"

    lines: list[str] = []
    for item in record.get("platforms") or []:
        label = str(item.get("label") or item.get("platform") or "")
        title = str(item.get("title") or "")
        lines.append(f"{label}：{title}" if title else label)
    for label, key in (("没有内容", "idle"), ("失败", "failed")):
        for item in record.get(key) or []:
            lines.append(f"{label}｜{item}")

    if not lines:
        lines.append("这一趟没有产出成稿。")
    return "\n".join(lines)


def url_for(record: dict | None, draft_url: str, run_url: str) -> str:
    """点击通知跳哪里：有成稿去分发总览，没有就去运行日志排查。"""
    if record and record.get("platforms") and draft_url:
        return draft_url
    return run_url


def level_for(record: dict | None) -> str:
    """Bark 的打扰级别：失败要穿透专注模式，空跑不该亮屏。"""
    if record is None or record.get("failed"):
        return "timeSensitive"
    if not record.get("platforms"):
        return "passive"
    return "active"


def build_push(
    root: Path, draft_url: str, run_url: str
) -> dict:
    """读回记录拼出 Bark 推送的完整载荷。"""
    record = read_record(root)
    return {
        "title": subject_for(record),
        "body": body_for(record),
        "url": url_for(record, draft_url, run_url),
        "group": "DailyWorkHorse",
        "level": level_for(record),
    }
