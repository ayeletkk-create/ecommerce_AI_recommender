"""Recommendation Service — orchestrates all models to produce ranked recommendations."""

from app.services import copurchase_service, cluster_service, clv_service
from app.services.db import query_df


def get_product_recommendations(product_id, top_n=5):
    """Get ranked product recommendations combining co-purchase and cluster signals."""
    # Get co-purchase based recommendations
    recs = copurchase_service.get_recommendations(product_id, top_n=top_n * 2)

    # Enrich with product stats from DB
    if recs:
        product_ids = [r['product_id'] for r in recs]
        placeholders = ','.join(f"'{pid}'" for pid in product_ids)
        try:
            stats = query_df(f"""
                SELECT product_id, product_category_name_english AS category,
                       orders_count, revenue_total, avg_price
                FROM mart.product_agg
                WHERE product_id IN ({placeholders})
            """)
            stats_dict = {row['product_id']: row for _, row in stats.iterrows()}
        except Exception:
            stats_dict = {}

        for r in recs:
            s = stats_dict.get(r['product_id'], {})
            if isinstance(s, dict):
                r['orders_count'] = s.get('orders_count', 0)
                r['avg_price'] = round(float(s.get('avg_price', 0)), 2)
                if not r.get('category') or r['category'] == 'unknown':
                    r['category'] = s.get('category', 'unknown')
            else:
                r['orders_count'] = int(s.get('orders_count', 0)) if hasattr(s, 'get') else 0
                r['avg_price'] = round(float(s.get('avg_price', 0)), 2) if hasattr(s, 'get') else 0

    return recs[:top_n]


def get_customer_recommendations(customer_unique_id, top_n=5):
    """Get personalized recommendations for a customer based on their profile."""
    # Get customer's purchase history for context
    try:
        history = query_df("""
            SELECT DISTINCT product_id, product_category_name_english AS category
            FROM mart.order_item_fact
            WHERE customer_unique_id = %s
        """, (customer_unique_id,))
    except Exception:
        history = None

    all_recs = []
    if history is not None and not history.empty:
        # Get co-purchase recommendations for each product the customer bought
        seen = set(history['product_id'].tolist())
        for pid in history['product_id'].tolist()[:5]:  # Limit to 5 products
            recs = copurchase_service.get_recommendations(pid, top_n=3)
            for r in recs:
                if r['product_id'] not in seen:
                    seen.add(r['product_id'])
                    all_recs.append(r)

    # Sort by lift
    all_recs.sort(key=lambda x: x.get('lift', 0), reverse=True)
    return all_recs[:top_n]


def get_customer_profile(customer_unique_id):
    """Get complete customer profile combining all services."""
    # Basic info from DB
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
            GROUP BY product_category_name_english
            ORDER BY count DESC
        """, (customer_unique_id,))
        profile['category_preferences'] = cats.to_dict('records')
    except Exception:
        profile['category_preferences'] = []

    return profile
