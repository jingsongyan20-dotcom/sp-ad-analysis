"""Model-level analysis; reuse the validated single-model calculation engine."""
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import argparse
import json
from pathlib import Path
import time
from zoneinfo import ZoneInfo

import numpy as np
import openpyxl
import pandas as pd
import plotly.express as px
from ad_analysis import (ROOT, Analysis, BASE, P_METRICS, B_METRICS, aggregate,
                         add_rates, load_config, manual_inputs, normalize, reconcile)
from ad_charts import figures, write_report


@dataclass
class MultiAnalysis:
    models: dict
    overview: pd.DataFrame
    destinations: pd.DataFrame
    mapping: dict
    metadata: dict
    output_dir: Path | None = None
    filter_data: dict = field(default_factory=dict)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"映射 JSON 出现重复键：{key}")
        result[key] = value
    return result


def load_mapping(path=None):
    path = Path(path or ROOT / 'product_mapping.json').resolve()
    mapping = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_keys)
    portfolios = mapping['portfolios']
    asins = mapping['asins']
    if not portfolios or not asins:
        raise ValueError('广告组合和 ASIN 映射均不能为空')
    for key, model in portfolios.items():
        if not key.strip() or key != key.strip() or not model.strip() or model != model.strip():
            raise ValueError('组合名称与型号不能为空或含首尾空格')
    for asin, item in asins.items():
        if len(asin) != 10 or not asin.isalnum() or asin != asin.upper():
            raise ValueError(f'ASIN 格式无效：{asin}')
        if item['model'] not in portfolios.values() or not item['variant'].strip():
            raise ValueError(f'ASIN 型号或变体名称无效：{asin}')
    if set(portfolios.values()) - {v['model'] for v in asins.values()}:
        raise ValueError('每个型号都必须配置 ASIN')
    if mapping['legacy_summary_model'] not in portfolios.values():
        raise ValueError('历史 ERP 的归属型号未配置')
    for model, asin in mapping.get('main_asins', {}).items():
        if asin not in asins or asins[asin]['model'] != model:
            raise ValueError(f'主推 ASIN 与型号不一致：{model} / {asin}')
    coverage = mapping.get('purchase_coverage_by_model', {})
    for model, period in coverage.items():
        if model not in portfolios.values() or len(period) != 2:
            raise ValueError('购买覆盖期必须为：型号: [开始日期, 结束日期]')
        dates = pd.to_datetime(period, errors='raise')
        if dates.isna().any() or dates[0] > dates[1]:
            raise ValueError(f'{model} 购买覆盖期无效')
    mapping['mapping_path'] = str(path)
    return mapping


def assign_models(p, b, mapping):
    p, b = p.copy(), b.copy()
    for label, frame in [('广告位', p), ('已购买商品', b)]:
        unknown = set(frame['广告组合名称']) - set(mapping['portfolios'])
        if unknown:
            raise ValueError(f'{label} 的广告组合尚未映射：{sorted(unknown)}。请补充 product_mapping.json')
        frame['产品型号'] = frame['广告组合名称'].map(mapping['portfolios'])
    advertised = b['广告ASIN'].map({k: v['model'] for k, v in mapping['asins'].items()})
    mismatch = advertised.isna() | advertised.ne(b['产品型号'])
    if mismatch.any():
        detail = b.loc[mismatch, ['广告组合名称', '广告ASIN']].drop_duplicates().to_dict('records')
        raise ValueError(f'广告 ASIN 未配置或与广告组合型号不一致：{detail}')
    b['购买型号'] = b['已购买的ASIN'].map({k: v['model'] for k, v in mapping['asins'].items()}).fillna('未映射ASIN')
    return p, b


def read_model_erp(mapping):
    generated = mapping.get('erp_generated_csv')
    manual = read_erp_file(mapping, mapping['erp_csv'])
    if not generated:
        return manual
    automatic = read_erp_file(mapping, generated)
    if automatic.empty:
        return manual
    if manual.empty:
        return automatic
    keys=['产品型号','日期']
    override=pd.MultiIndex.from_frame(manual[keys])
    keep=~pd.MultiIndex.from_frame(automatic[keys]).isin(override)
    return pd.concat([automatic.loc[keep],manual],ignore_index=True)


def read_erp_file(mapping, filename):
    path = Path(filename)
    if not path.is_absolute():
        path = Path(mapping['mapping_path']).parent / path
    cols = ['产品型号', '日期', 'ERP总订单', '备注']
    if not path.exists():
        return pd.DataFrame(columns=cols)
    data = pd.read_csv(path, encoding='utf-8-sig', dtype={'产品型号': str})
    if not set(cols).issubset(data.columns):
        raise ValueError(f'型号 ERP 必须包含：{cols}')
    data = data[cols].copy()
    if data.empty:
        return data
    if not data['产品型号'].isin(mapping['portfolios'].values()).all():
        raise ValueError('型号 ERP 含空白或未配置的产品型号')
    data['日期'] = pd.to_datetime(data['日期'], errors='raise').dt.normalize()
    if data['日期'].isna().any() or data.duplicated(['产品型号', '日期']).any():
        raise ValueError('型号 ERP 日期缺失或型号＋日期重复')
    values = pd.to_numeric(data['ERP总订单'], errors='coerce')
    if (data['ERP总订单'].notna() & values.isna()).any() or (values.notna() & (~np.isfinite(values) | values.lt(0) | values.mod(1).ne(0))).any():
        raise ValueError('型号 ERP 订单必须是非负整数或空白')
    data['ERP总订单'] = values
    return data


def calculate_models(p, b, config, mapping, legacy_manual, extra, summary=None):
    p, b = assign_models(p, b, mapping)
    models, rows = {}, []
    names = {k: v['variant'] for k, v in mapping['asins'].items()}
    for model in sorted(set(mapping['portfolios'].values())):
        mp, mb = p[p['产品型号'].eq(model)], b[b['产品型号'].eq(model)]
        if mp.empty:
            if not mb.empty:
                raise ValueError(f'{model} 有购买记录，但广告位无数据')
            rows.append({'产品型号': model, '状态': '当前无广告位数据'})
            continue
        cfg = {**config, 'model_name': model,
               'portfolio_names': [k for k, v in mapping['portfolios'].items() if v == model],
               'spu_asins': [k for k, v in mapping['asins'].items() if v['model'] == model],
               'main_product_asins': [], 'purchase_coverage_start': None, 'purchase_coverage_end': None}
        if model in mapping.get('purchase_coverage_by_model', {}):
            cfg['purchase_coverage_start'], cfg['purchase_coverage_end'] = mapping['purchase_coverage_by_model'][model]
        manual = legacy_manual.copy() if model == mapping['legacy_summary_model'] else pd.DataFrame(columns=['日期', '备注', 'AIR-ERP总订单'])
        overrides = extra[extra['产品型号'].eq(model)].rename(columns={'ERP总订单': 'AIR-ERP总订单'})
        if not overrides.empty:
            manual = pd.concat([manual[~manual['日期'].isin(overrides['日期'])], overrides[['日期', '备注', 'AIR-ERP总订单']]], ignore_index=True)
        d, w, pl, campaigns, products, issues = aggregate(mp, mb, manual, cfg, names)
        # Never imply an unlisted destination is definitively another model.
        unknown = mb[mb['购买型号'].eq('未映射ASIN')].groupby('日期')['SKU跳转订单数'].sum()
        d['未映射ASIN订单'] = d['日期'].map(unknown).fillna(0).where(d['购买报表覆盖'])
        d['已知跨型号订单'] = d['跨SPU订单'] - d['未映射ASIN订单']
        anchor = pd.Timestamp(cfg['week_anchor'])
        periods = anchor + pd.to_timedelta(((d['日期'] - anchor).dt.days // 7) * 7, unit='D')
        for col in ['未映射ASIN订单', '已知跨型号订单']:
            totals = d[col].groupby(periods).agg(lambda x: x.sum(min_count=len(x)))
            w[col] = w['周期开始'].map(totals)
        products['购买型号'] = products['已购买的ASIN'].map({k: v['model'] for k, v in mapping['asins'].items()}).fillna('未映射ASIN')
        products.loc[products['购买型号'].eq('未映射ASIN'), '归属'] = '未映射ASIN'
        issues.insert(0, f'本报告归属 {model}；SPU 指同型号全部已配置 ASIN。跨SPU订单包含未映射ASIN，不能全部认定为其他型号。')
        if not unknown.empty:
            issues.append(f'有 {len(set(mb.loc[mb["购买型号"].eq("未映射ASIN"), "已购买的ASIN"]))} 个购买ASIN尚未映射；同型号订单可能低估，请核对去向明细并补充映射')
        checks = reconcile(d, summary) if summary is not None and model == mapping['legacy_summary_model'] else pd.DataFrame()
        metadata = {'model': model, 'title': f'{model} · SP广告分析', 'config': cfg, 'currency': cfg['currency'],
                    'data_start': str(d['日期'].min().date()), 'data_end': str(d['日期'].max().date()),
                    'reconciliation': {} if checks.empty else checks['核对结果'].value_counts().to_dict()}
        result = Analysis(d, w, pl, campaigns, products, checks, issues, metadata)
        models[model] = result
        row = {'产品型号': model, '状态': '有数据', '开始日期': d['日期'].min(), '结束日期': d['日期'].max(),
               '广告位记录数': len(mp), '购买记录数': len(mb)}
        for col in BASE + ['SPU订单', '跨SPU订单', '未映射ASIN订单', '已知跨型号订单']:
            row[col] = d[col].sum(min_count=len(d))
        rows.append(row)
    overview = add_rates(pd.DataFrame(rows))
    destinations = b.groupby(['产品型号', '购买型号'], dropna=False)[list(B_METRICS.values())].sum().reset_index()
    return models, overview, destinations


def filter_portfolios(frame, mapping, label):
    frame = frame.dropna(how='all').copy()
    frame.columns = [str(c).strip() for c in frame.columns]
    if '广告组合名称' not in frame:
        raise ValueError(f'{label} 缺少列：广告组合名称')
    names = frame['广告组合名称'].astype('string').str.strip()
    keep = names.isin(mapping['portfolios'])
    ignored = names[~keep].fillna('（空白广告组合）').value_counts().to_dict()
    selected = frame.loc[keep].copy()
    selected['广告组合名称'] = names[keep]
    return selected, ignored


def analyze(config_path=None, mapping_path=None):
    config, mapping = load_config(config_path), load_mapping(mapping_path)
    source = Path(config['source'])
    payload = source.read_bytes()
    sheets = pd.read_excel(BytesIO(payload), sheet_name=[config['placement_sheet'], config['purchase_sheet']])
    raw_p, ignored_p = filter_portfolios(sheets[config['placement_sheet']], mapping, '广告位')
    raw_b, ignored_b = filter_portfolios(sheets[config['purchase_sheet']], mapping, '已购买商品')
    if raw_p.empty:
        raise ValueError('广告位中没有任何已配置广告组合的数据，请检查组合名称与 product_mapping.json')
    p = normalize(raw_p, P_METRICS, '广告位')
    b = normalize(raw_b, B_METRICS, '已购买商品') if not raw_b.empty else raw_b.rename(columns=B_METRICS)
    if b.empty:
        required = ['日期', '广告组合名称', '广告活动名称', '货币', '国家/地区', '广告ASIN', '已购买的ASIN', *B_METRICS.values()]
        if not set(required).issubset(b.columns):
            raise ValueError('空的已购买商品表也必须保留完整列名')
        b['日期'] = pd.to_datetime(b['日期'])
    book = openpyxl.load_workbook(BytesIO(payload), read_only=True, data_only=True)
    try:
        summary = book[config['summary_sheet']] if config['summary_sheet'] in book.sheetnames else None
        legacy = manual_inputs(summary, config) if summary is not None else pd.DataFrame(columns=['日期', '备注', 'AIR-ERP总订单'])
        models, overview, destinations = calculate_models(p, b, config, mapping, legacy, read_model_erp(mapping), summary)
    finally:
        book.close()
    metadata = {'source': str(source), 'source_sha256': sha256(payload).hexdigest(),
                'source_saved_at': datetime.fromtimestamp(source.stat().st_mtime, ZoneInfo('Asia/Shanghai')).isoformat(),
                'generated_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
                'placement_rows': len(p), 'purchase_rows': len(b), 'mapping': mapping,
                'ignored_portfolios': {'广告位': ignored_p, '已购买商品': ignored_b},
                'note': '汇总为广告来源型号；购买去向表仅包含其他SKU，不是全部订单。'}
    for result in models.values():
        result.metadata.update({k: v for k, v in metadata.items() if k != 'mapping'})
    mapped_p, mapped_b = assign_models(p, b, mapping)
    dated = {
        'placements': mapped_p.groupby(['日期', '产品型号', '放置'])[BASE].sum().reset_index(),
        'campaigns': mapped_p.groupby(['日期', '产品型号', '广告组合名称', '广告活动名称'])[BASE].sum().reset_index(),
        'purchases': mapped_b.groupby(['日期', '产品型号', '购买型号', '已购买的ASIN'])[list(B_METRICS.values())].sum().reset_index(),
    }
    return MultiAnalysis(models, overview, destinations, mapping, metadata, filter_data=dated)


def comparison_figures(result):
    available = result.overview[result.overview['状态'].eq('有数据')]
    fig = px.bar(available, x='产品型号', y=['花费', '广告总销售额'], barmode='group',
                 title='型号对比 · 各型号自身数据期合计（USD）', template='plotly_white')
    fig.update_layout(font_family='Microsoft YaHei, Arial', legend_title_text='')
    dest = px.bar(result.destinations, x='产品型号', y='SKU跳转订单数', color='购买型号',
                  title='其他SKU订单去向 · 不含同SKU留存', template='plotly_white')
    return [fig, dest]


def public_frame(frame):
    return frame.rename(columns={'AIR-ERP总订单': 'ERP总订单'})


def export(result):
    root = ROOT / 'outputs' / 'multi_product'
    folder = root / datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d_%H%M%S_%f')
    folder.mkdir(parents=True, exist_ok=False)
    result.overview.to_csv(folder / '型号对比.csv', index=False, encoding='utf-8-sig')
    result.destinations.to_csv(folder / '跨型号购买去向.csv', index=False, encoding='utf-8-sig')
    for i, (model, item) in enumerate(result.models.items(), 1):
        sub = folder / f'model_{i:02d}'
        sub.mkdir()
        for label, df in [('每日汇总', item.daily), ('周期汇总', item.weekly), ('广告位', item.placements),
                          ('广告活动', item.campaigns), ('购买ASIN去向', item.products), ('原表核对', item.reconciliation)]:
            public_frame(df).to_csv(sub / f'{label}.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
        write_report(item, sub / 'report.html')
        item.output_dir = sub
    from interactive_report import write_interactive_report
    write_interactive_report(result, folder / 'index.html')
    (folder / '运行记录.json').write_text(json.dumps({**result.metadata, 'issues': {k:v.issues for k,v in result.models.items()}}, ensure_ascii=False, indent=2), encoding='utf-8')
    latest = root / 'latest.tmp.json'
    latest.write_text(json.dumps({'folder': str(folder), 'report': str(folder / 'index.html')}, ensure_ascii=False, indent=2), encoding='utf-8')
    latest.replace(root / 'latest.json')
    result.output_dir = folder
    return folder


def run(config_path=None, mapping_path=None):
    result = analyze(config_path, mapping_path)
    export(result)
    for label, ignored in result.metadata.get('ignored_portfolios', {}).items():
        if ignored:
            print(f'{label} 已忽略 {sum(ignored.values())} 条未选组合记录：{ignored}')
    print(result.overview.to_string(index=False))
    print(f'输出：{result.output_dir}')
    return result


def fingerprint(config_path, mapping_path):
    from ad_analysis import fingerprint as legacy_fingerprint
    mapping = load_mapping(mapping_path)
    erp = Path(mapping['erp_csv'])
    if not erp.is_absolute():
        erp = Path(mapping['mapping_path']).parent / erp
    paths = [Path(mapping_path), erp]
    if mapping.get('erp_generated_csv'):
        generated=Path(mapping['erp_generated_csv'])
        paths.append(generated if generated.is_absolute() else Path(mapping['mapping_path']).parent / generated)
    return legacy_fingerprint(config_path) + tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else (str(p), None, None) for p in paths)


def watch(config_path, mapping_path, interval=3):
    print('监听原表、型号映射和 ERP。保存后自动导出；Notebook 需重新运行。Ctrl+C 停止。', flush=True)
    previous = candidate = None
    while True:
        try:
            current = fingerprint(config_path, mapping_path)
            if current == candidate and current != previous:
                run(config_path, mapping_path)
                previous = current
            candidate = current
        except Exception as error:
            print(f'本轮未更新，保留上次输出：{error}', flush=True)
        time.sleep(interval)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='多型号SP广告汇总')
    parser.add_argument('--config', type=Path, default=ROOT / 'ad_config.json')
    parser.add_argument('--mapping', type=Path, default=ROOT / 'product_mapping.json')
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    try:
        watch(args.config, args.mapping) if args.watch else run(args.config, args.mapping)
    except KeyboardInterrupt:
        print('监听已停止')
    except Exception as error:
        parser.exit(1, f'刷新失败：{error}\n')
