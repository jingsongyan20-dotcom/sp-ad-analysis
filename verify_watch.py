"""Exercise the real watcher and export pipeline in a separate test directory."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import pandas as pd
import ad_analysis

root = Path(__file__).resolve().parent
test_root = Path(tempfile.mkdtemp(prefix="watch-check-", dir=root / ".uv-cache"))
config = ad_analysis.load_config()
erp = test_root / "erp.csv"
erp.write_text("日期,AIR-ERP总订单,备注\n", encoding="utf-8-sig")
config["erp_override_csv"] = str(erp)
config_path = test_root / "config.json"
config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
count = 0

def next_tick(_):
    global count
    count += 1
    if count == 2:
        erp.write_text("日期,AIR-ERP总订单,备注\n2026-10-01,1000,测试刷新\n", encoding="utf-8-sig")
    if count >= 4:
        raise KeyboardInterrupt

with patch.object(ad_analysis, "ROOT", test_root), patch.object(ad_analysis.time, "sleep", next_tick):
    try:
        ad_analysis.watch(config_path)
    except KeyboardInterrupt:
        pass
folders = sorted(p for p in (test_root / "outputs" / "ad_analysis").iterdir() if p.is_dir())
assert len(folders) == 2, folders
first, second = [pd.read_csv(p / "C5V4_SP每日汇总.csv") for p in folders]
assert first.iloc[0]["AIR-ERP总订单"] == 150
assert second.iloc[0]["AIR-ERP总订单"] == 1000
assert first["花费"].equals(second["花费"])
assert len(second) == 38
print("Watcher verified: initial export + file-save-triggered recalculation; ERP updated, ad metrics unchanged. Production output untouched.")
