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
