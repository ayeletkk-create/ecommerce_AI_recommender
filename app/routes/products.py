import json
from flask import Blueprint, render_template, request
from app.services import copurchase_service, recommendation_service

products_bp = Blueprint('products', __name__)


@products_bp.route('/products')
def products_index():
    # Get all categories for the dropdown
    categories = copurchase_service.get_category_list()

    selected_cat = request.args.get('category', '')
    selected_product = request.args.get('product_id', '')
    cat_recs = []
    cat_products = []
    product_recs = []
    rec_chart = '{}'

    if selected_cat:
        # Category-level recommendations
        cat_recs = recommendation_service.get_category_recommendations(selected_cat, top_n=10)
        # Top products in selected category
        cat_products = recommendation_service.get_category_products(selected_cat, top_n=10)

        if cat_recs:
            rec_chart = json.dumps({
                'labels': [r['category'] for r in cat_recs[:8]],
                'lifts': [r['lift'] for r in cat_recs[:8]],
                'sources': [r.get('source', 'unknown') for r in cat_recs[:8]],
            })

    if selected_product:
        # Product-level drill-down
        product_recs = recommendation_service.get_product_recommendations(selected_product, top_n=5)

    return render_template('products.html',
        categories=categories,
        selected_cat=selected_cat,
        selected_product=selected_product,
        cat_recs=cat_recs,
        cat_products=cat_products,
        product_recs=product_recs,
        rec_chart=rec_chart,
    )
