"""本地模型输出的信任边界和跨场景意图回归。"""
import json
import unittest
from unittest.mock import patch

from app import document_scope, generation, intent, memory_suggestions, ollama
from app.report_scope import ScopeMismatch

ROWS = [
    {"document_title": "甲站", "content": "发车时间为08:55。"},
    {"document_title": "乙站", "content": "发车时间为09:10。"},
]


class IntentTests(unittest.TestCase):
    def test_source_is_literal_unique_and_current(self):
        query = "发车时间以甲站须知为准。"
        with patch("app.ollama.chat", return_value='{"资料":["甲站须知"]}') as model:
            hints = intent.source_names(query, ["甲站须知", "乙站细则"])
            self.assertNotIn("乙站细则", model.call_args.args[0][-1]["content"])
        self.assertEqual(document_scope.resolve(query, [(7, "甲站须知")], hints).ids, (7,))
        for titles in [[], [(8, "乙站细则")], [(7, "甲站须知"), (8, "甲站须知")]]:
            with self.assertRaises(ScopeMismatch):
                document_scope.resolve(query, titles, hints)

    def test_unverified_limit_never_expands_scope(self):
        for response in ["{}", "null", '{"资料":[]}', '{"资料":["其他通知"]}', '{"资料":[2]}']:
            with patch("app.ollama.chat", return_value=response), self.assertRaises(ScopeMismatch):
                intent.source_names("发车时间以甲站须知为准。", ["甲站须知"])

    def test_review_requires_valid_source_indices(self):
        for ids in [[True], [0], [3], [1, 1], ["2"], None]:
            with patch("app.ollama.chat", return_value=json.dumps(
                    {"所问": "时刻", "核对": "甲站", "编号": ids})), self.assertRaises(ScopeMismatch):
                intent.review("甲站八点发车吗？", ROWS)

    @patch("app.ollama.chat", return_value='{"属性":"发车时间","编号":[2,1],"对象":["乙站","甲站"]}')
    def test_order_recalculated_from_evidence(self, model):
        q = "乙站和甲站谁先发车？"
        self.assertEqual(intent.compare(q, ROWS), ("甲站更早发车（08:55），乙站为09:10。", ROWS[::-1]))
        for text in ["09:10或10:15", "09:95", "12分钟", "2月1日09:10", "调整为09:10"]:
            with self.assertRaises(ScopeMismatch):
                intent.compare(q, [ROWS[0], dict(ROWS[1], content=text)])
        with self.assertRaises(ScopeMismatch):
            intent.compare(q, ROWS[::-1])

    @patch("app.ollama.chat", return_value='{"属性":"发车时间","编号":[1,2],"对象":["港湾站","浅湾站"]}')
    def test_shared_suffix_keeps_longest_distinct_names(self, model):
        rows = [dict(r, document_title=n) for r, n in zip(ROWS, ["港湾站", "浅湾站"])]
        self.assertEqual(intent.compare("港湾和浅湾哪个站先发车？", rows)[0], "港湾更早发车（08:55），浅湾为09:10。")
        with self.assertRaises(ScopeMismatch):
            intent.compare("港湾和西山哪个站先发车？", rows)

    def test_question_boundary_keeps_statement_only(self):
        quote = "我喜欢先读提纲"
        answer = json.dumps({"分类": "长期偏好", "摘录": quote})
        with patch("app.ollama.memory_chat", return_value=answer) as model:
            self.assertEqual(memory_suggestions.suggest("何时发车？" + quote, [], []), quote)
            self.assertIsNone(memory_suggestions.suggest(quote + "？", [], []))
            model.reset_mock()
            for suffix in ["不要留档", "仅限本次对话", "禁止写进档案", "别再沿用", "将来无需继续照办"]:
                self.assertIsNone(memory_suggestions.suggest(quote + "。" + suffix, [], []))
            model.assert_not_called()

    def test_semantic_duplicate_requires_clear_difference(self):
        quote = "我喜欢先读提纲"
        saved = ["我通常想先看大纲"]
        for result in ['{"关系":"等价"}', '{"关系":"不确定"}', "null", ollama.GenerationError()]:
            with patch("app.ollama.memory_chat", side_effect=[
                    json.dumps({"分类": "长期偏好", "摘录": quote}), result]):
                self.assertIsNone(memory_suggestions.suggest(quote, saved, saved))

    def test_followup_cannot_expand_or_replace_draft(self):
        quote = "我爱读短句"
        query = quote + "，何时开课？我需要复习。"
        for response in [{"判定": "可复用", "建议": "我需要复习"},
                         {"判定": "仅限当前", "建议": quote},
                         {"判定": "可复用", "建议": quote, "额外": True}]:
            with patch("app.ollama.memory_chat", side_effect=[
                    json.dumps({"分类": "长期偏好", "摘录": quote}), json.dumps(response)]):
                self.assertIsNone(memory_suggestions.suggest(query, [], []))

    def test_name_retry_keeps_restrictions(self):
        name = "我希望朋友喊我小星"
        for question in ["哪天开课？以后不用再这么叫。", "为什么不能忘掉？", "你会记住这句话吗？"]:
            with patch("app.ollama.memory_chat", return_value='{"分类":"非本人","摘录":""}') as model:
                self.assertIsNone(memory_suggestions.suggest(name + "。" + question, [], []))
                self.assertLessEqual(model.call_count, 1)

    @patch("app.ollama.chat", return_value='{"属性":"车费","编号":[1,2],"对象":["甲站","乙站"]}')
    def test_cost_comparison(self, model):
        rows = [dict(r, content=price) for r, price in zip(ROWS, ["收费17元", "收费9元"])]
        self.assertEqual(intent.compare("甲站和乙站哪边更省钱？", rows)[0], "乙站费用更低（9元），甲站为17元。")

    def test_direction_ignores_names_and_titles(self):
        from app.quantities import number
        for names, query, unit, expected in [
            (["短线", "环线"], "短线和环线哪条更长？", "米", "环线更长"),
            (["高坡", "平原"], "高坡和平原哪个收费更低？", "元", "高坡收费更低"),
            (["周刊", "月刊"], "《短篇要求》周刊和月刊哪个字数上限更大？", "字", "月刊的字数上限更高"),
        ]:
            with self.subTest(query=query):
                answer = intent.comparison(query, names, [number("5", unit), number("9", unit)])
                self.assertTrue(answer.startswith(expected), answer)

    def test_retry_attribute_uses_only_checked_pair(self):
        rows = [dict(ROWS[0], content="机票88元。"), dict(ROWS[1], content="行李费2元。"),
                dict(ROWS[1], content="机票70元。")]
        empty = '{"属性":"缺失","编号":[],"对象":[]}'
        found = '{"属性":"机票","编号":[1,3],"对象":["甲站","乙站"]}'
        query = "甲站和乙站哪里的机票更便宜？"
        with patch("app.ollama.chat", side_effect=[empty, found]):
            self.assertEqual(intent.compare(query, rows)[1], [rows[0], rows[2]])
        for invalid in [empty, found.replace("[1,3]", "[1,4]"), found.replace("乙站", "丙站")]:
            with patch("app.ollama.chat", side_effect=[empty, invalid]), self.assertRaises(ScopeMismatch):
                intent.compare(query, rows)

    @patch("app.ollama.chat", return_value='{"属性":"票价","编号":[1,2],"对象":["海岸","森林"]}')
    def test_reorder_only_with_unambiguous_independent_evidence(self, model):
        q = "海岸和森林哪趟票价更高？"
        a = {"document_title": "海岸快线", "content": "海岸快线票价13元。"}
        b = {"document_title": "森林快线", "content": "森林快线票价9元。"}
        self.assertEqual(intent.compare(q, [b, a]), ("海岸票价更高（13元），森林为9元。", [a, b]))
        for conflict in [dict(a, document_title="线路"),
                         dict(a, content="成人票价13元。"),
                         dict(a, content="海岸快线与森林快线联票13元。"),
                         dict(a, content="海岸快线行程13分钟。")]:
            with self.assertRaises(ScopeMismatch):
                intent.compare(q, [b, conflict])

    @patch("app.ollama.chat", return_value='{"属性":"发车","编号":[1,2],"对象":["红枫线","白沙线"]}')
    def test_inverted_comparison_without_shared_suffix(self, model):
        rows = [dict(r, document_title=n) for r, n in zip(ROWS, ["红枫线", "白沙线"])]
        query = "红枫和白沙之间，最先发车的是谁？"
        self.assertEqual(intent.compare(query, rows)[0], "红枫更早发车（08:55），白沙为09:10。")
        with self.assertRaises(ScopeMismatch):
            intent.compare(query, rows + [dict(ROWS[0], document_title="红枫支线")])
        for wrong in ["红枫和海岛谁先发车？", "红枫谁先发车？"]:
            with self.assertRaises(ScopeMismatch):
                intent.compare(wrong, rows)

    @patch("app.ollama.chat", return_value='{"属性":"单查","编号":[],"对象":[]}')
    def test_simple_lookup_is_not_a_ranking(self, model):
        self.assertIsNone(intent.compare("甲站和乙站分别在哪发车？", ROWS))
        model.assert_not_called()
        model.return_value = '{"属性":"单查","编号":[],"对象":["甲站","乙站"]}'
        self.assertIsNone(intent.compare("甲站与乙站各在哪发车？", ROWS))
        model.assert_called_once()

    @patch("app.ollama.chat")
    def test_order_preference_not_part_of_question(self, model):
        self.assertIsNone(intent.compare("我希望先看要点，哪天放假？", ROWS))
        model.assert_not_called()

    def test_alternative_question_can_recover_exact_excerpt(self):
        source = {"document_title":"仪器", "content":"使用前先办理登记。"}
        abstain = '{"answer":"资料未说明","citations":[]}'
        match = '{"所问":"登记顺序","核对":"先登记","编号":[1]}'
        with patch("app.ollama.chat", side_effect=[abstain, abstain, match]):
            result = generation.generate("能不能用完了再登记？", [source], "模拟上下文")
            self.assertEqual(result, ("《仪器》使用前先办理登记。", [source], "excerpt"))

    def test_recheck_subject_never_fabricates_or_changes_speaker(self):
        other = '{"分类":"非本人","摘录":""}'
        q = "谁组织的？我习惯用联想法学习。"
        for subject, quote, expected in [
            ("本人长期", "我习惯用联想法学习", "我习惯用联想法学习"),
            ("他人", "我习惯用联想法学习", None),
            ("本人长期", "我爱看漫画", None),
            ("本人长期", "习惯用联想法学习", None),
        ]:
            second = json.dumps({"归属": subject, "原句": quote})
            with patch("app.ollama.memory_chat", side_effect=[other, second]) as model:
                self.assertEqual(memory_suggestions.suggest(q, [], []), expected)
                self.assertEqual(model.call_args.args[0][-1]["content"], q)

    def test_reuse_decision_cannot_bypass_refusal(self):
        quote = "我偏爱语音解释"
        q = quote + "。哪天开放？这事先放一边。"
        for check in ['{"后续态度":"不延续"}', '{"后续态度":"不明确"}',
                      '{"后续态度":"未限制","建议":"添加"}', ollama.GenerationError()]:
            with patch("app.ollama.memory_chat", side_effect=[
                    json.dumps({"分类": "长期偏好", "摘录": quote}), check]):
                self.assertIsNone(memory_suggestions.suggest(q, [], []))
        for kind in ("限制复用", "已有"):
            with patch("app.ollama.memory_chat", return_value=json.dumps(
                    {"分类": kind, "摘录": ""})) as model:
                self.assertIsNone(memory_suggestions.suggest(q, [], []))
                model.assert_called_once()
