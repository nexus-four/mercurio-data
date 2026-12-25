"""Cleaning functions for the 5 Olist tables.

Column names are kept exactly as in the CSV (including the "lenght" typo) so the
output matches docs/olist_erd.drawio and the Postgres schema.
Each clean_* function takes a raw DataFrame read with dtype=str and returns a new one.
"""

import pandas as pd

ORDER_STATUSES = {
    "created", "approved", "invoiced", "processing",
    "shipped", "delivered", "unavailable", "canceled",
}
ORDER_TS_COLS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]
UNKNOWN_CATEGORY = "unknown"
# Categories used in products.csv but missing from the translation file
EXTRA_TRANSLATIONS = {
    "pc_gamer": "pc_gamer",
    "portateis_cozinha_e_preparadores_de_alimentos": "portable_kitchen_food_preparers",
    UNKNOWN_CATEGORY: UNKNOWN_CATEGORY,
}


def _strip(df: pd.DataFrame, cols: list[str], lower: bool = False) -> pd.DataFrame:
    for c in cols:
        s = df[c].astype("string").str.strip()
        df[c] = s.str.lower() if lower else s
        df[c] = df[c].replace("", pd.NA)
    return df


def _num(df: pd.DataFrame, cols: list[str], dtype: str) -> pd.DataFrame:
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        if dtype.startswith("Int"):
            df[c] = df[c].astype(dtype)
    return df


def clean_category_translation(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().lstrip("\ufeff") for c in df.columns]  # hidden BOM
    df = _strip(df, ["product_category_name", "product_category_name_english"], lower=True)
    df = df.dropna(subset=["product_category_name"])
    extra = pd.DataFrame(
        {
            "product_category_name": list(EXTRA_TRANSLATIONS),
            "product_category_name_english": list(EXTRA_TRANSLATIONS.values()),
        }
    ).astype("string")
    df = pd.concat([df, extra], ignore_index=True)
    return df.drop_duplicates("product_category_name", keep="first").reset_index(drop=True)


def clean_products(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = _strip(df, ["product_id"])
    df = _strip(df, ["product_category_name"], lower=True)
    df = df.dropna(subset=["product_id"]).drop_duplicates("product_id", keep="first")
    df["product_category_name"] = df["product_category_name"].fillna(UNKNOWN_CATEGORY)
    num_cols = [
        "product_name_lenght", "product_description_lenght", "product_photos_qty",
        "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm",
    ]
    df = _num(df, num_cols, "Int64")
    # a weight or size of 0 is not physically possible: treat as missing
    for c in ["product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]:
        df.loc[df[c] <= 0, c] = pd.NA
    return df.reset_index(drop=True)


def clean_orders(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = _strip(df, ["order_id", "customer_id"])
    df = _strip(df, ["order_status"], lower=True)
    df = df.dropna(subset=["order_id", "customer_id"]).drop_duplicates("order_id", keep="first")
    for c in ORDER_TS_COLS:
        df[c] = pd.to_datetime(df[c], errors="coerce")  # nulls for undelivered are valid
    return df.reset_index(drop=True)


def clean_order_items(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = _strip(df, ["order_id", "product_id", "seller_id"])
    df = _num(df, ["order_item_id"], "Int64")
    df = _num(df, ["price", "freight_value"], "float64")
    df["shipping_limit_date"] = pd.to_datetime(df["shipping_limit_date"], errors="coerce")
    df = df.dropna(subset=["order_id", "order_item_id", "product_id", "seller_id"])
    df = df.drop_duplicates(["order_id", "order_item_id"], keep="first")
    return df.reset_index(drop=True)


def clean_order_payments(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = _strip(df, ["order_id"])
    df = _strip(df, ["payment_type"], lower=True)
    df = _num(df, ["payment_sequential", "payment_installments"], "Int64")
    df = _num(df, ["payment_value"], "float64")
    df = df.dropna(subset=["order_id", "payment_sequential"])
    # "not_defined" rows carry no money (value 0): drop them
    df = df[df["payment_type"] != "not_defined"]
    df = df.drop_duplicates(["order_id", "payment_sequential"], keep="first")
    return df.reset_index(drop=True)


def quality_report(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Checks that report problems without changing data. Expects the 5 cleaned tables."""
    o, i, p = t["orders"], t["order_items"], t["order_payments"]
    pr, tr = t["products"], t["product_category_translation"]
    checks: dict[str, int] = {
        "orders: unknown order_status": int((~o["order_status"].isin(ORDER_STATUSES)).sum()),
        "orders: delivered before purchase": int(
            (o["order_delivered_customer_date"] < o["order_purchase_timestamp"]).sum()
        ),
        "orders: delivered status but no delivery date": int(
            ((o["order_status"] == "delivered") & o["order_delivered_customer_date"].isna()).sum()
        ),
        "order_items: negative price/freight": int(((i["price"] < 0) | (i["freight_value"] < 0)).sum()),
        "order_items: order_id not in orders": int((~i["order_id"].isin(o["order_id"])).sum()),
        "order_items: product_id not in products": int((~i["product_id"].isin(pr["product_id"])).sum()),
        "order_payments: order_id not in orders": int((~p["order_id"].isin(o["order_id"])).sum()),
        "order_payments: payment_value is 0": int((p["payment_value"] == 0).sum()),
        "order_payments: installments is 0": int((p["payment_installments"] == 0).sum()),
        "products: category not in translation": int(
            (~pr["product_category_name"].isin(tr["product_category_name"])).sum()
        ),
        "products: missing weight": int(pr["product_weight_g"].isna().sum()),
        "orders: no items": int((~o["order_id"].isin(i["order_id"])).sum()),
        "orders: no payment": int((~o["order_id"].isin(p["order_id"])).sum()),
    }
    # payments should roughly equal items + freight per order (tolerance 1.00)
    paid = p.groupby("order_id")["payment_value"].sum()
    billed = (i["price"] + i["freight_value"]).groupby(i["order_id"]).sum()
    both = pd.concat([paid, billed], axis=1, keys=["paid", "billed"]).dropna()
    checks["orders: payment differs from items+freight by >1"] = int(
        ((both["paid"] - both["billed"]).abs() > 1).sum()
    )
    return pd.DataFrame({"check": checks.keys(), "rows": checks.values()})
