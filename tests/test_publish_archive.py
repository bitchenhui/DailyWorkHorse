"""用临时 bare 仓库验证归档、站点入口和重复发布。"""

import hashlib
import io
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from channels import ghpages
from channels.bundle import BundleChannel
from channels.report import write_record
from renderers.base import CopyField, ImageAsset, RenderResult
from tests.fixtures import make_bundle
from tests.test_local_publish import _BareOrigin, _git


class PublishArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.origin = _BareOrigin(self.base).path
        self.dist = self.base / "dist"

    def _render(self, date: str, title: str, text: str) -> Path:
        result = RenderResult(
            platform="xhs_script",
            platform_label="小红书·脚本",
            title=title,
            copy_fields=[CopyField("标题", title), CopyField("正文", text)],
            images=[ImageAsset("card_01.png", Image.new("RGB", (2, 2), "red"))],
            text_files={"note.txt": text},
        )
        BundleChannel(self.dist).deliver(replace(make_bundle(), date_text=date), result)
        write_record(self.dist, date, [{"platform": "xhs_script"}], [], [])
        return self.dist / "xhs_script"

    def _publish(self) -> str:
        log = io.StringIO()
        with redirect_stdout(log):
            ghpages.publish_to_gh_pages(self.dist, ["xhs_script"], origin=str(self.origin))
        return log.getvalue()

    def _clone_site(self) -> Path:
        site = self.base / "verify"
        _git(["clone", "-q", str(self.origin), str(site)], cwd=self.base)
        return site

    def test_first_issue_has_no_archive(self) -> None:
        self._render("2026-12-03", "First", "首次成稿")
        self.assertIn("线上无往期，跳过归档", self._publish())
        site = self._clone_site()
        self.assertFalse((site / "xhs_script/archive").exists())

    def test_second_issue_preserves_assets_and_links_and_identical_retry_skips(self) -> None:
        first = self._render("2026-12-03", "Plan Duo Bu Shi Fu Dan", "第一期")
        expected = {name: (first / name).read_bytes()
                    for name in ("meta.json", "note.txt", "card_01.png")}
        self._publish()

        self._render("2026-12-04", "Second", "第二期")
        self.assertIn("已归档 2026-12-03 · Plan Duo Bu Shi Fu Dan", self._publish())
        self.assertIn("本期内容未变，跳过归档", self._publish())

        site = self._clone_site()
        platform = site / "xhs_script"
        slug = "2026-12-03-plan-duo-bu-shi-fu-dan"
        archive = platform / "archive" / slug
        self.assertEqual([archive], list((platform / "archive").iterdir()))
        for name, content in expected.items():
            self.assertEqual(content, (archive / name).read_bytes(), name)
        self.assertEqual("第二期", (platform / "note.txt").read_text(encoding="utf-8"))

        archived_page = (archive / "index.html").read_text(encoding="utf-8")
        for fragment in (
            "<title>往期 · 2026-12-03 · Plan Duo Bu Shi Fu Dan",
            "../../../index.html",
            "copyField('field1')",
            "第一期",
            'download="card_01.png"',
        ):
            self.assertIn(fragment, archived_page)
        for root, prefix in ((site, "xhs_script/"), (platform, "")):
            page = (root / "index.html").read_text(encoding="utf-8")
            self.assertIn("往期", page)
            self.assertIn(f'href="{prefix}archive/{slug}/index.html"', page)
            self.assertIn("2026-12-03 · Plan Duo Bu Shi Fu Dan", page)

    def test_same_slug_gets_a_suffix_and_history_is_sorted_by_date(self) -> None:
        for date, title, text in (
            ("2026-12-02", "Same Title", "初稿"),
            ("2026-12-02", "Same Title", "修订稿"),
            ("2026-12-03", "中文标题", "中文稿"),
            ("2026-12-04", "Latest", "最新稿"),
        ):
            self._render(date, title, text)
            self._publish()

        site = self._clone_site()
        platform = site / "xhs_script"
        archive = platform / "archive"
        short_hash = hashlib.sha256("中文标题".encode()).hexdigest()[:8]
        chinese = f"2026-12-03-{short_hash}"
        for slug, text in (
            ("2026-12-02-same-title", "初稿"),
            ("2026-12-02-same-title-2", "修订稿"),
            (chinese, "中文稿"),
        ):
            self.assertEqual(text, (archive / slug / "note.txt").read_text(encoding="utf-8"))
            self.assertFalse((archive / slug / "archive").exists())
        for root in (site, platform):
            page = (root / "index.html").read_text(encoding="utf-8")
            self.assertLess(page.index(chinese), page.index("2026-12-02-same-title"))

    def test_ci_can_create_the_branch_on_an_empty_remote(self) -> None:
        empty_origin = self.base / "empty.git"
        _git(["init", "--bare", "-b", "gh-pages", str(empty_origin)], cwd=self.base)
        site = self.base / "published-site"
        self._render("2026-12-03", "First", "首次成稿")

        ghpages.restore_site(site, str(empty_origin), allow_missing=True)
        ghpages.publish_site(self.dist, site, str(empty_origin), ["xhs_script"])

        self.assertTrue((site / "xhs_script/index.html").is_file())
        self.assertIn("refs/heads/gh-pages", _git(["ls-remote", str(empty_origin)], cwd=self.base))

    def test_publish_rejects_a_stale_snapshot(self) -> None:
        self._render("2026-12-03", "First", "第一期")
        self._publish()
        stale = self.base / "stale"
        ghpages.restore_site(stale, str(self.origin))

        self._render("2026-12-04", "Second", "第二期")
        self._publish()
        self._render("2026-12-05", "Third", "第三期")
        with self.assertRaisesRegex(ghpages.LocalPublishError, "stale info"):
            ghpages.publish_site(self.dist, stale, str(self.origin), ["xhs_script"])

        site = self._clone_site()
        self.assertEqual("第二期", (site / "xhs_script/note.txt").read_text(encoding="utf-8"))
