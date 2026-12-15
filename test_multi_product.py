import unittest
import pandas as pd
import test_ad_analysis
from multi_product_analysis import calculate_models, assign_models, load_mapping, filter_portfolios


class MultiTests(unittest.TestCase):
    def setUp(self):
        fixture = test_ad_analysis.CalculationTests()
        fixture.setUp()
        self.p, self.b, self.manual, self.config = fixture.p, fixture.b, fixture.manual, fixture.config
        self.mapping = {'portfolios': {'组合': 'Air', '另一组合': 'Lite', '新组合': 'Air', '无数据': 'Swift'},
                        'asins': {'B0SAME': {'model': 'Air', 'variant': 'Air白'},
                                  'B0OTHER': {'model': 'Lite', 'variant': 'Lite紫'},
                                  'B0SWIFT': {'model': 'Swift', 'variant': 'Swift黑'}},
                        'legacy_summary_model': 'Air', 'purchase_coverage_by_model': {}}
        p2 = self.p.copy(); p2['广告组合名称'] = '另一组合'; p2['花费'] = 100
        b2 = self.b.iloc[[0]].copy(); b2['广告组合名称'] = '另一组合'; b2['广告ASIN'] = 'B0OTHER'
        self.p = pd.concat([self.p, p2], ignore_index=True)
        self.b = pd.concat([self.b, b2], ignore_index=True)
        self.extra = pd.DataFrame(columns=['产品型号', '日期', 'ERP总订单', '备注'])

    def calc(self):
        return calculate_models(self.p, self.b, self.config, self.mapping, self.manual, self.extra)

    def test_model_split_and_total_conservation(self):
        models, overview, dest = self.calc()
        self.assertEqual(models['Air'].daily.iloc[0]['花费'], 20)
        self.assertEqual(models['Lite'].daily.iloc[0]['花费'], 100)
        self.assertEqual(overview['花费'].sum(), self.p['花费'].sum())
        self.assertAlmostEqual(overview.set_index('产品型号').loc['Lite','CPC'], 10)
        self.assertEqual(dest['SKU跳转订单数'].sum(), 3)
        self.assertEqual(models['Air'].daily.iloc[0]['SPU订单'], 3)
        self.assertEqual(models['Lite'].daily.iloc[0]['SPU订单'], 3)

    def test_erp_isolation_and_override(self):
        models, _, _ = self.calc()
        self.assertEqual(models['Air'].daily.iloc[0]['AIR-ERP总订单'], 9)
        self.assertTrue(pd.isna(models['Lite'].daily.iloc[0]['AIR-ERP总订单']))
        self.extra = pd.DataFrame([{'产品型号':'Lite', '日期':pd.Timestamp('2026-10-01'), 'ERP总订单':0, '备注':''}])
        models, _, _ = self.calc()
        self.assertEqual(models['Lite'].daily.iloc[0]['AIR-ERP总订单'], 0)
        self.assertEqual(models['Air'].daily.iloc[0]['AIR-ERP总订单'], 9)

    def test_absent_model_is_not_zero(self):
        models, overview, _ = self.calc()
        self.assertNotIn('Swift', models)
        self.assertTrue(pd.isna(overview.set_index('产品型号').loc['Swift', '花费']))

    def test_no_purchases_unknown_until_coverage_confirmed(self):
        self.b = self.b[self.b['广告组合名称'].eq('组合')]
        models, _, _ = self.calc()
        self.assertTrue(pd.isna(models['Lite'].daily.iloc[0]['SPU订单']))
        self.assertEqual(models['Lite'].daily.iloc[0]['花费'], 100)
        self.mapping['purchase_coverage_by_model'] = {'Lite':['2026-10-01','2026-10-01']}
        models, _, _ = self.calc()
        self.assertEqual(models['Lite'].daily.iloc[0]['SPU订单'], 4)

    def test_unknown_destination_and_mapping_edit(self):
        self.b.loc[1, '已购买的ASIN'] = 'B0NEW'
        models, _, _ = self.calc()
        self.assertEqual(models['Air'].daily.iloc[0]['未映射ASIN订单'], 1)
        self.assertEqual(models['Air'].daily.iloc[0]['已知跨型号订单'], 0)
        self.mapping['asins']['B0NEW'] = {'model':'Air', 'variant':'新变体'}
        updated, _, _ = self.calc()
        self.assertEqual(updated['Air'].daily.iloc[0]['SPU订单'], 4)
        self.assertEqual(updated['Air'].daily.iloc[0]['花费'], 20)
        self.assertEqual(updated['Lite'].daily.iloc[0]['SPU订单'], models['Lite'].daily.iloc[0]['SPU订单'])

    def test_mismatch_and_unmapped_portfolio_fail(self):
        self.b.loc[0, '广告ASIN'] = 'B0OTHER'
        with self.assertRaisesRegex(ValueError, '不一致'):
            self.calc()
        self.b.loc[0, '广告组合名称'] = '陌生组合'
        with self.assertRaisesRegex(ValueError, '尚未映射'):
            self.calc()

    def test_alias_and_current_name_combine(self):
        extra_p = self.p.iloc[[0]].copy(); extra_p['广告组合名称'] = '新组合'
        extra_b = self.b.iloc[[0]].copy(); extra_b['广告组合名称'] = '新组合'
        self.p = pd.concat([self.p, extra_p], ignore_index=True)
        self.b = pd.concat([self.b, extra_b], ignore_index=True)
        models, _, _ = self.calc()
        self.assertEqual(models['Air'].daily.iloc[0]['花费'], 40)

    def test_supplied_mapping_counts(self):
        mapping = load_mapping()
        self.assertEqual(len(mapping['asins']), 24)
        self.assertEqual(len(set(mapping['portfolios'].values())), 5)
        self.assertEqual(mapping['portfolios']['Air 搜索权重'], 'Air')

    def test_filter_excludes_unselected_before_validation(self):
        raw = pd.DataFrame([{'广告组合名称':' 组合 ', '花费':20},
                            {'广告组合名称':'不需要', '花费':'无效金额'},
                            {'广告组合名称':None, '花费':10}])
        selected, ignored = filter_portfolios(raw, self.mapping, '广告位')
        self.assertEqual(selected['花费'].sum(),20)
        self.assertEqual(selected['广告组合名称'].tolist(),['组合'])
        self.assertEqual(sum(ignored.values()),2)
        empty, _ = filter_portfolios(raw, {'portfolios':{}}, '广告位')
        self.assertTrue(empty.empty)


if __name__ == '__main__':
    unittest.main()
