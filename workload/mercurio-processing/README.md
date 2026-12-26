# mercurio-processing

Cleans 5 Olist tables (orders, order_items, order_payments, products, product_category_translation),
builds one merged `sales` table, and loads everything into sqlite or Postgres.

```bash
uv sync

# 1. clean: CSV files in -> Parquet files out
uv run mercurio-processing --raw "..\..\..\Olist Ecommerce" --out "..\..\..\processed"

# 1b. (optional) export the cleaned tables to CSV for Google Sheets
uv run mercurio-export --processed "..\..\..\processed" --out "..\..\..\export_csv"

# 2a. load into sqlite (a single file, ships inside Docker)
uv run mercurio-load sqlite --processed "..\..\..\processed" --db "..\..\..\olist.db"

# 2b. load into Postgres (the database must already exist)
$env:DATABASE_URL = "postgresql://USER:PASSWORD@localhost:5432/DBNAME"
uv run mercurio-load postgres --processed "..\..\..\processed"

uv run pytest          # Postgres test runs only if DATABASE_URL is set
uv run ruff check .
```

Both loaders drop and rebuild their tables, so they are safe to re-run.

## The `sales` table

One row per order item. It adds, to each item: order status and dates, product category (Portuguese and English),
`item_total` (price + freight), `delivery_days`, `delivered_late` (1/0, blank if not delivered),
`purchase_month` (YYYY-MM), and payment info for the order.

If `customers.parquet` and/or `sellers.parquet` are in the processed folder (the other half of the project),
`customer_city`, `customer_state`, `seller_city` and `seller_state` are added automatically.

**Revenue warning:** `order_payment_total`, `order_max_installments` and `main_payment_type` repeat on every
item row of an order. Never SUM `order_payment_total` across rows. For sales amounts, SUM `item_total`.

## Foreign keys to the other tables

`orders.customer_id` and `order_items.seller_id` have no foreign key yet, because customers and sellers are loaded
separately. Once they exist in Postgres:

```sql
ALTER TABLE orders ADD FOREIGN KEY (customer_id) REFERENCES customers (customer_id);
ALTER TABLE order_items ADD FOREIGN KEY (seller_id) REFERENCES sellers (seller_id);
```
