import json
from flask import Blueprint, render_template
from app.services.db import query_df
from app.services import cluster_service, copurchase_service, clv_service

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
def index():
    # --- KPIs ---
    try:
        order_stats = query_df("""
            SELECT COUNT(*) AS total_orders,
                   AVG(order_total) AS avg_order_value,
                   SUM(order_total) AS total_revenue,
                   AVG(delivery_days) AS avg_delivery_days
            FROM mart.order_fact
        """).iloc[0]
    except Exception:
        order_stats = {'total_orders': 0, 'avg_order_value': 0, 'total_revenue': 0, 'avg_delivery_days': 0}

    try:
        customer_count = query_df("SELECT COUNT(*) AS cnt FROM mart.customer_agg").iloc[0]['cnt']
    except Exception:
        customer_count = 0

    clv_summary = clv_service.get_clv_summary()
    cluster_summary = cluster_service.get_cluster_summary()
    model_info = cluster_service.get_model_info()
    top_bundles = copurchase_service.get_top_category_bundles(15)
    cat_rules_count = copurchase_service.get_category_rules_count()

    # --- Charts Data ---
    cluster_chart = {
        'labels': cluster_summary['name'].tolist(),
        'values': cluster_summary['size'].tolist(),
    }

    alive_dist = clv_service.get_alive_distribution()

    # Category bundles bar chart
    bundle_labels = [f"{b['category_1']} + {b['category_2']}" for b in top_bundles[:10]]
    bundle_values = [b['co_count'] for b in top_bundles[:10]]
    bundle_lifts = [b['lift'] for b in top_bundles[:10]]
    bundle_chart = {'labels': bundle_labels, 'values': bundle_values, 'lifts': bundle_lifts}

    # Orders by state
    try:
        state_data = query_df("""
            SELECT c.customer_state, COUNT(DISTINCT o.order_id) AS orders
            FROM mart.order_fact o
            JOIN raw.customers c ON o.customer_unique_id = c.customer_unique_id
            GROUP BY c.customer_state
            ORDER BY orders DESC
            LIMIT 10
        """)
        state_chart = {
            'labels': state_data['customer_state'].tolist(),
            'values': state_data['orders'].tolist(),
        }
    except Exception:
        state_chart = {'labels': [], 'values': []}

    # Monthly trend
    try:
        monthly = query_df("""
            SELECT DATE_TRUNC('month', purchase_ts)::date AS month,
                   SUM(order_total) AS revenue,
                   COUNT(*) AS orders,
                   AVG(order_total) AS aov
            FROM mart.order_fact
            GROUP BY 1 ORDER BY 1
        """)
        trend_chart = {
            'labels': [str(d) for d in monthly['month'].tolist()],
            'revenue': [round(float(v), 2) for v in monthly['revenue']],
            'aov': [round(float(v), 2) for v in monthly['aov']],
        }
    except Exception:
        trend_chart = {'labels': [], 'revenue': [], 'aov': []}

    return render_template('dashboard.html',
        order_stats=order_stats,
        customer_count=customer_count,
        clv_summary=clv_summary,
        cluster_summary=cluster_summary,
        model_info=model_info,
        cat_rules_count=cat_rules_count,
        top_bundles=top_bundles,
        cluster_chart=json.dumps(cluster_chart),
        alive_dist=json.dumps(alive_dist),
        bundle_chart=json.dumps(bundle_chart),
        state_chart=json.dumps(state_chart),
        trend_chart=json.dumps(trend_chart),
    )
