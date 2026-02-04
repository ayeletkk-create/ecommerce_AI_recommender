-- ============================================================================
-- 03_validation_checks.sql
-- Data quality checks with results logged to meta.data_quality_results
-- Run this after staging views are created
-- ============================================================================

-- Start a validation run
DO $$
DECLARE
    v_run_id INTEGER;
    v_bad_count INTEGER;
    v_total_count INTEGER;
BEGIN
    -- Create a new validation run
    SELECT meta.start_etl_run('validation') INTO v_run_id;

    RAISE NOTICE 'Starting validation run %', v_run_id;

    -- ========================================================================
    -- UNIQUENESS CHECKS
    -- ========================================================================

    -- Check: orders.order_id uniqueness
    SELECT COUNT(*) - COUNT(DISTINCT order_id) INTO v_bad_count FROM raw.orders;
    SELECT COUNT(*) INTO v_total_count FROM raw.orders;
    PERFORM meta.log_dq_check(
        v_run_id, 'uniqueness_orders_order_id', 'raw.orders', 'uniqueness', 'fail',
        v_bad_count, v_total_count,
        'SELECT order_id, COUNT(*) FROM raw.orders GROUP BY order_id HAVING COUNT(*) > 1'
    );
    RAISE NOTICE 'uniqueness_orders_order_id: % duplicates', v_bad_count;

    -- Check: customers.customer_id uniqueness
    SELECT COUNT(*) - COUNT(DISTINCT customer_id) INTO v_bad_count FROM raw.customers;
    SELECT COUNT(*) INTO v_total_count FROM raw.customers;
    PERFORM meta.log_dq_check(
        v_run_id, 'uniqueness_customers_customer_id', 'raw.customers', 'uniqueness', 'fail',
        v_bad_count, v_total_count,
        'SELECT customer_id, COUNT(*) FROM raw.customers GROUP BY customer_id HAVING COUNT(*) > 1'
    );
    RAISE NOTICE 'uniqueness_customers_customer_id: % duplicates', v_bad_count;

    -- Check: products.product_id uniqueness
    SELECT COUNT(*) - COUNT(DISTINCT product_id) INTO v_bad_count FROM raw.products;
    SELECT COUNT(*) INTO v_total_count FROM raw.products;
    PERFORM meta.log_dq_check(
        v_run_id, 'uniqueness_products_product_id', 'raw.products', 'uniqueness', 'fail',
        v_bad_count, v_total_count,
        'SELECT product_id, COUNT(*) FROM raw.products GROUP BY product_id HAVING COUNT(*) > 1'
    );
    RAISE NOTICE 'uniqueness_products_product_id: % duplicates', v_bad_count;

    -- Check: sellers.seller_id uniqueness
    SELECT COUNT(*) - COUNT(DISTINCT seller_id) INTO v_bad_count FROM raw.sellers;
    SELECT COUNT(*) INTO v_total_count FROM raw.sellers;
    PERFORM meta.log_dq_check(
        v_run_id, 'uniqueness_sellers_seller_id', 'raw.sellers', 'uniqueness', 'fail',
        v_bad_count, v_total_count,
        'SELECT seller_id, COUNT(*) FROM raw.sellers GROUP BY seller_id HAVING COUNT(*) > 1'
    );
    RAISE NOTICE 'uniqueness_sellers_seller_id: % duplicates', v_bad_count;

    -- Check: order_items (order_id, order_item_id) uniqueness
    SELECT COUNT(*) - COUNT(DISTINCT (order_id, order_item_id)) INTO v_bad_count FROM raw.order_items;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_items;
    PERFORM meta.log_dq_check(
        v_run_id, 'uniqueness_order_items_composite', 'raw.order_items', 'uniqueness', 'fail',
        v_bad_count, v_total_count,
        'SELECT order_id, order_item_id, COUNT(*) FROM raw.order_items GROUP BY order_id, order_item_id HAVING COUNT(*) > 1'
    );
    RAISE NOTICE 'uniqueness_order_items_composite: % duplicates', v_bad_count;

    -- ========================================================================
    -- NULL CHECKS
    -- ========================================================================

    -- Check: orders.order_id NOT NULL
    SELECT COUNT(*) INTO v_bad_count FROM raw.orders WHERE order_id IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.orders;
    PERFORM meta.log_dq_check(
        v_run_id, 'null_orders_order_id', 'raw.orders', 'null', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.orders WHERE order_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'null_orders_order_id: % nulls', v_bad_count;

    -- Check: orders.customer_id NOT NULL
    SELECT COUNT(*) INTO v_bad_count FROM raw.orders WHERE customer_id IS NULL;
    PERFORM meta.log_dq_check(
        v_run_id, 'null_orders_customer_id', 'raw.orders', 'null', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.orders WHERE customer_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'null_orders_customer_id: % nulls', v_bad_count;

    -- Check: order_items.price NOT NULL
    SELECT COUNT(*) INTO v_bad_count FROM raw.order_items WHERE price IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_items;
    PERFORM meta.log_dq_check(
        v_run_id, 'null_order_items_price', 'raw.order_items', 'null', 'warn',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.order_items WHERE price IS NULL LIMIT 10'
    );
    RAISE NOTICE 'null_order_items_price: % nulls', v_bad_count;

    -- Check: order_items.product_id NOT NULL
    SELECT COUNT(*) INTO v_bad_count FROM raw.order_items WHERE product_id IS NULL;
    PERFORM meta.log_dq_check(
        v_run_id, 'null_order_items_product_id', 'raw.order_items', 'null', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.order_items WHERE product_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'null_order_items_product_id: % nulls', v_bad_count;

    -- Check: customers.customer_unique_id NOT NULL
    SELECT COUNT(*) INTO v_bad_count FROM raw.customers WHERE customer_unique_id IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.customers;
    PERFORM meta.log_dq_check(
        v_run_id, 'null_customers_customer_unique_id', 'raw.customers', 'null', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.customers WHERE customer_unique_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'null_customers_customer_unique_id: % nulls', v_bad_count;

    -- ========================================================================
    -- RANGE CHECKS
    -- ========================================================================

    -- Check: price >= 0
    SELECT COUNT(*) INTO v_bad_count FROM raw.order_items WHERE price < 0;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_items;
    PERFORM meta.log_dq_check(
        v_run_id, 'range_order_items_price_negative', 'raw.order_items', 'range', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.order_items WHERE price < 0 LIMIT 10'
    );
    RAISE NOTICE 'range_order_items_price_negative: % rows', v_bad_count;

    -- Check: freight_value >= 0
    SELECT COUNT(*) INTO v_bad_count FROM raw.order_items WHERE freight_value < 0;
    PERFORM meta.log_dq_check(
        v_run_id, 'range_order_items_freight_negative', 'raw.order_items', 'range', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.order_items WHERE freight_value < 0 LIMIT 10'
    );
    RAISE NOTICE 'range_order_items_freight_negative: % rows', v_bad_count;

    -- Check: payment_value >= 0
    SELECT COUNT(*) INTO v_bad_count FROM raw.order_payments WHERE payment_value < 0;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_payments;
    PERFORM meta.log_dq_check(
        v_run_id, 'range_order_payments_value_negative', 'raw.order_payments', 'range', 'fail',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.order_payments WHERE payment_value < 0 LIMIT 10'
    );
    RAISE NOTICE 'range_order_payments_value_negative: % rows', v_bad_count;

    -- Check: review_score BETWEEN 1 AND 5
    SELECT COUNT(*) INTO v_bad_count FROM raw.order_reviews
    WHERE review_score IS NOT NULL AND (review_score < 1 OR review_score > 5);
    SELECT COUNT(*) INTO v_total_count FROM raw.order_reviews;
    PERFORM meta.log_dq_check(
        v_run_id, 'range_order_reviews_score_invalid', 'raw.order_reviews', 'range', 'warn',
        v_bad_count, v_total_count,
        'SELECT * FROM raw.order_reviews WHERE review_score NOT BETWEEN 1 AND 5 LIMIT 10'
    );
    RAISE NOTICE 'range_order_reviews_score_invalid: % rows', v_bad_count;

    -- ========================================================================
    -- REFERENTIAL INTEGRITY CHECKS
    -- ========================================================================

    -- Check: orders.customer_id -> customers.customer_id
    SELECT COUNT(*) INTO v_bad_count
    FROM raw.orders o
    LEFT JOIN raw.customers c ON o.customer_id = c.customer_id
    WHERE c.customer_id IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.orders;
    PERFORM meta.log_dq_check(
        v_run_id, 'fk_orders_customer_id', 'raw.orders', 'referential', 'fail',
        v_bad_count, v_total_count,
        'SELECT o.* FROM raw.orders o LEFT JOIN raw.customers c ON o.customer_id = c.customer_id WHERE c.customer_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'fk_orders_customer_id: % orphans', v_bad_count;

    -- Check: order_items.order_id -> orders.order_id
    SELECT COUNT(*) INTO v_bad_count
    FROM raw.order_items oi
    LEFT JOIN raw.orders o ON oi.order_id = o.order_id
    WHERE o.order_id IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_items;
    PERFORM meta.log_dq_check(
        v_run_id, 'fk_order_items_order_id', 'raw.order_items', 'referential', 'fail',
        v_bad_count, v_total_count,
        'SELECT oi.* FROM raw.order_items oi LEFT JOIN raw.orders o ON oi.order_id = o.order_id WHERE o.order_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'fk_order_items_order_id: % orphans', v_bad_count;

    -- Check: order_items.product_id -> products.product_id
    SELECT COUNT(*) INTO v_bad_count
    FROM raw.order_items oi
    LEFT JOIN raw.products p ON oi.product_id = p.product_id
    WHERE p.product_id IS NULL;
    PERFORM meta.log_dq_check(
        v_run_id, 'fk_order_items_product_id', 'raw.order_items', 'referential', 'warn',
        v_bad_count, v_total_count,
        'SELECT oi.* FROM raw.order_items oi LEFT JOIN raw.products p ON oi.product_id = p.product_id WHERE p.product_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'fk_order_items_product_id: % orphans', v_bad_count;

    -- Check: order_items.seller_id -> sellers.seller_id
    SELECT COUNT(*) INTO v_bad_count
    FROM raw.order_items oi
    LEFT JOIN raw.sellers s ON oi.seller_id = s.seller_id
    WHERE s.seller_id IS NULL;
    PERFORM meta.log_dq_check(
        v_run_id, 'fk_order_items_seller_id', 'raw.order_items', 'referential', 'warn',
        v_bad_count, v_total_count,
        'SELECT oi.* FROM raw.order_items oi LEFT JOIN raw.sellers s ON oi.seller_id = s.seller_id WHERE s.seller_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'fk_order_items_seller_id: % orphans', v_bad_count;

    -- Check: order_payments.order_id -> orders.order_id
    SELECT COUNT(*) INTO v_bad_count
    FROM raw.order_payments op
    LEFT JOIN raw.orders o ON op.order_id = o.order_id
    WHERE o.order_id IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_payments;
    PERFORM meta.log_dq_check(
        v_run_id, 'fk_order_payments_order_id', 'raw.order_payments', 'referential', 'fail',
        v_bad_count, v_total_count,
        'SELECT op.* FROM raw.order_payments op LEFT JOIN raw.orders o ON op.order_id = o.order_id WHERE o.order_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'fk_order_payments_order_id: % orphans', v_bad_count;

    -- Check: order_reviews.order_id -> orders.order_id
    SELECT COUNT(*) INTO v_bad_count
    FROM raw.order_reviews orv
    LEFT JOIN raw.orders o ON orv.order_id = o.order_id
    WHERE o.order_id IS NULL;
    SELECT COUNT(*) INTO v_total_count FROM raw.order_reviews;
    PERFORM meta.log_dq_check(
        v_run_id, 'fk_order_reviews_order_id', 'raw.order_reviews', 'referential', 'warn',
        v_bad_count, v_total_count,
        'SELECT orv.* FROM raw.order_reviews orv LEFT JOIN raw.orders o ON orv.order_id = o.order_id WHERE o.order_id IS NULL LIMIT 10'
    );
    RAISE NOTICE 'fk_order_reviews_order_id: % orphans', v_bad_count;

    -- Complete the validation run
    PERFORM meta.complete_etl_run(v_run_id, 'success', NULL, NULL);

    RAISE NOTICE 'Validation run % completed', v_run_id;
END $$;

-- ============================================================================
-- SUMMARY QUERY: View overall validation status
-- ============================================================================
-- Run this after the validation to see results:

SELECT
    'VALIDATION SUMMARY' AS report,
    (SELECT MAX(run_id) FROM meta.etl_runs WHERE run_type = 'validation') AS run_id,
    COUNT(*) AS total_checks,
    SUM(CASE WHEN bad_row_count = 0 THEN 1 ELSE 0 END) AS passed,
    SUM(CASE WHEN bad_row_count > 0 AND severity = 'warn' THEN 1 ELSE 0 END) AS warnings,
    SUM(CASE WHEN bad_row_count > 0 AND severity = 'fail' THEN 1 ELSE 0 END) AS failures
FROM meta.data_quality_results
WHERE run_id = (SELECT MAX(run_id) FROM meta.etl_runs WHERE run_type = 'validation');

-- Detailed results for the latest run:
SELECT
    check_name,
    table_name,
    check_type,
    severity,
    bad_row_count,
    total_row_count,
    CASE
        WHEN bad_row_count = 0 THEN 'PASS'
        WHEN severity = 'warn' THEN 'WARN'
        ELSE 'FAIL'
    END AS status,
    ROUND(100.0 * bad_row_count / NULLIF(total_row_count, 0), 2) AS bad_pct
FROM meta.data_quality_results
WHERE run_id = (SELECT MAX(run_id) FROM meta.etl_runs WHERE run_type = 'validation')
ORDER BY
    CASE WHEN bad_row_count > 0 AND severity = 'fail' THEN 0
         WHEN bad_row_count > 0 AND severity = 'warn' THEN 1
         ELSE 2 END,
    check_name;

-- ============================================================================
-- END OF 03_validation_checks.sql
-- ============================================================================
