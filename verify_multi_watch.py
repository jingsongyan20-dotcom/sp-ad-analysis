"""Check real export refresh after mapping and ERP saves, without changing inputs."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import pandas as pd
import ad_analysis
import multi_product_analysis as multi

root = Path(__file__).resolve().parent
temp = Path(tempfile.mkdtemp(prefix='multi-watch-', dir=root / '.uv-cache'))
cfg = ad_analysis.load_config()
cfg['erp_override_csv'] = str(root / 'inputs' / 'ERP补充.csv')
config_path = temp / 'config.json'
config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
mapping = multi.load_mapping()
erp = temp / 'erp.csv'
erp.write_text('产品型号,日期,ERP总订单,备注\n', encoding='utf-8-sig')
mapping['erp_csv'] = str(erp)
mapping_path = temp / 'mapping.json'
mapping_path.write_text(json.dumps(mapping, ensure_ascii=False), encoding='utf-8')
ticks = 0


def next_tick(_):
    global ticks
    ticks += 1
    if ticks == 2:
        mapping['asins']['B0GWHG4WX7']['variant'] = '测试变体名'
        mapping_path.write_text(json.dumps(mapping, ensure_ascii=False), encoding='utf-8')
    if ticks == 4:
        erp.write_text('产品型号,日期,ERP总订单,备注\nAir,2026-10-01,1000,测试\n', encoding='utf-8-sig')
    if ticks >= 6:
        raise KeyboardInterrupt


with patch.object(multi, 'ROOT', temp), patch.object(multi.time, 'sleep', next_tick):
    try:
        multi.watch(config_path, mapping_path)
    except KeyboardInterrupt:
        pass
folders = sorted(p for p in (temp / 'outputs' / 'multi_product').iterdir() if p.is_dir())
assert len(folders) == 3
frames = [pd.read_csv(p / 'model_01' / '每日汇总.csv') for p in folders]
assert frames[0].iloc[0]['ERP总订单'] == 150
assert frames[2].iloc[0]['ERP总订单'] == 1000
assert frames[0]['花费'].equals(frames[2]['花费'])
products = pd.read_csv(folders[1] / 'model_01' / '购买ASIN去向.csv')
assert products.set_index('已购买的ASIN').loc['B0GWHG4WX7','商品名称'] == '测试变体名'
print('Verified initial export, mapping-save refresh and ERP-save refresh; production inputs/outputs unchanged.')
