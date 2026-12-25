"""Build the merged `sales` table and load the processed tables into sqlite or Postgres.

    uv run mercurio-load sqlite   --processed ..\\..\\..\\processed --db ..\\..\\..\\olist.db
    uv run mercurio-load postgres --processed ..\\..\\..\\processed          (uses DATABASE_URL)
"""

import argparse
import os
import sqlite3
from pathlib import Path

import pandas as pd

from .schema import INDEXES, LOAD_ORDER, SPEC, ddl

BASE_TABLES = [n for n in LOAD_ORDER if n != "sales"]


def read_processed(folder: Path) -> dict[str, pd.DataFrame]:
    t = {n: pd.read_parquet(folder / f"{n}.parquet") for n in BASE_TABLES}
    for extra in ("customers", "sellers"):  # optional: the friend's cleaned tables
        f = folder / f"{extra}.parquet"
        if f.exists():
            t[extra] = pd.read_parquet(f)
    return t


def build_sales(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per order item. Payments are totalled per order first, so prices are not repeated."""
    o, i, p, pr, tr = (t[k] for k in ("orders", "order_items", "order_payments", "products",
                                       "product_category_translation"))
    main_type = (
        p.sort_values("payment_value", ascending=False)
        .drop_duplicates("order_id")
        .set_index("order_id")["payment_type"]
        .rename("main_payment_type")
    )
    pay = p.groupby("order_id").agg(
        order_payment_total=("payment_value", "sum"),
        order_max_installments=("payment_installments", "max"),
    ).join(main_type).reset_index()

    s = i.merge(o, on="order_id", how="left")
    s = s.merge(pr[["product_id", "product_category_name", "product_weight_g"]], on="product_id", how="left")
    s = s.merge(tr, on="product_category_name", how="left")
    s = s.merge(pay, on="order_id", how="left")
    if "customers" in t:
        s = s.merge(t["customers"][["customer_id", "customer_city", "customer_state"]],
                    on="customer_id", how="left")
    if "sellers" in t:
        s = s.merge(t["sellers"][["seller_id", "seller_city", "seller_state"]],
                    on="seller_id", how="left")

    s["item_total"] = (s["price"] + s["freight_value"]).round(2)
    s["order_payment_total"] = s["order_payment_total"].round(2)
    s["purchase_month"] = s["order_purchase_timestamp"].dt.strftime("%Y-%m")
    delivered = s["order_delivered_customer_date"]
    s["delivery_days"] = ((delivered - s["order_purchase_timestamp"]).dt.total_seconds() / 86400).round(1)
    late = (delivered > s["order_estimated_delivery_date"]).astype("Int64")
    s["delivered_late"] = late.where(delivered.notna())

    cols = [c[0] for c in SPEC["sales"]["cols"] if c[0] in s.columns]
    return s[cols]


def all_tables(t: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    out = {n: t[n] for n in BASE_TABLES}
    out["sales"] = build_sales(t)
    return out


def _rows(df: pd.DataFrame) -> list[tuple]:
    """Plain Python values: ISO strings for dates, None for missing."""
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d %H:%M:%S")
    mask = out.notna()
    out = out.astype(object).where(mask, None)
    return [
        tuple(v.item() if hasattr(v, "item") else v for v in row)
        for row in out.itertuples(index=False, name=None)
    ]


def load_sqlite(tables: dict[str, pd.DataFrame], db_path: Path) -> dict[str, int]:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)  # always rebuild from scratch
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        for name in LOAD_ORDER:
            df = tables[name]
            con.execute(ddl(name, "sqlite", list(df.columns)))
            marks = ", ".join("?" * len(df.columns))
            con.executemany(f"INSERT INTO {name} ({', '.join(df.columns)}) VALUES ({marks})", _rows(df))
        for stmt in INDEXES:
            con.execute(stmt)
        con.commit()
        return {n: con.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in LOAD_ORDER}
    finally:
        con.close()


def load_postgres(tables: dict[str, pd.DataFrame], dsn: str) -> dict[str, int]:
    import psycopg

    with psycopg.connect(dsn) as con:  # one transaction: all or nothing
        with con.cursor() as cur:
            for name in reversed(LOAD_ORDER):
                cur.execute(f"DROP TABLE IF EXISTS {name} CASCADE")
            for name in LOAD_ORDER:
                df = tables[name]
                cur.execute(ddl(name, "postgres", list(df.columns)))
                with cur.copy(f"COPY {name} ({', '.join(df.columns)}) FROM STDIN") as cp:
                    for row in _rows(df):
                        cp.write_row(row)
            for stmt in INDEXES:
                cur.execute(stmt)
            counts = {}
            for n in LOAD_ORDER:
                cur.execute(f"SELECT COUNT(*) FROM {n}")
                counts[n] = cur.fetchone()[0]
        return counts


def main() -> None:
    ap = argparse.ArgumentParser(description="Load processed Olist tables into a database")
    sub = ap.add_subparsers(dest="target", required=True)
    for target in ("sqlite", "postgres"):
        sp = sub.add_parser(target)
        sp.add_argument("--processed", type=Path, default=Path("data/processed"))
    sub.choices["sqlite"].add_argument("--db", type=Path, default=Path("data/olist.db"))
    sub.choices["postgres"].add_argument(
        "--dsn", default=os.environ.get("DATABASE_URL"),
        help="postgresql://user:password@host:5432/dbname (or set DATABASE_URL)",
    )
    a = ap.parse_args()

    tables = all_tables(read_processed(a.processed))
    if a.target == "sqlite":
        counts = load_sqlite(tables, a.db)
    else:
        if not a.dsn:
            ap.error("give --dsn or set the DATABASE_URL environment variable")
        counts = load_postgres(tables, a.dsn)
    for name, n in counts.items():
        print(f"{name:32s} {n:>8,} rows")
