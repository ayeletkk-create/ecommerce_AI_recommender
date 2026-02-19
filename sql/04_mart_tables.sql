-- ============================================================================
-- 04_mart_tables.sql
-- Creates analytics/ML-ready fact and aggregate tables in mart schema
-- Uses DROP + CREATE pattern for idempotent rebuilds
-- ============================================================================

-- Start mart build run
DO $$
DECLARE
    v_run_id INTEGER;
BEGIN
    SELECT meta.start_etl_run('mart_build') INTO v_run_id;
    RAISE NOTICE 'Starting mart build run %', v_run_id;
END $$;

-- ============================================================================
-- mart.order_fact
-- One row per delivered order with aggregated metrics
-- ============================================================================
DROP TABLE IF EXISTS mart.order_fact CASCADE;

CREATE TABLE mart.order_fact AS
WITH order_items_agg AS (
    SELECT
        order_id,
        COUNT(*) AS items_count,
        SUM(price) AS items_total,
        SUM(freight_value) AS freight_total
    FROM stg.order_items_clean
    GROUP BY order_id
)
SELECT
    o.order_id,
    o.customer_id,
    c.customer_unique_id,

    -- Timestamps
    o.order_purchase_ts AS purchase_ts,
    o.order_approved_ts AS approved_ts,
    o.order_delivered_carrier_ts AS shipped_ts,
    o.order_delivered_customer_ts AS delivered_ts,
    o.order_estimated_delivery_ts AS estimated_delivery_ts,

    -- Delivery metrics
    EXTRACT(EPOCH FROM (o.order_delivered_customer_ts - o.order_purchase_ts)) / 86400.0 AS delivery_days,
    EXTRACT(EPOCH FROM (o.order_estimated_delivery_ts - o.order_delivered_customer_ts)) / 86400.0 AS delivery_diff_days,

    -- Order totals from items
    COALESCE(oia.items_count, 0) AS items_count,
    COALESCE(oia.items_total, 0) AS items_total,
    COALESCE(oia.freight_total, 0) AS freight_total,
    COALESCE(oia.items_total, 0) + COALESCE(oia.freight_total, 0) AS order_total,

    -- Payment totals
    COALESCE(p.payment_total, 0) AS payment_total,
    p.payment_count,
    p.max_installments,
    p.payment_types,

    -- Payment difference (should be ~0 for valid orders)
    (COALESCE(oia.items_total, 0) + COALESCE(oia.freight_total, 0)) - COALESCE(p.payment_total, 0) AS payment_diff

FROM stg.orders_clean o
LEFT JOIN raw.customers c ON o.customer_id = c.customer_id
LEFT JOIN order_items_agg oia ON o.order_id = oia.order_id
LEFT JOIN stg.payments_by_order p ON o.order_id = p.order_id
WHERE o.is_valid_revenue_order = TRUE;

-- Add indexes
CREATE INDEX idx_order_fact_order_id ON mart.order_fact(order_id);
CREATE INDEX idx_order_fact_customer_id ON mart.order_fact(customer_id);
CREATE INDEX idx_order_fact_purchase_ts ON mart.order_fact(purchase_ts);

-- ============================================================================
-- mart.order_item_fact
-- One row per order item for detailed analysis
-- ============================================================================
DROP TABLE IF EXISTS mart.order_item_fact CASCADE;

CREATE TABLE mart.order_item_fact AS
SELECT
    oi.order_id,
    oi.order_item_id,
    o.customer_id,
    c.customer_unique_id,

    -- Timestamps from order
    o.order_purchase_ts AS purchase_ts,
    o.order_delivered_customer_ts AS delivered_ts,

    -- Product info
    oi.product_id,
    oi.product_category_name,
    oi.product_category_name_english,

    -- Seller info
    oi.seller_id,

    -- Item values
    oi.price,
    oi.freight_value,
    oi.price + oi.freight_value AS item_total,

    -- Shipping deadline
    oi.shipping_limit_ts

FROM stg.order_items_clean oi
INNER JOIN stg.orders_clean o ON oi.order_id = o.order_id
LEFT JOIN raw.customers c ON o.customer_id = c.customer_id
WHERE o.is_valid_revenue_order = TRUE;

-- Add indexes
CREATE INDEX idx_order_item_fact_order_id ON mart.order_item_fact(order_id);
CREATE INDEX idx_order_item_fact_product_id ON mart.order_item_fact(product_id);
CREATE INDEX idx_order_item_fact_seller_id ON mart.order_item_fact(seller_id);
CREATE INDEX idx_order_item_fact_category ON mart.order_item_fact(product_category_name_english);

-- ============================================================================
-- mart.customer_agg
-- Customer-level aggregates for ML features
-- ============================================================================
DROP TABLE IF EXISTS mart.customer_agg CASCADE;

CREATE TABLE mart.customer_agg AS
WITH customer_orders AS (
    SELECT
        customer_unique_id,
        COUNT(DISTINCT order_id) AS orders_count,
        SUM(order_total) AS total_spend,
        AVG(order_total) AS avg_order_value,
        MIN(purchase_ts) AS first_purchase_ts,
        MAX(purchase_ts) AS last_purchase_ts
    FROM mart.order_fact
    GROUP BY customer_unique_id
),
customer_top_category AS (
    SELECT DISTINCT ON (customer_unique_id)
        customer_unique_id,
        product_category_name_english AS top_category_english,
        COUNT(*) AS category_count
    FROM mart.order_item_fact
    WHERE product_category_name_english IS NOT NULL
    GROUP BY customer_unique_id, product_category_name_english
    ORDER BY customer_unique_id, COUNT(*) DESC
)
SELECT
    co.customer_unique_id,

    -- Order metrics
    co.orders_count,
    ROUND(co.total_spend::numeric, 2) AS total_spend,
    ROUND(co.avg_order_value::numeric, 2) AS avg_order_value,

    -- Time-based features
    co.first_purchase_ts,
    co.last_purchase_ts,
    EXTRACT(EPOCH FROM (
        (date_trunc('year', (SELECT MAX(purchase_ts) FROM mart.order_fact)) + interval '1 year' - interval '1 day')
        - co.last_purchase_ts
    )) / 86400.0 AS days_since_last_purchase,
    EXTRACT(EPOCH FROM (co.last_purchase_ts - co.first_purchase_ts)) / 86400.0 AS customer_tenure_days,

    -- Category preference
    ctc.top_category_english

FROM customer_orders co
LEFT JOIN customer_top_category ctc ON co.customer_unique_id = ctc.customer_unique_id;

-- Add indexes
CREATE INDEX idx_customer_agg_unique_id ON mart.customer_agg(customer_unique_id);
CREATE INDEX idx_customer_agg_total_spend ON mart.customer_agg(total_spend DESC);

-- ============================================================================
-- mart.product_agg
-- Product-level aggregates for ML features
-- ============================================================================
DROP TABLE IF EXISTS mart.product_agg CASCADE;

CREATE TABLE mart.product_agg AS
SELECT
    oif.product_id,
    pe.product_category_name_english,

    -- Sales metrics
    COUNT(DISTINCT oif.order_id) AS orders_count,
    COUNT(*) AS items_sold,
    COUNT(DISTINCT oif.customer_unique_id) AS buyers_count,

    -- Revenue metrics
    ROUND(SUM(oif.price)::numeric, 2) AS revenue_total,
    ROUND(AVG(oif.price)::numeric, 2) AS avg_price,
    ROUND(MIN(oif.price)::numeric, 2) AS min_price,
    ROUND(MAX(oif.price)::numeric, 2) AS max_price,

    -- Freight metrics
    ROUND(AVG(oif.freight_value)::numeric, 2) AS avg_freight,
    ROUND(SUM(oif.freight_value)::numeric, 2) AS freight_total,

    -- Time range
    MIN(oif.purchase_ts) AS first_sale_ts,
    MAX(oif.purchase_ts) AS last_sale_ts

FROM mart.order_item_fact oif
LEFT JOIN stg.products_enriched pe ON oif.product_id = pe.product_id
GROUP BY oif.product_id, pe.product_category_name_english;

-- Add indexes
CREATE INDEX idx_product_agg_product_id ON mart.product_agg(product_id);
CREATE INDEX idx_product_agg_category ON mart.product_agg(product_category_name_english);
CREATE INDEX idx_product_agg_revenue ON mart.product_agg(revenue_total DESC);

-- ============================================================================
-- mart.seller_agg
-- Seller-level aggregates (bonus table for completeness)
-- ============================================================================
DROP TABLE IF EXISTS mart.seller_agg CASCADE;

CREATE TABLE mart.seller_agg AS
SELECT
    oif.seller_id,
    s.seller_city,
    s.seller_state,

    -- Sales metrics
    COUNT(DISTINCT oif.order_id) AS orders_count,
    COUNT(*) AS items_sold,
    COUNT(DISTINCT oif.customer_unique_id) AS customers_count,
    COUNT(DISTINCT oif.product_id) AS products_count,

    -- Revenue metrics
    ROUND(SUM(oif.price)::numeric, 2) AS revenue_total,
    ROUND(AVG(oif.price)::numeric, 2) AS avg_item_price,

    -- Freight metrics
    ROUND(SUM(oif.freight_value)::numeric, 2) AS freight_total,
    ROUND(AVG(oif.freight_value)::numeric, 2) AS avg_freight,

    -- Time range
    MIN(oif.purchase_ts) AS first_sale_ts,
    MAX(oif.purchase_ts) AS last_sale_ts

FROM mart.order_item_fact oif
LEFT JOIN stg.sellers_clean s ON oif.seller_id = s.seller_id
GROUP BY oif.seller_id, s.seller_city, s.seller_state;

-- Add indexes
CREATE INDEX idx_seller_agg_seller_id ON mart.seller_agg(seller_id);
CREATE INDEX idx_seller_agg_revenue ON mart.seller_agg(revenue_total DESC);

-- ============================================================================
-- Complete mart build run
-- ============================================================================
DO $$
DECLARE
    v_run_id INTEGER;
    v_total_rows INTEGER;
BEGIN
    SELECT MAX(run_id) INTO v_run_id
    FROM meta.etl_runs
    WHERE run_type = 'mart_build' AND status = 'running';

    SELECT
        (SELECT COUNT(*) FROM mart.order_fact) +
        (SELECT COUNT(*) FROM mart.order_item_fact) +
        (SELECT COUNT(*) FROM mart.customer_agg) +
        (SELECT COUNT(*) FROM mart.product_agg) +
        (SELECT COUNT(*) FROM mart.seller_agg)
    INTO v_total_rows;

    PERFORM meta.complete_etl_run(v_run_id, 'success', v_total_rows, NULL);
    RAISE NOTICE 'Mart build completed: % total rows', v_total_rows;
END $$;

-- ============================================================================
-- VERIFICATION QUERIES
-- Run these after mart build to verify correctness
-- ============================================================================

-- Row counts per mart table
SELECT 'mart.order_fact' AS table_name, COUNT(*) AS row_count FROM mart.order_fact
UNION ALL
SELECT 'mart.order_item_fact', COUNT(*) FROM mart.order_item_fact
UNION ALL
SELECT 'mart.customer_agg', COUNT(*) FROM mart.customer_agg
UNION ALL
SELECT 'mart.product_agg', COUNT(*) FROM mart.product_agg
UNION ALL
SELECT 'mart.seller_agg', COUNT(*) FROM mart.seller_agg;

-- Check payment_diff distribution (should be mostly 0)
SELECT
    CASE
        WHEN ABS(payment_diff) < 0.01 THEN 'exact_match'
        WHEN ABS(payment_diff) < 1.00 THEN 'diff_under_1'
        WHEN ABS(payment_diff) < 10.00 THEN 'diff_under_10'
        ELSE 'diff_over_10'
    END AS diff_bucket,
    COUNT(*) AS order_count,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
FROM mart.order_fact
GROUP BY 1
ORDER BY 1;

-- Top 10 categories by revenue
SELECT
    product_category_name_english,
    orders_count,
    buyers_count,
    revenue_total
FROM mart.product_agg
WHERE product_category_name_english IS NOT NULL
ORDER BY revenue_total DESC
LIMIT 10;

-- ============================================================================
-- END OF 04_mart_tables.sql
-- ============================================================================
