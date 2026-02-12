"""Actions Service — generates prioritized business action plans from all model outputs."""

import pandas as pd
from app.services import copurchase_service, cluster_service, clv_service, marketplace_service
from app.services.db import query_df

_DATASET_MONTHS = 20  # approximate months of data in the Olist dataset


def generate_all_actions():
    """Generate all action plans grouped by type."""
    return {
        'winback': _generate_winback_actions(),
        'bundles': _generate_bundle_actions(),
        'cluster_strategies': _generate_cluster_strategies(),
        'category_opportunities': _generate_category_actions(),
        'delivery_improvements': _generate_delivery_actions(),
    }


def get_action_summary(data):
    """Compute summary KPIs from generated actions."""
    all_actions = []
    by_type = {}
    for action_type, actions in data.items():
        by_type[action_type] = {
            'count': len(actions),
            'total_impact': sum(a.get('estimated_impact_brl', 0) for a in actions),
        }
        all_actions.extend(actions)

    priority_counts = {}
    for a in all_actions:
        p = a.get('priority', 'Low')
        priority_counts[p] = priority_counts.get(p, 0) + 1

    quick_wins = sum(1 for a in all_actions if a.get('priority') in ('High', 'Medium') and a.get('effort') == 'Low')

    return {
        'total_actions': len(all_actions),
        'total_impact': round(sum(a.get('estimated_impact_brl', 0) for a in all_actions), 0),
        'priority_counts': priority_counts,
        'quick_wins': quick_wins,
        'by_type': by_type,
    }


def _priority(impact_brl, high_threshold=5000, med_threshold=1000):
    if impact_brl >= high_threshold:
        return 'High'
    elif impact_brl >= med_threshold:
        return 'Medium'
    return 'Low'


# ── Win-Back Actions ──────────────────────────────────────────

def _generate_winback_actions():
    """Find at-risk repeat customers and group into campaign-level actions."""
    try:
        clv_service._load()
        preds = clv_service._predictions
        repeat_preds = clv_service._repeat_predictions

        # Filter repeat customers with low P(alive)
        at_risk = preds[(preds['frequency'] >= 1) & (preds['p_alive'] >= 0.15) & (preds['p_alive'] <= 0.40)].copy()
        if len(at_risk) == 0:
            # Relax thresholds
            at_risk = preds[(preds['frequency'] >= 1) & (preds['p_alive'] <= 0.50)].copy()

        if len(at_risk) == 0:
            return []

        # Get their CLV predictions
        at_risk_ids = set(at_risk.index.tolist())
        repeat_with_clv = repeat_preds[repeat_preds.index.isin(at_risk_ids)]

        # Get top categories for these customers
        try:
            customer_cats = query_df("""
                SELECT customer_unique_id, top_category_english
                FROM mart.customer_agg
                WHERE orders_count >= 2 AND top_category_english IS NOT NULL
            """)
            cat_map = dict(zip(customer_cats['customer_unique_id'], customer_cats['top_category_english']))
        except Exception:
            cat_map = {}

        # Group by category
        category_groups = {}
        for cid in at_risk.index:
            cat = cat_map.get(cid, 'unknown')
            if cat == 'unknown':
                continue
            if cat not in category_groups:
                category_groups[cat] = {'count': 0, 'total_clv': 0, 'avg_p_alive': 0, 'p_alive_sum': 0}
            category_groups[cat]['count'] += 1
            clv_val = float(repeat_with_clv.loc[cid, 'predicted_clv_90d']) if cid in repeat_with_clv.index else 0
            category_groups[cat]['total_clv'] += clv_val
            category_groups[cat]['p_alive_sum'] += float(at_risk.loc[cid, 'p_alive'])

        actions = []
        reactivation_rate = 0.10  # conservative 10%

        for cat, stats in sorted(category_groups.items(), key=lambda x: x[1]['total_clv'], reverse=True):
            if stats['count'] < 3:
                continue
            avg_p = stats['p_alive_sum'] / stats['count']
            impact = round(stats['total_clv'] * reactivation_rate, 0)
            avg_clv = round(stats['total_clv'] / stats['count'], 2) if stats['count'] > 0 else 0

            actions.append({
                'type': 'winback',
                'priority': _priority(impact),
                'title': f'Win-back: {cat} customers',
                'description': f"{stats['count']} repeat customers with P(alive) 15-40% and avg CLV R${avg_clv:,.0f}. "
                               f"Send personalized email with 15% discount on {cat} products.",
                'affected_customers': stats['count'],
                'estimated_impact_brl': impact,
                'effort': 'Low',
                'confidence': round(avg_p * 100, 0),
                'category': cat,
            })

        return actions[:15]  # top 15

    except Exception:
        return []


# ── Bundle Promotion Actions ──────────────────────────────────

def _generate_bundle_actions():
    """Find high-lift co-purchase pairs that should be promoted as bundles."""
    try:
        bundle = copurchase_service._load_category()
        cooc = bundle['cooccurrence']
        if len(cooc) == 0:
            return []

        # Get prices
        prices_df = query_df("""
            SELECT product_category_name_english AS category,
                   ROUND(AVG(avg_price)::numeric, 2) AS avg_price
            FROM mart.product_agg
            WHERE product_category_name_english IS NOT NULL
            GROUP BY 1
        """)
        price_map = dict(zip(prices_df['category'], prices_df['avg_price'].astype(float)))

        # Current AOV
        try:
            mkpi = marketplace_service.get_marketplace_kpis()
            current_aov = float(mkpi.get('avg_order_value', 142))
        except Exception:
            current_aov = 142.0

        viable = cooc[cooc['lift'] >= 1.5].copy()
        viable = viable.sort_values('lift', ascending=False)

        actions = []
        adoption_rate = 0.15  # 15% of eligible orders adopt the bundle

        for _, row in viable.head(20).iterrows():
            cat1, cat2 = row['category_1'], row['category_2']
            p1 = price_map.get(cat1, 0)
            p2 = price_map.get(cat2, 0)
            if p1 == 0 or p2 == 0:
                continue

            bundle_price = (p1 + p2) * 0.90  # 10% discount
            aov_uplift = bundle_price - current_aov
            monthly_co = row['co_count'] / _DATASET_MONTHS
            impact = round(monthly_co * max(aov_uplift, 0) * adoption_rate, 0)

            co_count = int(row['co_count'])
            lift = float(row['lift'])
            priority = 'High' if lift >= 3.0 and co_count >= 50 else ('Medium' if lift >= 2.0 else 'Low')

            actions.append({
                'type': 'bundle',
                'priority': priority,
                'title': f'Bundle: {cat1} + {cat2}',
                'description': f"Lift {lift:.1f} — {co_count} historical co-purchases. "
                               f"Bundle price R${bundle_price:,.0f} (10% off R${(p1 + p2):,.0f}). "
                               f"AOV uplift: R${max(aov_uplift, 0):,.0f}.",
                'affected_orders': round(monthly_co),
                'estimated_impact_brl': max(impact, 0),
                'effort': 'Low',
                'confidence': round(min(lift / 5 * 100, 100), 0),
                'lift': lift,
                'co_count': co_count,
            })

        actions.sort(key=lambda x: x['estimated_impact_brl'], reverse=True)
        return actions[:15]

    except Exception:
        return []


# ── Cluster Strategies ────────────────────────────────────────

def _generate_cluster_strategies():
    """Generate strategy recommendations for each customer cluster."""
    try:
        profiles = cluster_service.get_cluster_summary()
        if profiles is None or len(profiles) == 0:
            return []

        strategy_map = {
            'Champions': {
                'strategy': 'VIP loyalty program with exclusive early access to new categories and personalized product curation.',
                'effort': 'High',
                'growth_rate': 0.10,
            },
            'Loyal': {
                'strategy': 'Upsell to higher-value products and cross-sell complementary categories. Offer bundle deals.',
                'effort': 'Medium',
                'growth_rate': 0.12,
            },
            'Potential Loyal': {
                'strategy': 'Increase purchase frequency with targeted promotions and bundle offers. Time-limited discounts.',
                'effort': 'Medium',
                'growth_rate': 0.15,
            },
            'At Risk': {
                'strategy': 'Urgent re-engagement campaign. Personalized win-back email with exclusive discount and best-seller recommendations.',
                'effort': 'Low',
                'growth_rate': 0.08,
            },
            'Hibernating': {
                'strategy': 'Low-cost reactivation email sequence with trending products. Accept lower conversion rate.',
                'effort': 'Low',
                'growth_rate': 0.05,
            },
            'New Customers': {
                'strategy': 'Welcome series with educational content and first-purchase incentives. Guide toward second purchase.',
                'effort': 'Medium',
                'growth_rate': 0.20,
            },
        }

        actions = []
        for _, row in profiles.iterrows():
            name = row.get('name', f"Cluster {row.get('cluster', '?')}")
            size = int(row.get('size', 0))
            avg_monetary = float(row.get('avg_monetary', 0))

            config = strategy_map.get(name, {
                'strategy': 'Monitor and analyze this segment for specific opportunities.',
                'effort': 'Low',
                'growth_rate': 0.05,
            })

            impact = round(size * avg_monetary * config['growth_rate'], 0)
            priority = 'High' if name in ('Champions', 'At Risk') else 'Medium'

            actions.append({
                'type': 'cluster_strategy',
                'priority': priority,
                'title': f'{name} — {size:,} customers',
                'description': config['strategy'],
                'affected_customers': size,
                'estimated_impact_brl': impact,
                'effort': config['effort'],
                'confidence': 80,
                'cluster_name': name,
                'avg_monetary': avg_monetary,
                'avg_recency': float(row.get('avg_recency', 0)),
                'avg_frequency': float(row.get('avg_frequency', 0)),
            })

        actions.sort(key=lambda x: x['estimated_impact_brl'], reverse=True)
        return actions

    except Exception:
        return []


# ── Category Opportunities ────────────────────────────────────

def _generate_category_actions():
    """Identify growing and declining categories with recommendations."""
    try:
        cat_growth = marketplace_service.get_category_growth()
        growing = cat_growth.get('growing', [])
        declining = cat_growth.get('declining', [])

        actions = []

        for cat in growing[:8]:
            growth_pct = float(cat.get('growth_pct', 0))
            rev_after = float(cat.get('rev_after', 0))
            impact = round(rev_after * 0.10, 0)  # 10% capture of growth

            actions.append({
                'type': 'category_opportunity',
                'priority': 'High' if growth_pct > 100 else 'Medium',
                'title': f'Invest in: {cat["category"]}',
                'description': f"+{growth_pct:.0f}% growth — expanding demand. "
                               f"Recruit sellers, expand product range, and increase marketing spend.",
                'affected_orders': 0,
                'estimated_impact_brl': impact,
                'effort': 'Medium',
                'confidence': 70,
                'growth_pct': growth_pct,
                'direction': 'growing',
            })

        for cat in declining[:5]:
            growth_pct = float(cat.get('growth_pct', 0))
            rev_after = float(cat.get('rev_after', 0))
            impact = round(abs(rev_after * growth_pct / 100) * 0.20, 0)  # 20% recovery

            actions.append({
                'type': 'category_opportunity',
                'priority': 'Medium' if growth_pct < -30 else 'Low',
                'title': f'Investigate: {cat["category"]}',
                'description': f"{growth_pct:.0f}% decline — check seller activity, pricing, and competition. "
                               f"Consider promotional campaign or strategic sunsetting.",
                'affected_orders': 0,
                'estimated_impact_brl': impact,
                'effort': 'Low',
                'confidence': 50,
                'growth_pct': growth_pct,
                'direction': 'declining',
            })

        return actions

    except Exception:
        return []


# ── Delivery Improvements ─────────────────────────────────────

def _generate_delivery_actions():
    """Flag states with slow delivery and estimate improvement impact."""
    try:
        delivery = marketplace_service.get_delivery_by_state()
        geo_aov = marketplace_service.get_geo_aov()
        if not delivery:
            return []

        # Build revenue map
        rev_map = {g['state']: float(g.get('revenue', 0)) for g in geo_aov}

        # National average for benchmarking
        avg_days = sum(float(d['avg_days']) for d in delivery) / len(delivery)

        actions = []
        for d in delivery:
            if float(d['avg_days']) < 20:
                continue  # Only flag slow states

            state = d['state']
            orders = int(d['orders'])
            state_avg = float(d['avg_days'])
            p90 = float(d['p90_days'])
            revenue = rev_map.get(state, 0)

            # Faster delivery → higher repeat rate → more revenue
            # Conservative estimate: each day saved = 0.5% repeat rate improvement
            days_to_save = state_avg - avg_days
            repeat_rate_improvement = days_to_save * 0.005
            impact = round(revenue * repeat_rate_improvement, 0)

            actions.append({
                'type': 'delivery_improvement',
                'priority': 'High' if state_avg >= 25 else 'Medium',
                'title': f'Fix delivery: {state}',
                'description': f"Avg {state_avg:.0f} days (P90: {p90:.0f} days) vs national avg {avg_days:.0f} days. "
                               f"{orders:,} orders affected. Consider regional distribution hub or carrier partnership.",
                'affected_orders': orders,
                'estimated_impact_brl': max(impact, 0),
                'effort': 'High',
                'confidence': 60,
                'state': state,
                'avg_days': state_avg,
                'p90_days': p90,
                'benchmark': round(avg_days, 1),
            })

        actions.sort(key=lambda x: x['estimated_impact_brl'], reverse=True)
        return actions[:10]

    except Exception:
        return []
