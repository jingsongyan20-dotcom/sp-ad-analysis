"""Embed dated data and Plotly locally: a self-contained, offline dashboard."""
import json
from hashlib import sha256
from pathlib import Path
import pandas as pd
from plotly.offline import get_plotlyjs

ROOT = Path(__file__).resolve().parent


def records(frame):
    frame = frame.copy()
    if '日期' in frame:
        frame['日期'] = pd.to_datetime(frame['日期']).dt.strftime('%Y-%m-%d')
    return json.loads(frame.to_json(orient='records', force_ascii=False))


def payload(result):
    daily = []
    for model, item in result.models.items():
        frame = item.daily.copy()
        frame['产品型号'] = model
        daily.extend(records(frame))
    return {'notes_namespace': sha256(str(ROOT).encode('utf-8')).hexdigest()[:16],
            'models': sorted(set(result.mapping['portfolios'].values())), 'daily': daily,
            **{k: records(v) for k,v in result.filter_data.items()},
            'week_anchor': next(iter(result.models.values())).metadata['config']['week_anchor'],
            'asins': result.mapping['asins'], 'generated': result.metadata['generated_at']}


def write_interactive_report(result, path):
    data = json.dumps(payload(result), ensure_ascii=False, allow_nan=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    template = (ROOT / 'report_template.html').read_text(encoding='utf-8')
    html = template.replace('/*PLOTLY_BUNDLE*/', get_plotlyjs()).replace('/*REPORT_ENGINE*/', (ROOT / 'report_filter.js').read_text(encoding='utf-8'))
    html = html.replace('/*NOTES_ENGINE*/', (ROOT / 'report_notes.js').read_text(encoding='utf-8'))
    html = html.replace('/*REPORT_DATA*/', data)
    path.write_text(html, encoding='utf-8')
