#!/usr/bin/env python3
"""
01_load_raw.py
Loads Olist CSV files into raw.* tables using PostgreSQL COPY for performance.

Environment Variables:
    DATABASE_URL: PostgreSQL connection string (required)
                  Example: postgresql://user:pass@host:5432/dbname
    DATA_DIR:     Directory containing CSV files (default: ./olist files/)

Usage:
    python scripts/01_load_raw.py

The script automatically loads from .env file if present.
"""

import os
import sys
import logging
from pathlib import Path

# Load .env file if present
try:
    from dotenv import load_dotenv
    env_path = Path(__file__).parent.parent / '.env'
    load_dotenv(env_path)
except ImportError:
    pass  # python-dotenv not installed, use environment variables directly

import psycopg2
from psycopg2 import sql

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# CSV to table mapping
# Format: (csv_filename, schema.table_name, column_list)
CSV_TABLE_MAPPING = [
    (
        "olist_customers_dataset.csv",
        "raw.customers",
        ["customer_id", "customer_unique_id", "customer_zip_code_prefix",
         "customer_city", "customer_state"]
    ),
    (
        "olist_orders_dataset.csv",
        "raw.orders",
        ["order_id", "customer_id", "order_status", "order_purchase_timestamp",
         "order_approved_at", "order_delivered_carrier_date",
         "order_delivered_customer_date", "order_estimated_delivery_date"]
    ),
    (
        "olist_order_items_dataset.csv",
        "raw.order_items",
        ["order_id", "order_item_id", "product_id", "seller_id",
         "shipping_limit_date", "price", "freight_value"]
    ),
    (
        "olist_order_payments_dataset.csv",
        "raw.order_payments",
        ["order_id", "payment_sequential", "payment_type",
         "payment_installments", "payment_value"]
    ),
    (
        "olist_order_reviews_dataset.csv",
        "raw.order_reviews",
        ["review_id", "order_id", "review_score", "review_comment_title",
         "review_comment_message", "review_creation_date", "review_answer_timestamp"]
    ),
    (
        "olist_products_dataset.csv",
        "raw.products",
        ["product_id", "product_category_name", "product_name_lenght",
         "product_description_lenght", "product_photos_qty", "product_weight_g",
         "product_length_cm", "product_height_cm", "product_width_cm"]
    ),
    (
        "olist_sellers_dataset.csv",
        "raw.sellers",
        ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"]
    ),
    (
        "olist_geolocation_dataset.csv",
        "raw.geolocation",
        ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng",
         "geolocation_city", "geolocation_state"]
    ),
    (
        "product_category_name_translation.csv",
        "raw.category_translation",
        ["product_category_name", "product_category_name_english"]
    ),
]


def get_connection(database_url: str):
    """Create a database connection from URL."""
    try:
        conn = psycopg2.connect(database_url)
        conn.autocommit = False
        # Set statement timeout to 10 minutes for large COPY operations
        cur = conn.cursor()
        cur.execute("SET statement_timeout = '600000'")  # 10 minutes
        cur.close()
        conn.commit()
        return conn
    except psycopg2.Error as e:
        logger.error(f"Failed to connect to database: {e}")
        sys.exit(1)


def truncate_table(cursor, table_name: str):
    """Truncate a table (idempotent reload)."""
    schema, table = table_name.split(".")
    cursor.execute(
        sql.SQL("TRUNCATE TABLE {}.{} CASCADE").format(
            sql.Identifier(schema),
            sql.Identifier(table)
        )
    )
    logger.info(f"Truncated {table_name}")


def load_csv_to_table(cursor, csv_path: Path, table_name: str, columns: list) -> int:
    """
    Load a CSV file into a table using COPY.
    Returns the number of rows loaded.
    """
    schema, table = table_name.split(".")

    # Build COPY command
    columns_sql = sql.SQL(", ").join([sql.Identifier(c) for c in columns])
    copy_sql = sql.SQL(
        "COPY {}.{}({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE, NULL '')"
    ).format(
        sql.Identifier(schema),
        sql.Identifier(table),
        columns_sql
    )

    # Execute COPY
    with open(csv_path, 'r', encoding='utf-8') as f:
        cursor.copy_expert(copy_sql.as_string(cursor), f)

    # Get row count
    cursor.execute(
        sql.SQL("SELECT COUNT(*) FROM {}.{}").format(
            sql.Identifier(schema),
            sql.Identifier(table)
        )
    )
    row_count = cursor.fetchone()[0]

    return row_count


def start_etl_run(cursor) -> int:
    """Start a new ETL run and return the run_id."""
    cursor.execute("SELECT meta.start_etl_run('raw_load')")
    return cursor.fetchone()[0]


def complete_etl_run(cursor, run_id: int, status: str, rows_loaded: int, error_msg: str = None):
    """Complete an ETL run with status."""
    cursor.execute(
        "SELECT meta.complete_etl_run(%s, %s, %s, %s)",
        (run_id, status, rows_loaded, error_msg)
    )


def main():
    # Get configuration from environment
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        logger.error("DATABASE_URL environment variable is required")
        sys.exit(1)

    # Default data directory relative to script location
    script_dir = Path(__file__).parent.parent
    default_data_dir = script_dir / "olist files"
    data_dir = Path(os.environ.get("DATA_DIR", default_data_dir))

    if not data_dir.exists():
        logger.error(f"Data directory not found: {data_dir}")
        sys.exit(1)

    logger.info(f"Data directory: {data_dir}")
    logger.info("Starting raw data load...")

    # Connect to database
    conn = get_connection(database_url)
    cursor = conn.cursor()

    run_id = None
    total_rows = 0
    loaded_tables = []

    try:
        # Start ETL run tracking
        run_id = start_etl_run(cursor)
        conn.commit()
        logger.info(f"Started ETL run {run_id}")

        # Load each CSV file
        for csv_filename, table_name, columns in CSV_TABLE_MAPPING:
            csv_path = data_dir / csv_filename

            if not csv_path.exists():
                logger.warning(f"CSV file not found, skipping: {csv_path}")
                continue

            logger.info(f"Loading {csv_filename} -> {table_name}")

            # Truncate table for idempotent reload
            truncate_table(cursor, table_name)

            # Load data
            row_count = load_csv_to_table(cursor, csv_path, table_name, columns)
            total_rows += row_count
            loaded_tables.append((table_name, row_count))

            logger.info(f"  Loaded {row_count:,} rows into {table_name}")

        # Commit all changes
        conn.commit()

        # Complete ETL run
        complete_etl_run(cursor, run_id, 'success', total_rows)
        conn.commit()

        # Print summary
        logger.info("=" * 60)
        logger.info("LOAD SUMMARY")
        logger.info("=" * 60)
        for table_name, row_count in loaded_tables:
            logger.info(f"  {table_name}: {row_count:,} rows")
        logger.info("-" * 60)
        logger.info(f"  TOTAL: {total_rows:,} rows")
        logger.info(f"  ETL Run ID: {run_id}")
        logger.info("=" * 60)

    except Exception as e:
        logger.error(f"Error during load: {e}")
        conn.rollback()

        if run_id:
            try:
                cursor = conn.cursor()
                complete_etl_run(cursor, run_id, 'failed', total_rows, str(e))
                conn.commit()
            except Exception:
                pass

        raise

    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
