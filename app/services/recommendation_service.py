"""Recommendation Service — orchestrates all models to produce ranked recommendations."""

from app.services import copurchase_service, cluster_service, clv_service
from app.services.db import query_df


def get_category_recommendations(category, top_n=8):
    """Get ranked category recommendations combining rules and co-occurrence."""
    return copurchase_service.get_category_recommendations(category, top_n=top_n)


def get_category_products(category, top_n=10):
    """Get top products in a specific category with synthetic labels."""
    try:
        products = query_df("""
            SELECT product_id, product_category_name_english AS category,
                   orders_count, items_sold, buyers_count,
                   revenue_total, avg_price
            FROM mart.product_agg
            WHERE product_category_name_english = %s
            ORDER BY orders_count DESC
            LIMIT %s
        """, (category, top_n))
        result = products.to_dict('records')
        for r in result:
            r['label'] = copurchase_service.get_product_label(r['product_id'])
        return result
    except Exception:
        return []


def get_product_recommendations(product_id, top_n=5):
    """Get ranked product recommendations (drill-down level)."""
    return copurchase_service.get_product_recommendations(product_id, top_n=top_n)


def get_customer_recommendations(customer_unique_id, top_n=5):
    """Get personalized category recommendations for a customer."""
    # Get customer's purchase history categories
    try:
        history = query_df("""
            SELECT DISTINCT product_category_name_english AS category
            FROM mart.order_item_fact
            WHERE customer_unique_id = %s
              AND product_category_name_english IS NOT NULL
        """, (customer_unique_id,))
    except Exception:
        history = None

    all_recs = []
    seen_cats = set()
    if history is not None and not history.empty:
        bought_cats = set(history['category'].tolist())
        for cat in history['category'].tolist()[:5]:
            recs = copurchase_service.get_category_recommendations(cat, top_n=3)
            for r in recs:
                if r['category'] not in seen_cats and r['category'] not in bought_cats:
                    seen_cats.add(r['category'])
                    r['based_on'] = cat
                    all_recs.append(r)

    all_recs.sort(key=lambda x: x.get('lift', 0), reverse=True)
    return all_recs[:top_n]


def get_customer_profile(customer_unique_id):
    """Get complete customer profile combining all services."""
    try:
        info = query_df("""
            SELECT customer_unique_id, orders_count, total_spend,
                   avg_order_value, days_since_last_purchase,
                   customer_tenure_days, top_category_english
            FROM mart.customer_agg
            WHERE customer_unique_id = %s
        """, (customer_unique_id,))
    except Exception:
        info = None

    if info is None or info.empty:
        return None

    row = info.iloc[0]
    profile = {
        'customer_unique_id': customer_unique_id,
        'orders_count': int(row['orders_count']),
        'total_spend': round(float(row['total_spend']), 2),
        'avg_order_value': round(float(row['avg_order_value']), 2),
        'days_since_last_purchase': int(row['days_since_last_purchase']),
        'customer_tenure_days': int(row['customer_tenure_days']),
        'top_category': row['top_category_english'],
    }

    # CLV + P(alive)
    clv = clv_service.get_customer_clv(customer_unique_id)
    if clv:
        profile.update(clv)

    # Cluster
    cluster = cluster_service.get_customer_cluster(customer_unique_id)
    if cluster:
        profile['cluster_id'] = cluster['cluster_id']
        profile['cluster_name'] = cluster['cluster_name']

    # Purchase history
    try:
        orders = query_df("""
            SELECT order_id, purchase_ts, order_total, items_count
            FROM mart.order_fact
            WHERE customer_unique_id = %s
            ORDER BY purchase_ts DESC
            LIMIT 10
        """, (customer_unique_id,))
        profile['orders'] = orders.to_dict('records')
    except Exception:
        profile['orders'] = []

    # Category preferences
    try:
        cats = query_df("""
            SELECT product_category_name_english AS category, COUNT(*) AS count,
                   SUM(price) AS total_spend
            FROM mart.order_item_fact
            WHERE customer_unique_id = %s
              AND product_category_name_english IS NOT NULL
            GROUP BY product_category_name_english
            ORDER BY count DESC
        """, (customer_unique_id,))
        profile['category_preferences'] = cats.to_dict('records')
    except Exception:
        profile['category_preferences'] = []

    return profile
