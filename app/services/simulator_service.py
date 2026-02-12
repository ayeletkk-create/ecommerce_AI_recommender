"""Simulator Service — what-if revenue projections using existing model outputs."""

from app.services import copurchase_service, clv_service, cluster_service, marketplace_service
from app.services.db import query_df

_DATASET_MONTHS = 20
_category_prices_cache = None


def _get_category_prices():
    global _category_prices_cache
    if _category_prices_cache is not None:
        return _category_prices_cache
    try:
        df = query_df("""
            SELECT product_category_name_english AS category,
                   ROUND(AVG(avg_price)::numeric, 2) AS avg_price
            FROM mart.product_agg
            WHERE product_category_name_english IS NOT NULL
            GROUP BY 1
        """)
        _category_prices_cache = dict(zip(df['category'], df['avg_price'].astype(float)))
    except Exception:
        _category_prices_cache = {}
    return _category_prices_cache


def get_simulator_defaults():
    """Return default values for all simulator inputs."""
    try:
        mkpi = marketplace_service.get_marketplace_kpis()
        current_aov = float(mkpi.get('avg_order_value', 142))
    except Exception:
        current_aov = 142.0

    return {
        'current_aov': round(current_aov, 2),
        'default_discount': 10,
        'default_p_alive_min': 15,
        'default_p_alive_max': 40,
        'default_reactivation_rate': 10,
        'default_aov_increase': 10,
        'default_budget': 10000,
    }


# ── Bundle Promotion Simulator ────────────────────────────────

def simulate_bundle_promotion(category_1, category_2, discount_pct):
    """Simulate the revenue impact of a bundle promotion between two categories."""
    bundle = copurchase_service._load_category()
    cooc = bundle['cooccurrence']
    prices = _get_category_prices()

    p1 = prices.get(category_1, 0)
    p2 = prices.get(category_2, 0)
    if p1 == 0 or p2 == 0:
        return {'error': f'Price data not found for one or both categories.'}

    combined_price = p1 + p2
    bundle_price = round(combined_price * (1 - discount_pct / 100), 2)

    # Find co-occurrence data
    pair = cooc[
        ((cooc['category_1'] == category_1) & (cooc['category_2'] == category_2)) |
        ((cooc['category_1'] == category_2) & (cooc['category_2'] == category_1))
    ]

    if len(pair) == 0:
        co_count = 0
        lift = 1.0
    else:
        co_count = int(pair.iloc[0]['co_count'])
        lift = float(pair.iloc[0]['lift'])

    try:
        mkpi = marketplace_service.get_marketplace_kpis()
        current_aov = float(mkpi.get('avg_order_value', 142))
    except Exception:
        current_aov = 142.0

    baseline_monthly = co_count / _DATASET_MONTHS
    adoption_multiplier = 1 + (discount_pct / 10)
    projected_monthly = round(baseline_monthly * adoption_multiplier, 1)
    additional_orders = round(projected_monthly - baseline_monthly, 1)
    aov_increase = round(bundle_price - current_aov, 2)
    monthly_revenue_impact = round(projected_monthly * bundle_price - baseline_monthly * current_aov, 0)
    annual_revenue_impact = round(monthly_revenue_impact * 12, 0)

    # Sensitivity data: vary discount from 5% to 30%
    sensitivity_discounts = list(range(5, 35, 5))
    sensitivity_revenue = []
    for d in sensitivity_discounts:
        bp = combined_price * (1 - d / 100)
        am = 1 + (d / 10)
        pm = baseline_monthly * am
        rev = round(pm * bp - baseline_monthly * current_aov, 0)
        sensitivity_revenue.append(rev)

    return {
        'category_1': category_1,
        'category_2': category_2,
        'avg_price_1': round(p1, 2),
        'avg_price_2': round(p2, 2),
        'combined_price': round(combined_price, 2),
        'bundle_price': bundle_price,
        'discount_pct': discount_pct,
        'historical_co_count': co_count,
        'lift': round(lift, 2),
        'baseline_monthly_bundles': round(baseline_monthly, 1),
        'projected_monthly_bundles': projected_monthly,
        'additional_monthly_orders': additional_orders,
        'aov_increase': aov_increase,
        'current_aov': current_aov,
        'monthly_revenue_impact': monthly_revenue_impact,
        'annual_revenue_impact': annual_revenue_impact,
        'chart_data': {
            'discount_pcts': sensitivity_discounts,
            'projected_revenue': sensitivity_revenue,
        },
    }


# ── Win-Back Campaign Simulator ───────────────────────────────

def simulate_winback_campaign(p_alive_min, p_alive_max, reactivation_rate_pct):
    """Simulate revenue recovery from a win-back campaign."""
    clv_service._load()
    preds = clv_service._predictions
    repeat_preds = clv_service._repeat_predictions

    # Filter customers
    target = preds[
        (preds['frequency'] >= 1) &
        (preds['p_alive'] >= p_alive_min) &
        (preds['p_alive'] <= p_alive_max)
    ]
    target_count = len(target)

    if target_count == 0:
        return {
            'target_customers': 0,
            'avg_clv': 0,
            'total_clv_at_risk': 0,
            'recovered_revenue': 0,
            'cost_estimate': 0,
            'roi_pct': 0,
            'p_alive_min': p_alive_min,
            'p_alive_max': p_alive_max,
            'reactivation_rate_pct': reactivation_rate_pct,
            'chart_data': {'reactivation_rates': [], 'recovered_revenue': [], 'roi': []},
        }

    # Get CLV values
    target_ids = set(target.index.tolist())
    repeat_with_clv = repeat_preds[repeat_preds.index.isin(target_ids)]

    if len(repeat_with_clv) > 0 and 'predicted_clv_90d' in repeat_with_clv.columns:
        total_clv = float(repeat_with_clv['predicted_clv_90d'].sum())
        avg_clv = float(repeat_with_clv['predicted_clv_90d'].mean())
    else:
        # Fallback: use monetary_value
        total_clv = float(target['monetary_value'].sum()) if 'monetary_value' in target.columns else 0
        avg_clv = total_clv / target_count if target_count > 0 else 0

    recovered = round(total_clv * (reactivation_rate_pct / 100), 0)
    cost = round(target_count * 2.50, 0)  # R$2.50 per email
    roi = round((recovered - cost) / cost * 100, 1) if cost > 0 else 0

    # Sensitivity: vary reactivation rate
    rates = list(range(5, 35, 5))
    sensitivity_revenue = [round(total_clv * (r / 100), 0) for r in rates]
    sensitivity_roi = [round((total_clv * (r / 100) - cost) / cost * 100, 1) if cost > 0 else 0 for r in rates]

    return {
        'target_customers': target_count,
        'avg_clv': round(avg_clv, 2),
        'total_clv_at_risk': round(total_clv, 0),
        'recovered_revenue': recovered,
        'cost_estimate': cost,
        'roi_pct': roi,
        'p_alive_min': p_alive_min,
        'p_alive_max': p_alive_max,
        'reactivation_rate_pct': reactivation_rate_pct,
        'chart_data': {
            'reactivation_rates': rates,
            'recovered_revenue': sensitivity_revenue,
            'roi': sensitivity_roi,
        },
    }


# ── AOV Growth Simulator ──────────────────────────────────────

def simulate_aov_growth(target_increase_pct):
    """Determine which bundles are needed to hit a target AOV increase."""
    try:
        mkpi = marketplace_service.get_marketplace_kpis()
        current_aov = float(mkpi.get('avg_order_value', 142))
        total_orders = int(mkpi.get('total_orders', 99000))
    except Exception:
        current_aov = 142.0
        total_orders = 99000

    target_aov = round(current_aov * (1 + target_increase_pct / 100), 2)
    aov_gap = round(target_aov - current_aov, 2)
    monthly_orders = total_orders / _DATASET_MONTHS

    # Get top category bundles
    bundles = copurchase_service.get_top_category_bundles(20)
    prices = _get_category_prices()

    recommended = []
    cumulative_impact = 0

    for b in bundles:
        p1 = prices.get(b['category_1'], 0)
        p2 = prices.get(b['category_2'], 0)
        if p1 == 0 or p2 == 0:
            continue

        bundle_price = (p1 + p2) * 0.90
        aov_uplift = bundle_price - current_aov
        if aov_uplift <= 0:
            continue

        monthly_co = b['co_count'] / _DATASET_MONTHS
        # How much does this bundle contribute to overall AOV?
        contribution = (monthly_co * aov_uplift) / monthly_orders
        cumulative_impact += contribution

        recommended.append({
            'categories': f"{b['category_1']} + {b['category_2']}",
            'lift': round(float(b['lift']), 2),
            'bundle_price': round(bundle_price, 2),
            'aov_uplift': round(aov_uplift, 2),
            'monthly_co_purchases': round(monthly_co, 1),
            'contribution_to_aov': round(contribution, 2),
            'feasibility': round(min(float(b['lift']) / 5 * 100, 100), 0),
        })

    monthly_revenue_impact = round(cumulative_impact * monthly_orders, 0)
    annual_revenue_impact = round(monthly_revenue_impact * 12, 0)

    return {
        'current_aov': current_aov,
        'target_aov': target_aov,
        'aov_gap': aov_gap,
        'target_increase_pct': target_increase_pct,
        'cumulative_aov_impact': round(cumulative_impact, 2),
        'achievable': cumulative_impact >= aov_gap,
        'recommended_bundles': recommended[:10],
        'monthly_revenue_impact': monthly_revenue_impact,
        'annual_revenue_impact': annual_revenue_impact,
        'chart_data': {
            'labels': [r['categories'] for r in recommended[:10]],
            'aov_uplift': [r['aov_uplift'] for r in recommended[:10]],
            'feasibility': [r['feasibility'] for r in recommended[:10]],
        },
    }


# ── Cluster Investment Simulator ──────────────────────────────

def simulate_cluster_investment(cluster_id, budget_brl):
    """Model customer upgrades from one cluster to the next with a given budget."""
    profiles = cluster_service.get_cluster_summary()
    if profiles is None or len(profiles) == 0:
        return {'error': 'No cluster data available.'}

    profiles = profiles.sort_values('avg_monetary', ascending=True).reset_index(drop=True)

    # Find the selected cluster
    target_row = profiles[profiles['cluster'] == cluster_id]
    if len(target_row) == 0:
        target_row = profiles.iloc[[0]]

    current = target_row.iloc[0]
    current_name = current.get('name', f'Cluster {cluster_id}')
    current_size = int(current.get('size', 0))
    avg_monetary = float(current.get('avg_monetary', 0))

    if current_size == 0:
        return {'error': 'Empty cluster.'}

    # Find the next higher cluster by monetary value
    current_idx = profiles.index[profiles['cluster'] == cluster_id].tolist()
    if current_idx:
        idx = current_idx[0]
        if idx < len(profiles) - 1:
            next_cluster = profiles.iloc[idx + 1]
        else:
            next_cluster = profiles.iloc[idx]  # already the top
    else:
        next_cluster = profiles.iloc[-1]

    next_name = next_cluster.get('name', 'Next Tier')
    next_monetary = float(next_cluster.get('avg_monetary', avg_monetary))
    clv_increase_per_customer = next_monetary - avg_monetary

    cost_per_customer = budget_brl / current_size if current_size > 0 else 0
    conversion_rate = min(0.30, cost_per_customer / max(avg_monetary, 1) * 0.5)
    customers_upgraded = round(current_size * conversion_rate)
    projected_clv_increase = round(customers_upgraded * clv_increase_per_customer, 0)
    roi = round((projected_clv_increase - budget_brl) / budget_brl * 100, 1) if budget_brl > 0 else 0

    # Sensitivity: vary budget
    budgets = [1000, 5000, 10000, 20000, 50000, 100000]
    sensitivity_upgraded = []
    sensitivity_roi = []
    for b in budgets:
        cpc = b / current_size if current_size > 0 else 0
        cr = min(0.30, cpc / max(avg_monetary, 1) * 0.5)
        cu = round(current_size * cr)
        pci = cu * clv_increase_per_customer
        r = round((pci - b) / b * 100, 1) if b > 0 else 0
        sensitivity_upgraded.append(cu)
        sensitivity_roi.append(r)

    return {
        'cluster_id': cluster_id,
        'cluster_name': current_name,
        'cluster_size': current_size,
        'avg_monetary': round(avg_monetary, 2),
        'budget': budget_brl,
        'cost_per_customer': round(cost_per_customer, 2),
        'target_cluster_name': next_name,
        'target_avg_monetary': round(next_monetary, 2),
        'clv_increase_per_customer': round(clv_increase_per_customer, 2),
        'conversion_rate': round(conversion_rate * 100, 1),
        'customers_upgraded': customers_upgraded,
        'projected_clv_increase': projected_clv_increase,
        'roi_pct': roi,
        'chart_data': {
            'budgets': budgets,
            'customers_upgraded': sensitivity_upgraded,
            'roi': sensitivity_roi,
        },
    }
