import unittest
import tempfile
from pathlib import Path
import pandas as pd
from import_erp_sales import summarize
from multi_product_analysis import ROOT, read_model_erp


class ERPTests(unittest.TestCase):
    def setUp(self):
        self.mapping={'asins':{'A':{'model':'X'},'B':{'model':'X'}},'portfolios':{'组合':'X'}}
        self.data=pd.DataFrame([
            {'时间':'2026-10-01','ASIN':'A','国家':'美国','店铺':'LaifenDirect-US','订单量':2,'销量':3},
            {'时间':'2026-10-01','ASIN':'B','国家':'美国','店铺':'LaifenDirect-US','订单量':4,'销量':4},
            {'时间':'2026-10-02','ASIN':'A','国家':'美国','店铺':'LaifenDirect-US','订单量':0,'销量':0},
            {'时间':'2026-10-01','ASIN':'OTHER','国家':'美国','店铺':'LaifenDirect-US','订单量':99,'销量':99}])

    def calc(self,data=None):
        return summarize(self.data if data is None else data,self.mapping,pd.Timestamp('2026-10-01'),pd.Timestamp('2026-10-03'))

    def test_units_not_orders_and_exclusion_missing_vs_zero(self):
        s,d,i,g=self.calc()
        self.assertEqual(s.iloc[0]['ERP总订单'],7)
        self.assertEqual(s.iloc[0]['订单量(参考)'],6)
        self.assertEqual(s.iloc[0]['销量(件数)'],7)
        self.assertEqual(s.iloc[1]['ERP总订单'],0)
        self.assertTrue(pd.isna(s.iloc[2]['ERP总订单']))
        self.assertIn('ASIN缺行',s.iloc[1]['备注'])
        self.assertEqual(len(i),1)
        self.assertEqual(len(g),3)

    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError,'重复'):
            self.calc(pd.concat([self.data,self.data.iloc[[0]]]))

    def test_missing_asin_rejected(self):
        with self.assertRaisesRegex(ValueError,'整段缺失'):
            self.calc(self.data[self.data['ASIN'].ne('B')])

    def test_manual_override_preserved(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.uv-cache') as temp:
            p=Path(temp)
            (p/'auto.csv').write_text('产品型号,日期,ERP总订单,备注\nX,2026-10-01,6,自动\nX,2026-10-02,8,自动\n',encoding='utf-8-sig')
            (p/'manual.csv').write_text('产品型号,日期,ERP总订单,备注\nX,2026-10-01,0,人工\n',encoding='utf-8-sig')
            m={**self.mapping,'mapping_path':str(p/'map.json'),'erp_csv':'manual.csv','erp_generated_csv':'auto.csv'}
            data=read_model_erp(m).sort_values('日期')
            self.assertEqual(data['ERP总订单'].tolist(),[0,8])
            self.assertEqual(data.iloc[0]['备注'],'人工')


if __name__=='__main__':
    unittest.main()
