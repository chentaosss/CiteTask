"""上下文只按本轮请求使用。历史内容由服务器核对，不允许客户端注入。"""
import json
import unittest
from unittest.mock import patch

from app import conversation, db
from app.report_scope import ScopeMismatch
from app.models import Chunk
from tests.isolated_app import isolated_app
from tests.test_semantic import account, document, put, vector, DIGEST


def source(title, content):
    return {"document_title": title, "content": content}


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.names = [(1, "湖畔班通知"), (2, "远山班通知")]
        self.pair = conversation.Turn("远山班和湖畔班哪个学费更高？", [
            source("湖畔班通知", "湖畔班学费80元。"), source("远山班通知", "远山班学费100元。")])

    def test_listing_new_subject_does_not_force_the_last_document(self):
        query = "创新竞赛的报名条件和奖励分别是什么？"
        with patch.object(conversation, "_choose", side_effect=AssertionError("完整主语无需推断")) as choose:
            actual, _ = conversation.resolve(query, [self.pair], self.names)
            self.assertEqual(actual, query)
            previous = conversation.Turn("请介绍报名条件", [source("报名须知", "报名要交学生证")])
            self.assertEqual(conversation.resolve(query, [previous], self.names)[0], query)
            for question in ("它们的学费和地点分别是什么？", "两者的老师和时间各自是什么？",
                             "学费分别是多少？"):
                actual, _ = conversation.resolve(question, [self.pair], self.names)
                for _, title in self.names:
                    self.assertIn(title, actual)
            choose.assert_not_called()

    def test_parallel_followup_needs_unique_field_per_document(self):
        query = "根据《湖畔班通知》和《远山班通知》，开课时间分别是多少"
        rows = [{"document_id": i, "content": text} for i, text in (
            (1, "开课时间为09:30。"), (2, "开课时间为10:15。"),
            (1, "学费80元。"), (2, "上课时间为90分钟。"))]
        def select(items, question=query):
            return conversation.narrow(question, [self.pair], items)

        self.assertEqual(select(rows), rows[:2])
        self.assertEqual(select(rows[1:]), rows[1:])
        duplicate = rows + [{"document_id": 1, "content": "周末开课时间为08:30。"}]
        self.assertEqual(select(duplicate), duplicate)
        self.assertEqual(select(rows, query.replace("开课时间", "开课时间和学费")), rows)

    def test_presentation_clauses_keep_factual_question_and_scope(self):
        clean = conversation.factual_question
        self.assertEqual(clean("我喜欢大家叫我青禾。它在哪报名？"), "它在哪报名？")
        self.assertEqual(clean("我习惯先看结论再看原因，展览何时开放？请不要记住。"), "展览何时开放？")
        for q in ("我喜欢看电影，电影节在哪？", "谁负责记录？只看《馆规》。", "要保存吗？不保存会怎样？"):
            self.assertEqual(clean(q), q)
        self.assertTrue(conversation.resolve("我希望你叫我小叶。前者在哪里？", [self.pair], self.names)[0].startswith("根据《远山班通知》"))

    def test_named_group_switch_does_not_force_a_source(self):
        last = conversation.Turn("参加前要做什么？", [source("报名通知", "带上证件")])
        titles = [(1, "报名通知"), (2, "东港研学安排")]
        q = "东港组在哪里集合？"
        with patch.object(conversation, "_choose", side_effect=AssertionError):
            self.assertEqual(conversation.resolve(q, [last], titles)[0], q)
        self.assertFalse(conversation._named_switch(q, titles + [(3, "东港安排")], last.titles))
        self.assertFalse(conversation._named_switch("上一组在哪里集合？", titles, last.titles))

    def test_subject_order_and_previous_attribute(self):
        question, history = conversation.resolve("前者在哪集合？", [self.pair], self.names)
        self.assertIn("《远山班通知》", question)
        last = conversation.Turn(question, [source("远山班通知", "集合地点在车站。")])
        follow, _ = conversation.resolve("后者呢？", history + [last], self.names)
        self.assertIn("《湖畔班通知》", follow)
        self.assertIn("集合", follow)
        self.assertNotIn("学费", follow)

    def test_ambiguity_and_scope(self):
        for text in ("它的地点呢？", "那地点呢？", "《不存在的文件》呢？"):
            with self.assertRaises(ScopeMismatch):
                conversation.resolve(text, [self.pair], self.names)
        single = conversation.Turn("湖畔班的学费？", [self.pair.rows[0]])
        with self.assertRaises(ScopeMismatch):
            conversation.resolve("同一份资料里远山班学费多少？", [single], self.names)

    def test_explicit_and_new_subject(self):
        query = "《远山班通知》开课时间是多少？"
        self.assertEqual(conversation.resolve(query, [self.pair], self.names)[0], query)
        fresh = "换个话题，哪天考试？"
        self.assertEqual(conversation.resolve(fresh, [self.pair], self.names), (fresh, [self.pair]))
        reset = "新问题，哪天考试？"
        self.assertEqual(conversation.resolve(reset, [self.pair], self.names), (reset, []))

    def test_attribute_and_document_reference_keep_scope(self):
        last = conversation.Turn("湖畔班在哪里集合？", [source("湖畔班通知", "集合地点在车站。")])
        for q in ["学费是多少？", "费用呢？", "地点在哪里？", "还有负责人是谁？"]:
            question, _ = conversation.resolve(q, [last], self.names)
            self.assertIn("《湖畔班通知》", question)
        for q in ["那里面有没有说远山班的学费？", "这份文件里说远山班要交多少？"]:
            with self.assertRaises(ScopeMismatch):
                conversation.resolve(q, [last], self.names)

    def test_follow_the_cheaper_option(self):
        question, _ = conversation.resolve("便宜的那家在哪上课？", [self.pair], self.names)
        self.assertIn("《湖畔班通知》", question)
        self.assertIn("在哪上课", question)
        tied = conversation.Turn(self.pair.question, [self.pair.rows[0], source("远山班通知", "学费80元。")])
        with self.assertRaises(ScopeMismatch):
            conversation.resolve("便宜的那家在哪上课？", [tied], self.names)

    def test_older_rank_and_topic_switch(self):
        last = conversation.Turn("湖畔班在哪上课？", [source("湖畔班通知", "湖畔班在北楼上课。")])
        q, _ = conversation.resolve("学费较高的那家呢？", [self.pair, last], self.names)
        self.assertIn("《远山班通知》", q)
        self.assertIn("上课", q)
        switch = conversation.Turn("换个话题，档案室在哪里？", [source("档案室", "档案室在二楼。")])
        with self.assertRaises(ScopeMismatch):
            conversation.resolve("前者在哪上课？", [self.pair, switch], self.names)
        q, _ = conversation.resolve("回到刚才那两班，分别在哪上课？", [self.pair, switch], self.names)
        self.assertIn("《湖畔班通知》", q)
        self.assertIn("《远山班通知》", q)

    def test_three_subjects_keep_question_order(self):
        turn = conversation.Turn("山风、海岸、春田分别几点出发？", [
            source("春田班通知", "春田班08:45出发。"),
            source("山风班通知", "山风班10:00出发。"),
            source("海岸班通知", "海岸班09:00出发。")])
        names = [(i, title) for i, title in enumerate(turn.titles)]
        q, _ = conversation.resolve("第二个的集合地点在哪里？", [turn], names)
        self.assertIn("《海岸班通知》", q)
        with self.assertRaises(ScopeMismatch):
            conversation.resolve("后者哪里集合？", [turn], names)

    def test_same_document_objects(self):
        turn = conversation.Turn("《出库清单》相机和支架的押金哪个更高？", [
            source("出库清单", "相机押金50元。"), source("出库清单", "支架押金20元。")])
        query, _ = conversation.resolve("便宜的那个还到哪里？", [turn], [(1, "出库清单")])
        rows = [dict(source("出库清单", name+"还到西楼。"), document_id=1) for name in ("相机", "支架")]
        self.assertEqual(conversation.narrow(query, [turn], rows), [rows[1]])

    def test_short_property_is_not_an_object(self):
        last = conversation.Turn("湖畔班在哪里上课？", [source("湖畔班通知", "湖畔班在西楼上课。")])
        query, _ = conversation.resolve("主讲人呢？", [last], self.names)
        self.assertIn("主讲人", query)
        self.assertNotIn("上课", query)

    def test_explicit_metric_takes_priority_over_previous_comparison(self):
        for attribute in ("开场时间", "发车时间", "闭馆时间", "入场时间", "净重", "路程"):
            query, _ = conversation.resolve("那两家" + attribute + "相差多少？", [self.pair], self.names)
            self.assertIn(attribute, query)
            self.assertNotIn("学费", query)
        question, _ = conversation.resolve("差多少元？", [self.pair], self.names)
        self.assertIn("学费", question)

    def test_grouped_cost_and_followup(self):
        rows = [dict(source("湖畔班通知", text), document_id=1) for text in ("学费80元。", "报名费15元。")]
        q = "根据《湖畔班通知》，费用是多少？"
        self.assertEqual(conversation.narrow(q, [self.pair], rows), rows)
        history = [self.pair, conversation.Turn(q, rows)]
        query, _ = conversation.resolve("报名费呢？", history, self.names)
        self.assertIn("《湖畔班通知》", query)
        self.assertIn("报名费", query)
        query, _ = conversation.resolve("另一家呢？", history, self.names)
        self.assertIn("《远山班通知》", query)
        self.assertIn("费用", query)
        # 旧版签发、尚未过期的待确认凭据仍可使用。
        pending = {"title": "湖畔班通知", "topic": "费用是多少？"}
        query, _ = conversation.resolve("报名费呢？", [self.pair], self.names, pending)
        self.assertIn("《湖畔班通知》", query)

    def test_semantic_choice_requires_existing_object(self):
        a = conversation.Turn("湖畔班的学费？", [self.pair.rows[0]])
        b = conversation.Turn("游泳馆在何处？", [source("游泳馆", "游泳馆在西楼。")])
        for key in (0, 3, True):
            with patch("app.intent._infer", return_value={"编号": key}), self.assertRaises(ScopeMismatch):
                conversation.resolve("刚才那个培训在哪上课？", [a, b], self.names)
        with patch("app.intent._infer", return_value={"编号": 1}):
            query, _ = conversation.resolve("刚才那个培训在哪上课？", [a, b], self.names)
            self.assertIn("《湖畔班通知》", query)

    def test_new_question_drops_unneeded_model_field(self):
        with patch("app.intent._infer", return_value={"关系":"新问","属性":"推测的时间和额外内容"}):
            self.assertEqual(conversation._choose("下周什么时候报名？", self.pair), ("新问", ""))

    def test_untrusted_model_cannot_add_evidence(self):
        for field in ("未出现的属性", "12元", "《其他文件》"):
            with patch("app.intent._infer", return_value={"关系": "沿用", "属性": field}):
                with self.assertRaises(ScopeMismatch):
                    conversation._choose("这次想问其他问题", self.pair)


class ConversationApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(isolated_app())

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            self.uid, self.headers = account()
            _, self.other = account()
            self.ids = document(self.uid, "合唱训练手册", ["训练地点在排练厅。", "排练时间为09:00。"])
            for key in self.ids:
                put(key, vector(1, 0))
            db.session.commit()
        self.enterContext(patch("app.ollama.model_digest", return_value=DIGEST))
        self.embed = self.enterContext(patch("app.ollama.embed", return_value=[vector(1, 0)]))
        self.chat = self.enterContext(patch("app.ollama.chat", return_value=json.dumps(
            {"answer": "在排练厅。", "citations": [1]})))

    def ask(self, query, token="", headers=None):
        response = self.client.post("/api/qa", json={"query": query, "context": token},
                                    headers=headers or self.headers)
        self.assertEqual(response.status_code, 200)
        return response.json["data"]

    def test_account_tamper_expiry(self):
        token = self.ask("《合唱训练手册》里训练地点在哪？")["context"]
        self.embed.reset_mock()
        for candidate, headers in [(token, self.other), (token + "x", self.headers)]:
            result = self.ask("那排练时间呢？", candidate, headers)
            self.assertEqual(result["status"], "needs_review")
            self.assertFalse(result["answer"] or result["candidates"] or result["citations"])
        with patch("app.conversation.LIFETIME", -1):
            self.assertEqual(self.ask("那排练时间呢？", token)["status"], "needs_review")
        self.embed.assert_not_called()

    def test_failed_focus_separate_from_citations(self):
        self.chat.return_value = json.dumps({"answer":"资料未说明","citations":[]})
        failed = self.ask("《合唱训练手册》的场地租金是多少？")
        self.assertEqual(failed["status"],"insufficient")
        self.assertFalse(failed["citations"])
        token = failed["context"]
        with self.app.app_context():
            history, pending = conversation.restore(self.uid, token)
            self.assertFalse(history)
            self.assertEqual(set(pending), {"focus"})
        self.assertEqual(self.ask("它的训练地点呢？", token, self.other)["status"], "needs_review")
        self.chat.return_value = json.dumps({"answer":"在排练厅。","citations":[1]})
        self.assertIn("合唱训练手册",self.ask("它的训练地点呢？",token)["resolved_query"])
        with self.app.app_context():
            from app.models import Document
            doc = db.session.get(Document, db.session.get(Chunk,self.ids[0]).document_id)
            doc.title = "新版训练安排"
            db.session.commit()
        self.assertEqual(self.ask("它的训练地点呢？",token)["status"],"sources_changed")

    def test_unbound_listing_and_changed_second_citation(self):
        with self.app.app_context():
            for title in ("周末集训", "夏季集训"):
                ids = document(self.uid, title, ["报名费为20元。", "培训费为130元。"])
                for key in ids:
                    put(key, vector(1, 0))
            db.session.commit()
        for q in ("费用是多少？", "我实际需要交多少钱？"):
            data = self.ask(q)
            self.assertEqual(data["status"], "needs_review")
            self.assertFalse(data["citations"] or data["answer"])
        result = self.ask("《夏季集训》费用是多少？")
        self.assertEqual([r["chunk_id"] for r in result["citations"]], ids)
        self.assertIn("若", result["answer"])
        with self.app.app_context():
            db.session.get(Chunk, ids[1]).content = "培训费为100元。"
            db.session.commit()
        after = self.ask("报名费呢？", result["context"])
        self.assertEqual(after["status"], "sources_changed")
        self.assertFalse(after["citations"] or after["answer"])

    def test_changed_previous_source(self):
        token = self.ask("《合唱训练手册》里训练地点在哪？")["context"]
        with self.app.app_context():
            db.session.get(Chunk, self.ids[0]).content = "训练地点在礼堂。"
            db.session.commit()
        self.embed.reset_mock()
        result = self.ask("排练时间呢？", token)
        self.assertEqual(result["status"], "sources_changed")
        self.assertFalse(result["citations"] or result["candidates"])
        self.embed.assert_not_called()

    def test_retrieve_again_and_keep_original_api(self):
        question = "《合唱训练手册》里训练地点在哪？"
        data = self.client.post("/api/qa", json={"query": question}, headers=self.headers).json["data"]
        self.assertNotIn("context", data)
        token = self.ask(question)["context"]
        self.chat.return_value = json.dumps({"answer": "09:00", "citations": [1]})
        result = self.ask("那排练时间呢？", token)
        self.assertIn("排练时间", result["resolved_query"])
        self.assertEqual(result["citations"][0]["chunk_id"], self.ids[1])
        self.assertNotEqual(result["context"], token)
        self.assertEqual(self.embed.call_args.args[0], [result["resolved_query"]])

    def test_client_history_rejected(self):
        for context in ([], {"question": "其他资料"}, "a" * 16385, None):
            response = self.client.post("/api/qa", json={"query": "继续", "context": context},
                                        headers=self.headers)
            self.assertEqual(response.status_code, 400)
        self.chat.assert_not_called()
