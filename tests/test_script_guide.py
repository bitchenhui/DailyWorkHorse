"""「爆点脚本·攻略形态」的测试：新卡型的解析校验、渲染分发、封面配图、
script.json 往返。既有 ``test_script.py`` 覆盖旧观点形态，这里只测增量——
新增字段全部有默认值，旧 JSON 的行为在旧测试里继续成立。"""

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from enrich.script import (
    ANGLE_LIMIT,
    BODY_MAX_BY_TYPE,
    ITEM_LIMIT,
    STEP_LIMIT,
    TABLE_CELL_LIMIT,
    parse_script,
)
from renderers import scriptcards
from sources import script as script_source
from tests.fixtures import make_experience, make_script_bundle

# 一期合法的攻略脚本原始 JSON：5 页覆盖全部卡型，页 3 的 image 由测试
# 按需注入（tempdir 里的程序生成假图，不依赖真实截图）。
_RAW_BASE = {
    "topic": "用 agent 写脚本前，先看我的失败数据",
    "angle": "热点都在吹 AI 写代码，我说说真实成功率与绕开步骤",
    "hot_ref": "acme/awesome-agent-framework",
    "experience_id": "claude-transcode",
    "cover_image": None,
    "titles": [
        {"text": "让 AI 写脚本，42% 都失败了", "formula": "数字"},
        {"text": "AI 写代码没你想的那么稳", "formula": "反常识"},
    ],
    "hook": "这周 agent 框架又刷屏了，我上周刚好让 Claude 重写了我的批量转码脚本。",
    "pages": [
        {
            "type": "point",
            "heading": "热点是什么",
            "body": "一个 agent 框架连着三天霸榜，宣传语是「让每个工程师拥有 10 倍产出」。",
            "visual_hint": "无",
            "experience_id": None,
        },
        {
            "type": "steps",
            "heading": "照着做四步",
            "body": "复现我的完整流程，命令都能直接抄。",
            "steps": [
                "挑 10 个文件放进 tests/ 目录",
                "让 Claude 写 ffmpeg 循环脚本",
                "先跑样本看报错",
                "加 --stats 再放全量",
            ],
            "visual_hint": "steps 卡",
            "experience_id": None,
        },
        {
            "type": "screenshot",
            "heading": "翻车现场",
            "body": "42% 失败的真实终端输出，错误指向同一个 shell 引号。",
            "visual_hint": "screenshot 卡：素材截图",
            "experience_id": "claude-transcode",
        },
        {
            "type": "table",
            "heading": "两种放跑方式",
            "body": "同一批素材的对照。",
            "table": {
                "columns": ["放跑方式", "失败率", "排查耗时"],
                "rows": [
                    ["直接全量", "42%", "半天"],
                    ["先试 10 个", "0%", "10 分钟"],
                    ["加样本再全量", "0%", "15 分钟"],
                ],
            },
            "visual_hint": "table 卡",
            "experience_id": None,
        },
        {
            "type": "checklist",
            "heading": "放全量前的检查",
            "body": "过一遍这四条再放跑。",
            "items": [
                "样本集：先挑 10 个文件",
                "报错归因：是否同一类错误",
                "加 --dry-run 验证",
                "备好回滚命令",
            ],
            "visual_hint": "checklist 卡",
            "experience_id": None,
        },
    ],
    "closing": "你让 AI 写的脚本，第一次跑通了吗？",
    "tags": ["AI编程", "Claude", "agent", "程序员"],
}

_EXPERIENCES = [make_experience()]


def _raw(**overrides) -> str:
    data = json.loads(json.dumps(_RAW_BASE, ensure_ascii=False))
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


def _digest(image: Image.Image) -> str:
    """字节指纹：断言消息里放哈希而不是整卡原始字节，失败输出才可读。"""
    return hashlib.sha256(image.tobytes()).hexdigest()


def _fake_screenshot(path: Path, color: str = "#123456") -> Path:
    """程序生成的假截图：1 张深色小图即可，不依赖真实素材。"""
    Image.new("RGB", (800, 500), color).save(path)
    return path


class ParseGuidePageTests(unittest.TestCase):
    def test_all_five_card_types_survive_parsing(self) -> None:
        copy = parse_script(_raw(), _EXPERIENCES)

        types = [page.get("type", "point") for page in copy.pages]
        self.assertEqual(
            ["point", "steps", "screenshot", "table", "checklist"], types
        )
        self.assertEqual(4, len(copy.pages[1]["steps"]))
        self.assertEqual(3, len(copy.pages[3]["table"]["rows"]))
        self.assertEqual(4, len(copy.pages[4]["items"]))
        # point 页不写 type 键：稀疏存储，旧 JSON 往返才逐字节不变。
        self.assertNotIn("type", copy.pages[0])

    def test_table_page_without_table_is_rejected_so_it_can_be_retried(self) -> None:
        pages = json.loads(_raw())["pages"]
        del pages[3]["table"]

        with self.assertRaisesRegex(RuntimeError, "table"):
            parse_script(_raw(pages=pages), _EXPERIENCES)

    def test_malformed_table_is_rejected_with_a_readable_problem(self) -> None:
        pages = json.loads(_raw())["pages"]
        pages[3]["table"] = {"columns": ["只有一列"], "rows": [["x"], ["y"], ["z"]]}

        with self.assertRaisesRegex(RuntimeError, "列数不足"):
            parse_script(_raw(pages=pages), _EXPERIENCES)

    def test_oversized_table_is_clamped_not_rejected(self) -> None:
        pages = json.loads(_raw())["pages"]
        long_cell = "十四个字以上的超长单元格内容应当被截断掉"
        pages[3]["table"] = {
            "columns": ["方式", "失败率", "耗时", "备注"],
            "rows": [[long_cell, "42%", "半天", "x"] for _ in range(7)],
        }

        table = parse_script(_raw(pages=pages), _EXPERIENCES).pages[3]["table"]

        self.assertEqual(4, len(table["columns"]))
        self.assertEqual(6, len(table["rows"]))
        for row in table["rows"]:
            for cell in row:
                self.assertLessEqual(len(cell), TABLE_CELL_LIMIT)

    def test_steps_page_without_steps_is_rejected(self) -> None:
        pages = json.loads(_raw())["pages"]
        del pages[1]["steps"]

        with self.assertRaisesRegex(RuntimeError, "steps"):
            parse_script(_raw(pages=pages), _EXPERIENCES)

    def test_checklist_without_items_is_rejected(self) -> None:
        pages = json.loads(_raw())["pages"]
        del pages[4]["items"]

        with self.assertRaisesRegex(RuntimeError, "checklist"):
            parse_script(_raw(pages=pages), _EXPERIENCES)

    def test_steps_and_items_are_clamped(self) -> None:
        pages = json.loads(_raw())["pages"]
        pages[1]["steps"] = [f"第 {i} 步" for i in range(1, 8)] + ["超长" * 30]
        pages[4]["items"] = [f"条目 {i}" for i in range(1, 8)] + ["超长" * 30]

        copy = parse_script(_raw(pages=pages), _EXPERIENCES)

        steps = copy.pages[1]["steps"]
        self.assertEqual(5, len(steps))
        self.assertLessEqual(max(len(s) for s in steps), STEP_LIMIT)
        items = copy.pages[4]["items"]
        self.assertEqual(5, len(items))
        self.assertLessEqual(max(len(s) for s in items), ITEM_LIMIT)

    def test_body_is_truncated_per_card_type(self) -> None:
        pages = json.loads(_raw())["pages"]
        long_body = "超长正文" * 30
        for page in pages:
            page["body"] = long_body

        copy = parse_script(_raw(pages=pages), _EXPERIENCES)

        for page in copy.pages:
            self.assertLessEqual(len(page["body"]), BODY_MAX_BY_TYPE[page.get("type", "point")])

    def test_nonexistent_image_is_cleared_with_a_log_not_an_error(self) -> None:
        data = json.loads(_raw())
        data["pages"][2]["image"] = "no/such/shot.png"
        data["cover_image"] = "no/such/cover.png"

        copy = parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES)

        self.assertNotIn("image", copy.pages[2])
        self.assertEqual("", copy.cover_image)

    def test_existing_image_and_cover_image_are_kept(self) -> None:
        with TemporaryDirectory() as tmp:
            shot = _fake_screenshot(Path(tmp) / "shot.png")
            cover = _fake_screenshot(Path(tmp) / "cover.png")
            data = json.loads(_raw())
            data["pages"][2]["image"] = str(shot)
            data["cover_image"] = str(cover)

            copy = parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES)

            self.assertEqual(str(shot), copy.pages[2]["image"])
            self.assertEqual(str(cover), copy.cover_image)

    def test_angle_is_truncated_to_the_cover_capacity(self) -> None:
        data = json.loads(_raw())
        data["angle"] = "超长角度" * 20

        copy = parse_script(json.dumps(data, ensure_ascii=False), _EXPERIENCES)

        self.assertEqual(ANGLE_LIMIT, len(copy.angle))

    def test_unknown_page_type_falls_back_to_point(self) -> None:
        pages = json.loads(_raw())["pages"]
        pages[1]["type"] = "fold-out"
        # 未知类型按 point 处理，也就按 point 的 20 字正文下限把关。
        pages[1]["body"] = "复现我的完整流程，四步走，命令都能直接抄下来用。"

        copy = parse_script(_raw(pages=pages), _EXPERIENCES)

        self.assertNotIn("type", copy.pages[1])


class GuideRendererTests(unittest.TestCase):
    def _guide_bundle(self, shot: str = "", cover: str = ""):
        bundle = make_script_bundle()
        script = bundle.script
        script.angle = "热点都在吹 AI 写代码，我说说真实成功率与绕开步骤"
        script.pages[1]["type"] = "steps"
        script.pages[1]["body"] = "复现我的完整流程，命令都能直接抄。"
        script.pages[1]["steps"] = [
            "挑 10 个文件放进 tests/ 目录",
            "让 Claude 写 ffmpeg 循环脚本",
            "先跑样本看报错",
            "加 --stats 再放全量",
        ]
        script.pages[2]["type"] = "screenshot"
        script.pages[2]["body"] = "42% 失败的真实终端输出，错误指向同一个 shell 引号。"
        script.pages[3]["type"] = "table"
        script.pages[3]["body"] = "同一批素材的对照。"
        script.pages[3]["table"] = {
            "columns": ["放跑方式", "失败率", "排查耗时"],
            "rows": [
                ["直接全量", "42%", "半天"],
                ["先试 10 个", "0%", "10 分钟"],
                ["加样本再全量", "0%", "15 分钟"],
            ],
        }
        script.pages.append(
            {
                "heading": "放全量前的检查",
                "body": "过一遍这四条再放跑。",
                "visual_hint": "checklist 卡",
                "experience_id": None,
                "type": "checklist",
                "items": [
                    "样本集：先挑 10 个文件",
                    "报错归因：是否同一类错误",
                    "加 --dry-run 验证",
                    "备好回滚命令",
                ],
            }
        )
        if shot:
            script.pages[2]["image"] = shot
        if cover:
            script.cover_image = cover
        return bundle

    def test_guide_pages_render_one_card_each_at_full_size(self) -> None:
        with TemporaryDirectory() as tmp:
            shot = str(_fake_screenshot(Path(tmp) / "shot.png"))
            bundle = self._guide_bundle(shot=shot, cover=shot)

            result = scriptcards.render(bundle)

            # 5 页 + 封面 + 收尾 = 7 张，全部 1080×1440。
            self.assertEqual(7, len(result.images))
            for asset in result.images:
                self.assertEqual((1080, 1440), asset.image.size)

    def test_screenshot_page_without_any_image_falls_back_to_point(self) -> None:
        bundle = self._guide_bundle()
        page = bundle.script.pages[2]

        fallback = scriptcards._content_card(bundle, page, 4, 7)
        plain = scriptcards._point_card(bundle, page, 4, 7)

        self.assertEqual(_digest(plain), _digest(fallback))

    def test_page_image_wins_over_the_experience_screenshot(self) -> None:
        with TemporaryDirectory() as tmp:
            page_shot = _fake_screenshot(Path(tmp) / "page.png", "#123456")
            other = _fake_screenshot(Path(tmp) / "other.png", "#654321")
            with_page_image = self._guide_bundle(shot=str(page_shot))
            with_experience = self._guide_bundle()
            with_experience.experiences[0]["截图"] = str(other)

            first = scriptcards._content_card(with_page_image, with_page_image.script.pages[2], 4, 7)
            second = scriptcards._content_card(with_experience, with_experience.script.pages[2], 4, 7)

            self.assertNotEqual(_digest(first), _digest(second))

    def test_cover_image_changes_the_cover_and_missing_files_do_not(self) -> None:
        with TemporaryDirectory() as tmp:
            shot = str(_fake_screenshot(Path(tmp) / "shot.png"))
            with_cover = scriptcards._cover_card(self._guide_bundle(cover=shot), 7)
            plain = scriptcards._cover_card(self._guide_bundle(), 7)
            missing = scriptcards._cover_card(self._guide_bundle(cover="no/such.png"), 7)

            self.assertNotEqual(_digest(with_cover), _digest(plain))
            # 路径不存在 → 与无图封面逐字节一致，不炸也不画占位框。
            self.assertEqual(_digest(plain), _digest(missing))

    def test_note_body_leads_with_the_angle_and_no_prefix(self) -> None:
        bundle = self._guide_bundle()

        body = scriptcards.build_note_body(bundle)

        first_paragraph = body.split("\n")[0]
        self.assertEqual(bundle.script.angle, first_paragraph)
        self.assertNotIn("切入点：", body)
        self.assertIn(bundle.script.hook, body)

    def test_guide_script_json_roundtrip_is_byte_identical(self) -> None:
        """攻略形态的 script.json 同样是两步跑法的交接物：带 type/
        table/steps/items/image/cover_image 的脚本，序列化 → 反序列化 →
        渲染必须与直接渲染逐字节一致。"""
        with TemporaryDirectory() as tmp:
            shot = str(_fake_screenshot(Path(tmp) / "shot.png"))
            bundle = self._guide_bundle(shot=shot, cover=shot)
            first = scriptcards.render(bundle)
            data = json.loads(first.text_files["script.json"])

            self.assertEqual(shot, data["cover_image"])
            self.assertEqual("table", data["pages"][3]["type"])

            persona = (
                f"## 我是谁\n\n{bundle.identity}\n\n## 免责声明\n\n{bundle.disclaimer}"
            )
            rebuilt = script_source.bundle_from_script_data(
                data, persona, bundle.experiences
            )
            second = scriptcards.render(rebuilt)

            self.assertEqual(
                [a.name for a in first.images], [a.name for a in second.images]
            )
            for left, right in zip(first.images, second.images):
                self.assertEqual(_digest(left.image), _digest(right.image))
            self.assertEqual(first.text_files["note.txt"], second.text_files["note.txt"])
            self.assertEqual(
                first.text_files["script.json"], second.text_files["script.json"]
            )


if __name__ == "__main__":
    unittest.main()
