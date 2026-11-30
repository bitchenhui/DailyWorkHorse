"""本地发布（``--publish`` / channels.ghpages）的测试。

端到端用本地 bare 仓库充当 origin，全程离线，绝不碰真实远端。
纯函数部分只落在临时目录上。
"""

import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pipeline
from channels import ghpages
from channels.report import write_record
from renderers.base import CopyField, RenderResult
from tests.fixtures import make_bundle


def _git(args: list[str], cwd: Path) -> str:
    """测试自己的 git 封装（与被测代码无关，不经过 GIT_PROXY）。"""
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _platform_dir(root: Path, platform: str, marker: str, date: str) -> Path:
    """造一个平台产物目录：meta.json + 成稿页 + 一张图卡。"""
    path = root / platform
    path.mkdir(parents=True)
    (path / "meta.json").write_text(
        json.dumps(
            {
                "platform": platform,
                "label": platform,
                "date": date,
                "title": f"{platform} {marker}",
                "counts": ["6 张图卡"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (path / "index.html").write_text(marker, encoding="utf-8")
    (path / "card_01.png").write_bytes(marker.encode())
    return path


class _BareOrigin:
    """本地 bare 仓库充当 origin，预置一个 v1 版 gh-pages。"""

    def __init__(self, base: Path) -> None:
        self.path = base / "origin.git"
        _git(["init", "--bare", "-b", "gh-pages", str(self.path)], cwd=base)
        seed = base / "seed"
        seed.mkdir()
        (seed / ".nojekyll").touch()
        (seed / "index.html").write_text("旧总览", encoding="utf-8")
        for platform in ("wechat_mp", "xhs"):
            _platform_dir(seed, platform, "v1", "2026-11-01")
        write_record(seed, "2026-11-01", [], [], [])
        _git(["init", "-q", "-b", "gh-pages"], cwd=seed)
        _git(["add", "-A"], cwd=seed)
        _git(
            ["-c", "user.name=test", "-c", "user.email=test@test", "commit", "-q", "-m", "v1"],
            cwd=seed,
        )
        _git(["push", "-q", str(self.path), "HEAD:gh-pages"], cwd=seed)

    def heads(self, base: Path) -> str:
        return _git(["ls-remote", "--heads", str(self.path)], cwd=base)


class ReplacePlatformDirsTests(unittest.TestCase):
    """只替换指定平台目录，其它目录原样保留。"""

    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.dist = self.base / "dist"
        self.site = self.base / "site"
        self.site.mkdir()
        (self.site / ".nojekyll").touch()
        for platform in ("wechat_mp", "xhs"):
            _platform_dir(self.site, platform, "v1", "2026-11-01")
        _platform_dir(self.dist, "xhs_script", "v2", "2026-11-30")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_only_replaces_the_given_platforms(self) -> None:
        ghpages.replace_platform_dirs(self.dist, self.site, ["xhs_script"])

        self.assertEqual("v2", (self.site / "xhs_script" / "index.html").read_text(encoding="utf-8"))
        self.assertEqual("v1", (self.site / "wechat_mp" / "index.html").read_text(encoding="utf-8"))
        self.assertEqual("v1", (self.site / "xhs" / "index.html").read_text(encoding="utf-8"))
        self.assertTrue((self.site / ".nojekyll").is_file())

    def test_stale_files_in_the_replaced_dir_are_removed(self) -> None:
        stale = _platform_dir(self.site, "xhs_script", "v1", "2026-11-01")
        (stale / "card_09.png").write_bytes(b"stale")

        ghpages.replace_platform_dirs(self.dist, self.site, ["xhs_script"])

        self.assertFalse((stale / "card_09.png").exists())
        self.assertEqual("v2", (stale / "index.html").read_text(encoding="utf-8"))

    def test_rejects_platforms_missing_from_dist(self) -> None:
        with self.assertRaises(ghpages.LocalPublishError):
            ghpages.replace_platform_dirs(self.dist, self.site, ["xhs_topic"])

    def test_rejects_suspicious_directory_names(self) -> None:
        for name in ("../evil", "a/b", ""):
            with self.assertRaises(ghpages.LocalPublishError):
                ghpages.replace_platform_dirs(self.dist, self.site, [name])


class RebuildSiteIndexTests(unittest.TestCase):
    """总览页在站点根上重建（列站点现有什么），last-run.json 取本次运行记录。"""

    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.dist = self.base / "dist"
        self.site = self.base / "site"
        for root, platforms in (
            (self.site, ("wechat_mp", "xhs")),
            (self.dist, ("xhs_script",)),
        ):
            for platform in platforms:
                _platform_dir(root, platform, "v2", "2026-11-30")
        write_record(
            self.dist,
            "2026-11-30",
            [{"platform": "xhs_script", "label": "小红书·脚本", "title": "本期标题"}],
            [],
            [],
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_overview_lists_every_site_platform(self) -> None:
        ghpages.replace_platform_dirs(self.dist, self.site, ["xhs_script"])
        ghpages.rebuild_site_index(self.dist, self.site)

        page = (self.site / "index.html").read_text(encoding="utf-8")
        for platform in ("wechat_mp", "xhs", "xhs_script"):
            self.assertIn(f'href="{platform}/index.html"', page)
        self.assertIn("共 3 项", page)

    def test_last_run_json_is_this_runs_record(self) -> None:
        ghpages.rebuild_site_index(self.dist, self.site)

        record = json.loads((self.site / "last-run.json").read_text(encoding="utf-8"))
        self.assertEqual("2026-11-30", record["date"])
        self.assertEqual("xhs_script", record["platforms"][0]["platform"])

    def test_missing_last_run_json_is_a_readable_error(self) -> None:
        (self.dist / "last-run.json").unlink()
        with self.assertRaises(ghpages.LocalPublishError):
            ghpages.rebuild_site_index(self.dist, self.site)


class LocalPublishEndToEndTests(unittest.TestCase):
    """对本地 bare 仓库完整发布一趟：不打网络，不碰真实远端。"""

    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.origin = _BareOrigin(self.base)
        self.dist = self.base / "dist"
        _platform_dir(self.dist, "xhs_script", "v2", "2026-11-30")
        write_record(self.dist, "2026-11-30", [], [], [])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _clone_site(self) -> Path:
        out = self.base / "verify"
        _git(
            ["clone", "-q", "--branch", "gh-pages", str(self.origin.path), str(out)],
            cwd=self.base,
        )
        return out

    def test_publishes_only_this_runs_platforms(self) -> None:
        message = ghpages.publish_to_gh_pages(
            self.dist, ["xhs_script"], origin=str(self.origin.path)
        )

        self.assertTrue(message.startswith("xhs_script @ "))
        site = self._clone_site()
        self.assertEqual("v2", (site / "xhs_script" / "index.html").read_text(encoding="utf-8"))
        self.assertEqual("v1", (site / "wechat_mp" / "index.html").read_text(encoding="utf-8"))
        self.assertEqual("v1", (site / "xhs" / "index.html").read_text(encoding="utf-8"))
        self.assertTrue((site / ".nojekyll").is_file())
        self.assertEqual(
            json.loads((self.dist / "last-run.json").read_text(encoding="utf-8")),
            json.loads((site / "last-run.json").read_text(encoding="utf-8")),
        )
        page = (site / "index.html").read_text(encoding="utf-8")
        for platform in ("wechat_mp", "xhs", "xhs_script"):
            self.assertIn(f'href="{platform}/index.html"', page)

    def test_the_site_stays_a_single_commit(self) -> None:
        """与 CI 同结构：一个提交覆盖，反复发布也不累积历史。"""
        for _ in range(2):
            ghpages.publish_to_gh_pages(
                self.dist, ["xhs_script"], origin=str(self.origin.path)
            )

        site = self._clone_site()
        self.assertEqual("1", _git(["rev-list", "--count", "HEAD"], cwd=site))

    def test_a_missing_gh_pages_branch_is_a_readable_error(self) -> None:
        empty = self.base / "empty.git"
        _git(["init", "--bare", str(empty)], cwd=self.base)

        with self.assertRaises(ghpages.LocalPublishError):
            ghpages.publish_to_gh_pages(
                self.dist, ["xhs_script"], origin=str(empty)
            )
        self.assertEqual("", _git(["ls-remote", "--heads", str(empty)], cwd=self.base))

    def test_a_missing_local_output_never_touches_the_remote(self) -> None:
        before = self.origin.heads(self.base)

        with self.assertRaises(ghpages.LocalPublishError):
            ghpages.publish_to_gh_pages(
                self.dist, ["xhs_topic"], origin=str(self.origin.path)
            )

        self.assertEqual(before, self.origin.heads(self.base))


class GitProxyTests(unittest.TestCase):
    """GIT_PROXY 只以 -c 参数传给单条 git 命令，不写进 git config。"""

    def test_no_args_without_the_variable(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("GIT_PROXY", None)
            self.assertEqual([], ghpages.git_proxy_args())

    def test_the_proxy_becomes_dash_c_arguments(self) -> None:
        with mock.patch.dict(os.environ, {"GIT_PROXY": "http://127.0.0.1:7897"}):
            self.assertEqual(
                [
                    "-c",
                    "http.proxy=http://127.0.0.1:7897",
                    "-c",
                    "https.proxy=http://127.0.0.1:7897",
                ],
                ghpages.git_proxy_args(),
            )

    def test_run_git_prepends_the_proxy_to_the_command(self) -> None:
        recorded: dict = {}

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        def fake_run(cmd, **kwargs):
            recorded["cmd"] = cmd
            return _Proc()

        with mock.patch.dict(os.environ, {"GIT_PROXY": "http://127.0.0.1:7897"}):
            with mock.patch.object(ghpages.subprocess, "run", fake_run):
                ghpages.run_git(["status"])

        self.assertEqual(
            [
                "git",
                "-c",
                "http.proxy=http://127.0.0.1:7897",
                "-c",
                "https.proxy=http://127.0.0.1:7897",
                "status",
            ],
            recorded["cmd"],
        )


class ParserTests(unittest.TestCase):
    """--publish 与 --dry-run 互斥：同时给就是参数错误（退出码 2）。"""

    def test_both_flags_is_a_usage_error(self) -> None:
        import main

        with mock.patch.object(main.sys, "argv", ["main.py", "--publish", "--dry-run"]):
            with self.assertRaises(SystemExit) as ctx:
                main.main()
        self.assertEqual(2, ctx.exception.code)

    def test_publish_alone_parses(self) -> None:
        import main

        args = main.build_parser().parse_args(["--publish"])
        self.assertTrue(args.publish)
        self.assertFalse(args.dry_run)


class FakeChannel:
    def preflight(self) -> None:
        pass

    def deliver(self, bundle, result):
        from channels.base import DeliveryResult

        return DeliveryResult(channel="fake", ok=True, detail="", location="mem")


def _result(platform: str) -> RenderResult:
    return RenderResult(
        platform=platform,
        platform_label=platform,
        title="标题",
        copy_fields=[CopyField("正文", "文案")],
    )


class PushPlusAndPublishWiringTests(unittest.TestCase):
    """本地缺 PUSHPLUS_TOKEN：跳过并提示，退出码 0；--publish 转发平台清单。"""

    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.saved = (
            pipeline.FEEDS,
            pipeline.resolve_channel,
            pipeline.enabled_platforms,
            pipeline.DIST_DIR,
        )
        pipeline.resolve_channel = lambda platform: FakeChannel()
        pipeline.enabled_platforms = lambda: ("xhs_script",)
        pipeline.DIST_DIR = Path(self.tmp.name)
        pipeline.FEEDS = (
            pipeline.Feed(
                "script",
                make_bundle,
                {"xhs_script": lambda b: _result("xhs_script")},
            ),
        )

    def tearDown(self) -> None:
        (
            pipeline.FEEDS,
            pipeline.resolve_channel,
            pipeline.enabled_platforms,
            pipeline.DIST_DIR,
        ) = self.saved
        self.tmp.cleanup()

    def _run(self, publish: bool = False):
        with mock.patch.dict(os.environ):
            os.environ.pop("PUSHPLUS_TOKEN", None)
            with mock.patch.object(pipeline.pushplus, "send") as send:
                with mock.patch.object(pipeline, "publish_to_gh_pages") as publish_mock:
                    code = pipeline.run(dry_run=False, publish=publish)
        return code, send, publish_mock

    def test_a_missing_token_skips_the_push_and_succeeds(self) -> None:
        code, send, _ = self._run()

        self.assertEqual(0, code)
        send.assert_not_called()

    def test_a_present_token_still_sends(self) -> None:
        with mock.patch.dict(os.environ, {"PUSHPLUS_TOKEN": "token"}):
            with mock.patch.object(pipeline.pushplus, "send") as send:
                self.assertEqual(0, pipeline.run(dry_run=False))
        send.assert_called_once()

    def test_publish_forwards_the_rendered_platforms(self) -> None:
        code, _, publish_mock = self._run(publish=True)

        self.assertEqual(0, code)
        publish_mock.assert_called_once_with(Path(self.tmp.name), ["xhs_script"])

    def test_no_publish_by_default(self) -> None:
        _, _, publish_mock = self._run(publish=False)

        publish_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
