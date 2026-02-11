import json
from flask import Blueprint, render_template
from app.services import marketplace_service

marketplace_bp = Blueprint('marketplace', __name__)


@marketplace_bp.route('/marketplace')
def marketplace_index():
    mkpi = marketplace_service.get_marketplace_kpis()
    skpi = marketplace_service.get_seller_kpis()
    concentration = marketplace_service.get_seller_concentration()
    tenure = marketplace_service.get_seller_tenure()
    cat_growth = marketplace_service.get_category_growth()
    delivery = marketplace_service.get_delivery_by_state()
    geo_aov = marketplace_service.get_geo_aov()
    top_cats = marketplace_service.get_top_categories(10)
    monthly = marketplace_service.get_monthly_gmv()

    # Chart data: seller concentration
    concentration_chart = json.dumps(concentration)

    # Chart data: category growth (top 10 growing)
    growing = cat_growth.get('growing', [])[:10]
    growth_chart = json.dumps({
        'labels': [g['category'] for g in growing],
        'values': [g['growth_pct'] for g in growing],
    })

    # Chart data: category decline (top 10 declining)
    declining = cat_growth.get('declining', [])[:10]
    decline_chart = json.dumps({
        'labels': [d['category'] for d in declining],
        'values': [d['growth_pct'] for d in declining],
    })

    # Chart data: delivery by state
    delivery_chart = json.dumps({
        'labels': [d['state'] for d in delivery[:15]],
        'avg': [float(d['avg_days']) for d in delivery[:15]],
        'p90': [float(d['p90_days']) for d in delivery[:15]],
    })

    # Chart data: geo AOV
    geo_chart = json.dumps({
        'labels': [g['state'] for g in geo_aov[:15]],
        'aov': [float(g['aov']) for g in geo_aov[:15]],
        'orders': [int(g['orders']) for g in geo_aov[:15]],
    })

    # Chart data: top categories
    top_cats_chart = json.dumps({
        'labels': [c['category'] for c in top_cats],
        'revenue': [float(c['revenue']) for c in top_cats],
        'pct': [float(c['pct_revenue']) for c in top_cats],
    })

    # Chart data: monthly GMV
    monthly_chart = json.dumps(monthly)

    # Chart data: seller tenure
    tenure_chart = json.dumps({
        'labels': [t['tenure'] for t in tenure],
        'sellers': [int(t['sellers']) for t in tenure],
        'avg_orders': [float(t['avg_orders']) for t in tenure],
    })

    return render_template('marketplace.html',
        mkpi=mkpi,
        skpi=skpi,
        concentration=concentration,
        tenure=tenure,
        cat_growth=cat_growth,
        delivery=delivery,
        geo_aov=geo_aov,
        top_cats=top_cats,
        concentration_chart=concentration_chart,
        growth_chart=growth_chart,
        decline_chart=decline_chart,
        delivery_chart=delivery_chart,
        geo_chart=geo_chart,
        top_cats_chart=top_cats_chart,
        monthly_chart=monthly_chart,
        tenure_chart=tenure_chart,
    )
