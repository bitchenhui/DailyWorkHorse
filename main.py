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
from enrich.script import MAX_SCRIPT_FILE_PAGES, MIN_PAGES
from core.config import load_dotenv

load_dotenv()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="每日内容分发")
    parser.add_argument("--dry-run", action="store_true", help="跳过微信推送")
    parser.add_argument(
        "--publish",
        action="store_true",
        help="渲染完成后在本地执行与 publish.yml 等价的 gh-pages 发布"
        "（取回线上站点 → 只覆盖本次平台目录 → 单提交强推）；与 --dry-run 互斥",
    )
    parser.add_argument(
        "--topic",
        default="",
        help="今天想聊的主题（xhs_topic 用）或想蹭的热点/角度（xhs_script 用）；"
        "不传则自动选题",
    )
    parser.add_argument(
        "--pages", type=int, choices=range(MIN_PAGES, MAX_SCRIPT_FILE_PAGES + 1),
        help="生成 xhs_script 的正文页数（默认 3–5 页，不含封面和收尾）",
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
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.dry_run and args.publish:
        # 发布本身就是完整运行的收尾，半途而废的 dry-run 没有可发布的语义。
        parser.error("--publish 与 --dry-run 互斥：本地发布要真跑完整管线")

    if args.platforms.strip():
        os.environ["ENABLED_PLATFORMS"] = args.platforms.strip()
    elif args.script_file.strip():
        # 只重渲染脚本图卡时不需要其它平台，避免顺手把 LLM 生成的那几路也跑了。
        os.environ["ENABLED_PLATFORMS"] = "xhs_script"
    if args.script_file.strip():
        os.environ["SCRIPT_FILE"] = args.script_file.strip()
    if args.pages is not None:
        os.environ["SCRIPT_PAGES"] = str(args.pages)
    if args.topic.strip():
        os.environ["TOPIC_OVERRIDE"] = args.topic.strip()
    if args.publish:
        # 互斥已在上面拦下，这里 dry_run 必为 False。
        return pipeline.run(dry_run=False, publish=True)
    # 不带 --publish 时保持原有调用形状（publish 默认 False）。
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
