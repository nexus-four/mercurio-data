"""One table spec that generates the DDL for both sqlite and Postgres.

Each column is (name, postgres type, sqlite type).
Foreign keys to customers and sellers are left out on purpose: those tables are cleaned
separately. Add them later with the ALTER TABLE statements in the README.
"""

TS = ("timestamp", "TEXT")  # sqlite stores timestamps as ISO text

SPEC: dict[str, dict] = {
    "product_category_translation": {
        "cols": [
            ("product_category_name", "text", "TEXT"),
            ("product_category_name_english", "text", "TEXT"),
        ],
        "pk": ["product_category_name"],
        "fks": [],
    },
    "products": {
        "cols": [
            ("product_id", "text", "TEXT"),
            ("product_category_name", "text", "TEXT"),
            ("product_name_lenght", "integer", "INTEGER"),
            ("product_description_lenght", "integer", "INTEGER"),
            ("product_photos_qty", "integer", "INTEGER"),
            ("product_weight_g", "integer", "INTEGER"),
            ("product_length_cm", "integer", "INTEGER"),
            ("product_height_cm", "integer", "INTEGER"),
            ("product_width_cm", "integer", "INTEGER"),
        ],
        "pk": ["product_id"],
        "fks": [],
    },
    "orders": {
        "cols": [
            ("order_id", "text", "TEXT"),
            ("customer_id", "text", "TEXT"),
            ("order_status", "text", "TEXT"),
            ("order_purchase_timestamp", *TS),
            ("order_approved_at", *TS),
            ("order_delivered_carrier_date", *TS),
            ("order_delivered_customer_date", *TS),
            ("order_estimated_delivery_date", *TS),
        ],
        "pk": ["order_id"],
        "fks": [],
    },
    "order_items": {
        "cols": [
            ("order_id", "text", "TEXT"),
            ("order_item_id", "integer", "INTEGER"),
            ("product_id", "text", "TEXT"),
            ("seller_id", "text", "TEXT"),
            ("shipping_limit_date", *TS),
            ("price", "numeric(12,2)", "REAL"),
            ("freight_value", "numeric(12,2)", "REAL"),
        ],
        "pk": ["order_id", "order_item_id"],
        "fks": [("order_id", "orders", "order_id"), ("product_id", "products", "product_id")],
    },
    "order_payments": {
        "cols": [
            ("order_id", "text", "TEXT"),
            ("payment_sequential", "integer", "INTEGER"),
            ("payment_type", "text", "TEXT"),
            ("payment_installments", "integer", "INTEGER"),
            ("payment_value", "numeric(12,2)", "REAL"),
        ],
        "pk": ["order_id", "payment_sequential"],
        "fks": [("order_id", "orders", "order_id")],
    },
    # One row per order item. Order, product and payment info are copied onto each row.
    "sales": {
        "cols": [
            ("order_id", "text", "TEXT"),
            ("order_item_id", "integer", "INTEGER"),
            ("product_id", "text", "TEXT"),
            ("seller_id", "text", "TEXT"),
            ("price", "numeric(12,2)", "REAL"),
            ("freight_value", "numeric(12,2)", "REAL"),
            ("item_total", "numeric(12,2)", "REAL"),
            ("shipping_limit_date", *TS),
            ("customer_id", "text", "TEXT"),
            ("order_status", "text", "TEXT"),
            ("order_purchase_timestamp", *TS),
            ("purchase_month", "text", "TEXT"),
            ("order_approved_at", *TS),
            ("order_delivered_carrier_date", *TS),
            ("order_delivered_customer_date", *TS),
            ("order_estimated_delivery_date", *TS),
            ("delivery_days", "double precision", "REAL"),
            ("delivered_late", "smallint", "INTEGER"),
            ("product_category_name", "text", "TEXT"),
            ("product_category_name_english", "text", "TEXT"),
            ("product_weight_g", "integer", "INTEGER"),
            # repeated on every item row of the order: never SUM these across rows
            ("order_payment_total", "numeric(12,2)", "REAL"),
            ("order_max_installments", "integer", "INTEGER"),
            ("main_payment_type", "text", "TEXT"),
            # present only if customers.parquet / sellers.parquet exist
            ("customer_city", "text", "TEXT"),
            ("customer_state", "text", "TEXT"),
            ("seller_city", "text", "TEXT"),
            ("seller_state", "text", "TEXT"),
        ],
        "pk": ["order_id", "order_item_id"],
        "fks": [],
    },
}

LOAD_ORDER = list(SPEC)


def ddl(name: str, dialect: str, columns: list[str] | None = None) -> str:
    """CREATE TABLE statement. `columns` limits the columns (used for optional ones)."""
    spec = SPEC[name]
    idx = 1 if dialect == "postgres" else 2
    cols = [c for c in spec["cols"] if columns is None or c[0] in columns]
    lines = [f"    {c[0]} {c[idx]}" for c in cols]
    lines.append(f"    PRIMARY KEY ({', '.join(spec['pk'])})")
    for col, ref_table, ref_col in spec["fks"]:
        lines.append(f"    FOREIGN KEY ({col}) REFERENCES {ref_table} ({ref_col})")
    return f"CREATE TABLE {name} (\n" + ",\n".join(lines) + "\n)"


INDEXES = [
    "CREATE INDEX idx_items_product ON order_items (product_id)",
    "CREATE INDEX idx_items_seller ON order_items (seller_id)",
    "CREATE INDEX idx_orders_customer ON orders (customer_id)",
    "CREATE INDEX idx_sales_category ON sales (product_category_name_english)",
    "CREATE INDEX idx_sales_month ON sales (purchase_month)",
    "CREATE INDEX idx_sales_seller ON sales (seller_id)",
]
