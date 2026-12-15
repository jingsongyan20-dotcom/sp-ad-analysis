"""Offline Plotly report and notebook figures, driven by one calculation result."""
from html import escape
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

COLORS = ["#233B50", "#336B87", "#BA7849", "#6E8B75"]


def figures(result):
    d = result.daily
    figs = []
    sales = make_subplots(specs=[[{"secondary_y": True}]])
    sales.add_trace(go.Bar(x=d["日期"], y=d["花费"], name="花费 (USD)", marker_color=COLORS[0]), secondary_y=False)
    sales.add_trace(go.Scatter(x=d["日期"], y=d["广告总销售额"], name="广告销售额 (USD)", line=dict(color=COLORS[1])), secondary_y=False)
    sales.add_trace(go.Scatter(x=d["日期"], y=d["广告总订单数"], name="广告订单", line=dict(color=COLORS[2], dash="dot")), secondary_y=True)
    sales.update_layout(title="花费、销售额与广告订单")
    sales.update_yaxes(title_text="USD", secondary_y=False)
    sales.update_yaxes(title_text="订单数", secondary_y=True, showgrid=False)
    figs.append(sales)
    rates = px.line(d, x="日期", y=["广告总体转化率", "SPU留存转化率", "点击率"], color_discrete_sequence=COLORS, title="点击与转化效率")
    rates.update_yaxes(tickformat=".1%", title="比率")
    figs.append(rates)
    order_columns = ["SKU留存订单", "SPU内跨SKU订单", "已知跨型号订单", "未映射ASIN订单"] if "未映射ASIN订单" in d else ["SKU留存订单", "SPU内跨SKU订单", "跨SPU订单"]
    orders = px.bar(d, x="日期", y=order_columns,
                    color_discrete_sequence=COLORS, title="订单留存与跨商品去向")
    orders.update_yaxes(title="订单数")
    figs.append(orders)
    placement = px.bar(result.placements, x="放置", y=["花费", "广告总销售额"], barmode="group",
                       color_discrete_sequence=COLORS, title="各广告位的花费与销售额")
    placement.update_yaxes(title="USD")
    figs.append(placement)
    products = result.products.head(15).sort_values("SKU跳转订单数").copy()
    products["商品"] = products["商品名称"] + " / " + products["已购买的ASIN"]
    fig = px.bar(products, x="SKU跳转订单数", y="商品", color="归属", orientation="h",
                 color_discrete_map={"同SPU跨SKU": COLORS[1], "其他SPU": COLORS[2], "未映射ASIN": "#888888"}, title="其他SKU订单去向 Top 15（不含同SKU留存）")
    fig.update_layout(height=620)
    figs.append(fig)
    for fig in figs:
        fig.update_layout(template="plotly_white", font=dict(family="Microsoft YaHei, Arial", size=13),
                          margin=dict(l=60, r=60, t=65, b=70), hovermode="x unified",
                          legend_title_text="", legend=dict(orientation="h", y=-0.20),
                          paper_bgcolor="white", plot_bgcolor="white")
        fig.update_xaxes(showgrid=False, title_text=None)
        fig.update_yaxes(gridcolor="#eeeeee", zeroline=False)
    return figs


def write_report(result, path):
    d = result.daily
    values = [("花费 (USD)", d["花费"].sum()), ("广告销售额 (USD)", d["广告总销售额"].sum()),
              ("广告订单", d["广告总订单数"].sum()), ("SPU订单", d["SPU订单"].sum(min_count=len(d)))]
    cards = "".join(f'<div class="metric"><span>{escape(name)}</span><strong>{value:,.2f}</strong></div>' if pd.notna(value)
                    else f'<div class="metric"><span>{escape(name)}</span><strong>缺少数据</strong></div>' for name, value in values)
    plot_html = "".join(fig.to_html(full_html=False, include_plotlyjs=True if i == 0 else False,
                                   config={"displaylogo": False, "responsive": True}) for i, fig in enumerate(figures(result)))
    note_html = "".join(f"<li>{escape(item)}</li>" for item in result.issues)
    checks = result.metadata["reconciliation"]
    daily_cols = ["日期", "展示量", "点击量", "花费", "广告总订单数", "广告总销售额", "CPC", "ACOS", "SPU订单", "ERP状态"]
    weekly_cols = ["周期开始", "周期结束", "周期状态", "花费", "广告总订单数", "SPU订单", "广告总体转化率", "SPU留存转化率", "CPC", "日均花费"]
    def table(df):
        formatted = df.copy()
        for col in formatted:
            if pd.api.types.is_datetime64_any_dtype(formatted[col]):
                formatted[col] = formatted[col].dt.strftime("%Y-%m-%d")
            elif any(x in col for x in ["率", "ACOS", "占比"]):
                formatted[col] = formatted[col].map(lambda x: "—" if pd.isna(x) else f"{x:.2%}")
        return formatted.to_html(index=False, escape=True, na_rep="—", float_format=lambda x: f"{x:,.2f}", border=0)
    metadata = result.metadata
    html = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SP 广告数据分析</title>
<style>body{{font:15px/1.7 "Microsoft YaHei",Arial,sans-serif;margin:0;background:#f4f6f8;color:#233B50}}main{{max-width:1250px;margin:auto;padding:32px}}h1{{font-size:28px;margin-bottom:6px}}h2{{font-size:20px}}.meta{{color:#566777}}.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:24px 0}}.metric,section{{background:white;border:1px solid #dfe5ea;border-radius:8px;padding:20px}}.metric span,.metric strong{{display:block}}.metric strong{{font-size:25px;margin-top:8px}}section{{margin:20px 0}}.table{{overflow:auto;max-height:550px}}table{{border-collapse:collapse;white-space:nowrap;width:100%;font-size:13px}}th{{position:sticky;top:0;background:#edf1f4}}td,th{{padding:8px 12px;text-align:right;border-bottom:1px solid #e8ecf0}}li{{margin:6px 0}}@media(max-width:760px){{main{{padding:12px}}.metrics{{grid-template-columns:repeat(2,1fr)}}}}</style></head>
<body><main><h1>C5V4 (SP全广告组)</h1><div class="meta">数据期：{escape(metadata['data_start'])} 至 {escape(metadata['data_end'])}　货币：{escape(metadata['currency'])}<br>来源：{escape(metadata['source'].split(chr(92))[-1])} / 广告位、已购买商品<br>源文件保存时间：{escape(metadata['source_saved_at'])}<br>报告生成时间：{escape(metadata['generated_at'])}</div>
<div class="metrics">{cards}</div><section><h2>计算口径与数据提示</h2><p>汇总比率按合计分子 ÷ 合计分母计算。零分母显示缺失值。周按 {escape(metadata['config']['week_anchor'])} 起每七天分组。文件是本次刷新的快照，更新源数据后需重新生成。</p><ul>{note_html}</ul><p>原表缓存核对：{escape(str(checks))}。旧表未刷新时出现差异是可能的，明细见同目录核对 CSV。</p></section>
{plot_html}<section><h2>周汇总</h2><div class="table">{table(result.weekly[weekly_cols])}</div></section><section><h2>每日汇总</h2><div class="table">{table(d[daily_cols])}</div></section></main></body></html>'''
    html = html.replace('<h1>C5V4 (SP全广告组)</h1>', '<h1>' + escape(metadata.get('title', 'C5V4 (SP全广告组)')) + '</h1>')
    path.write_text(html, encoding="utf-8")
