"""本地与 Actions 共用的 gh-pages 发布流程。"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import os
import re
import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable

from channels.bundle import add_archive_links, archive_publish_page, without_archive_links
from channels.overview import archive_links, read_meta, write_overview
from channels.report import RECORD, read_record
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


def _issue_files(directory: Path) -> set[Path]:
    files = set()
    for child in directory.iterdir():
        if child.name == "archive":
            continue
        if child.is_file():
            files.add(Path(child.name))
        elif child.is_dir():
            files.update(path.relative_to(directory) for path in child.rglob("*") if path.is_file())
    return files


def _same_issue(source: Path, target: Path) -> bool:
    files = _issue_files(source)
    if files != _issue_files(target):
        return False
    for relative in files:
        new, old = source / relative, target / relative
        if relative == Path("index.html"):
            old_page = without_archive_links(old.read_text(encoding="utf-8"))
            if new.read_text(encoding="utf-8") != old_page:
                return False
        elif not filecmp.cmp(new, old, shallow=False):
            return False
    return True


def _copy_issue(source: Path, target: Path) -> None:
    # 只排除平台根下的往期目录，避免把之前的快照递归复制进去。
    def ignore(directory: str, names: list[str]) -> set[str]:
        return {"archive"} if Path(directory) == source else set()

    shutil.copytree(source, target, dirs_exist_ok=True, ignore=ignore)


def _archive_issue(platform_dir: Path) -> None:
    meta = read_meta(platform_dir)
    try:
        issue_date = date.fromisoformat(str(meta.get("date", ""))).isoformat()
    except ValueError as error:
        raise LocalPublishError(f"{platform_dir.name} 的线上成稿缺少有效日期，无法归档") from error
    title = str(meta.get("title", ""))
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].rstrip("-")
    if not slug:
        slug = hashlib.sha256(title.encode("utf-8")).hexdigest()[:8]
    stem = f"{issue_date}-{slug}"
    archive = platform_dir / "archive"
    target = archive / stem
    suffix = 2
    while target.exists():
        target = archive / f"{stem}-{suffix}"
        suffix += 1

    _copy_issue(platform_dir, target)
    page = target / "index.html"
    old_page = page.read_text(encoding="utf-8") if page.is_file() else ""
    page.write_text(archive_publish_page(old_page, issue_date, title), encoding="utf-8")
    safe_print(f"{platform_dir.name}：已归档 {issue_date} · {title} → {target.relative_to(platform_dir.parent)}/")


def replace_platform_dirs(
    dist: Path, site: Path, platforms: Iterable[str]
) -> None:
    """替换本次产出的平台，保留旧成稿快照和其它平台。"""
    for platform in platforms:
        if not _PLATFORM_NAME.fullmatch(platform):
            raise LocalPublishError(f"平台目录名不合法：{platform!r}")
        source = dist / platform
        if not source.is_dir():
            raise LocalPublishError(
                f"缺少 {source}：本次运行没有渲染出该平台的产物，"
                "不能往站点上发布空目录"
            )
        target = site / platform
        if target.is_dir():
            if _same_issue(source, target):
                safe_print(f"{platform}：本期内容未变，跳过归档")
            else:
                _archive_issue(target)
            for child in target.iterdir():
                if child.name == "archive":
                    continue
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
        else:
            safe_print(f"{platform}：线上无往期，跳过归档")
        _copy_issue(source, target)
        page = target / "index.html"
        links = archive_links(target)
        if page.is_file() and links:
            page.write_text(add_archive_links(page.read_text(encoding="utf-8"), links), encoding="utf-8")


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
    """重建单提交，只有远端仍是取回时的版本才允许覆盖。"""
    previous = _run(["rev-parse", "--verify", "HEAD"], cwd=site, check=False)
    shutil.rmtree(site / ".git")
    _run(["init", "-q", "-b", BRANCH], cwd=site)
    identity = _identity_args(site)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    message = f"{','.join(platforms) or 'last-run'} @ {stamp}"
    _run([*identity, "add", "-A"], cwd=site)
    _run([*identity, "commit", "-q", "-m", message], cwd=site)
    _run(
        ["push", "-q", f"--force-with-lease=refs/heads/{BRANCH}:{previous}", origin, f"HEAD:{BRANCH}"],
        cwd=site,
    )
    return message


def restore_site(site: Path, origin: str, allow_missing: bool = False) -> None:
    """在独立目录取回站点；只有明确没有 gh-pages 时，CI 才从空站点开始。"""
    safe_print(f"发布：取回线上 {BRANCH} …")
    try:
        if allow_missing and not run_git(["ls-remote", "--heads", origin, f"refs/heads/{BRANCH}"]):
            run_git(["init", "-q", "-b", BRANCH, str(site)])
            return
        run_git(["clone", "--depth", "1", "--branch", BRANCH, origin, str(site)])
    except LocalPublishError as error:
        raise LocalPublishError(f"取回线上站点失败，本次不推送：{error}") from error


def publish_site(dist: Path, site: Path, origin: str, platforms: list[str]) -> str:
    """将成稿合入站点，再重建总览并推送。"""
    replace_platform_dirs(dist, site, platforms)
    rebuild_site_index(dist, site)
    # Pages 默认会跑 Jekyll，下划线开头的文件会被吞掉。
    (site / ".nojekyll").touch()
    try:
        message = commit_and_force_push(site, origin, platforms)
    except LocalPublishError as error:
        raise LocalPublishError(f"推送 {BRANCH} 失败：{error}") from error
    safe_print(f"已推送 {BRANCH}：{message}")
    return message


def publish_to_gh_pages(
    dist: Path,
    platforms: list[str],
    origin: str | None = None,
    repo_root: Path | None = None,
) -> str:
    """把本地本次渲染的平台发布到 origin 的 gh-pages，返回提交说明。"""
    if not platforms:
        raise LocalPublishError("本次运行没有任何平台产出，无可发布")
    origin = origin or origin_url(repo_root)
    with TemporaryDirectory(prefix="dwh-ghpages-") as tmp:
        site = Path(tmp) / "site"
        restore_site(site, origin)
        return publish_site(dist, site, origin, platforms)


def main() -> None:
    """Actions 分两步调用，生成成稿时可读取线上行情落款。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("restore", "publish"))
    parser.add_argument("site", type=Path)
    parser.add_argument("--dist", type=Path, default=PROJECT_ROOT / "dist")
    args = parser.parse_args()

    origin = origin_url()
    if args.action == "restore":
        restore_site(args.site, origin, allow_missing=True)
    else:
        record = read_record(args.dist)
        if record is None:
            raise LocalPublishError(f"缺少有效的 {args.dist / RECORD}")
        platforms = [item["platform"] for item in record["platforms"]]
        publish_site(args.dist, args.site, origin, platforms)


if __name__ == "__main__":
    main()
