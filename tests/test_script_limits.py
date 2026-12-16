"""脚本页数、正文边界及封面和收尾排版。"""

import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

from enrich import script
from renderers import fonts, scriptcards
from renderers.theme import DARK, DARK2, LIGHT
from sources import script as source
from tests.fixtures import make_script_bundle, make_script_copy


class LayoutTests(unittest.TestCase):
    def test_closing_matches_content_footer(self):
        images = scriptcards.render(make_script_bundle(), theme=DARK).images
        area = (DARK.margin, 1320, 700, 1400)
        footer = images[-1].image.crop(area)
        self.assertGreater(len(footer.getcolors(100000)), 1)
        self.assertEqual(images[1].image.crop(area).tobytes(), footer.tobytes())

    def test_chip_shrinks_then_wraps_without_loss(self):
        bundle = make_script_bundle()
        bundle.script.hot_ref = "热点" * 55
        with mock.patch.object(scriptcards, "_draw_mixed_lines", wraps=scriptcards._draw_mixed_lines) as draw:
            scriptcards._cover_card(bundle, 6)
        lines, font = draw.call_args_list[0].args[2:4]
        self.assertEqual(18, font.size)
        self.assertGreater(len(lines), 1)
        self.assertEqual(bundle.script.hot_ref, "".join(lines))
        for line in lines:
            self.assertLessEqual(fonts.text_width(line, font) + 56, DARK.content_width)

    def test_cover_centers_text_and_actual_shot_height(self):
        bundle = make_script_bundle()
        bundle.identity = "工程师"
        with TemporaryDirectory() as tmp, mock.patch.object(
            scriptcards, "_draw_mixed_lines", wraps=scriptcards._draw_mixed_lines
        ) as draw:
            def chip_top():
                draw.reset_mock()
                scriptcards._cover_card(bundle, 6)
                return draw.call_args_list[0].args[1][1] - 13

            plain = chip_top()
            angle = draw.call_args_list[-2].args
            bottom = angle[1][1] + len(angle[2]) * angle[5]
            self.assertAlmostEqual(plain - DARK.cover_shot_top, DARK.cover_image_bottom - bottom, delta=1)
            bundle.script.cover_image = str(Path(tmp) / "shot.png")
            Image.new("RGB", (800, 100)).save(bundle.script.cover_image)
            self.assertEqual(plain - (100 + 24 + 36) // 2, chip_top())

    def test_keep_words_and_punctuation_together(self):
        font = fonts.load_font(32)
        for text, word, count in [("公司订阅，", "订阅", 3), ("模型在它背后", "它背后", 4)]:
            lines = fonts.wrap(text, font, fonts.text_width(text[:count], font), avoid_line_start=True)
            self.assertTrue(any(word in line for line in lines))
            self.assertFalse(any(line.startswith("，") for line in lines))
            self.assertEqual(text, "".join(lines))


class ScriptLimitTests(unittest.TestCase):
    def setUp(self):
        self.data = asdict(make_script_copy())

    def test_body_stops_at_sentence_and_marks_omission(self):
        page = self.data["pages"][0]
        page.update(type="screenshot", body="甲" * 65 + "。" + "乙" * 40)
        copy = script.parse_script(json.dumps(self.data))
        self.assertEqual("甲" * 65 + "。…", copy.pages[0]["body"])
        self.assertEqual("甲" * 79 + "…", script._clip_body("甲" * 81, 80))

    def test_long_heading_survives_file_reload_and_prompt_matches(self):
        heading = "OpenAI、ChatGPT、Codex 谁管谁"
        self.data["pages"][0]["heading"] = heading
        bundle = source.bundle_from_script_data(self.data, "", [])
        self.assertEqual(heading, bundle.script.pages[0]["heading"])
        self.assertIn("每页 heading 不超过 28 字", script.SYSTEM_PROMPT)

    def test_full_width_heading_fits_all_themes(self):
        bundle = make_script_bundle()
        page = bundle.script.pages[0]
        page["heading"] = "模型" * 14
        for theme in (DARK, DARK2, LIGHT):
            with self.subTest(theme=theme.name):
                font = scriptcards._card_heading_font(page, theme)
                self.assertLessEqual(fonts.text_width(page["heading"], font), theme.content_width)
                with mock.patch.object(scriptcards, "_draw_title_lines", wraps=scriptcards._draw_title_lines) as draw:
                    scriptcards._point_card(bundle, page, 2, 6, theme)
                lines = draw.call_args.args[2]
                self.assertEqual(page["heading"], "".join(lines))
                self.assertLessEqual(len(lines), theme.heading_max_lines)

    def test_hot_ref_boundary(self):
        self.data["hot_ref"] = "热" * 20
        script.parse_script(json.dumps(self.data))
        self.data["hot_ref"] += "点"
        with self.assertRaisesRegex(RuntimeError, "hot_ref 超过 20"):
            script.parse_script(json.dumps(self.data))

    def test_file_keeps_twelve_pages_and_warns_on_thirteen(self):
        self.data["pages"] *= 3
        with mock.patch.object(script, "safe_print") as log:
            bundle = source.bundle_from_script_data(self.data, "", [])
            self.assertEqual(12, len(bundle.script.pages))
            self.assertNotIn("WARNING", str(log.call_args_list))
            self.data["pages"].append(self.data["pages"][0])
            bundle = source.bundle_from_script_data(self.data, "", [])
            self.assertEqual(12, len(bundle.script.pages))
            self.assertRegex(log.call_args.args[0], "WARNING.*13.*12")

    def test_cli_pages_reaches_prompt_and_parser(self):
        import main

        self.data["pages"] *= 2
        with (
            mock.patch.dict("os.environ", {}, clear=True),
            mock.patch("sys.argv", ["main.py", "--topic", "热点", "--pages", "8"]),
            mock.patch.object(main.pipeline, "run", side_effect=lambda **kw: source.build_script_bundle()),
            mock.patch.object(source, "load_experiences", return_value=[]),
            mock.patch.object(source, "previous_script", return_value=""),
            mock.patch.object(script.llm, "complete", return_value=json.dumps(self.data)) as complete,
        ):
            bundle = main.main()
        self.assertIn("pages：8 页", complete.call_args.args[0])
        self.assertEqual(8, len(bundle.script.pages))
        self.assertIn("pages：3–5 页", script.SYSTEM_PROMPT)
