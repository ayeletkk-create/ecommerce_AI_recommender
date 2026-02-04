-- ============================================================================
-- 01_raw_tables.sql
-- Creates raw tables matching CSV structure 1:1 with minimal constraints
-- ============================================================================

-- ----------------------------------------------------------------------------
-- raw.customers
-- Source: olist_customers_dataset.csv (99,441 rows)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.customers (
    customer_id              TEXT PRIMARY KEY,
    customer_unique_id       TEXT NOT NULL,
    customer_zip_code_prefix TEXT,
    customer_city            TEXT,
    customer_state           TEXT
);

CREATE INDEX IF NOT EXISTS idx_customers_unique_id
    ON raw.customers(customer_unique_id);
CREATE INDEX IF NOT EXISTS idx_customers_zip_prefix
    ON raw.customers(customer_zip_code_prefix);

-- ----------------------------------------------------------------------------
-- raw.orders
-- Source: olist_orders_dataset.csv (99,441 rows)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.orders (
    order_id                       TEXT PRIMARY KEY,
    customer_id                    TEXT NOT NULL,
    order_status                   TEXT,
    order_purchase_timestamp       TEXT,  -- Will parse to timestamptz in staging
    order_approved_at              TEXT,
    order_delivered_carrier_date   TEXT,
    order_delivered_customer_date  TEXT,
    order_estimated_delivery_date  TEXT
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id
    ON raw.orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status
    ON raw.orders(order_status);

-- ----------------------------------------------------------------------------
-- raw.order_items
-- Source: olist_order_items_dataset.csv (112,650 rows)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.order_items (
    order_id            TEXT NOT NULL,
    order_item_id       INTEGER NOT NULL,
    product_id          TEXT NOT NULL,
    seller_id           TEXT NOT NULL,
    shipping_limit_date TEXT,
    price               NUMERIC(10,2),
    freight_value       NUMERIC(10,2),
    PRIMARY KEY (order_id, order_item_id)
);

CREATE INDEX IF NOT EXISTS idx_order_items_order_id
    ON raw.order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id
    ON raw.order_items(product_id);
CREATE INDEX IF NOT EXISTS idx_order_items_seller_id
    ON raw.order_items(seller_id);

-- ----------------------------------------------------------------------------
-- raw.order_payments
-- Source: olist_order_payments_dataset.csv (103,886 rows)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.order_payments (
    order_id             TEXT NOT NULL,
    payment_sequential   INTEGER NOT NULL,
    payment_type         TEXT,
    payment_installments INTEGER,
    payment_value        NUMERIC(10,2),
    PRIMARY KEY (order_id, payment_sequential)
);

CREATE INDEX IF NOT EXISTS idx_order_payments_order_id
    ON raw.order_payments(order_id);

-- ----------------------------------------------------------------------------
-- raw.order_reviews
-- Source: olist_order_reviews_dataset.csv (104,719 rows)
-- Note: review_id is not guaranteed unique (some orders have multiple reviews)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.order_reviews (
    review_id                TEXT,
    order_id                 TEXT NOT NULL,
    review_score             INTEGER,
    review_comment_title     TEXT,
    review_comment_message   TEXT,
    review_creation_date     TEXT,
    review_answer_timestamp  TEXT
);

CREATE INDEX IF NOT EXISTS idx_order_reviews_order_id
    ON raw.order_reviews(order_id);
CREATE INDEX IF NOT EXISTS idx_order_reviews_review_id
    ON raw.order_reviews(review_id);

-- ----------------------------------------------------------------------------
-- raw.products
-- Source: olist_products_dataset.csv (32,951 rows)
-- Note: Column names have typo "lenght" - kept as-is for 1:1 mapping
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.products (
    product_id                 TEXT PRIMARY KEY,
    product_category_name      TEXT,
    product_name_lenght        INTEGER,  -- Typo in original CSV
    product_description_lenght INTEGER,  -- Typo in original CSV
    product_photos_qty         INTEGER,
    product_weight_g           INTEGER,
    product_length_cm          NUMERIC(10,2),
    product_height_cm          NUMERIC(10,2),
    product_width_cm           NUMERIC(10,2)
);

-- ----------------------------------------------------------------------------
-- raw.sellers
-- Source: olist_sellers_dataset.csv (3,095 rows)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.sellers (
    seller_id              TEXT PRIMARY KEY,
    seller_zip_code_prefix TEXT,
    seller_city            TEXT,
    seller_state           TEXT
);

CREATE INDEX IF NOT EXISTS idx_sellers_zip_prefix
    ON raw.sellers(seller_zip_code_prefix);

-- ----------------------------------------------------------------------------
-- raw.geolocation
-- Source: olist_geolocation_dataset.csv (1,000,163 rows)
-- Note: No primary key - multiple lat/lng entries per zip_code_prefix
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.geolocation (
    geolocation_zip_code_prefix TEXT NOT NULL,
    geolocation_lat             NUMERIC(18,15),
    geolocation_lng             NUMERIC(18,15),
    geolocation_city            TEXT,
    geolocation_state           TEXT
);

CREATE INDEX IF NOT EXISTS idx_geolocation_zip_prefix
    ON raw.geolocation(geolocation_zip_code_prefix);

-- ----------------------------------------------------------------------------
-- raw.category_translation
-- Source: product_category_name_translation.csv (71 rows)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.category_translation (
    product_category_name         TEXT PRIMARY KEY,
    product_category_name_english TEXT
);

-- ============================================================================
-- END OF 01_raw_tables.sql
-- ============================================================================
