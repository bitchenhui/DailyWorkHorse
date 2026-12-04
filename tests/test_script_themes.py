"""爆点脚本主题、标题标记与截图版式的回归测试。"""

from __future__ import annotations

import json
import os
import unittest
from dataclasses import fields
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageColor, ImageDraw

from renderers import scriptcards
from renderers.fonts import wrap
from renderers.theme import DARK, DARK2, LIGHT, ScriptTheme, select_script_theme
from sources.script import bundle_from_script_data

FIXTURES = Path(__file__).parent / "fixtures"


def _luminance(color: str) -> float:
    def linear(channel: int) -> float:
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, ImageColor.getrgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class ScriptThemeTests(unittest.TestCase):
    def _bundle(self):
        data = json.loads((FIXTURES / "script_v2_sample_highlight.json").read_text())
        return bundle_from_script_data(data, "", data["experiences_used"])

    def test_theme_selection_defaults_and_logs_invalid_values(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIs(DARK2, select_script_theme())
        for theme in (DARK, DARK2, LIGHT):
            with self.subTest(theme=theme.name), patch.dict(os.environ, SCRIPT_THEME=theme.name):
                self.assertIs(theme, select_script_theme())
        with (
            patch.dict(os.environ, SCRIPT_THEME="unknown"),
            patch("renderers.theme.safe_print") as log,
        ):
            self.assertIs(DARK, select_script_theme())
            self.assertIn("unknown", log.call_args.args[0])

    def test_render_uses_selected_theme_for_all_eight_cards(self):
        bundle = self._bundle()
        for theme in (DARK, DARK2, LIGHT):
            with self.subTest(theme=theme.name), patch.dict(os.environ, SCRIPT_THEME=theme.name):
                images = scriptcards.render(bundle).images
                self.assertEqual(8, len(images))
                for asset in images:
                    self.assertEqual((1080, 1440), asset.image.size)
                    self.assertEqual(ImageColor.getrgb(theme.background), asset.image.getpixel((0, 0)))
                if theme.progress:
                    x = theme.margin + theme.content_width // 2
                    y = theme.progress_y + theme.progress_height // 2
                    self.assertEqual(ImageColor.getrgb(theme.line), images[0].image.getpixel((x, y)))
                    self.assertEqual(ImageColor.getrgb(theme.accent), images[-1].image.getpixel((x, y)))

    def test_dark2_layout_draws_all_text_inside_the_canvas_and_numbers_each_card(self):
        bundle = self._bundle()
        flow = bundle.script.pages[3]
        self.assertEqual("assets/screenshots/orchestration-flow.png", flow["image"])
        self.assertEqual("contain", flow["image_fit"])
        self.assertEqual("assets/screenshots/orca.png", bundle.script.cover_image)
        text_calls = []
        draw_text = ImageDraw.ImageDraw.text

        def check_text(draw, xy, text, *args, **kwargs):
            font = kwargs["font"]
            stroke = kwargs.get("stroke_width", 0)
            left, top, right, bottom = draw.textbbox(xy, text, font=font, stroke_width=stroke)
            self.assertGreaterEqual(min(left, top), 0, text)
            self.assertLessEqual(right, scriptcards.WIDTH, text)
            self.assertLessEqual(bottom, scriptcards.HEIGHT, text)
            text_calls.append(text)
            return draw_text(draw, xy, text, *args, **kwargs)

        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(ImageDraw.ImageDraw, "text", new=check_text),
        ):
            assets = scriptcards.render(bundle).images

        self.assertEqual([f"card_{i:02d}.png" for i in range(1, 9)], [a.name for a in assets])
        self.assertEqual(
            [f"{i:02d} / 08" for i in range(1, 9)],
            [text for text in text_calls if text.endswith(" / 08")],
        )
        self.assertEqual(6, text_calls.count("2026-12-03 · AI 工具攻略"))
        self.assertEqual(1, text_calls.count("2026-12-03 · 实践分享"))

    def test_dark2_wrapped_lines_do_not_start_with_punctuation(self):
        bundle = self._bundle()
        bundle.script.pages[0]["body"] = (
            "先核对任务，再挑工具。把工作拆成几步：先跑样本，再看输出，"
            "最后复查结果。哪一步出了问题？记下报错，再回到对应步骤。"
        ) * 2
        punct = "，。、；：！？）」』%"
        checked = []

        def check_wrap(*args, **kwargs):
            lines = wrap(*args, **kwargs)
            for line in lines:
                self.assertFalse(line and line[0] in punct, line)
            checked.append(lines)
            return lines

        with patch.object(scriptcards, "wrap", side_effect=check_wrap):
            scriptcards.render(bundle, theme=DARK2)
        self.assertTrue(any(len(lines) >= 3 for lines in checked))

    def test_title_markers_become_ranges_and_survive_json_roundtrip(self):
        bundle = self._bundle()
        title = bundle.script.titles[0]
        self.assertEqual("plan 多不是负担，是阵容", title["text"])
        self.assertEqual(["plan 多", "阵容"], [title["text"][a:b] for a, b in title["highlights"]])
        page = bundle.script.pages[0]
        self.assertEqual("我的分工原则：全员上场", page["heading"])
        self.assertEqual([(7, 11)], page["heading_highlights"])
        self.assertNotIn("**", scriptcards.build_note(bundle))

        data = json.loads(scriptcards.build_script_json(bundle))
        self.assertEqual("**plan 多**不是负担，是**阵容**", data["titles"][0]["text"])
        self.assertEqual("我的分工原则：**全员上场**", data["pages"][0]["heading"])
        data["image_fit"] = "contain"
        data["pages"][2]["image_fit"] = "cover-top"
        rebuilt = bundle_from_script_data(data, "", bundle.experiences)
        self.assertEqual(bundle.script.titles, rebuilt.script.titles)
        self.assertEqual("contain", rebuilt.script.image_fit)
        self.assertEqual("cover-top", rebuilt.script.pages[2]["image_fit"])

    def test_cover_top_crops_portrait_to_top_four_by_three(self):
        self.assertEqual((0, 0, 1616, 1212), scriptcards._cover_top_box(1616, 1920))
        self.assertEqual((300, 0, 1500, 900), scriptcards._cover_top_box(1800, 900))
        shot = Image.new("RGB", (80, 120), "green")
        ImageDraw.Draw(shot).rectangle((0, 60, 79, 119), fill="red")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "shot.png"
            shot.save(path)
            image = Image.new("RGB", (1080, 1440), DARK2.background)
            scriptcards._paste_feature_shot(image, path, 100, 720, "", DARK2)
            self.assertEqual(ImageColor.getrgb("green"), image.getpixel((200, 750)))
            scriptcards._paste_feature_shot(image, path, 100, 720, "contain", DARK2)
            self.assertEqual(ImageColor.getrgb(DARK2.panel), image.getpixel((200, 750)))
            self.assertEqual(ImageColor.getrgb("red"), image.getpixel((540, 500)))

    def test_three_presets_have_their_palette_and_layout_fields(self):
        for theme in (DARK, DARK2, LIGHT):
            with self.subTest(theme=theme.name):
                self.assertIsInstance(theme, ScriptTheme)
                for field in fields(ScriptTheme):
                    value = getattr(theme, field.name)
                    self.assertIsNotNone(value, field.name)
                    if isinstance(value, str):
                        self.assertTrue(value, field.name)
        self.assertEqual((912, 960, 960), tuple(t.content_width for t in (DARK, DARK2, LIGHT)))
        self.assertEqual(112, DARK2.title_max_size)
        self.assertEqual("#FAF7F2", LIGHT.background)

    def test_modern_themes_have_at_least_4_5_text_contrast(self):
        for theme in (LIGHT, DARK2):
            pairs = [
                (theme.ink, theme.background),
                (theme.body, theme.background),
                (theme.angle, theme.background),
                (theme.muted, theme.background),
                (theme.body, theme.panel),
                (theme.body, theme.zebra),
                (theme.chip_ink, theme.chip_fill),
                (theme.highlight_ink, theme.accent),
                (theme.highlight_ink, theme.accent2),
                (theme.header_ink, theme.header_fill),
            ]
            if theme.step_stroke:
                # 白色序号以深色描边与薄荷绿底隔开。
                pairs.extend([(theme.step_ink, theme.ink), (theme.ink, theme.accent)])
            else:
                pairs.append((theme.step_ink, theme.accent))
            for foreground, background in pairs:
                with self.subTest(theme=theme.name, foreground=foreground, background=background):
                    low, high = sorted((_luminance(foreground), _luminance(background)))
                    self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)
