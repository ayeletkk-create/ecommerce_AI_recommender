"""Marketplace Service — analytics for the marketplace owner."""

from app.services.db import query_df


def get_marketplace_kpis():
    """High-level marketplace KPIs."""
    try:
        kpis = query_df("""
            SELECT COUNT(*) AS total_orders,
                   COUNT(DISTINCT customer_unique_id) AS total_customers,
                   ROUND(SUM(order_total)::numeric, 0) AS total_gmv,
                   ROUND(AVG(order_total)::numeric, 2) AS avg_order_value,
                   ROUND(AVG(delivery_days)::numeric, 1) AS avg_delivery_days
            FROM mart.order_fact
        """).iloc[0]
        return kpis.to_dict()
    except Exception:
        return {'total_orders': 0, 'total_customers': 0, 'total_gmv': 0,
                'avg_order_value': 0, 'avg_delivery_days': 0}


def get_seller_kpis():
    """Seller-level KPIs."""
    try:
        kpis = query_df("""
            SELECT COUNT(*) AS total_sellers,
                   COUNT(*) FILTER (WHERE orders_count >= 10) AS active_sellers,
                   COUNT(*) FILTER (WHERE orders_count >= 100) AS top_sellers,
                   ROUND(AVG(revenue_total)::numeric, 0) AS avg_seller_revenue,
                   ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY revenue_total)::numeric, 0) AS median_seller_revenue
            FROM mart.seller_agg
        """).iloc[0]
        return kpis.to_dict()
    except Exception:
        return {'total_sellers': 0, 'active_sellers': 0, 'top_sellers': 0,
                'avg_seller_revenue': 0, 'median_seller_revenue': 0}


def get_seller_concentration():
    """Revenue concentration: top 10% vs bottom 90%."""
    try:
        df = query_df("""
            WITH ranked AS (
                SELECT seller_id, revenue_total,
                       NTILE(10) OVER (ORDER BY revenue_total DESC) AS decile
                FROM mart.seller_agg
            )
            SELECT decile,
                   COUNT(*) AS sellers,
                   ROUND(SUM(revenue_total)::numeric, 0) AS revenue
            FROM ranked
            GROUP BY 1
            ORDER BY 1
        """)
        labels = [f"D{d}" for d in df['decile'].tolist()]
        values = [float(v) for v in df['revenue'].tolist()]
        sellers = [int(s) for s in df['sellers'].tolist()]
        top10_rev = float(df[df['decile'] == 1]['revenue'].sum())
        total_rev = float(df['revenue'].sum())
        top10_pct = round(100 * top10_rev / total_rev, 1) if total_rev else 0
        return {
            'labels': labels, 'values': values, 'sellers': sellers,
            'top10_pct': top10_pct
        }
    except Exception:
        return {'labels': [], 'values': [], 'sellers': [], 'top10_pct': 0}


def get_seller_tenure():
    """Seller retention by tenure bucket."""
    try:
        df = query_df("""
            WITH seller_months AS (
                SELECT seller_id,
                       COUNT(DISTINCT DATE_TRUNC('month', purchase_ts)) AS active_months,
                       COUNT(DISTINCT order_id) AS total_orders
                FROM mart.order_item_fact
                GROUP BY 1
            )
            SELECT
                CASE
                    WHEN active_months = 1 THEN '1 month'
                    WHEN active_months BETWEEN 2 AND 3 THEN '2-3 months'
                    WHEN active_months BETWEEN 4 AND 6 THEN '4-6 months'
                    WHEN active_months BETWEEN 7 AND 12 THEN '7-12 months'
                    WHEN active_months > 12 THEN '12+ months'
                END AS tenure,
                COUNT(*) AS sellers,
                ROUND(AVG(total_orders)::numeric, 1) AS avg_orders
            FROM seller_months
            GROUP BY 1
            ORDER BY MIN(active_months)
        """)
        return df.to_dict('records')
    except Exception:
        return []


def get_category_growth():
    """Category growth: first half vs second half of data."""
    try:
        df = query_df("""
            WITH monthly AS (
                SELECT product_category_name_english AS cat,
                       DATE_TRUNC('month', purchase_ts) AS month,
                       SUM(price) AS revenue
                FROM mart.order_item_fact
                WHERE product_category_name_english IS NOT NULL
                GROUP BY 1, 2
            ),
            halves AS (
                SELECT cat,
                       COALESCE(SUM(revenue) FILTER (WHERE month < '2018-01-01'), 0) AS h1_rev,
                       COALESCE(SUM(revenue) FILTER (WHERE month >= '2018-01-01'), 0) AS h2_rev
                FROM monthly
                GROUP BY 1
                HAVING SUM(revenue) FILTER (WHERE month < '2018-01-01') > 1000
                   AND SUM(revenue) FILTER (WHERE month >= '2018-01-01') > 1000
            )
            SELECT cat AS category,
                   ROUND(h1_rev::numeric, 0) AS rev_before,
                   ROUND(h2_rev::numeric, 0) AS rev_after,
                   ROUND(((h2_rev - h1_rev) / NULLIF(h1_rev, 0) * 100)::numeric, 1) AS growth_pct
            FROM halves
            ORDER BY growth_pct DESC
        """)
        growing = df.head(10).to_dict('records')
        declining = df.tail(10).sort_values('growth_pct').to_dict('records')
        return {'growing': growing, 'declining': declining}
    except Exception:
        return {'growing': [], 'declining': []}


def get_delivery_by_state():
    """Delivery performance by customer state."""
    try:
        df = query_df("""
            SELECT c.customer_state AS state,
                   COUNT(*) AS orders,
                   ROUND(AVG(o.delivery_days)::numeric, 1) AS avg_days,
                   ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY o.delivery_days)::numeric, 1) AS p90_days
            FROM mart.order_fact o
            JOIN raw.customers c ON o.customer_unique_id = c.customer_unique_id
            WHERE o.delivery_days IS NOT NULL AND o.delivery_days > 0
            GROUP BY 1
            HAVING COUNT(*) >= 50
            ORDER BY avg_days DESC
        """)
        return df.to_dict('records')
    except Exception:
        return []


def get_geo_aov():
    """AOV and order volume by state."""
    try:
        df = query_df("""
            SELECT c.customer_state AS state,
                   COUNT(DISTINCT o.customer_unique_id) AS customers,
                   COUNT(*) AS orders,
                   ROUND(SUM(o.order_total)::numeric, 0) AS revenue,
                   ROUND(AVG(o.order_total)::numeric, 2) AS aov
            FROM mart.order_fact o
            JOIN raw.customers c ON o.customer_unique_id = c.customer_unique_id
            GROUP BY 1
            HAVING COUNT(*) >= 50
            ORDER BY revenue DESC
        """)
        return df.to_dict('records')
    except Exception:
        return []


def get_top_products(top_n=10, sort_by='items_sold'):
    """Top products by items sold or revenue."""
    try:
        order_col = 'items_sold' if sort_by == 'items_sold' else 'revenue_total'
        df = query_df(f"""
            SELECT product_id,
                   product_category_name_english AS category,
                   items_sold,
                   orders_count,
                   buyers_count,
                   revenue_total,
                   avg_price,
                   min_price,
                   max_price
            FROM mart.product_agg
            WHERE product_category_name_english IS NOT NULL
            ORDER BY {order_col} DESC
            LIMIT %s
        """, (top_n,))
        return df.to_dict('records')
    except Exception:
        return []


def get_top_categories(top_n=10):
    """Top categories by revenue."""
    try:
        df = query_df("""
            SELECT product_category_name_english AS category,
                   ROUND(SUM(price)::numeric, 0) AS revenue,
                   COUNT(*) AS items_sold,
                   COUNT(DISTINCT order_id) AS orders,
                   ROUND(100.0 * SUM(price) / SUM(SUM(price)) OVER(), 1) AS pct_revenue
            FROM mart.order_item_fact
            WHERE product_category_name_english IS NOT NULL
            GROUP BY 1
            ORDER BY revenue DESC
            LIMIT %s
        """, (top_n,))
        return df.to_dict('records')
    except Exception:
        return []


def get_monthly_gmv():
    """Monthly GMV + orders trend."""
    try:
        df = query_df("""
            SELECT DATE_TRUNC('month', purchase_ts)::date AS month,
                   ROUND(SUM(order_total)::numeric, 0) AS gmv,
                   COUNT(*) AS orders,
                   ROUND(AVG(order_total)::numeric, 2) AS aov
            FROM mart.order_fact
            GROUP BY 1
            ORDER BY 1
        """)
        return {
            'labels': [str(d) for d in df['month'].tolist()],
            'gmv': [float(v) for v in df['gmv']],
            'orders': [int(v) for v in df['orders']],
            'aov': [float(v) for v in df['aov']],
        }
    except Exception:
        return {'labels': [], 'gmv': [], 'orders': [], 'aov': []}


def get_top_customers(top_n=20, sort_by='total_spend'):
    """Top customers by total spend or order count."""
    try:
        order_col = 'total_spend' if sort_by == 'total_spend' else 'orders_count'
        df = query_df(f"""
            SELECT customer_unique_id,
                   orders_count,
                   ROUND(total_spend::numeric, 2) AS total_spend,
                   ROUND(avg_order_value::numeric, 2) AS avg_order_value,
                   ROUND(days_since_last_purchase::numeric, 0) AS days_since_last_purchase,
                   ROUND(customer_tenure_days::numeric, 0) AS customer_tenure_days,
                   top_category_english
            FROM mart.customer_agg
            ORDER BY {order_col} DESC
            LIMIT %s
        """, (top_n,))
        return df.to_dict('records')
    except Exception:
        return []


def get_customer_details(customer_id):
    """Get full details for a specific customer."""
    try:
        # Basic profile
        profile = query_df("""
            SELECT customer_unique_id,
                   orders_count,
                   ROUND(total_spend::numeric, 2) AS total_spend,
                   ROUND(avg_order_value::numeric, 2) AS avg_order_value,
                   first_purchase_ts,
                   last_purchase_ts,
                   ROUND(days_since_last_purchase::numeric, 0) AS days_since_last_purchase,
                   ROUND(customer_tenure_days::numeric, 0) AS customer_tenure_days,
                   top_category_english
            FROM mart.customer_agg
            WHERE customer_unique_id = %s
        """, (customer_id,))
        if profile.empty:
            return None

        # Purchase history
        orders = query_df("""
            SELECT order_id,
                   purchase_ts,
                   ROUND(order_total::numeric, 2) AS order_total,
                   items_count,
                   ROUND(delivery_days::numeric, 1) AS delivery_days
            FROM mart.order_fact
            WHERE customer_unique_id = %s
            ORDER BY purchase_ts DESC
            LIMIT 20
        """, (customer_id,))

        # Category breakdown
        categories = query_df("""
            SELECT product_category_name_english AS category,
                   COUNT(*) AS items_bought,
                   ROUND(SUM(price)::numeric, 2) AS category_spend
            FROM mart.order_item_fact
            WHERE customer_unique_id = %s
              AND product_category_name_english IS NOT NULL
            GROUP BY 1
            ORDER BY category_spend DESC
        """, (customer_id,))

        return {
            'profile': profile.iloc[0].to_dict(),
            'orders': orders.to_dict('records'),
            'categories': categories.to_dict('records'),
        }
    except Exception:
        return None


def get_category_details(category):
    """Get detailed stats for a specific product category."""
    try:
        stats = query_df("""
            SELECT product_category_name_english AS category,
                   COUNT(DISTINCT product_id) AS unique_products,
                   COUNT(DISTINCT order_id) AS total_orders,
                   COUNT(*) AS items_sold,
                   COUNT(DISTINCT customer_unique_id) AS unique_buyers,
                   ROUND(SUM(price)::numeric, 2) AS total_revenue,
                   ROUND(AVG(price)::numeric, 2) AS avg_price,
                   ROUND(MIN(price)::numeric, 2) AS min_price,
                   ROUND(MAX(price)::numeric, 2) AS max_price,
                   ROUND(AVG(freight_value)::numeric, 2) AS avg_freight,
                   MIN(purchase_ts) AS first_sale,
                   MAX(purchase_ts) AS last_sale
            FROM mart.order_item_fact
            WHERE LOWER(product_category_name_english) = LOWER(%s)
            GROUP BY 1
        """, (category,))
        if stats.empty:
            return None

        # Monthly trend for this category
        monthly = query_df("""
            SELECT DATE_TRUNC('month', purchase_ts)::date AS month,
                   COUNT(*) AS items_sold,
                   ROUND(SUM(price)::numeric, 0) AS revenue
            FROM mart.order_item_fact
            WHERE LOWER(product_category_name_english) = LOWER(%s)
            GROUP BY 1
            ORDER BY 1
        """, (category,))

        # Top products in this category
        top_products = query_df("""
            SELECT product_id,
                   items_sold,
                   orders_count,
                   revenue_total,
                   avg_price
            FROM mart.product_agg
            WHERE LOWER(product_category_name_english) = LOWER(%s)
            ORDER BY items_sold DESC
            LIMIT 5
        """, (category,))

        return {
            'stats': stats.iloc[0].to_dict(),
            'monthly_trend': monthly.to_dict('records'),
            'top_products': top_products.to_dict('records'),
        }
    except Exception:
        return None


def get_order_analysis():
    """Basket size, payment methods, and order composition analysis."""
    try:
        # Basket size distribution
        basket = query_df("""
            SELECT
                CASE
                    WHEN items_count = 1 THEN '1 item'
                    WHEN items_count = 2 THEN '2 items'
                    WHEN items_count = 3 THEN '3 items'
                    WHEN items_count BETWEEN 4 AND 5 THEN '4-5 items'
                    ELSE '6+ items'
                END AS basket_size,
                COUNT(*) AS orders,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER(), 1) AS pct,
                ROUND(AVG(order_total)::numeric, 2) AS avg_order_value
            FROM mart.order_fact
            GROUP BY 1
            ORDER BY MIN(items_count)
        """)

        # Payment methods
        payments = query_df("""
            SELECT
                CASE
                    WHEN payment_types LIKE '%%credit_card%%' THEN 'Credit Card'
                    WHEN payment_types LIKE '%%boleto%%' THEN 'Boleto'
                    WHEN payment_types LIKE '%%debit_card%%' THEN 'Debit Card'
                    WHEN payment_types LIKE '%%voucher%%' THEN 'Voucher'
                    ELSE 'Other'
                END AS payment_method,
                COUNT(*) AS orders,
                ROUND(SUM(order_total)::numeric, 0) AS revenue,
                ROUND(AVG(order_total)::numeric, 2) AS avg_order_value
            FROM mart.order_fact
            GROUP BY 1
            ORDER BY revenue DESC
        """)

        # Installment analysis
        installments = query_df("""
            SELECT
                CASE
                    WHEN max_installments = 1 THEN '1 (no installment)'
                    WHEN max_installments BETWEEN 2 AND 3 THEN '2-3'
                    WHEN max_installments BETWEEN 4 AND 6 THEN '4-6'
                    WHEN max_installments BETWEEN 7 AND 10 THEN '7-10'
                    ELSE '10+'
                END AS installments,
                COUNT(*) AS orders,
                ROUND(AVG(order_total)::numeric, 2) AS avg_order_value
            FROM mart.order_fact
            WHERE max_installments IS NOT NULL
            GROUP BY 1
            ORDER BY MIN(max_installments)
        """)

        return {
            'basket_size': basket.to_dict('records'),
            'payment_methods': payments.to_dict('records'),
            'installments': installments.to_dict('records'),
        }
    except Exception:
        return {'basket_size': [], 'payment_methods': [], 'installments': []}


def get_revenue_breakdown():
    """Revenue breakdown by state, time period, and customer type."""
    try:
        # By state (top 10)
        by_state = query_df("""
            SELECT c.customer_state AS state,
                   COUNT(*) AS orders,
                   ROUND(SUM(o.order_total)::numeric, 0) AS revenue,
                   ROUND(100.0 * SUM(o.order_total) / SUM(SUM(o.order_total)) OVER(), 1) AS pct_revenue
            FROM mart.order_fact o
            JOIN raw.customers c ON o.customer_unique_id = c.customer_unique_id
            GROUP BY 1
            ORDER BY revenue DESC
            LIMIT 10
        """)

        # By quarter
        by_quarter = query_df("""
            SELECT DATE_TRUNC('quarter', purchase_ts)::date AS quarter,
                   COUNT(*) AS orders,
                   ROUND(SUM(order_total)::numeric, 0) AS revenue,
                   ROUND(AVG(order_total)::numeric, 2) AS aov
            FROM mart.order_fact
            GROUP BY 1
            ORDER BY 1
        """)

        # Repeat vs one-time revenue
        by_customer_type = query_df("""
            SELECT
                CASE WHEN ca.orders_count = 1 THEN 'One-Time' ELSE 'Repeat' END AS customer_type,
                COUNT(DISTINCT o.customer_unique_id) AS customers,
                COUNT(*) AS orders,
                ROUND(SUM(o.order_total)::numeric, 0) AS revenue,
                ROUND(AVG(o.order_total)::numeric, 2) AS avg_order_value
            FROM mart.order_fact o
            JOIN mart.customer_agg ca ON o.customer_unique_id = ca.customer_unique_id
            GROUP BY 1
        """)

        return {
            'by_state': by_state.to_dict('records'),
            'by_quarter': by_quarter.to_dict('records'),
            'by_customer_type': by_customer_type.to_dict('records'),
        }
    except Exception:
        return {'by_state': [], 'by_quarter': [], 'by_customer_type': []}
