from pathlib import Path
import nbformat as nb

root = Path(__file__).resolve().parent
target = root / '多型号SP广告分析.ipynb'
if target.exists():
    raise FileExistsError('Notebook 已存在；请直接编辑，避免覆盖个人修改')
book = nb.v4.new_notebook()
book.metadata.kernelspec = {'display_name': 'Python 3.12 (.venv - ribao)', 'language': 'python', 'name': 'ribao-py312'}
book.cells = [
nb.v4.new_markdown_cell('''# 多型号 SP 广告分析
更新 Excel 的「广告位」「已购买商品」后保存，在此点击 **全部运行**。
型号归属来自 `product_mapping.json`，以广告组合决定广告来源型号，以购买 ASIN 决定购买去向。
现有历史 ERP 仅归属 Air；其他型号 ERP 在 `inputs/型号ERP补充.csv` 按“产品型号＋日期”填写。
新型号没有原始记录时显示“当前无广告位数据”，不会用零代替。下方图表和表格可通过型号选择框切换。'''),
nb.v4.new_code_cell('''import sys
from pathlib import Path
root = Path.cwd()
if not (root / 'multi_product_analysis.py').exists():
    raise FileNotFoundError("请从项目根目录运行 Notebook")
assert sys.version_info[:2] == (3, 12), '请切换到项目 .venv / Python 3.12'
assert (PROJECT / "ad_analysis.py").is_file(), "请从项目根目录运行 Notebook"
if str(root) not in sys.path:
    sys.path.insert(0, str(root))
import importlib
import ad_analysis, ad_charts, multi_product_analysis as multi
for module in (ad_analysis, ad_charts, multi):
    importlib.reload(module)
from IPython.display import display, Markdown, FileLink
import plotly.io as pio
pio.renderers.default = 'plotly_mimetype'
result = multi.run(root / 'ad_config.json', root / 'product_mapping.json')'''),
nb.v4.new_markdown_cell('## 型号对比\n各型号可能覆盖不同日期，请先核对起止日期。比率按合计分子÷合计分母计算。'),
nb.v4.new_code_cell('''display(result.overview)
for fig in multi.comparison_figures(result):
    display(fig)
display(result.destinations)
display(FileLink(str(result.output_dir / 'index.html')))'''),
nb.v4.new_markdown_cell('''## 查看一个型号
运行后使用下拉框切换；切换不会重新读 Excel。更新 Excel 或映射后需再次全部运行。
SPU 表示该型号的已配置 ASIN。未映射购买 ASIN 保留在明细中，同型号订单可能因此低估。
型号内部变体的广告花费无法从现有广告位报告准确拆分。'''),
nb.v4.new_code_cell('''import ipywidgets as widgets
selector = widgets.Dropdown(options=sorted(set(result.mapping['portfolios'].values())), value='Air', description='产品型号：')
output = widgets.Output()
def show_model(change=None):
    with output:
        output.clear_output(wait=True)
        model = selector.value
        if model not in result.models:
            display(Markdown(f'**{model}：当前无广告位数据。** 导入该型号的两份原始报告后重新运行。'))
            return
        item = result.models[model]
        display(Markdown(f'### {model}'))
        for issue in item.issues:
            print('•', issue)
        daily_cols = ['日期', '花费', '广告总订单数', '广告总销售额', 'SPU订单', '已知跨型号订单', '未映射ASIN订单', 'AIR-ERP总订单', 'ERP状态']
        display(multi.public_frame(item.daily[daily_cols]))
        display(multi.public_frame(item.weekly))
        for fig in ad_charts.figures(item):
            display(fig)
        display(item.placements)
        display(item.campaigns)
        display(item.products)
        if not item.reconciliation.empty:
            display(item.reconciliation['核对结果'].value_counts().to_frame('数量'))
        display(FileLink(str(item.output_dir / 'report.html')))
selector.observe(show_model, names='value')
display(selector, output)
show_model()'''),
nb.v4.new_markdown_cell('''## 保存后自动导出
VS Code → 终端 → 运行任务 → **多型号广告分析：监听保存并刷新**。
任务运行期间监听原 Excel、映射和 ERP 的修改，输出到 `outputs/multi_product/时间戳/`。
Notebook 显示为运行时快照，仍需重新运行才能看到最新数据。

如确认某型号购买报告完整但没有购买记录，可在 `product_mapping.json` 的 `purchase_coverage_by_model` 填写该型号完整覆盖期，例如 `"Lite": ["2026-10-01", "2026-11-07"]`。未经确认保持空白，缺失数据不自动当作零。''')]
nb.write(book, target)
print(target)
