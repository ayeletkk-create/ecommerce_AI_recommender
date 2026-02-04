-- ============================================================================
-- 02_staging_clean.sql
-- Creates staging views with cleaning, validation, and standardization
-- ============================================================================

-- ----------------------------------------------------------------------------
-- stg.orders_clean
-- Parses timestamps to timestamptz, normalizes status, adds revenue flag
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.orders_clean AS
SELECT
    order_id,
    customer_id,
    LOWER(TRIM(order_status)) AS order_status,

    -- Parse timestamps (assuming Brazil timezone: America/Sao_Paulo)
    CASE
        WHEN order_purchase_timestamp IS NOT NULL AND order_purchase_timestamp != ''
        THEN (order_purchase_timestamp || ' America/Sao_Paulo')::timestamptz
    END AS order_purchase_ts,

    CASE
        WHEN order_approved_at IS NOT NULL AND order_approved_at != ''
        THEN (order_approved_at || ' America/Sao_Paulo')::timestamptz
    END AS order_approved_ts,

    CASE
        WHEN order_delivered_carrier_date IS NOT NULL AND order_delivered_carrier_date != ''
        THEN (order_delivered_carrier_date || ' America/Sao_Paulo')::timestamptz
    END AS order_delivered_carrier_ts,

    CASE
        WHEN order_delivered_customer_date IS NOT NULL AND order_delivered_customer_date != ''
        THEN (order_delivered_customer_date || ' America/Sao_Paulo')::timestamptz
    END AS order_delivered_customer_ts,

    CASE
        WHEN order_estimated_delivery_date IS NOT NULL AND order_estimated_delivery_date != ''
        THEN (order_estimated_delivery_date || ' America/Sao_Paulo')::timestamptz
    END AS order_estimated_delivery_ts,

    -- Flag for valid revenue orders (delivered = actual revenue)
    CASE
        WHEN LOWER(TRIM(order_status)) = 'delivered' THEN TRUE
        ELSE FALSE
    END AS is_valid_revenue_order

FROM raw.orders
WHERE order_id IS NOT NULL;

-- ----------------------------------------------------------------------------
-- stg.products_enriched
-- Joins with category translation to get English names
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.products_enriched AS
SELECT
    p.product_id,
    p.product_category_name,
    COALESCE(ct.product_category_name_english, 'unknown') AS product_category_name_english,

    -- Keep original dimension columns (with typos preserved for traceability)
    p.product_name_lenght AS product_name_length,
    p.product_description_lenght AS product_description_length,
    p.product_photos_qty,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm,

    -- Computed: volume in cm³
    CASE
        WHEN p.product_length_cm > 0 AND p.product_height_cm > 0 AND p.product_width_cm > 0
        THEN p.product_length_cm * p.product_height_cm * p.product_width_cm
    END AS product_volume_cm3

FROM raw.products p
LEFT JOIN raw.category_translation ct
    ON p.product_category_name = ct.product_category_name;

-- ----------------------------------------------------------------------------
-- stg.geo_zip_prefix
-- Deduplicates geolocation by zip_code_prefix (avg lat/lng, mode city/state)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.geo_zip_prefix AS
WITH geo_agg AS (
    SELECT
        geolocation_zip_code_prefix AS zip_code_prefix,
        AVG(geolocation_lat) AS lat,
        AVG(geolocation_lng) AS lng,
        -- Mode for city (most common)
        MODE() WITHIN GROUP (ORDER BY geolocation_city) AS city,
        -- Mode for state (most common)
        MODE() WITHIN GROUP (ORDER BY geolocation_state) AS state,
        COUNT(*) AS geo_points_count
    FROM raw.geolocation
    WHERE geolocation_zip_code_prefix IS NOT NULL
    GROUP BY geolocation_zip_code_prefix
)
SELECT
    zip_code_prefix,
    ROUND(lat::numeric, 6) AS latitude,
    ROUND(lng::numeric, 6) AS longitude,
    city,
    state,
    geo_points_count
FROM geo_agg;

-- ----------------------------------------------------------------------------
-- stg.payments_by_order
-- Aggregates payments per order
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.payments_by_order AS
SELECT
    order_id,
    SUM(payment_value) AS payment_total,
    COUNT(*) AS payment_count,
    MAX(payment_installments) AS max_installments,
    -- Aggregate payment types (e.g., 'credit_card, voucher')
    STRING_AGG(DISTINCT payment_type, ', ' ORDER BY payment_type) AS payment_types
FROM raw.order_payments
WHERE order_id IS NOT NULL
GROUP BY order_id;

-- ----------------------------------------------------------------------------
-- stg.order_items_clean
-- Ensures valid (order_id, order_item_id), filters invalid prices
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.order_items_clean AS
SELECT
    oi.order_id,
    oi.order_item_id,
    oi.product_id,
    oi.seller_id,

    -- Parse shipping limit date
    CASE
        WHEN oi.shipping_limit_date IS NOT NULL AND oi.shipping_limit_date != ''
        THEN (oi.shipping_limit_date || ' America/Sao_Paulo')::timestamptz
    END AS shipping_limit_ts,

    -- Ensure non-negative values (default to 0 if negative/null)
    GREATEST(COALESCE(oi.price, 0), 0) AS price,
    GREATEST(COALESCE(oi.freight_value, 0), 0) AS freight_value,

    -- Convenience: include product category
    pe.product_category_name,
    pe.product_category_name_english

FROM raw.order_items oi
LEFT JOIN stg.products_enriched pe
    ON oi.product_id = pe.product_id
WHERE oi.order_id IS NOT NULL
  AND oi.order_item_id IS NOT NULL;

-- ----------------------------------------------------------------------------
-- stg.customers_clean
-- Clean customer data with geo enrichment
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.customers_clean AS
SELECT
    c.customer_id,
    c.customer_unique_id,
    c.customer_zip_code_prefix,
    INITCAP(c.customer_city) AS customer_city,
    UPPER(c.customer_state) AS customer_state,
    -- Join geo data
    g.latitude AS customer_lat,
    g.longitude AS customer_lng
FROM raw.customers c
LEFT JOIN stg.geo_zip_prefix g
    ON c.customer_zip_code_prefix = g.zip_code_prefix;

-- ----------------------------------------------------------------------------
-- stg.sellers_clean
-- Clean seller data with geo enrichment
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.sellers_clean AS
SELECT
    s.seller_id,
    s.seller_zip_code_prefix,
    INITCAP(s.seller_city) AS seller_city,
    UPPER(s.seller_state) AS seller_state,
    -- Join geo data
    g.latitude AS seller_lat,
    g.longitude AS seller_lng
FROM raw.sellers s
LEFT JOIN stg.geo_zip_prefix g
    ON s.seller_zip_code_prefix = g.zip_code_prefix;

-- ----------------------------------------------------------------------------
-- stg.reviews_clean
-- Clean reviews with parsed timestamps
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg.reviews_clean AS
SELECT
    review_id,
    order_id,
    review_score,
    NULLIF(TRIM(review_comment_title), '') AS review_comment_title,
    NULLIF(TRIM(review_comment_message), '') AS review_comment_message,

    CASE
        WHEN review_creation_date IS NOT NULL AND review_creation_date != ''
        THEN (review_creation_date || ' America/Sao_Paulo')::timestamptz
    END AS review_creation_ts,

    CASE
        WHEN review_answer_timestamp IS NOT NULL AND review_answer_timestamp != ''
        THEN (review_answer_timestamp || ' America/Sao_Paulo')::timestamptz
    END AS review_answer_ts,

    -- Validate score is in range
    CASE
        WHEN review_score BETWEEN 1 AND 5 THEN TRUE
        ELSE FALSE
    END AS is_valid_score

FROM raw.order_reviews
WHERE order_id IS NOT NULL;

-- ============================================================================
-- END OF 02_staging_clean.sql
-- ============================================================================
