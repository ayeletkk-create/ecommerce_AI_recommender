import json
from flask import Blueprint, render_template, request
from app.services.db import query_df
from app.services import recommendation_service

customers_bp = Blueprint('customers', __name__)


@customers_bp.route('/customers')
def customers_index():
    # Get repeat customers for dropdown (most orders first)
    try:
        top_customers = query_df("""
            SELECT customer_unique_id, orders_count, total_spend,
                   top_category_english AS top_category
            FROM mart.customer_agg
            WHERE orders_count >= 2
            ORDER BY orders_count DESC, total_spend DESC
            LIMIT 200
        """)
        customers = top_customers.to_dict('records')
    except Exception:
        customers = []

    selected_id = request.args.get('customer_id', '')
    profile = None
    recommendations = []
    category_chart = '{}'

    if selected_id:
        profile = recommendation_service.get_customer_profile(selected_id)
        recommendations = recommendation_service.get_customer_recommendations(selected_id, top_n=5)

        if profile and profile.get('category_preferences'):
            cats = profile['category_preferences'][:8]
            category_chart = json.dumps({
                'labels': [c['category'] for c in cats],
                'values': [int(c['count']) for c in cats],
            })

    return render_template('customers.html',
        customers=customers,
        selected_id=selected_id,
        profile=profile,
        recommendations=recommendations,
        category_chart=category_chart,
    )
