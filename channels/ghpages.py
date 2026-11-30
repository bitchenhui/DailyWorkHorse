"""本地 gh-pages 发布：复刻 publish.yml 的「取回站点 → 覆盖本期 → 单提交强推」。

CI 里站点更新只存在于 workflow（本地 ``python main.py`` 不带 ``--dry-run``
时原本只产 ``dist/``）；``main.py --publish`` 把同样的发布步骤搬到本地：
渲染完成后取回线上站点，**只覆盖本次运行渲染出的平台目录**，其余平台目录
原样保留（上午发的公众号成稿不会被下午这趟抹掉），再按 CI 的结构重建
总览页、单提交、强推。

任一步失败（clone 不到、本地产物缺失）都在推送之前发生，线上分支不会被动。
本机直连 github.com 超时的问题由 ``GIT_PROXY`` 环境变量解决：每次 git
子进程调用前读取，有值就给**该次命令**加 ``-c http.proxy=… -c https.proxy=…``，
不写进 git config。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable

from channels.overview import write_overview
from channels.report import RECORD
from core.config import PROJECT_ROOT
from core.console import safe_print

BRANCH = "gh-pages"

# 平台目录名只允许字母数字与 -_，防止路径拼接被带出站点根。
_PLATFORM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class LocalPublishError(RuntimeError):
    """本地发布失败（附可读原因）。抛出时线上 gh-pages 一定没有被改动。"""


def git_proxy_args() -> list[str]:
    """``GIT_PROXY`` 有值时返回只对单条 git 命令生效的 ``-c`` 代理参数。"""
    proxy = os.environ.get("GIT_PROXY", "").strip()
    if not proxy:
        return []
    return ["-c", f"http.proxy={proxy}", "-c", f"https.proxy={proxy}"]


def _run(
    args: list[str], cwd: Path | None = None, check: bool = True
) -> str:
    """跑一条 git 命令，返回 stdout；失败时抛出带 stderr 的可读错误。"""
    cmd = ["git", *git_proxy_args(), *args]
    # 不交互：认证缺失时直接报错，而不是挂在终端等输入。
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, env=env, capture_output=True, text=True
        )
    except OSError as error:
        raise LocalPublishError(f"无法执行 git：{error}") from error
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise LocalPublishError(
            f"git {' '.join(args)} 失败（exit {proc.returncode}）：{detail}"
        )
    return proc.stdout.strip()


def run_git(args: list[str], cwd: Path | None = None) -> str:
    """对外版：任何失败都视为发布错误。"""
    return _run(args, cwd=cwd, check=True)


def origin_url(repo_root: Path | None = None) -> str:
    """取 origin 的远端地址；本地发布需要一个可推的 origin。"""
    root = repo_root or PROJECT_ROOT
    try:
        return run_git(["remote", "get-url", "origin"], cwd=root)
    except LocalPublishError as error:
        raise LocalPublishError(
            f"取不到 origin 远端地址（在 {root} 下）：{error}"
        ) from error


def replace_platform_dirs(
    dist: Path, site: Path, platforms: Iterable[str]
) -> None:
    """把 ``dist/<platform>/`` 整目录替换到站点根下，其它目录不动。

    同 CI 语义：每个平台目录是各自信息源的「最新一期」，整目录替换才能
    顺带清掉上一期多出来的文件（BundleChannel 本来就是先清后写）。
    """
    for platform in platforms:
        if not _PLATFORM_NAME.match(platform):
            raise LocalPublishError(f"平台目录名不合法：{platform!r}")
        source = dist / platform
        if not source.is_dir():
            raise LocalPublishError(
                f"缺少 {source}：本次运行没有渲染出该平台的产物，"
                "不能往站点上发布空目录"
            )
        target = site / platform
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)


def rebuild_site_index(dist: Path, site: Path) -> None:
    """重建站点根 ``index.html``，并覆盖 ``last-run.json``。

    总览页扫的是**站点上现有什么**（其它平台留在上面的目录一并列出），
    所以要在站点根上重建，而不是把本地 ``dist/index.html`` 直接拷过去。
    ``last-run.json`` 与 CI 一致：直接取本次运行落在 dist 里的运行记录。
    """
    record = dist / RECORD
    if not record.is_file():
        raise LocalPublishError(
            f"缺少 {record}：运行记录先落盘才谈得上发布"
        )
    shutil.copyfile(record, site / RECORD)
    write_overview(site)


def _identity_args(site: Path) -> list[str]:
    """本机没配全局 git 身份时，给这次提交一个兜底（只影响本次命令）。"""
    args: list[str] = []
    if not _run(["config", "--get", "user.name"], cwd=site, check=False):
        args += ["-c", "user.name=DailyWorkHorse local publish"]
    if not _run(["config", "--get", "user.email"], cwd=site, check=False):
        args += ["-c", "user.email=dailyworkhorse@localhost"]
    return args


def commit_and_force_push(
    site: Path, origin: str, platforms: list[str]
) -> str:
    """重建成单提交再强推（与 CI 同结构：一个提交覆盖，不累积历史）。

    gh-pages 装的是图片和视频，历史版本没人回看，按天累积提交只会让仓库
    体积只涨不跌；分支只是发布载体，源码在 main 上。所以丢掉 clone 出来的
    ``.git`` 重新 init——本地反复发布也不会让站点历史变长。
    """
    shutil.rmtree(site / ".git")
    _run(["init", "-q", "-b", BRANCH], cwd=site)
    identity = _identity_args(site)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    message = f"{','.join(platforms)} @ {stamp}"
    _run([*identity, "add", "-A"], cwd=site)
    _run([*identity, "commit", "-q", "-m", message], cwd=site)
    _run(["push", "-q", "--force", origin, f"HEAD:{BRANCH}"], cwd=site)
    return message


def publish_to_gh_pages(
    dist: Path,
    platforms: list[str],
    origin: str | None = None,
    repo_root: Path | None = None,
) -> str:
    """把 ``dist`` 里本次渲染的平台目录发布到 origin 的 gh-pages。

    返回提交说明。失败抛 :class:`LocalPublishError`，线上分支不动：
    clone 与本地产物校验都在推送之前，推送本身被远端拒绝时分支也无变化。
    """
    if not platforms:
        raise LocalPublishError("本次运行没有任何平台产出，无可发布")
    origin = origin or origin_url(repo_root)

    safe_print(f"本地发布：取回 {origin} 的 {BRANCH} …")
    with TemporaryDirectory(prefix="dwh-ghpages-") as tmp:
        site = Path(tmp) / "site"
        try:
            run_git(
                ["clone", "--depth", "1", "--branch", BRANCH, origin, str(site)]
            )
        except LocalPublishError as error:
            raise LocalPublishError(
                f"取回线上站点失败，本次不推送（线上分支未动）：{error}"
            ) from error

        replace_platform_dirs(dist, site, platforms)
        rebuild_site_index(dist, site)
        # Pages 默认会跑 Jekyll，下划线开头的文件会被吞掉；clone 出来的
        # 站点已有它，touch 保证首次发布也不缺。
        (site / ".nojekyll").touch()

        try:
            message = commit_and_force_push(site, origin, platforms)
        except LocalPublishError as error:
            raise LocalPublishError(
                f"推送 {BRANCH} 失败（线上分支未动）：{error}"
            ) from error

    safe_print(f"已强推 {BRANCH}：{message}")
    return message

