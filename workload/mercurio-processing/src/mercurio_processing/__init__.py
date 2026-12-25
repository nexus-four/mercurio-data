import argparse
from pathlib import Path

import pandas as pd

from .clean import (
    clean_category_translation,
    clean_order_items,
    clean_order_payments,
    clean_orders,
    clean_products,
    quality_report,
)

# table name -> (raw CSV file name, cleaning function)
TABLES = {
    "product_category_translation": ("product_category_name_translation.csv", clean_category_translation),
    "products": ("olist_products_dataset.csv", clean_products),
    "orders": ("olist_orders_dataset.csv", clean_orders),
    "order_items": ("olist_order_items_dataset.csv", clean_order_items),
    "order_payments": ("olist_order_payments_dataset.csv", clean_order_payments),
}


def run(raw: Path, out: Path) -> pd.DataFrame:
    out.mkdir(parents=True, exist_ok=True)
    cleaned: dict[str, pd.DataFrame] = {}
    for name, (fname, fn) in TABLES.items():
        df = pd.read_csv(raw / fname, dtype=str, encoding="utf-8-sig")
        cleaned[name] = fn(df)
        cleaned[name].to_parquet(out / f"{name}.parquet", index=False)
        print(f"{name:32s} {len(df):>8,} -> {len(cleaned[name]):>8,} rows")
    report = quality_report(cleaned)
    report.to_csv(out / "quality_report.csv", index=False)
    print("\n" + report.to_string(index=False))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Clean 5 Olist tables")
    ap.add_argument("--raw", type=Path, default=Path("data/raw"))
    ap.add_argument("--out", type=Path, default=Path("data/processed"))
    a = ap.parse_args()
    run(a.raw, a.out)
