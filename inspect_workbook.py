from pathlib import Path
import json
import datetime as dt
import zipfile
import xml.etree.ElementTree as ET
import pandas as pd
import openpyxl

SOURCE = Path(r'C:\Users\10231432\Desktop\SHC5V4 广告数据分析.xlsx')
w = openpyxl.load_workbook(SOURCE, read_only=True, data_only=False)
v = openpyxl.load_workbook(SOURCE, read_only=True, data_only=True)
s = w.worksheets[1]
sv = v.worksheets[1]
print('FORMULAS first daily row:')
for row in s.iter_rows(min_row=5, max_row=5, max_col=34):
    for c in row:
        print(c.coordinate, getattr(c.value, 'text', c.value))
print('SUMMARY date rows / weekly boundaries / manual inputs:')
for rf, rv in zip(s.iter_rows(min_row=5, max_col=34), sv.iter_rows(min_row=5, max_col=34)):
    if rf[0].value is not None:
        print(rf[0].row, str(rf[0].value), 'B:F', [c.value for c in rv[1:6]],
              'ERP',rv[7].value,'note',rv[6].value,'week',rf[9].value)
for name in ['广告位','已购买商品']:
    df = pd.read_excel(SOURCE, sheet_name=name)
    print('\nRAW',name,df.shape, 'date range',df['日期'].min(),df['日期'].max())
    for col in ['货币','国家/地区','广告组合名称','放置']:
        if col in df: print(col,df[col].value_counts().to_dict())
    print('Null dates',df['日期'].isna().sum(),'exact duplicates',df.duplicated().sum())
    numeric = ['展示量','点击量','花费','7天总订单数(#)','7天总销售额'] if name=='广告位' else ['7天内其他SKU订单数(#)','7天内其他SKU销售额']
    print('Totals',df[numeric].sum().to_dict())
    print('First dates',df.groupby('日期')[numeric].sum().head(3).to_dict('index'))
with zipfile.ZipFile(SOURCE) as z:
    for name in z.namelist():
        if name.startswith('xl/pivotTables/pivotTable') and name.endswith('.xml'):
            root=ET.fromstring(z.read(name))
            print('PIVOT',name, root.attrib)
            for ch in root:
                if ch.tag.split('}')[-1] in ['location','pageFields','rowFields','dataFields']:
                    print(ET.tostring(ch,encoding='unicode')[:1800])
w.close(); v.close()
