import os
import sqlite3

import pytest

from mercurio_processing.load import (
    all_tables,
    build_sales,
    load_postgres,
    load_sqlite,
    read_processed,
)


def test_sales_one_row_per_item_and_payments_not_duplicated(processed):
    s = build_sales(read_processed(processed))
    assert len(s) == 2
    o1 = s[s["order_id"] == "o1"].iloc[0]
    assert o1["item_total"] == 110.0
    assert o1["order_payment_total"] == 110.0  # two payments added up, not 2 rows
    assert o1["main_payment_type"] == "credit_card"
    assert o1["order_max_installments"] == 2
    assert o1["delivery_days"] == 4.0
    assert o1["delivered_late"] == 0
    assert o1["product_category_name_english"] == "health_beauty"


def test_sales_undelivered_has_no_delivery_info(processed):
    s = build_sales(read_processed(processed))
    o2 = s[s["order_id"] == "o2"].iloc[0]
    assert o2["delivery_days"] != o2["delivery_days"]  # NaN
    assert o2["delivered_late"] is None or str(o2["delivered_late"]) == "<NA>"
    assert o2["product_category_name_english"] == "unknown"


def test_load_sqlite(processed, tmp_path):
    db = tmp_path / "olist.db"
    counts = load_sqlite(all_tables(read_processed(processed)), db)
    assert counts["orders"] == 3 and counts["order_payments"] == 3 and counts["sales"] == 2
    con = sqlite3.connect(db)
    total = con.execute("SELECT SUM(item_total) FROM sales").fetchone()[0]
    assert total == 165.0
    row = con.execute(
        "SELECT order_purchase_timestamp, delivered_late FROM sales WHERE order_id='o1'"
    ).fetchone()
    assert row == ("2018-01-01 10:00:00", 0)
    assert con.execute("SELECT COUNT(*) FROM orders WHERE order_delivered_customer_date IS NULL").fetchone()[0] == 2
    con.close()
    # running twice must not fail or duplicate
    assert load_sqlite(all_tables(read_processed(processed)), db)["sales"] == 2


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="set DATABASE_URL to test Postgres")
def test_load_postgres(processed):
    import psycopg

    dsn = os.environ["DATABASE_URL"]
    t = all_tables(read_processed(processed))
    assert load_postgres(t, dsn)["sales"] == 2
    assert load_postgres(t, dsn)["sales"] == 2  # re-run is safe
    with psycopg.connect(dsn) as con:
        total = con.execute("SELECT SUM(item_total) FROM sales").fetchone()[0]
        assert float(total) == 165.0
        late = con.execute("SELECT delivered_late FROM sales WHERE order_id='o1'").fetchone()[0]
        assert late == 0


def test_sales_uses_friends_tables_when_present(processed):
    import pandas as pd

    pd.DataFrame({"customer_id": ["c1", "c2"], "customer_city": ["sao paulo", "rio"],
                  "customer_state": ["SP", "RJ"]}).to_parquet(processed / "customers.parquet")
    pd.DataFrame({"seller_id": ["s1"], "seller_city": ["curitiba"],
                  "seller_state": ["PR"]}).to_parquet(processed / "sellers.parquet")
    s = build_sales(read_processed(processed))
    assert {"customer_city", "seller_state"} <= set(s.columns)
    assert s.loc[s["order_id"] == "o1", "customer_state"].iloc[0] == "SP"
