"""Read ASIN sales export and create model/date ERP input without editing Excel."""
import argparse
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import numpy as np
import pandas as pd
from multi_product_analysis import ROOT, load_mapping


def summarize(frame, mapping, start, end):
    frame = frame.dropna(how='all').copy()
    required = ['时间','ASIN','国家','店铺','销量','订单量']
    if not set(required).issubset(frame.columns):
        raise ValueError(f'销量表必须包含 {required}')
    frame['ASIN'] = frame['ASIN'].astype('string').str.strip().str.upper()
    ignored = frame[~frame['ASIN'].isin(mapping['asins'])].copy()
    data = frame[frame['ASIN'].isin(mapping['asins'])].copy()
    if data.empty:
        raise ValueError('没有匹配到已配置 ASIN')
    if set(data['国家']) != {'美国'} or set(data['店铺']) != {'LaifenDirect-US'}:
        raise ValueError('来源国家/店铺与本项目美国 LaifenDirect-US 范围不同，请核实')
    data['日期'] = pd.to_datetime(data['时间'],errors='raise').dt.normalize()
    if data['日期'].isna().any() or not data['日期'].between(start,end).all():
        raise ValueError('来源日期缺失或超出指定覆盖期')
    if data.duplicated(['日期','ASIN','国家','店铺']).any():
        raise ValueError('日期＋ASIN＋店铺出现重复行，无法判断是否重复导出')
    for col in ['销量','订单量']:
        values = pd.to_numeric(data[col],errors='coerce')
        if values.isna().any() or not np.isfinite(values).all() or values.lt(0).any() or values.mod(1).ne(0).any():
            raise ValueError(f'{col} 必须为非负整数，不允许缺失')
        data[col]=values
    absent=set(mapping['asins'])-set(data['ASIN'])
    if absent:
        raise ValueError(f'以下已配置 ASIN 整段缺失：{sorted(absent)}，请确认导出范围')
    data['产品型号']=data['ASIN'].map({k:v['model'] for k,v in mapping['asins'].items()})
    totals=data.groupby(['产品型号','日期'])[['订单量','销量']].sum()
    grid=pd.MultiIndex.from_product([sorted(set(mapping['portfolios'].values())),pd.date_range(start,end)],names=['产品型号','日期'])
    summary=totals.reindex(grid).rename(columns={'订单量':'订单量(参考)','销量':'销量(件数)'}).reset_index()
    summary['ERP总订单']=summary['销量(件数)']
    summary['备注']='来源：销量统计；ERP采用ASIN销量之和（件数）；缺行ASIN未计入'
    summary.loc[summary['ERP总订单'].isna(),'备注']='来源：销量统计；该型号当日无记录，ERP留空待核实'
    asin_grid=pd.MultiIndex.from_product([sorted(mapping['asins']),pd.date_range(start,end)],names=['ASIN','日期'])
    present=pd.MultiIndex.from_frame(data[['ASIN','日期']])
    missing=asin_grid.difference(present).to_frame(index=False)
    missing['产品型号']=missing['ASIN'].map({k:v['model'] for k,v in mapping['asins'].items()})
    gaps=missing.groupby(['产品型号','日期']).size()
    for i,row in summary.iterrows():
        count=int(gaps.get((row['产品型号'],row['日期']),0))
        if count and pd.notna(row['ERP总订单']):
            summary.at[i,'备注'] += f'；ASIN缺行 {count} 个，仅按已提供记录汇总，缺行原因待核实'
    assert summary['ERP总订单'].sum()==data['销量'].sum()
    assert summary['订单量(参考)'].sum()==data['订单量'].sum()
    assert summary['销量(件数)'].sum()==data['销量'].sum()
    return summary,data,ignored,missing


def run(source,start='2026-10-01',end='2026-12-01'):
    source=Path(source)
    before=source.read_bytes()
    mapping=load_mapping()
    from io import BytesIO
    frame=pd.read_excel(BytesIO(before),sheet_name=0)
    summary,data,ignored,missing=summarize(frame,mapping,pd.Timestamp(start),pd.Timestamp(end))
    folder=ROOT/'outputs'/'erp_import'/datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d_%H%M%S_%f')
    folder.mkdir(parents=True)
    for name,df in [('每日型号销量与订单',summary),('已匹配ASIN明细',data),('未纳入ASIN明细',ignored),('ASIN日期缺行核对',missing)]:
        df.to_csv(folder/f'{name}.csv',index=False,encoding='utf-8-sig',date_format='%Y-%m-%d')
    target=ROOT/'inputs'/'型号ERP自动汇总.csv'
    if target.exists():
        (folder/'原ERP自动汇总备份.csv').write_bytes(target.read_bytes())
    temporary=target.with_suffix('.tmp.csv')
    summary[['产品型号','日期','ERP总订单','备注']].to_csv(temporary,index=False,encoding='utf-8-sig',date_format='%Y-%m-%d')
    temporary.replace(target)
    metadata={'source':str(source),'source_sha256':sha256(before).hexdigest(),'period':[start,end],
              'matched_rows':len(data),'ignored_rows':len(ignored),'missing_asin_dates':len(missing),
              'blank_model_days':int(summary['ERP总订单'].isna().sum()),'erp_metric':'销量（件数）',
              'note':'按已提供行汇总销量件数，缺行ASIN未计入；ERP总订单为兼容字段名，实际采用销量。'}
    (folder/'导入记录.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    assert source.read_bytes()==before
    print(summary.groupby('产品型号')[['ERP总订单','销量(件数)']].sum().to_string())
    print(json.dumps(metadata,ensure_ascii=False))
    print(f'汇总及核对输出：{folder}')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',default=str(Path(__file__).resolve().parent / 'inputs' / '销量统计.xlsx'))
    parser.add_argument('--start',default='2026-10-01');parser.add_argument('--end',default='2026-12-01')
    args=parser.parse_args()
    run(args.source,args.start,args.end)
