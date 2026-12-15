"""Read two Amazon reports; calculate repeatable SP daily/weekly metrics.

The input workbook is always opened read-only. No pivot refresh or Excel process
is required. All rates are recomputed from their numerators and denominators.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import time
from zoneinfo import ZoneInfo

import numpy as np
import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parent
P_METRICS = {
    "展示量": "展示量", "点击量": "点击量", "花费": "花费",
    "7天总订单数(#)": "广告总订单数", "7天总销售额": "广告总销售额",
}
B_METRICS = {"7天内其他SKU订单数(#)": "SKU跳转订单数", "7天内其他SKU销售额": "SKU跳转销售额"}
BASE = list(P_METRICS.values())
RATIOS = {
    "点击率": ("点击量", "展示量"), "广告总体转化率": ("广告总订单数", "点击量"),
    "CPC": ("花费", "点击量"), "CPA": ("花费", "广告总订单数"),
    "ACOS": ("花费", "广告总销售额"), "ROAS": ("广告总销售额", "花费"),
    "SKU订单跳转率": ("SKU跳转订单数", "广告总订单数"),
    "SKU留存转化率": ("SKU留存订单", "点击量"),
    "SPU留存率": ("SPU订单", "广告总订单数"),
    "SPU留存转化率": ("SPU订单", "点击量"),
    "广告SPU-CPA": ("花费", "SPU订单"),
    "ERP口径CPA": ("花费", "AIR-ERP总订单"),
}


@dataclass
class Analysis:
    daily: pd.DataFrame
    weekly: pd.DataFrame
    placements: pd.DataFrame
    campaigns: pd.DataFrame
    products: pd.DataFrame
    reconciliation: pd.DataFrame
    issues: list[str]
    metadata: dict
    output_dir: Path | None = None


def ratio(a, b):
    return a.div(b.where(b.ne(0)))


def add_rates(frame):
    frame = frame.copy()
    for name, (numerator, denominator) in RATIOS.items():
        if numerator in frame and denominator in frame:
            frame[name] = ratio(frame[numerator], frame[denominator])
    return frame


def load_config(path=None):
    path = Path(path or ROOT / "ad_config.json").resolve()
    config = json.loads(path.read_text(encoding="utf-8"))
    source = Path(config["source"])
    config["source"] = str(source if source.is_absolute() else path.parent / source)
    config["config_path"] = str(path)
    for key in ["spu_asins", "main_product_asins"]:
        config[key] = [str(x).strip().upper() for x in config.get(key, [])]
        if len(config[key]) != len(set(config[key])):
            raise ValueError(f"配置 {key} 存在重复 ASIN")
    if not config["spu_asins"]:
        raise ValueError("必须配置同 SPU 的 ASIN 清单")
    if not set(config["main_product_asins"]).issubset(config["spu_asins"]):
        raise ValueError("主推 ASIN 必须属于所配置 SPU")
    return config


def normalize(df, metrics, name):
    df = df.dropna(how="all").copy()
    df.columns = [str(c).strip() for c in df.columns]
    required = ["日期", "广告活动名称", "广告组合名称", "货币", "国家/地区", *metrics]
    required += ["放置"] if name == "广告位" else ["广告ASIN", "已购买的ASIN"]
    missing = set(required) - set(df.columns)
    if missing:
        raise ValueError(f"{name} 缺少列：{sorted(missing)}")
    if df.empty:
        raise ValueError(f"{name} 没有数据；无法判断是零转化还是尚未导入")
    dates = pd.to_datetime(df["日期"], errors="coerce")
    if dates.isna().any():
        raise ValueError(f"{name} 存在空日期或无效日期，Excel 行号：{list(df.index[dates.isna()] + 2)[:10]}")
    df["日期"] = dates.dt.normalize()
    for col in required:
        if col not in metrics and col != "日期":
            if df[col].isna().any():
                raise ValueError(f"{name} 的 {col} 存在空值")
            df[col] = df[col].astype(str).str.strip()
            if df[col].eq("").any():
                raise ValueError(f"{name} 的 {col} 存在空值")
    for col in metrics:
        values = pd.to_numeric(df[col], errors="coerce")
        if values.isna().any() or not np.isfinite(values).all() or values.lt(0).any():
            raise ValueError(f"{name} 的 {col} 含缺失、非数字、无穷或负数，请检查原始导出")
        if ("订单" in col or col in ["展示量", "点击量"]) and values.mod(1).ne(0).any():
            raise ValueError(f"{name} 的 {col} 含非整数计数")
        df[col] = values
    for col in ["广告ASIN", "已购买的ASIN"]:
        if col in df:
            df[col] = df[col].str.upper()
    # Full source rows, not just date/campaign, distinguish legitimate line items.
    if df.duplicated().any():
        raise ValueError(f"{name} 有 {int(df.duplicated().sum())} 条完全重复记录，可能重复粘贴。请确认后移除重复记录再运行")
    return df.rename(columns=metrics)


def validate_scope(p, b, config):
    for name, df in [("广告位", p), ("已购买商品", b)]:
        if df.empty:
            continue
        for col, key in [("货币", "currency"), ("国家/地区", "country")]:
            if set(df[col]) != {config[key]}:
                raise ValueError(f"{name} 的 {col} 与配置不一致：{sorted(df[col].unique())}，不能混合汇总")
        unknown = set(df["广告组合名称"]) - set(config["portfolio_names"])
        if unknown:
            raise ValueError(f"{name} 含配置以外的广告组合：{sorted(unknown)}。请确认统计范围后修改配置")
    keys = ["日期", "广告组合名称", "广告活动名称", "国家/地区", "货币"]
    pk = pd.MultiIndex.from_frame(p[keys].drop_duplicates())
    missing = ~pd.MultiIndex.from_frame(b[keys]).isin(pk)
    if missing.any():
        raise ValueError(f"已购买商品中有 {int(missing.sum())} 条记录在广告位中找不到同日期/组合/活动。两份报表范围不一致")
    unknown_advertised = set(b["广告ASIN"]) - set(config["spu_asins"])
    if unknown_advertised:
        raise ValueError(f"已购买商品包含 SPU 清单外的广告 ASIN：{sorted(unknown_advertised)}，请先确认商品分组")


def manual_inputs(summary, config):
    rows = []
    for row in summary.iter_rows(min_row=5, max_col=8, values_only=True):
        if isinstance(row[0], datetime):
            rows.append({"日期": pd.Timestamp(row[0]).normalize(), "备注": row[6], "AIR-ERP总订单": row[7]})
    result = pd.DataFrame(rows, columns=["日期", "备注", "AIR-ERP总订单"])
    if result["日期"].duplicated().any():
        raise ValueError("原汇总表存在重复日期，无法唯一读取 ERP 手工输入")
    override = Path(config.get("erp_override_csv", "inputs/ERP补充.csv"))
    if not override.is_absolute():
        override = Path(config["config_path"]).parent / override
    if override.exists():
        extra = pd.read_csv(override, encoding="utf-8-sig")
        required = ["日期", "AIR-ERP总订单", "备注"]
        if not set(required).issubset(extra.columns):
            raise ValueError(f"{override.name} 必须包含 {required}")
        if not extra.empty:
            extra["日期"] = pd.to_datetime(extra["日期"], errors="raise").dt.normalize()
            if extra["日期"].isna().any() or extra["日期"].duplicated().any():
                raise ValueError("ERP补充.csv 的日期缺失或重复")
            # A supplied row deliberately overrides ERP and note, including a blank.
            result = pd.concat([result[~result["日期"].isin(extra["日期"])], extra[required]], ignore_index=True)
    values = pd.to_numeric(result["AIR-ERP总订单"], errors="coerce")
    invalid = result["AIR-ERP总订单"].notna() & values.isna()
    if invalid.any() or values.dropna().lt(0).any() or values.dropna().mod(1).ne(0).any():
        raise ValueError("ERP订单必须为非负整数或空白")
    result["AIR-ERP总订单"] = values
    return result


def aggregate(p, b, manual, config, names=None):
    names = names or {}
    issues = []
    validate_scope(p, b, config)
    daily = p.groupby("日期")[BASE].sum().sort_index()
    index = pd.date_range(daily.index.min(), daily.index.max(), freq="D", name="日期")
    missing_days = index.difference(daily.index)
    daily = daily.reindex(index)
    daily["广告位有记录"] = ~daily.index.isin(missing_days)
    if len(missing_days):
        issues.append("广告位缺少日期（未按零填补）：" + ", ".join(x.strftime("%Y-%m-%d") for x in missing_days))
    start = pd.Timestamp(config.get("purchase_coverage_start") or b["日期"].min())
    end = pd.Timestamp(config.get("purchase_coverage_end") or b["日期"].max())
    if start > end or start > b["日期"].min() or end < b["日期"].max():
        raise ValueError("已购买商品覆盖期配置无效或排除了报表内已有日期")
    covered = daily.index.to_series().between(start, end) & daily["广告位有记录"]
    daily["购买报表覆盖"] = covered
    grouped = b.groupby("日期")[list(B_METRICS.values())].sum()
    daily = daily.join(grouped)
    for col in B_METRICS.values():
        daily[col] = daily[col].fillna(0).where(covered)
    # Purchased report contains OTHER SKU conversions; do not count total orders twice.
    daily["SKU留存订单"] = daily["广告总订单数"] - daily["SKU跳转订单数"]
    daily["SKU留存销售额"] = daily["广告总销售额"] - daily["SKU跳转销售额"]
    retained = b[b["已购买的ASIN"].isin(config["spu_asins"])].groupby("日期")["SKU跳转订单数"].sum()
    daily["SPU内跨SKU订单"] = retained.reindex(index).fillna(0).where(covered)
    daily["SPU订单"] = daily["SKU留存订单"] + daily["SPU内跨SKU订单"]
    daily["跨SPU订单"] = daily["SKU跳转订单数"] - daily["SPU内跨SKU订单"]
    for col in ["SKU留存订单", "SKU留存销售额", "SPU订单"]:
        if daily[col].lt(-0.01).any():
            issues.append(f"{col} 出现负数，可能存在报表范围或归因差异；保留原计算值，请核对原始报表")
    daily = daily.join(manual.set_index("日期"))
    daily["ERP状态"] = np.where(daily["AIR-ERP总订单"].isna(), "未提供ERP", "已提供")
    daily["非SP订单估算(ERP减SPU)"] = daily["AIR-ERP总订单"] - daily["SPU订单"]
    daily["非SP订单占比估算"] = ratio(daily["非SP订单估算(ERP减SPU)"], daily["AIR-ERP总订单"])
    daily = add_rates(daily)
    pivot = b.pivot_table(index="日期", columns="已购买的ASIN", values="SKU跳转订单数", aggfunc="sum", fill_value=0)
    for asin in sorted(set(names) | set(pivot.columns) | set(config["spu_asins"])):
        values = pivot[asin] if asin in pivot else pd.Series(dtype=float)
        daily[f"ASIN订单:{asin}"] = values.reindex(index).fillna(0).where(covered)
    if config["main_product_asins"]:
        # Retained purchases attributable to the advertised SKU can be recovered
        # only at total level; an arbitrary subset of SPU ASINs is not identifiable.
        issues.append("主推ASIN已填写，但广告位报表无SKU粒度，无法准确分配同SKU留存订单；主推转化率暂不计算")
    elif not config.get("model_name"):
        issues.append("主推订单口径待确认：原表日公式扣 AP 列，周公式扣 AQ 列，暂不沿用")
    anchor = pd.Timestamp(config["week_anchor"])
    week = anchor + pd.to_timedelta(((daily.index - anchor).days // 7) * 7, unit="D")
    additive = BASE + list(B_METRICS.values()) + ["SKU留存订单", "SKU留存销售额", "SPU内跨SKU订单", "SPU订单", "跨SPU订单", "AIR-ERP总订单", "非SP订单估算(ERP减SPU)"]
    additive += [c for c in daily if c.startswith("ASIN订单:")]
    weekly = daily[additive].groupby(week).agg(lambda x: x.sum(min_count=len(x)))
    weekly.index.name = "周期开始"
    weekly["周期结束"] = weekly.index + pd.Timedelta(days=6)
    weekly["已覆盖日历天数"] = daily.groupby(week).size()
    weekly["广告位有效天数"] = daily["广告位有记录"].groupby(week).sum()
    weekly["购买报表覆盖天数"] = daily["购买报表覆盖"].groupby(week).sum()
    weekly["ERP有效天数"] = daily["AIR-ERP总订单"].groupby(week).count()
    weekly["周期状态"] = np.where(weekly["广告位有效天数"].eq(7), "完整7天", "不足7天/有缺失")
    weekly["日均花费"] = ratio(weekly["花费"], weekly["已覆盖日历天数"])
    weekly["非SP订单日均估算"] = ratio(weekly["非SP订单估算(ERP减SPU)"], weekly["已覆盖日历天数"])
    weekly["非SP订单占比估算"] = ratio(weekly["非SP订单估算(ERP减SPU)"], weekly["AIR-ERP总订单"])
    weekly = add_rates(weekly)
    placements = add_rates(p.groupby("放置")[BASE].sum()).reset_index()
    campaigns = add_rates(p.groupby(["广告组合名称", "广告活动名称"])[BASE].sum()).reset_index()
    products = b.groupby("已购买的ASIN")[list(B_METRICS.values())].sum().reset_index()
    products["商品名称"] = products["已购买的ASIN"].map(names).astype("string").fillna("未命名ASIN")
    products["归属"] = np.where(products["已购买的ASIN"].isin(config["spu_asins"]), "同SPU跨SKU", "其他SPU")
    products = products.sort_values("SKU跳转订单数", ascending=False)
    missing_erp = int(daily["AIR-ERP总订单"].isna().sum())
    if missing_erp:
        issues.append(f"{missing_erp} 天缺少 ERP 订单，仅相关指标留空，广告指标照常计算")
    if not covered.all():
        issues.append("两份报表覆盖期不同，购买报表覆盖期外的留存/跳转指标留空")
    if pd.isna(start) or pd.isna(end):
        issues.append("该型号没有购买记录且未确认完整导出日期；留存/跳转指标留空。确认报告完整后可配置该型号购买报表覆盖期")
    else:
        issues.append(f"购买报表覆盖期：{start:%Y-%m-%d} 至 {end:%Y-%m-%d}；默认取记录最早/最晚日期，区间内无记录按0。可在配置中指定确认过的完整导出日期")
    issues.append("ERP减SPU仅为非SP订单估算，可能包含SB/SD等广告订单，不能直接视为纯自然订单；两类报表日期与归因口径也可能不同")
    return daily.reset_index(), weekly.reset_index(), placements, campaigns, products, issues


def reconcile(daily, summary):
    mapping = {"展示量": 1, "点击量": 2, "广告总订单数": 3, "花费": 4,
               "广告总体转化率": 5, "广告总销售额": 16, "点击率": 17, "CPC": 18,
               "SKU跳转订单数": 23, "SKU跳转销售额": 24, "SKU留存订单": 25,
               "SKU留存销售额": 26, "SKU订单跳转率": 27, "SKU留存转化率": 28,
               "SPU订单": 29, "SPU留存率": 30, "SPU留存转化率": 32}
    actual = daily.set_index("日期")
    rows = []
    for values in summary.iter_rows(min_row=5, max_col=34, values_only=True):
        if not isinstance(values[0], datetime) or pd.Timestamp(values[0]) not in actual.index:
            continue
        date = pd.Timestamp(values[0])
        for metric, col in mapping.items():
            original = values[col]
            current = actual.loc[date, metric]
            try:
                original = float(original)
            except (TypeError, ValueError):
                original = np.nan
            tolerance = 0.011 if any(x in metric for x in ["花费", "销售额", "CPC"]) else 1e-8
            status = "无法比较" if pd.isna(original) or pd.isna(current) else ("一致" if abs(current - original) <= tolerance else "不一致")
            rows.append({"日期": date, "指标": metric, "原表缓存值": original, "Python计算": current, "差异": current - original, "核对结果": status})
    return pd.DataFrame(rows, columns=["日期", "指标", "原表缓存值", "Python计算", "差异", "核对结果"])


def analyze(config_path=None):
    config = load_config(config_path)
    path = Path(config["source"])
    payload = path.read_bytes()  # Consistent, read-only snapshot of all three tabs.
    snapshot = BytesIO(payload)
    sheets = pd.read_excel(snapshot, sheet_name=[config["placement_sheet"], config["purchase_sheet"]])
    p = normalize(sheets[config["placement_sheet"]], P_METRICS, "广告位")
    b = normalize(sheets[config["purchase_sheet"]], B_METRICS, "已购买商品")
    workbook = openpyxl.load_workbook(BytesIO(payload), read_only=True, data_only=True)
    try:
        summary = workbook[config["summary_sheet"]]
        headers = list(summary.iter_rows(min_row=3, max_row=4, values_only=True))
        names = {str(asin): str(label) for label, asin in zip(*headers) if isinstance(asin, str) and asin.startswith("B0")}
        manual = manual_inputs(summary, config)
        daily, weekly, placements, campaigns, products, issues = aggregate(p, b, manual, config, names)
        checks = reconcile(daily, summary)
    finally:
        workbook.close()
    if not checks.empty and checks["核对结果"].eq("不一致").any():
        issues.append("与原汇总表缓存存在差异。更新原始数据后缓存可能过时，请看核对明细；新结果以原始数据重算为准")
    metadata = {
        "source": str(path), "source_sha256": sha256(payload).hexdigest(),
        "source_saved_at": datetime.fromtimestamp(path.stat().st_mtime, ZoneInfo("Asia/Shanghai")).isoformat(),
        "generated_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "placement_rows": len(p), "purchase_rows": len(b),
        "data_start": str(daily["日期"].min().date()), "data_end": str(daily["日期"].max().date()),
        "currency": config["currency"], "config": config,
        "reconciliation": checks["核对结果"].value_counts().to_dict(),
    }
    return Analysis(daily, weekly, placements, campaigns, products, checks, issues, metadata)


def export(result):
    from ad_charts import write_report
    root = ROOT / "outputs" / "ad_analysis"
    stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d_%H%M%S_%f")
    folder = root / stamp
    folder.mkdir(parents=True, exist_ok=False)
    for name, df in [("C5V4_SP每日汇总", result.daily), ("SP每周汇总", result.weekly),
                     ("广告位对比", result.placements), ("广告活动对比", result.campaigns),
                     ("购买ASIN去向", result.products), ("与原汇总表核对", result.reconciliation)]:
        # UTF-8 BOM allows direct opening in Chinese Excel. Rates remain fractions.
        df.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    (folder / "运行记录.json").write_text(json.dumps({**result.metadata, "issues": result.issues}, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(result, folder / "广告分析报告.html")
    temporary = root / "latest.tmp.json"
    temporary.write_text(json.dumps({"folder": str(folder), "report": str(folder / "广告分析报告.html")}, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(root / "latest.json")
    result.output_dir = folder
    return folder


def run(config_path=None):
    result = analyze(config_path)
    export(result)
    print(f"完成：{len(result.daily)}天，{result.metadata['placement_rows']}条广告位，{result.metadata['purchase_rows']}条购买记录")
    print(f"输出：{result.output_dir}")
    print(f"原表核对：{result.metadata['reconciliation']}")
    return result


def fingerprint(config_path):
    config = load_config(config_path)
    files = [Path(config_path), Path(config["source"])]
    erp = Path(config.get("erp_override_csv", "inputs/ERP补充.csv"))
    files.append(erp if erp.is_absolute() else Path(config_path).parent / erp)
    return tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else (str(f), None, None) for f in files)


def watch(config_path, interval=3):
    print("监听已启动。保存两个原始子表后自动导出新结果；Notebook 的显示需重新运行。Ctrl+C 停止。", flush=True)
    previous = None
    candidate = None
    while True:
        try:
            current = fingerprint(config_path)
            if current != previous and current == candidate:
                run(config_path)
                previous = current
            candidate = current
        except Exception as error:
            print(f"本轮未更新，保留上次结果：{error}。下轮重试。", flush=True)
        time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SP广告汇总与可视化")
    parser.add_argument("--config", type=Path, default=ROOT / "ad_config.json")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    try:
        watch(args.config.resolve()) if args.watch else run(args.config)
    except KeyboardInterrupt:
        print("监听已停止")
    except Exception as error:
        parser.exit(1, f"刷新失败：{error}\n")
