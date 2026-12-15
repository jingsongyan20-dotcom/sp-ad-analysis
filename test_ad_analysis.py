import copy
import unittest
import numpy as np
import pandas as pd
from ad_analysis import aggregate, normalize, P_METRICS, B_METRICS


class CalculationTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(spu_asins=["B0SAME"], main_product_asins=[], currency="USD", country="美国", portfolio_names=["组合"], week_anchor="2026-10-01")
        common = {"日期": pd.Timestamp("2026-10-01"), "广告组合名称": "组合", "广告活动名称": "活动", "货币": "USD", "国家/地区": "美国"}
        self.p = pd.DataFrame([{**common, "放置": "顶部", "展示量": 100, "点击量": 10, "花费": 20, "广告总订单数": 4, "广告总销售额": 80}])
        self.b = pd.DataFrame([{**common, "广告ASIN": "B0SAME", "已购买的ASIN": "B0SAME", "SKU跳转订单数": 1, "SKU跳转销售额": 20},
                               {**common, "广告ASIN": "B0SAME", "已购买的ASIN": "B0OTHER", "SKU跳转订单数": 1, "SKU跳转销售额": 20}])
        self.manual = pd.DataFrame([{"日期": common["日期"], "备注": "", "AIR-ERP总订单": 9}])

    def calculate(self, p=None, b=None):
        return aggregate(self.p if p is None else p, self.b if b is None else b, self.manual, self.config)

    def test_retained_and_cross_spu_not_double_counted(self):
        d = self.calculate()[0].iloc[0]
        self.assertEqual(d["SKU留存订单"], 2)
        self.assertEqual(d["SPU订单"], 3)
        self.assertEqual(d["跨SPU订单"], 1)
        self.assertEqual(d["SKU留存订单"] + d["SPU内跨SKU订单"] + d["跨SPU订单"], 4)
        self.assertAlmostEqual(d["SPU留存转化率"], .3)

    def test_new_date_and_missing_erp_propagate(self):
        p2 = self.p.copy(); p2["日期"] += pd.Timedelta(days=1); p2["点击量"] = 90
        b2 = self.b.copy(); b2["日期"] += pd.Timedelta(days=1)
        d, w, *_ = self.calculate(pd.concat([self.p, p2]), pd.concat([self.b, b2]))
        self.assertEqual(len(d), 2)
        self.assertEqual(d.iloc[1]["广告总订单数"], 4)
        self.assertTrue(pd.isna(d.iloc[1]["AIR-ERP总订单"]))
        self.assertTrue(pd.isna(w.iloc[0]["AIR-ERP总订单"]))
        self.assertAlmostEqual(w.iloc[0]["广告总体转化率"], 8 / 100)
        self.assertEqual(w.iloc[0]["周期状态"], "不足7天/有缺失")

    def test_zero_denominator_not_false_zero(self):
        p = self.p.copy(); p["点击量"] = 0; p["展示量"] = 0
        d = self.calculate(p)[0]
        self.assertTrue(pd.isna(d.iloc[0]["CPC"]))
        self.assertTrue(pd.isna(d.iloc[0]["点击率"]))

    def test_purchase_outside_coverage_is_unknown(self):
        p2 = self.p.copy(); p2["日期"] += pd.Timedelta(days=1)
        d = self.calculate(pd.concat([self.p, p2]))[0]
        self.assertTrue(pd.isna(d.iloc[1]["SPU订单"]))
        self.assertEqual(d.iloc[1]["广告总订单数"], 4)

    def test_missing_calendar_date_not_silently_zero(self):
        p2 = self.p.copy(); p2["日期"] += pd.Timedelta(days=2)
        b2 = self.b.copy(); b2["日期"] += pd.Timedelta(days=2)
        d, w, *_ = self.calculate(pd.concat([self.p, p2]), pd.concat([self.b, b2]))
        self.assertEqual(len(d), 3)
        self.assertTrue(pd.isna(d.iloc[1]["花费"]))
        self.assertTrue(pd.isna(w.iloc[0]["花费"]))

    def test_unknown_asin_is_kept(self):
        b = self.b.copy(); b.loc[1, "已购买的ASIN"] = "B0NEW"
        d, _, _, _, products, _ = self.calculate(b=b)
        self.assertEqual(d.iloc[0]["ASIN订单:B0NEW"], 1)
        self.assertIn("B0NEW", products["已购买的ASIN"].tolist())

    def test_mismatched_campaign_rejected(self):
        b = self.b.copy(); b["广告活动名称"] = "别的活动"
        with self.assertRaisesRegex(ValueError, "范围不一致"):
            self.calculate(b=b)

    def test_mixed_currency_rejected(self):
        b = self.b.copy(); b["货币"] = "EUR"
        with self.assertRaisesRegex(ValueError, "货币"):
            self.calculate(b=b)

    def test_duplicate_input_rejected(self):
        raw = self.p.rename(columns={v:k for k,v in P_METRICS.items()})
        with self.assertRaisesRegex(ValueError, "重复"):
            normalize(pd.concat([raw, raw], ignore_index=True), P_METRICS, "广告位")

    def test_zero_is_preserved_but_missing_measure_rejected(self):
        raw = self.p.rename(columns={v:k for k,v in P_METRICS.items()})
        raw["花费"] = 0
        self.assertEqual(normalize(raw, P_METRICS, "广告位").iloc[0]["花费"], 0)
        raw["花费"] = np.nan
        with self.assertRaisesRegex(ValueError, "缺失"):
            normalize(raw, P_METRICS, "广告位")


if __name__ == '__main__':
    unittest.main(verbosity=2)
