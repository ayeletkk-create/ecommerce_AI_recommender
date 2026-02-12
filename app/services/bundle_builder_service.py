"""Bundle Builder Service — auto-generates optimal product bundles from co-purchase data."""

import pandas as pd
from app.services import copurchase_service
from app.services.db import query_df

_bundles_cache = None
_category_prices = None


def _get_category_prices():
    """Query average prices and stats per category."""
    global _category_prices
    if _category_prices is not None:
        return _category_prices
    try:
        _category_prices = query_df("""
            SELECT product_category_name_english AS category,
                   ROUND(AVG(avg_price)::numeric, 2) AS avg_price,
                   SUM(orders_count) AS total_orders,
                   ROUND(SUM(revenue_total)::numeric, 0) AS total_revenue,
                   COUNT(*) AS product_count
            FROM mart.product_agg
            WHERE product_category_name_english IS NOT NULL
            GROUP BY 1
        """)
        return _category_prices
    except Exception:
        _category_prices = pd.DataFrame()
        return _category_prices


def _get_cluster_category_affinity():
    """Which categories are most popular among repeat customers."""
    try:
        return query_df("""
            SELECT top_category_english AS category,
                   COUNT(*) AS customer_count
            FROM mart.customer_agg
            WHERE orders_count >= 2 AND top_category_english IS NOT NULL
            GROUP BY 1
            ORDER BY customer_count DESC
        """)
    except Exception:
        return pd.DataFrame()


def _find_transitive_third(cat1, cat2, cooc, min_lift=1.3):
    """Find a third category that connects to both cat1 and cat2 via co-occurrence."""
    matches_1 = set()
    matches_2 = set()

    for _, row in cooc.iterrows():
        if row['lift'] < min_lift:
            continue
        a, b = row['category_1'], row['category_2']
        if a == cat1 or b == cat1:
            other = b if a == cat1 else a
            if other != cat2:
                matches_1.add(other)
        if a == cat2 or b == cat2:
            other = b if a == cat2 else a
            if other != cat1:
                matches_2.add(other)

    common = matches_1 & matches_2
    if not common:
        return None

    # Pick the one with highest combined lift
    best = None
    best_lift = 0
    for cat in common:
        lift_sum = 0
        for _, row in cooc.iterrows():
            a, b = row['category_1'], row['category_2']
            if (a == cat or b == cat) and (a in (cat1, cat2) or b in (cat1, cat2)):
                lift_sum += row['lift']
        if lift_sum > best_lift:
            best_lift = lift_sum
            best = cat
    return best


def build_all_bundles():
    """Generate all bundle candidates from co-purchase data."""
    global _bundles_cache
    if _bundles_cache is not None:
        return _bundles_cache

    bundle = copurchase_service._load_category()
    cooc = bundle['cooccurrence']
    prices = _get_category_prices()
    affinity = _get_cluster_category_affinity()

    if len(cooc) == 0 or len(prices) == 0:
        _bundles_cache = []
        return _bundles_cache

    price_map = dict(zip(prices['category'], prices['avg_price'].astype(float)))
    orders_map = dict(zip(prices['category'], prices['total_orders'].astype(int)))

    # Top category among repeat buyers for targeting
    top_repeat_cat = affinity['category'].iloc[0] if len(affinity) > 0 else None

    # Filter viable pairs
    viable = cooc[(cooc['lift'] >= 1.5) & (cooc['co_count'] >= 10)].copy()
    if len(viable) == 0:
        # Relax thresholds
        viable = cooc[(cooc['lift'] >= 1.2) & (cooc['co_count'] >= 5)].copy()

    candidates = []
    for _, row in viable.iterrows():
        cat1, cat2 = row['category_1'], row['category_2']
        p1 = price_map.get(cat1)
        p2 = price_map.get(cat2)
        if p1 is None or p2 is None:
            continue

        combined = float(p1) + float(p2)
        candidates.append({
            'category_1': cat1,
            'category_2': cat2,
            'category_3': None,
            'avg_price_1': round(float(p1), 2),
            'avg_price_2': round(float(p2), 2),
            'avg_price_3': None,
            'combined_price': round(combined, 2),
            'lift': round(float(row['lift']), 2),
            'confidence': round(float(row.get('confidence', 0)), 2) if 'confidence' in row.index else 0,
            'co_count': int(row['co_count']),
            'orders_cat1': orders_map.get(cat1, 0),
            'orders_cat2': orders_map.get(cat2, 0),
            'items_count': 2,
        })

    if not candidates:
        _bundles_cache = []
        return _bundles_cache

    # Sort by combined price for tier assignment
    candidates.sort(key=lambda x: x['combined_price'])
    n = len(candidates)
    p33 = candidates[n // 3]['combined_price'] if n > 3 else candidates[0]['combined_price']
    p66 = candidates[2 * n // 3]['combined_price'] if n > 3 else candidates[-1]['combined_price']

    bundles = []
    for idx, c in enumerate(candidates):
        # Tier assignment
        if c['combined_price'] <= p33:
            tier = 'starter'
            discount_pct = 5
        elif c['combined_price'] <= p66:
            tier = 'value'
            discount_pct = 10
        else:
            tier = 'premium'
            discount_pct = 15
            # Try to find a transitive third category for premium
            third = _find_transitive_third(c['category_1'], c['category_2'], cooc)
            if third and third in price_map:
                c['category_3'] = third
                c['avg_price_3'] = round(float(price_map[third]), 2)
                c['combined_price'] = round(c['combined_price'] + float(price_map[third]), 2)
                c['items_count'] = 3

        bundle_price = round(c['combined_price'] * (1 - discount_pct / 100), 2)
        monthly_volume = round(c['co_count'] / 20, 1)  # 20 months in dataset
        projected_revenue = round(monthly_volume * bundle_price, 2)

        # Determine target audience based on which category is more popular with repeat buyers
        target = 'All Customers'
        if len(affinity) > 0:
            for _, aff_row in affinity.head(20).iterrows():
                if aff_row['category'] in (c['category_1'], c['category_2']):
                    target = f"{aff_row['category']} buyers"
                    break

        bundles.append({
            'bundle_id': f'bundle_{idx + 1:03d}',
            'category_1': c['category_1'],
            'category_2': c['category_2'],
            'category_3': c['category_3'],
            'avg_price_1': c['avg_price_1'],
            'avg_price_2': c['avg_price_2'],
            'avg_price_3': c['avg_price_3'],
            'combined_price': c['combined_price'],
            'bundle_price': bundle_price,
            'discount_pct': discount_pct,
            'lift': c['lift'],
            'co_count': c['co_count'],
            'items_count': c['items_count'],
            'estimated_monthly_volume': monthly_volume,
            'projected_monthly_revenue': projected_revenue,
            'target_audience': target,
            'tier': tier,
        })

    # Sort by projected revenue descending
    bundles.sort(key=lambda x: x['projected_monthly_revenue'], reverse=True)
    _bundles_cache = bundles
    return bundles


def get_tier_summary():
    """Return counts and averages per tier."""
    bundles = build_all_bundles()
    summary = {}
    for tier in ('starter', 'value', 'premium'):
        tier_bundles = [b for b in bundles if b['tier'] == tier]
        if tier_bundles:
            summary[tier] = {
                'count': len(tier_bundles),
                'avg_price': round(sum(b['bundle_price'] for b in tier_bundles) / len(tier_bundles), 2),
                'total_projected_revenue': round(sum(b['projected_monthly_revenue'] for b in tier_bundles), 2),
            }
        else:
            summary[tier] = {'count': 0, 'avg_price': 0, 'total_projected_revenue': 0}

    summary['total'] = {
        'count': len(bundles),
        'total_projected_revenue': round(sum(b['projected_monthly_revenue'] for b in bundles), 2),
    }
    return summary


def filter_bundles(tier=None, category=None, price_min=None, price_max=None):
    """Filter bundles by criteria."""
    bundles = build_all_bundles()
    result = bundles

    if tier:
        result = [b for b in result if b['tier'] == tier]

    if category:
        result = [b for b in result if category in (b['category_1'], b['category_2'], b.get('category_3'))]

    if price_min is not None:
        result = [b for b in result if b['bundle_price'] >= price_min]

    if price_max is not None:
        result = [b for b in result if b['bundle_price'] <= price_max]

    return result


def get_all_categories():
    """Return sorted list of categories that appear in bundles."""
    bundles = build_all_bundles()
    cats = set()
    for b in bundles:
        cats.add(b['category_1'])
        cats.add(b['category_2'])
        if b.get('category_3'):
            cats.add(b['category_3'])
    return sorted(cats)
