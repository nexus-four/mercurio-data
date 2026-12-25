import pandas as pd

from mercurio_processing.clean import (
    clean_category_translation,
    clean_order_items,
    clean_order_payments,
    clean_orders,
    clean_products,
)


def df(**cols):
    return pd.DataFrame({k: v for k, v in cols.items()}, dtype=str)


def test_translation_bom_dedupe_and_extras():
    raw = pd.DataFrame(
        {"\ufeffproduct_category_name": [" Beleza ", "beleza", "casa"],
         "product_category_name_english": ["health_beauty", "dup", "home"]}
    )
    out = clean_category_translation(raw)
    assert list(out.columns) == ["product_category_name", "product_category_name_english"]
    assert out["product_category_name"].is_unique
    assert {"pc_gamer", "unknown", "beleza"} <= set(out["product_category_name"])


def test_products_null_category_zero_weight_and_dupes():
    raw = df(
        product_id=["a", "a", "b"],
        product_category_name=[None, "x", " Casa "],
        product_name_lenght=["10", "10", "5"],
        product_description_lenght=["1", "1", "1"],
        product_photos_qty=["1", "1", "1"],
        product_weight_g=["0", "5", "100"],
        product_length_cm=["1", "1", "1"],
        product_height_cm=["1", "1", "1"],
        product_width_cm=["1", "1", "1"],
    )
    out = clean_products(raw)
    assert len(out) == 2
    assert out.loc[0, "product_category_name"] == "unknown"
    assert pd.isna(out.loc[0, "product_weight_g"])
    assert out.loc[1, "product_category_name"] == "casa"


def test_orders_parse_dates_dedupe_status():
    raw = df(
        order_id=["o1", "o1", "o2"], customer_id=["c1", "c1", "c2"],
        order_status=[" Delivered", "delivered", "shipped"],
        order_purchase_timestamp=["2018-01-01 10:00:00"] * 3,
        order_approved_at=["2018-01-01 11:00:00", None, None],
        order_delivered_carrier_date=[None] * 3,
        order_delivered_customer_date=["bad", None, None],
        order_estimated_delivery_date=["2018-02-01 00:00:00"] * 3,
    )
    out = clean_orders(raw)
    assert len(out) == 2 and out.loc[0, "order_status"] == "delivered"
    assert pd.api.types.is_datetime64_any_dtype(out["order_purchase_timestamp"])
    assert pd.isna(out.loc[0, "order_delivered_customer_date"])  # bad value -> NaT


def test_order_items_pk_unique_and_numeric():
    raw = df(
        order_id=["o1", "o1", "o2"], order_item_id=["1", "1", "1"],
        product_id=["p", "p", "p"], seller_id=["s", "s", None],
        shipping_limit_date=["2018-01-05 00:00:00"] * 3,
        price=["10.5", "10.5", "3"], freight_value=["1", "1", "1"],
    )
    out = clean_order_items(raw)
    assert len(out) == 1 and out.loc[0, "price"] == 10.5


def test_payments_drop_not_defined_and_dupes():
    raw = df(
        order_id=["o1", "o1", "o2", "o3"], payment_sequential=["1", "1", "1", "1"],
        payment_type=["Credit_Card", "credit_card", "not_defined", "boleto"],
        payment_installments=["2", "2", "0", "1"], payment_value=["20", "20", "0", "5"],
    )
    out = clean_order_payments(raw)
    assert list(out["order_id"]) == ["o1", "o3"]
    assert out.loc[0, "payment_type"] == "credit_card"
