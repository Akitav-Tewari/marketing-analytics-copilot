"""Build the Olist marketing funnel database (data/olist_funnel.duckdb).

Two public Olist datasets, both CC BY-NC-SA 4.0:
  * Marketing Funnel by Olist: 8,000 marketing qualified leads and the 842 that became sellers
  * Brazilian E-Commerce Public Dataset by Olist: about 100,000 orders, 2016 to 2018

The CSV files are read from data/raw/olist/. Any file that is missing is downloaded from a
public GitHub mirror and checked against the SHA-256 hash of the original Kaggle file, so the
database is the same wherever it is built. The Kaggle pages are in data/README.md.

Tables keep the original Olist names and columns. The only changes are dropping the
"olist_" prefix and "_dataset" suffix, setting column types, and leaving out the review
free text and the geolocation file, which the questions do not use.
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw" / "olist"
DB_PATH = ROOT / "olist_funnel.duckdb"
MIRROR = "https://raw.githubusercontent.com/dujiaying/olist/master/data/"

FILES = {
    "olist_marketing_qualified_leads_dataset.csv": "5537753b7549ce4068e52e2402c29f2773c5375fc0575520ae8f3f301f666573",
    "olist_closed_deals_dataset.csv": "1433f402d8fff00ca167579de641d9525f6e846368958c166f699ef1b0c31f3d",
    "olist_sellers_dataset.csv": "1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e",
    "olist_orders_dataset.csv": "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf",
    "olist_order_items_dataset.csv": "0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279",
    "olist_order_reviews_dataset.csv": "0dff69f6fed33a13648020198ea94d7ae12afbdd4904186c6cd904e27a3e1ccd",
    "olist_products_dataset.csv": "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc",
    "olist_customers_dataset.csv": "983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2",
    "product_category_name_translation.csv": "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278",
}

TABLES = {
    "marketing_qualified_leads": """
        SELECT mql_id, CAST(first_contact_date AS DATE) AS first_contact_date,
               landing_page_id, origin
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "closed_deals": """
        SELECT mql_id, seller_id, sdr_id, sr_id,
               CAST(won_date AS TIMESTAMP) AS won_date,
               business_segment, lead_type, lead_behaviour_profile,
               CAST(has_company AS BOOLEAN) AS has_company,
               CAST(has_gtin AS BOOLEAN) AS has_gtin,
               average_stock, business_type,
               CAST(declared_product_catalog_size AS DOUBLE) AS declared_product_catalog_size,
               CAST(declared_monthly_revenue AS DOUBLE) AS declared_monthly_revenue
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "sellers": """
        SELECT seller_id, seller_zip_code_prefix, seller_city, seller_state
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "orders": """
        SELECT order_id, customer_id, order_status,
               CAST(order_purchase_timestamp AS TIMESTAMP) AS order_purchase_timestamp,
               CAST(order_approved_at AS TIMESTAMP) AS order_approved_at,
               CAST(order_delivered_carrier_date AS TIMESTAMP) AS order_delivered_carrier_date,
               CAST(order_delivered_customer_date AS TIMESTAMP) AS order_delivered_customer_date,
               CAST(order_estimated_delivery_date AS TIMESTAMP) AS order_estimated_delivery_date
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "order_items": """
        SELECT order_id, CAST(order_item_id AS INTEGER) AS order_item_id, product_id, seller_id,
               CAST(shipping_limit_date AS TIMESTAMP) AS shipping_limit_date,
               CAST(price AS DECIMAL(10, 2)) AS price,
               CAST(freight_value AS DECIMAL(10, 2)) AS freight_value
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "order_reviews": """
        SELECT review_id, order_id, CAST(review_score AS INTEGER) AS review_score,
               CAST(review_creation_date AS TIMESTAMP) AS review_creation_date,
               CAST(review_answer_timestamp AS TIMESTAMP) AS review_answer_timestamp
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "products": """
        SELECT product_id, product_category_name,
               CAST(product_photos_qty AS INTEGER) AS product_photos_qty,
               CAST(product_weight_g AS INTEGER) AS product_weight_g
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "customers": """
        SELECT customer_id, customer_unique_id, customer_zip_code_prefix,
               customer_city, customer_state
        FROM read_csv('{f}', header = true, all_varchar = true)""",
    "product_category_name_translation": """
        SELECT product_category_name, product_category_name_english
        FROM read_csv('{f}', header = true, all_varchar = true)""",
}

SOURCE_FILE = {
    "marketing_qualified_leads": "olist_marketing_qualified_leads_dataset.csv",
    "closed_deals": "olist_closed_deals_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "product_category_name_translation": "product_category_name_translation.csv",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_files() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        path = RAW / name
        if not path.exists():
            print(f"downloading {name}")
            urllib.request.urlretrieve(MIRROR + name, path)
        actual = sha256(path)
        if actual != expected:
            sys.exit(f"{name}: hash does not match the original Olist file. Delete it and run again, "
                     "or download it from Kaggle (see data/README.md).")


def build() -> None:
    ensure_files()
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = duckdb.connect(str(DB_PATH))
    for table, sql in TABLES.items():
        f = (RAW / SOURCE_FILE[table]).as_posix()
        con.execute(f"CREATE TABLE {table} AS {sql.format(f=f)}")
        n = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        print(f"{table:<36}{n:>9,} rows")
    con.close()
    print(f"wrote {DB_PATH.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    build()
