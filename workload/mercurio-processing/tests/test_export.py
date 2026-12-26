import csv

import pytest

from mercurio_processing.export import export_csv


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_export_csv_formats(processed, tmp_path):
    out = tmp_path / "csv"
    counts = export_csv(processed, out)
    assert counts["orders"][0] == 3 and counts["order_payments"][0] == 3
    assert {p.stem for p in out.glob("*.csv")} == {
        "orders", "order_items", "order_payments", "products", "product_category_translation",
    }

    orders = read(out / "orders.csv")
    assert orders[0]["order_purchase_timestamp"] == "2018-01-01 10:00:00"
    assert orders[1]["order_delivered_customer_date"] == ""  # missing -> blank, not "NaT"

    products = read(out / "products.csv")
    assert products[0]["product_weight_g"] == "300"  # integer, not "300.0"
    assert products[1]["product_weight_g"] == ""  # weight 0 was cleaned to missing
    assert products[1]["product_category_name"] == "unknown"

    items = read(out / "order_items.csv")
    assert items[0]["order_item_id"] == "1" and float(items[0]["price"]) == 100.0


def test_export_csv_needs_parquet(tmp_path):
    with pytest.raises(FileNotFoundError):
        export_csv(tmp_path, tmp_path / "out")
