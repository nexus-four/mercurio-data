import pytest

from mercurio_processing import run

RAW = {
    "product_category_name_translation.csv":
        "product_category_name,product_category_name_english\nbeleza_saude,health_beauty\ncasa,home\n",
    "olist_products_dataset.csv":
        "product_id,product_category_name,product_name_lenght,product_description_lenght,product_photos_qty,"
        "product_weight_g,product_length_cm,product_height_cm,product_width_cm\n"
        "p1,beleza_saude,20,100,2,300,10,5,5\np2,,10,50,1,0,1,1,1\np3,pc_gamer,10,50,1,100,1,1,1\n",
    "olist_orders_dataset.csv":
        "order_id,customer_id,order_status,order_purchase_timestamp,order_approved_at,"
        "order_delivered_carrier_date,order_delivered_customer_date,order_estimated_delivery_date\n"
        "o1,c1,delivered,2018-01-01 10:00:00,2018-01-01 11:00:00,2018-01-02 10:00:00,2018-01-05 10:00:00,2018-01-10 00:00:00\n"
        "o2,c2,shipped,2018-01-02 10:00:00,2018-01-02 11:00:00,,,2018-01-12 00:00:00\n"
        "o3,c3,canceled,2018-01-03 10:00:00,,,,2018-01-13 00:00:00\n",
    "olist_order_items_dataset.csv":
        "order_id,order_item_id,product_id,seller_id,shipping_limit_date,price,freight_value\n"
        "o1,1,p1,s1,2018-01-03 00:00:00,100,10\no2,1,p2,s1,2018-01-04 00:00:00,50,5\n",
    "olist_order_payments_dataset.csv":
        "order_id,payment_sequential,payment_type,payment_installments,payment_value\n"
        "o1,1,credit_card,2,60\no1,2,voucher,1,50\no2,1,boleto,1,55\n",
}


@pytest.fixture
def processed(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for name, text in RAW.items():
        (raw / name).write_text(text, encoding="utf-8")
    out = tmp_path / "processed"
    run(raw, out)
    return out
