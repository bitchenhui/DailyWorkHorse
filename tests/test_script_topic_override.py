"""手动选题、攻略素材纪律与读者端产物的回归测试。"""

import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pipeline
from enrich import script
from renderers import scriptcards
from sources import script as script_source
from tests.fixtures import make_script_bundle, make_script_copy


class TopicOverrideTests(unittest.TestCase):
    def test_cli_topic_flows_into_prompt_and_fills_missing_hot_ref(self) -> None:
        with mock.patch("core.config.load_dotenv"):
            import main as cli

        topic = "用 Claude Code  切换供应商"
        data = asdict(make_script_copy())
        del data["hot_ref"]

        with TemporaryDirectory() as tmp:
            dist = Path(tmp)
            with (
                mock.patch("sys.argv", ["main.py", "--dry-run", "--topic", topic]),
                mock.patch.dict("os.environ", {"ENABLED_PLATFORMS": "xhs_script"}, clear=True),
                mock.patch.object(pipeline, "DIST_DIR", dist),
                mock.patch.object(script_source, "DIST_DIR", dist),
                mock.patch.object(script_source, "load_persona", return_value="## 我是谁\n\n工程师"),
                mock.patch.object(script_source, "load_experiences", return_value=[]),
                mock.patch.object(script_source.hot_source, "collect") as collect,
                mock.patch.object(script.llm, "complete", return_value=json.dumps(data)) as complete,
            ):
                self.assertEqual(0, cli.main())
            result = json.loads((dist / "xhs_script" / "script.json").read_text(encoding="utf-8"))

        collect.assert_not_called()
        complete.assert_called_once()
        user_prompt = complete.call_args.args[1]
        self.assertIn(f"=== 主人指定的热点/角度 ===\n{topic}\n", user_prompt)
        self.assertIn("hot_ref 照抄这句话；不要写热点缺位", user_prompt)
        self.assertNotIn("今日热点素材为空", user_prompt)
        self.assertEqual(topic, result["hot_ref"])
        self.assertEqual(topic, result["topic_override"])

    def test_user_prompt_without_override_is_unchanged(self) -> None:
        for hot_fuel, hot_section in (
            ("热点 A", "=== 今日热点素材（从中选 1 个，hot_ref 原样抄其标题） ===\n热点 A"),
            ("", "今日热点素材为空：请写一条「热点缺位」的说明性 angle，不得编造热点"),
        ):
            with self.subTest(hot_fuel=hot_fuel):
                expected = (
                    f"=== 人设 ===\n工程师\n\n=== 今日安排 ===\n\n{hot_section}\n\n"
                    "=== 素材库 ===\n（空：experience_id 必须为 null，不得编造亲身经历）\n\n"
                    "=== 数字纪律 ===\n素材库可用数字：（无）\n"
                    "主人给定的补充数字：3 次（没有就不写数字）\n\n"
                    "=== 必须避开 ===\n这个主题最近刚发过：上一期"
                )
                self.assertEqual(
                    expected, script._build_user_prompt("工程师", hot_fuel, [], "上一期", "3 次")
                )

    def test_script_file_still_requires_hot_ref(self) -> None:
        data = asdict(make_script_copy())
        data["hot_ref"] = None
        data["topic_override"] = "手动选题"

        with self.assertRaisesRegex(RuntimeError, "缺 hot_ref"):
            script_source.bundle_from_script_data(data, "", [])

    def test_system_prompt_requires_sourced_details_and_self_check(self) -> None:
        for phrase in (
            "命令、按钮名、设置项、价格、数字、模型名只能来自 experiences.md 或 SCRIPT_EXTRA_NUMBERS",
            "用动作描述代替，例如「在 CC Switch 里切到对应供应商」",
            "输出前自检：逐条检查 steps、items 和 table 的每个单元格",
            "发现没有素材依据的命令或数字就改成动作描述",
            "标「待补」或「待主人补」的字段视为没有信息，不能据此写结论",
            "每个单元格不超过 20 字",
        ):
            self.assertIn(phrase, script.SYSTEM_PROMPT)


class GuideOutputTests(unittest.TestCase):
    def test_long_tool_name_survives_parsing_and_fits_the_table(self) -> None:
        tool_name = "Claude Code + Switch"
        data = asdict(make_script_copy())
        data["pages"][0].update(
            type="table",
            table={"columns": ["工具名称对照结果汇总说明" * 2] * 4, "rows": [[tool_name] * 4] * 3},
        )
        page = script.parse_script(json.dumps(data)).pages[0]
        table = page["table"]
        self.assertEqual(tool_name, table["rows"][0][0])
        self.assertEqual(20, len(table["columns"][0]))

        size, widths = scriptcards._table_metrics(table["columns"], table["rows"])
        self.assertLess(size, scriptcards.TABLE_CELL_FONT)
        header_font = scriptcards.load_font(size, bold=True)
        cell_font = scriptcards.load_font(size)
        for column, width in zip(table["columns"], widths):
            self.assertLessEqual(scriptcards.text_width(column, header_font), width)
            self.assertLessEqual(scriptcards.text_width(tool_name, cell_font), width)

    def test_note_includes_guide_content_under_each_page(self) -> None:
        bundle = make_script_bundle()
        bundle.script.pages = [
            {
                "type": "steps",
                "heading": "步骤",
                "body": "开始配置",
                "steps": ["打开工具", "切换供应商"],
            },
            {
                "type": "table",
                "heading": "对比",
                "body": "对照本次实践",
                "table": {
                    "columns": ["工具", "设置", "结果"],
                    "rows": [["甲", "自动", "通过"], ["乙", "手动", "通过"]],
                },
            },
            {
                "type": "checklist",
                "heading": "清单",
                "body": "操作完成后",
                "items": ["检查设置", "保存结果"],
            },
        ]
        note = scriptcards.render(bundle).text_files["note.txt"]
        self.assertIn(
            "01｜步骤\n开始配置\n1. 打开工具\n2. 切换供应商\n\n"
            "02｜对比\n对照本次实践\n- 甲｜自动｜通过\n- 乙｜手动｜通过\n\n"
            "03｜清单\n操作完成后\n- 检查设置\n- 保存结果",
            note,
        )

    def test_manual_cover_uses_reader_facing_footer(self) -> None:
        bundle = make_script_bundle()
        bundle.source_note = "手动指定"
        manual_cover = scriptcards._cover_card(bundle, 6)
        bundle.source_note = "实践分享"
        self.assertEqual(scriptcards._cover_card(bundle, 6).tobytes(), manual_cover.tobytes())
