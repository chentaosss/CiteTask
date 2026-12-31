import unittest

from app.document_scope import ScopeMismatch, guard, resolve


class EditionScopeTest(unittest.TestCase):
    titles = [(1, "2017年风电并网简报"), (2, "2018年风电并网简报"), (3, "2017年水电简报")]

    def test_year_and_subject(self):
        self.assertEqual(resolve("2017年风电装机有多少？", self.titles).ids, (1,))
        self.assertEqual(resolve("18年风电装机有多少？", self.titles).ids, (2,))
        for question in ("2019年风电装机有多少？", "2017年简报怎么说？"):
            with self.assertRaises(ScopeMismatch):
                resolve(question, self.titles)

    def test_version_and_command(self):
        titles = [(5, "Tool 11 Push"), (6, "Tool 12 Push"), (7, "Tool 11 Pull")]
        self.assertEqual(resolve("Tool 11 Push 如何使用？", titles).ids, (5,))
        with self.assertRaises(ScopeMismatch):
            resolve("Tool 13 Push 如何使用？", titles)

    def test_region_and_population(self):
        rows = [dict(content="江南市城镇居民月均开支", document_title="调查")]
        self.assertEqual(guard("江南市城镇居民开支多少？", rows, scoped=True), rows)
        self.assertFalse(guard("江北市城镇居民开支多少？", rows, scoped=True))
        self.assertFalse(guard("江南市农村居民开支多少？", rows, scoped=True))


class TableScopeTest(unittest.TestCase):
    def test_named_units(self):
        from app.generation import table_answer
        rows = [dict(content=s, _table=True) for s in
                ("站点 | 流量 | 水位", "(立方米/秒) | (米)", "西坝 | 15.7 | 9")]
        answer, refs, _ = table_answer("表中西坝的水位是多少？", rows)
        self.assertIn("水位为9米", answer)
        self.assertEqual(refs, rows)
        self.assertIsNone(table_answer("表中西坝的水位是多少？", rows[1:]))
        self.assertIsNone(table_answer("表中东坝的水位是多少？", rows))

    def test_multiple_metrics(self):
        rows = [dict(content="平均数", document_title="抽样"),
                dict(content="中位数", document_title="抽样")]
        self.assertEqual(guard("平均数和中位数分别是多少？", rows, scoped=True), rows)
