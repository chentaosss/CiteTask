"""用独立资料验证语法清单边界、技术说明翻译及逐段选引。"""
import unittest
from unittest.mock import patch

from app import citation_review, db, document_scope, english_brief, intent, option_list
from tests.isolated_app import isolated_app
from tests.test_semantic import DIGEST, account, document, put, vector


def rows(*lines):
    return [dict(document_id=9, document_title="示例工具", position=i, content=line)
            for i, line in enumerate(lines, 1)]


MARKER = "where option can be one of:"
LISTING = "MUTED [ boolean ]\nMAX_SIZE limit\nDEBUG_MODE [ FAST | SAFE ]"


class ListTests(unittest.TestCase):
    def test_only_membership(self):
        self.assertEqual(option_list.requested("选项清单是否包含max_size？"), "MAX_SIZE")
        for q in ("支持MAX_SIZE吗", "选项表有没有MAX_SIZE和MUTED", "选项表里MAX_SIZE默认是多少"):
            self.assertIsNone(option_list.requested(q))

    def test_options_are_not_arguments(self):
        proof = option_list.locate(rows(MARKER, LISTING, "Notes"))
        self.assertEqual(proof[1]["_options"], {"MUTED", "MAX_SIZE", "DEBUG_MODE"})

    def test_duplicate_broken_or_truncated(self):
        full = rows(MARKER, LISTING, "Description")
        for data in (full + full, full[:2], rows(MARKER, LISTING, "MORE x", "Notes"),
                     rows(MARKER, "A a\nB [x", "Description"),
                     rows(MARKER, "A a\nB ...", "Description"),
                     rows(MARKER, "A a\nA b", "Notes"),
                     rows(MARKER, "LEVEL x\nCOUNT y NAME z", "Notes"),
                     [full[0], dict(full[1], document_id=8), full[2]]):
            self.assertFalse(option_list.locate(data))


class ListApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.enterContext(patch("app.ollama.embed", return_value=[vector(1, 0)]))
        self.enterContext(patch("app.ollama.chat", side_effect=AssertionError("不能推测清单内容")))

    def ask(self, option, stale=0):
        with self.app.app_context():
            uid, headers = account()
            other, _ = account()
            for owner in (uid, other):
                entries = LISTING if owner == uid else LISTING + "\nDEBUG threshold"
                keys = document(owner, "新工具指南", ["Syntax", MARKER, entries, "Description",
                                                "For DEBUG examples see the next section."])
                for i, key in enumerate(keys, 1):
                    put(key, vector(0, 1) if i == 3 else vector(1, 0), version=2 if i == stale else 1)
            db.session.commit()
        res = self.client.post("/api/qa", headers=headers,
                               json={"query": f"《新工具指南》的语法选项表里有没有列出 {option}？"})
        self.assertEqual(res.status_code, 200, res.json)
        return res.json["data"]

    def test_presence_and_absence(self):
        for name, expected in (("MAX_SIZE", "列出了 MAX_SIZE"), ("DEBUG", "未列出 DEBUG")):
            result = self.ask(name)
            self.assertEqual(result["status"], "answered")
            self.assertIn(expected, result["answer"])
            self.assertEqual([r["content"] for r in result["citations"]], [LISTING])

    def test_stale_boundary_or_content(self):
        for stale in (1, 2, 3, 4, 5):
            result = self.ask("DEBUG", stale)
            self.assertIn(result["status"], ("insufficient", "needs_review"))
            self.assertFalse(result["answer"] or result["citations"])


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.refs = rows("--wide Show the complete width of every frame in the current series.",
                         "render [--wide] [--fast] [--scale value]\n     filename")

    def test_checked_reduction_preserves_identity(self):
        with patch.object(intent, "_infer", return_value={"独立充分": True}):
            kept = citation_review._reduce("使用 --wide 有什么效果", self.refs, "")
        self.assertEqual(len(kept), 1)
        self.assertIs(kept[0], self.refs[0])

    def test_failed_check_out_of_range_and_duplicate_ids(self):
        for value in (None, {"独立充分": 1}, {"独立充分": False}):
            with patch.object(intent, "_infer", return_value=value):
                self.assertEqual(citation_review._reduce("--wide 含义", self.refs, ""), self.refs)
        for value in ([False], [0], [3], [1, 1], "1"):
            with patch.object(intent, "_infer", return_value={"编号": value}):
                self.assertEqual(citation_review._review("q", self.refs, ""), self.refs)

    def test_keep_conditions_and_numbers(self):
        for condition in ("Unless a narrower window is requested.", "The maximum width is 24 columns."):
            group = [self.refs[0], dict(self.refs[1], content=condition)]
            with patch.object(intent, "_infer", return_value={"独立充分": True}):
                self.assertEqual(citation_review._reduce("--wide 含义", group, "最大宽度为24列"), group)

    def test_short_flag_not_inferred_from_long_flag(self):
        refs = rows("--wide Show the complete width of every frame in the current series.", "-w")
        with patch.object(intent, "_infer", return_value={"独立充分": True}):
            self.assertEqual(citation_review._reduce("--wide 含义", refs, "使用 -w 或 --wide。"), refs)

    def test_no_cross_source_or_unresolved_pruning(self):
        q = "这个配置默认是什么"
        with patch.object(intent, "_infer") as infer:
            self.assertEqual(citation_review._reduce(q, self.refs, ""), self.refs)
            self.refs[1]["document_id"] = 8
            self.assertEqual(citation_review.simplify(q, (), document_scope.Scope((), q, ()), "答复",
                                                     "generated", self.refs), ("答复", self.refs))
            infer.assert_not_called()

    def test_table_numbers_must_agree(self):
        pair = rows("全年出货量41吨。", "出货量 | 14")
        self.assertEqual(citation_review._chinese("出货量多少吨", pair), pair)
        pair[1]["content"] = "出货量 | 41"
        self.assertEqual(citation_review._chinese("出货量多少吨", pair), pair[:1])


class TechnicalTests(unittest.TestCase):
    def test_format_specific_default(self):
        pair = rows("SEPARATOR The default is a semicolon in log format, a space in flat format.")
        for fmt, word in (("LOG", "分号"), ("FLAT", "空格")):
            q = f"{fmt} 的默认分隔符是什么？"
            self.assertEqual(english_brief._format_default(q, pair), f"默认分隔符是{word}。")
        for q in ("log和flat默认分隔符各是什么", "zip默认分隔符是什么", "log默认分隔符是什么，能否修改"):
            self.assertIsNone(english_brief._format_default(q, pair))

    def test_conflicting_and_conditional_defaults(self):
        q = "log默认分隔符是什么"
        for text in ("The default is a comma in log format, a space in log format.",
                     "The default is a comma in log format, a space in flat format. Except on legacy systems."):
            self.assertIsNone(english_brief._format_default(q, rows(text)))

    def check_text(self, original, draft, approved=True):
        with patch.object(intent, "_infer", side_effect=[
            {"简短回答": draft},
            {"逐项答全": True, "适用条件和否定正确": approved, "术语数值与操作顺序正确": True},
        ]):
            return english_brief._technical("配置默认值是什么", rows(original))

    def test_signed_and_padded_defaults(self):
        for val in ("-4", "0007"):
            result = self.check_text("LOCALE Defaults to " + val + ".", val)
            self.assertIn(val, result)
        self.assertIsNone(self.check_text("RANK Defaults to -8.", "默认值是8。"))
        self.assertIsNone(self.check_text("MASK Defaults to 0007.", "默认值是7。"))

    def test_strict_limit_and_flag(self):
        s = "MAX_BYTES The size must be less than 48 bytes."
        for draft in ("不超过48字节。", "默认值为48字节。", "少于48小时。", "传入--skip后少于48字节。"):
            self.assertIsNone(self.check_text(s, draft))
        self.assertEqual(self.check_text(s, "少于48字节。"), "少于48字节。")

    def test_ambiguous_or_rejected(self):
        self.assertIsNone(self.check_text("MODE Defaults to true.", "默认值为 true。", False))
        self.assertIsNone(self.check_text("--walk This option is irrelevant here.", "不会遍历文件。"))
        with patch.object(intent, "_infer") as infer:
            self.assertIsNone(english_brief._technical("这个操作是否生效", rows("APPLY Sets the profile.")))
            infer.assert_not_called()
