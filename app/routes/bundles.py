import json
from flask import Blueprint, render_template, request
from app.services import bundle_builder_service

bundles_bp = Blueprint('bundles', __name__)


@bundles_bp.route('/bundles')
def bundles_index():
    # Get filter params
    tier = request.args.get('tier', '')
    category = request.args.get('category', '')
    price_min = request.args.get('price_min', type=float)
    price_max = request.args.get('price_max', type=float)

    tier_summary = bundle_builder_service.get_tier_summary()
    categories = bundle_builder_service.get_all_categories()

    # Apply filters
    if tier or category or price_min or price_max:
        bundles = bundle_builder_service.filter_bundles(
            tier=tier or None,
            category=category or None,
            price_min=price_min,
            price_max=price_max,
        )
    else:
        bundles = bundle_builder_service.build_all_bundles()

    # Chart: tier distribution
    tier_chart = json.dumps({
        'labels': ['Starter', 'Value', 'Premium'],
        'values': [
            tier_summary['starter']['count'],
            tier_summary['value']['count'],
            tier_summary['premium']['count'],
        ],
        'colors': ['#00b894', '#0984e3', '#6c5ce7'],
    })

    # Chart: top 10 bundles by projected revenue
    top10 = bundles[:10]
    revenue_chart = json.dumps({
        'labels': [f"{b['category_1']} + {b['category_2']}" + (f" + {b['category_3']}" if b.get('category_3') else '') for b in top10],
        'values': [b['projected_monthly_revenue'] for b in top10],
        'lifts': [b['lift'] for b in top10],
    })

    return render_template('bundles.html',
        bundles=bundles,
        tier_summary=tier_summary,
        categories=categories,
        selected_tier=tier,
        selected_category=category,
        selected_price_min=price_min,
        selected_price_max=price_max,
        tier_chart=tier_chart,
        revenue_chart=revenue_chart,
    )
