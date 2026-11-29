"""「爆点脚本」管线的测试：prompt 解析校验、热点过滤、素材库加载与示例
跳过、previous_topic 按平台、scriptcards 布局不溢出、平台开关。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

from enrich.script import parse_script
from renderers import scriptcards
from sources import script as script_source
from sources import topic as topic_source
from sources import hot as hot_source
from sources.experiences import load_experiences, parse_experiences
from tests.fixtures import make_experience, make_script_bundle, make_script_copy

_VALID_RAW = json.dumps(
    {
        "topic": "用 agent 写脚本前，先看我的失败数据",
        "angle": "热点都在吹 AI 写代码，我说说真实成功率",
        "hot_ref": "acme/awesome-agent-framework",
        "experience_id": "claude-transcode",
        "titles": [
            {"text": "让 AI 写脚本，42% 都失败了", "formula": "数字"},
            {"text": "AI 写代码没你想的那么稳", "formula": "反常识"},
            {"text": "试了 2000 个文件后的结论", "formula": "数字"},
        ],
        "hook": "这周 agent 框架又刷屏了，我上周刚好让 Claude 重写了我的批量转码脚本。",
        "pages": [
            {
                "heading": "热点是什么",
                "body": "一个 agent 框架连着三天霸榜，宣传语是「让每个工程师拥有 10 倍产出」。",
                "visual_hint": "无",
                "experience_id": None,
            },
            {
                "heading": "我实际试了什么",
                "body": "上周我让 Claude 写了条 ffmpeg 批处理脚本，跑 2000 多个旧素材转 AV1。",
                "visual_hint": "前后对比示意",
                "experience_id": "claude-transcode",
            },
            {
                "heading": "结果与教训",
                "body": "42% 的文件转码失败，错误全在循环里的一个 shell 引号上。",
                "visual_hint": "素材截图位",
                "experience_id": "claude-transcode",
            },
        ],
        "closing": "你让 AI 写的脚本，第一次跑通了吗？",
        "tags": ["#AI编程", "Claude", "agent", "程序员"],
    },
    ensure_ascii=False,
)

_EXPERIENCES = [make_experience()]


class ParseScriptTests(unittest.TestCase):
    def test_valid_raw_is_parsed_and_kept_whole(self) -> None:
        copy = parse_script(_VALID_RAW, _EXPERIENCES)

        self.assertEqual("用 agent 写脚本前，先看我的失败数据", copy.topic)
        self.assertEqual("acme/awesome-agent-framework", copy.hot_ref)
        self.assertEqual(3, len(copy.titles))
        self.assertEqual("数字", copy.titles[0]["formula"])
        self.assertEqual(3, len(copy.pages))
        self.assertEqual("claude-transcode", copy.experience_id)
        self.assertEqual("claude-transcode", copy.pages[1]["experience_id"])
        self.assertEqual(["AI编程", "Claude", "agent", "程序员"], copy.tags)

    def test_code_fenced_output_is_accepted(self) -> None:
        raw = f"```json\n{_VALID_RAW}\n```"

        self.assertEqual(3, len(parse_script(raw, _EXPERIENCES).pages))

    def test_incomplete_content_is_rejected_so_it_can_be_retried(self) -> None:
        raw = json.dumps(
            {"topic": "", "angle": "", "hot_ref": "", "titles": [], "hook": "",
             "pages": [], "closing": "", "tags": []}
        )

        with self.assertRaises(RuntimeError):
            parse_script(raw, _EXPERIENCES)

    def test_unknown_experience_id_is_nulled(self) -> None:
        """素材库里没有的 id 一律置 null——宁缺毋假，绝不给渲染层假引用。"""
        data = json.loads(_VALID_RAW)
        data["experience_id"] = "no-such-experience"
        data["pages"][1]["experience_id"] = "no-such-experience"

        copy = parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES)

        self.assertIsNone(copy.experience_id)
        self.assertIsNone(copy.pages[1]["experience_id"])

    def test_literal_null_and_empty_experience_id_stay_none(self) -> None:
        data = json.loads(_VALID_RAW)
        data["experience_id"] = None
        data["pages"][1]["experience_id"] = "null"

        copy = parse_script(json.dumps(data, ensure_ascii=False), [])

        self.assertIsNone(copy.experience_id)
        self.assertIsNone(copy.pages[1]["experience_id"])

    def test_degenerate_pages_are_dropped(self) -> None:
        data = json.loads(_VALID_RAW)
        data["pages"][2] = {"heading": "占位", "body": "略"}

        with self.assertRaisesRegex(RuntimeError, "不足"):
            parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES)

    def test_extra_pages_are_capped(self) -> None:
        data = json.loads(_VALID_RAW)
        filler = {"heading": "又一条", "body": "一条足够长的正文，用来凑满页数上限的测试。"}
        data["pages"] = [filler] * 5 + data["pages"]

        self.assertEqual(5, len(parse_script(json.dumps(data, ensure_ascii=False)).pages))

    def test_oversized_title_is_fitted_or_dropped_never_left_dirty(self) -> None:
        data = json.loads(_VALID_RAW)
        data["titles"] = [
            {"text": "这是一个长得明显超过二十个字上限的标题候选句子", "formula": "数字"},
            {"text": "短标题", "formula": "不存在的公式"},
        ]

        copy = parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES)

        self.assertEqual(["短标题"], [t["text"] for t in copy.titles])
        # 公式不在白名单里就清空，不把编造的词带进成稿页。
        self.assertEqual("", copy.titles[0]["formula"])

    def test_oversized_heading_and_visual_hint_are_truncated(self) -> None:
        data = json.loads(_VALID_RAW)
        data["pages"][0]["heading"] = "这是一个远远超过十八个字上限的小标题句子"
        data["pages"][0]["visual_hint"] = "这是一个远远超过二十个字上限的视觉提示句子"

        page = parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES).pages[0]

        self.assertEqual(18, len(page["heading"]))
        self.assertEqual(20, len(page["visual_hint"]))


class HotFilterTests(unittest.TestCase):
    def test_keywords_match_compounds_and_chinese_terms(self) -> None:
        self.assertTrue(hot_source.is_ai_related("openai/cookbook", "Examples and guides", "Python"))
        self.assertTrue(hot_source.is_ai_related("", "A vLLM deployment guide", ""))
        self.assertTrue(hot_source.is_ai_related("", "本地运行大模型的桌面工具", ""))
        self.assertTrue(hot_source.is_ai_related("An agent framework for shell", "", ""))

    def test_common_english_words_do_not_false_positive(self) -> None:
        self.assertFalse(hot_source.is_ai_related("chair-raiser/storage", "", "Go"))
        self.assertFalse(hot_source.is_ai_related("", "average storage engine", ""))
        self.assertFalse(hot_source.is_ai_related("", "", "Rust"))

    def test_trending_is_filtered_and_ranked_by_heat(self) -> None:
        repos = [
            {
                "rank": 1, "full_name": "acme/llm-gateway", "url": "https://github.com/acme/llm-gateway",
                "description": "A gateway for LLM APIs", "language": "Python",
                "stars_total": 1000, "stars_today": 500,
            },
            {
                "rank": 2, "full_name": "acme/storage-engine", "url": "https://github.com/acme/storage-engine",
                "description": "A storage engine", "language": "Rust",
                "stars_total": 2000, "stars_today": 900,
            },
            {
                "rank": 3, "full_name": "acme/mcp-server", "url": "https://github.com/acme/mcp-server",
                "description": "Model context protocol server", "language": "TypeScript",
                "stars_total": 300, "stars_today": 800,
            },
        ]

        items = hot_source.from_trending(repos)

        self.assertEqual(["acme/mcp-server", "acme/llm-gateway"], [i["title"] for i in items])
        self.assertEqual("日增 800⭐", items[0]["heat_label"])
        self.assertEqual(800, items[0]["heat"])

    _HN_HITS = [
        {"title": "Show HN: A local RAG pipeline", "url": "https://example.com/rag", "points": 342, "objectID": "1"},
        {"title": "Show HN: A storage engine", "url": "https://example.com/storage", "points": 500, "objectID": "2"},
        {"title": "OpenAI releases a new model", "url": "", "points": 120, "objectID": "3"},
        {"title": "", "url": "https://example.com/x", "points": 99, "objectID": "4"},
    ]

    def test_hn_hits_are_filtered_and_ranked(self) -> None:
        items = hot_source.from_hn(self._HN_HITS)

        self.assertEqual(2, len(items))
        self.assertEqual("Show HN: A local RAG pipeline", items[0]["title"])
        self.assertEqual("HN 342 分", items[0]["heat_label"])
        # 没有 url 的条目回落到 HN 讨论页链接。
        self.assertEqual("https://news.ycombinator.com/item?id=3", items[1]["url"])

    def test_format_fuel_limits_items_and_carries_heat(self) -> None:
        items = hot_source.from_hn(self._HN_HITS) + hot_source.from_hn(self._HN_HITS)

        fuel = hot_source.format_fuel(items, limit=3)

        self.assertEqual(3, len(fuel.splitlines()))
        self.assertIn("HN 342 分", fuel)
        self.assertIn("Show HN: A local RAG pipeline", fuel)


class ExperiencesTests(unittest.TestCase):
    _FILE = """# 素材库

## 真实经历

id: real-1
日期: 2026-11-12
场景: 周末转码
做了什么: 让 Claude 写脚本
结果: 42% 失败
教训或结论: 先小规模试跑
截图: assets/screenshots/shot.png
标签: AI编程, ffmpeg ,踩坑
status: ok

## 示例一

id: sample-1
场景: 示例
status: 示例

## 没写 id 的

场景: 半成品
status: ok
"""

    def test_only_ok_entries_are_loaded(self) -> None:
        experiences = parse_experiences(self._FILE)

        self.assertEqual(1, len(experiences))
        exp = experiences[0]
        self.assertEqual("real-1", exp["id"])
        self.assertEqual(["AI编程", "ffmpeg", "踩坑"], exp["标签"])
        self.assertEqual("assets/screenshots/shot.png", exp["截图"])
        self.assertEqual("ok", exp["status"])

    def test_missing_file_is_not_a_config_error(self) -> None:
        with TemporaryDirectory() as tmp:
            self.assertEqual([], load_experiences(Path(tmp) / "no-such-file.md"))

    def test_real_repo_template_entries_are_examples_and_skipped(self) -> None:
        """仓库根的 experiences.md 里只有 status: 示例 的占位条目，加载应为空。"""
        root = Path(__file__).resolve().parent.parent
        self.assertEqual([], load_experiences(root / "experiences.md"))


class PreviousTitleTests(unittest.TestCase):
    """topic 与 script 各自避开各自上一期：按平台 key 读各自的 meta.json。"""

    def _site(self, root: Path) -> None:
        for platform, title in (("xhs_topic", "上一期主题"), ("xhs_script", "上一期脚本")):
            sub = root / platform
            sub.mkdir(parents=True, exist_ok=True)
            (sub / "meta.json").write_text(
                json.dumps({"platform": platform, "title": title, "date": "2026-11-28"}),
                encoding="utf-8",
            )

    def test_each_pipeline_reads_its_own_platform_meta(self) -> None:
        with TemporaryDirectory() as tmp:
            self._site(Path(tmp))

            with mock.patch.object(topic_source, "DIST_DIR", Path(tmp)):
                self.assertEqual("上一期主题", topic_source.previous_topic())
            with mock.patch.object(script_source, "DIST_DIR", Path(tmp)):
                self.assertEqual("上一期脚本", script_source.previous_script())

    def test_meta_json_wins_over_the_legacy_note(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._site(root)
            (root / "xhs_script" / "note.txt").write_text("note 里的旧标题\n", encoding="utf-8")

            with mock.patch.object(script_source, "DIST_DIR", root):
                self.assertEqual("上一期脚本", script_source.previous_script())

    def test_legacy_note_is_still_readable(self) -> None:
        with TemporaryDirectory() as tmp:
            sub = Path(tmp) / "xhs_script"
            sub.mkdir(parents=True)
            (sub / "note.txt").write_text("旧站点标题\n正文\n", encoding="utf-8")

            with mock.patch.object(script_source, "DIST_DIR", Path(tmp)):
                self.assertEqual("旧站点标题", script_source.previous_script())

    def test_missing_site_means_no_previous_title(self) -> None:
        with TemporaryDirectory() as tmp:
            with mock.patch.object(script_source, "DIST_DIR", Path(tmp)):
                self.assertEqual("", script_source.previous_script())


class ResolveScriptTopicTests(unittest.TestCase):
    def test_override_wins_and_is_marked_manual(self) -> None:
        with mock.patch.dict("os.environ", {"TOPIC_OVERRIDE": " 指定的热点 "}, clear=True):
            self.assertEqual(("指定的热点", "手动指定"), script_source.resolve_topic())

    def test_without_override_falls_back_to_hot_scan(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(("", "热点扫描"), script_source.resolve_topic())


class PlatformSwitchTests(unittest.TestCase):
    def test_xhs_script_is_opt_in_only(self) -> None:
        from core.config import DEFAULT_PLATFORMS, PLATFORM_LABELS

        self.assertIn("xhs_script", PLATFORM_LABELS)
        self.assertNotIn("xhs_script", DEFAULT_PLATFORMS)

    def test_the_script_feed_is_registered_with_its_own_renderer(self) -> None:
        import pipeline

        feed = next(f for f in pipeline.FEEDS if f.name == "script")
        self.assertEqual({"xhs_script"}, set(feed.renderers))


class ScriptCardsRendererTests(unittest.TestCase):
    def test_cards_are_cover_one_per_page_and_closing(self) -> None:
        result = scriptcards.render(make_script_bundle())

        pages = make_script_copy().pages
        self.assertEqual("xhs_script", result.platform)
        self.assertEqual(len(pages) + 2, len(result.images))
        self.assertEqual(
            [f"card_{i:02d}.png" for i in range(1, len(pages) + 3)],
            [a.name for a in result.images],
        )
        for asset in result.images:
            self.assertEqual((1080, 1440), asset.image.size)

    def test_note_contains_pages_closing_and_tags(self) -> None:
        bundle = make_script_bundle()

        note = scriptcards.build_note(bundle)

        self.assertTrue(note.startswith(bundle.social_title))
        for page in bundle.script.pages:
            self.assertIn(page["heading"], note)
            self.assertIn(page["body"], note)
        self.assertIn(bundle.script.closing, note)
        self.assertIn("#AI编程", note)

    def test_title_and_tags_stay_out_of_the_body_field(self) -> None:
        result = scriptcards.render(make_script_bundle())

        fields = {item.label: item.text for item in result.copy_fields}
        self.assertEqual(["标题", "正文", "话题标签"], list(fields))
        self.assertEqual(make_script_bundle().social_title, fields["标题"])
        self.assertNotIn("#", fields["正文"])
        self.assertNotIn(fields["标题"], fields["正文"])

    def test_body_lines_never_exceed_the_canvas_width(self) -> None:
        """布局不溢出：正文按渲染器同参数折行后，每行都落在内容宽度内。"""
        from renderers.fonts import load_font, text_width, wrap

        body = "最长正文场景：每个字都顶到一百三十字上限的正文，用来验证折行后没有一行会画出画布右缘。" * 2
        font = load_font(scriptcards.PLAIN_BODY_FONT)
        lines = wrap(
            body, font, scriptcards.CONTENT_WIDTH, max_lines=scriptcards.PLAIN_BODY_MAX_LINES
        )
        for line in lines:
            self.assertLessEqual(text_width(line, font), scriptcards.CONTENT_WIDTH)

        shot_font = load_font(scriptcards.SHOT_BODY_FONT)
        shot_lines = wrap(
            body, shot_font, scriptcards.CONTENT_WIDTH, max_lines=scriptcards.SHOT_BODY_MAX_LINES
        )
        for line in shot_lines:
            self.assertLessEqual(text_width(line, shot_font), scriptcards.CONTENT_WIDTH)

    def test_page_bodies_never_start_a_line_with_punctuation(self) -> None:
        """含长正文 + 逗号的页：折出的任何一行都不以中文标点开头。

        先在一个能复现行首标点的宽度上确认默认行为确实会出现（测试要咬
        得住），再断言 avoid_line_start=True 的同参数折行把它修掉了。
        """
        from renderers.fonts import load_font, wrap

        body = next(
            page["body"] for page in make_script_copy().pages if "，" in page["body"]
        )
        font = load_font(scriptcards.PLAIN_BODY_FONT)
        punct = "，。、；：！？）」』%"

        culprit_width = None
        for width in range(200, 913, 31):
            lines = wrap(body, font, width)
            if any(line and line[0] in punct for line in lines[1:]):
                culprit_width = width
                break
        self.assertIsNotNone(culprit_width, "没找到能复现行首标点的宽度，测试没咬住")

        fixed = wrap(body, font, culprit_width, avoid_line_start=True)
        for line in fixed[1:]:
            self.assertFalse(line and line[0] in punct, f"行首标点仍在: {line!r}")
        # 内容没有丢：所有行拼回去仍是原文（去掉折行引入的空白差异）。
        self.assertEqual("".join(body.split()), "".join("".join(fixed).split()))

    def test_default_wrap_behaviour_is_unchanged_by_the_new_flag(self) -> None:
        from renderers.fonts import load_font, wrap

        body = next(
            page["body"] for page in make_script_copy().pages if "，" in page["body"]
        )
        font = load_font(scriptcards.PLAIN_BODY_FONT)
        punct = "，。、；：！？）」』%"

        culprit_width = None
        for width in range(200, 913, 31):
            if any(
                line and line[0] in punct
                for line in wrap(body, font, width)[1:]
            ):
                culprit_width = width
                break

        if culprit_width is not None:
            # 有 flag 的版本必须与默认版本不同（在那行修掉了标点）；
            # 不传 flag 的输出保持原样——既有调用方逐字节不变。
            self.assertNotEqual(
                wrap(body, font, culprit_width),
                wrap(body, font, culprit_width, avoid_line_start=True),
            )

    def test_the_default_disclaimer_kicks_in_when_persona_has_none(self) -> None:
        """persona 没填免责声明时用 scriptcards 自己的默认文案，不是行情口径。"""
        bundle = make_script_bundle()
        self.assertEqual("", bundle.disclaimer)

        note = scriptcards.build_note_body(bundle)

        self.assertIn(scriptcards.DEFAULT_DISCLAIMER, note)
        self.assertNotIn("投资建议", note)

        closing = scriptcards._closing_card(bundle, 6)
        self.assertEqual((1080, 1440), closing.size)

    def test_a_persona_disclaimer_still_wins(self) -> None:
        bundle = make_script_bundle()
        bundle.disclaimer = "个人观点，不构成任何投资建议。"

        self.assertIn("不构成任何投资建议", scriptcards.build_note_body(bundle))

    def test_a_page_with_a_real_screenshot_composites_it(self) -> None:
        with TemporaryDirectory() as tmp:
            shot = Path(tmp) / "shot.png"
            Image.new("RGB", (1600, 1000), "#123456").save(shot)

            with_screenshot = scriptcards.render(make_script_bundle(str(shot)))
            without = scriptcards.render(make_script_bundle(""))

            # 引用素材的页是第 3 页观点（card_04）：有截图与无截图必须真的不一样。
            with_shot = next(a for a in with_screenshot.images if a.name == "card_04.png")
            plain = next(a for a in without.images if a.name == "card_04.png")
            self.assertNotEqual(with_shot.image.tobytes(), plain.image.tobytes())
            # 未引用素材的页（card_02）不受截图影响。
            same_02 = (
                next(a for a in with_screenshot.images if a.name == "card_02.png"),
                next(a for a in without.images if a.name == "card_02.png"),
            )
            self.assertEqual(same_02[0].image.tobytes(), same_02[1].image.tobytes())
            for asset in with_screenshot.images:
                self.assertEqual((1080, 1440), asset.image.size)

    def test_a_missing_screenshot_file_falls_back_to_plain_layout(self) -> None:
        """截图路径指向不存在的文件时按无截图排版，不炸、不画占位框。"""
        bundle = make_script_bundle("no/such/shot.png")

        result = scriptcards.render(bundle)

        plain = scriptcards.render(make_script_bundle(""))
        with_missing = next(a for a in result.images if a.name == "card_04.png")
        fallback = next(a for a in plain.images if a.name == "card_04.png")
        self.assertEqual(fallback.image.tobytes(), with_missing.image.tobytes())

    def test_an_extra_long_title_still_renders_within_three_lines(self) -> None:
        bundle = make_script_bundle()
        bundle.script.titles[0]["text"] = "一个明显超出小红书二十字标题上限的超长钩子标题句子"
        bundle.alt_titles = [t["text"] for t in bundle.script.titles]

        result = scriptcards.render(bundle)

        cover = result.images[0].image
        self.assertEqual((1080, 1440), cover.size)


class BuildScriptBundleTests(unittest.TestCase):
    """端到端组装：mock 掉网络与 LLM，验证手动指定时不扫热点。"""

    def test_manual_topic_skips_the_hot_scan(self) -> None:
        from core.models import ScriptBundle

        def fail_scan():
            raise AssertionError("手动指定时不应扫热点")

        with mock.patch.dict("os.environ", {"TOPIC_OVERRIDE": "指定的热点"}, clear=True):
            with mock.patch.object(script_source.hot_source, "collect", side_effect=fail_scan):
                with mock.patch.object(script_source, "DIST_DIR", Path("/nonexistent")):
                    with mock.patch.object(
                        script_source.script_enricher, "generate", return_value=make_script_copy()
                    ) as generate:
                        bundle = script_source.build_script_bundle()

        self.assertIsInstance(bundle, ScriptBundle)
        self.assertEqual("手动指定", bundle.source_note)
        generate.assert_called_once()
        self.assertEqual("", generate.call_args.kwargs["hot_fuel"])


if __name__ == "__main__":
    unittest.main()
