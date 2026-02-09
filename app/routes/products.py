import json
from flask import Blueprint, render_template, request
from app.services.db import query_df
from app.services import recommendation_service

products_bp = Blueprint('products', __name__)


@products_bp.route('/products')
def products_index():
    # Get products with most sales for the dropdown
    try:
        top_products = query_df("""
            SELECT product_id, product_category_name_english AS category,
                   orders_count, avg_price
            FROM mart.product_agg
            WHERE orders_count >= 5
            ORDER BY orders_count DESC
            LIMIT 200
        """)
        products = top_products.to_dict('records')
    except Exception:
        products = []

    selected_id = request.args.get('product_id', '')
    product_info = None
    recommendations = []
    rec_chart = '{}'

    if selected_id:
        # Get product info
        try:
            info = query_df("""
                SELECT product_id, product_category_name_english AS category,
                       orders_count, items_sold, buyers_count,
                       revenue_total, avg_price, min_price, max_price
                FROM mart.product_agg
                WHERE product_id = %s
            """, (selected_id,))
            if not info.empty:
                product_info = info.iloc[0].to_dict()
        except Exception:
            pass

        # Get recommendations
        recommendations = recommendation_service.get_product_recommendations(selected_id, top_n=8)

        if recommendations:
            rec_chart = json.dumps({
                'labels': [r.get('category', r['product_id'][:12]) for r in recommendations[:6]],
                'lifts': [r.get('lift', 0) for r in recommendations[:6]],
                'sources': [r.get('source', 'unknown') for r in recommendations[:6]],
            })

    return render_template('products.html',
        products=products,
        selected_id=selected_id,
        product_info=product_info,
        recommendations=recommendations,
        rec_chart=rec_chart,
    )
