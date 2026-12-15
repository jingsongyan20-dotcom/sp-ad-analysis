"""Create the project notebook once; never overwrite a user's edited notebook."""
from pathlib import Path
import nbformat as nbf

root = Path(__file__).resolve().parent
path = root / "SP广告分析.ipynb"
if path.exists():
    raise FileExistsError(f"Notebook 已存在，不覆盖：{path}")
notebook = nbf.v4.new_notebook()
notebook.metadata = {
    "kernelspec": {"display_name": "Python 3.12 (.venv - ribao)", "language": "python", "name": "ribao-py312"},
    "language_info": {"name": "python", "version": "3.12.16"},
}
notebook.cells = [
    nbf.v4.new_markdown_cell("""# C5V4 (SP全广告组)

更新桌面工作簿的 **广告位** 和 **已购买商品** 两个子表并保存，再点击 **Run All / 全部运行**。
结果在本 Notebook 中显示，同时导出 CSV 和离线 HTML 图表。原 Excel 不会被改写。

右上角内核请选择 **Python 3.12 (.venv - ribao)** 或项目 `.venv`，不要选全局 Python 3.15。
如需自动导出：VS Code 菜单“终端 → 运行任务 → 广告分析：监听原表保存并自动刷新”。监听会刷新导出文件；已显示的 Notebook 单元格仍需重新运行。
"""),
    nbf.v4.new_code_cell("""import sys
from pathlib import Path
assert sys.version_info[:2] == (3, 12), f"请选择项目 Python 3.12 内核，当前为 {sys.version}"
PROJECT = Path.cwd()
assert (PROJECT / "ad_analysis.py").is_file(), "请从项目根目录运行 Notebook"
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))
import importlib
import ad_analysis
import ad_charts
importlib.reload(ad_analysis)
importlib.reload(ad_charts)
from IPython.display import display, Markdown, FileLink
result = ad_analysis.run(PROJECT / "ad_config.json")
display(Markdown(f"**数据期：{result.metadata['data_start']} 至 {result.metadata['data_end']}，货币 USD**"))
print("解释器：", sys.executable)
for issue in result.issues:
    print("提示：", issue)
"""),
    nbf.v4.new_markdown_cell("## 每日汇总\n比率由汇总后的分子和分母相除。NaN 表示分母为零或相关数据尚未提供，并非 0%。"),
    nbf.v4.new_code_cell("""daily = result.daily
columns = ["日期", "展示量", "点击量", "花费", "广告总订单数", "广告总销售额",
           "点击率", "广告总体转化率", "CPC", "ACOS", "SKU跳转订单数", "SKU留存订单",
           "SPU订单", "SPU留存率", "SPU留存转化率", "AIR-ERP总订单", "ERP状态"]
display(daily[columns])
"""),
    nbf.v4.new_markdown_cell("## 每周汇总\n沿用原表以 2026-10-01 为锚点的七天周期。最后一个周期不足七天会标注，周比率按合计计算。"),
    nbf.v4.new_code_cell("""display(result.weekly[["周期开始", "周期结束", "周期状态", "广告位有效天数", "花费", "广告总订单数",
                       "SPU订单", "广告总体转化率", "SPU留存转化率", "CPC", "日均花费", "ERP有效天数"]])"""),
    nbf.v4.new_markdown_cell("## 可视化\n支持缩放、悬停读取数值、点击图例隐藏/显示系列。可从图表工具栏下载 PNG。"),
    nbf.v4.new_code_cell("""for figure in ad_charts.figures(result):
    figure.show(renderer="plotly_mimetype")"""),
    nbf.v4.new_markdown_cell("## 广告位与广告活动\n广告位报表只有活动维度，没有广告组和 SKU 维度；本视图的活动对比不等于广告组对比。"),
    nbf.v4.new_code_cell("""display(result.placements)
display(result.campaigns.sort_values("花费", ascending=False))
display(result.products)"""),
    nbf.v4.new_markdown_cell("## 原表核对与导出\n核对对象是原 Excel 已保存的汇总缓存。你更新原始数据但不刷新旧透视表后，出现差异是正常的；请以原始数据重算结果为准。"),
    nbf.v4.new_code_cell("""display(result.reconciliation.groupby("核对结果").size().rename("核对项数").to_frame())
display(result.reconciliation[result.reconciliation["核对结果"] != "一致"])
print("本次导出目录：", result.output_dir)
display(FileLink(str(result.output_dir / "广告分析报告.html")))
print("完整指标见 C5V4_SP每日汇总.csv；比率导出为小数，例如 0.125 = 12.5%。")"""),
    nbf.v4.new_markdown_cell("""## ERP 与商品口径

- 已有 ERP 和备注从原汇总表按日期读取。新日期没有 ERP 时，仅 ERP 相关指标为空。
- 补充新日期的 ERP：编辑项目的 `inputs/ERP补充.csv`，列为“日期、AIR-ERP总订单、备注”。同日期的补充行优先于原表，留空也会覆盖。
- 同 SPU 的七个 ASIN 来自原表 AI:AO 列，可在 `ad_config.json` 的 `spu_asins` 中维护。新购买 ASIN 自动进入去向明细；新广告 ASIN 必须先确认归属。
- “ERP−SPU”称为**非SP订单估算**，可能包含其他广告类型的订单，不能直接当作纯自然订单。
- 原表“日自然订单”实际采用周日均公式，本程序分别列出逐日差额和周日均。原表“主推”日/周扣除的 ASIN 不一致，未自动照搬。
- 两个子表应来自相同日期、站点、货币和活动范围。已有文件为 USD / 美国 / Air 搜索权重与Air 销量权重。
- 广告指标采用源报表的 7 天归因口径。原文件中的留存公式是汇总相减，程序复现此口径，并非订单 ID 级去重。
"""),
]
nbf.write(notebook, path)
print(path)
