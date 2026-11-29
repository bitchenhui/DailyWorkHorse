#!/usr/bin/env python3
"""GitHub Trending / A股资金流 / 人设主题 / 爆点脚本 → 各平台成稿 → 微信通知.

入口只负责解析命令行与错误退出码，实际逻辑见 ``pipeline`` 与各分层模块。
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback

import pipeline
from core.config import load_dotenv

load_dotenv()


def main() -> int:
    parser = argparse.ArgumentParser(description="每日内容分发")
    parser.add_argument("--dry-run", action="store_true", help="跳过微信推送")
    parser.add_argument(
        "--topic",
        default="",
        help="今天想聊的主题（xhs_topic 用）或想蹭的热点/角度（xhs_script 用）；"
        "不传则自动选题",
    )
    parser.add_argument(
        "--script-file",
        default="",
        help="只渲染 xhs_script：从 script.json 反序列化脚本，不扫热点、不调 LLM",
    )
    parser.add_argument(
        "--platforms",
        default="",
        help="临时指定启用哪些平台（逗号分隔），等价于设置 ENABLED_PLATFORMS",
    )
    args = parser.parse_args()

    if args.platforms.strip():
        os.environ["ENABLED_PLATFORMS"] = args.platforms.strip()
    elif args.script_file.strip():
        # 只重渲染脚本图卡时不需要其它平台，避免顺手把 LLM 生成的那几路也跑了。
        os.environ["ENABLED_PLATFORMS"] = "xhs_script"
    if args.script_file.strip():
        os.environ["SCRIPT_FILE"] = args.script_file.strip()
    if args.topic.strip():
        os.environ["TOPIC_OVERRIDE"] = args.topic.strip()
    return pipeline.run(dry_run=args.dry_run)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 — 定时任务需要明确失败退出码
        try:
            print(f"ERROR: {exc}", file=sys.stderr)
            traceback.print_exc()
        except UnicodeEncodeError:
            print(f"ERROR: {exc!r}", file=sys.stderr)
        raise SystemExit(1)
