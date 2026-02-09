"""Co-Purchase Service — loads FP-Growth rules and co-occurrence matrix."""

import os
import joblib
import pandas as pd

_bundle = None


def _load():
    global _bundle
    if _bundle is None:
        model_dir = os.environ.get(
            'MODEL_DIR',
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'models'),
        )
        _bundle = joblib.load(os.path.join(model_dir, 'copurchase_rules.pkl'))
    return _bundle


def get_recommendations(product_id, top_n=5):
    """Get recommended products for a given product_id using rules + co-occurrence."""
    b = _load()
    results = []

    # 1. Check association rules
    rules = b['rules']
    if len(rules) > 0:
        for _, row in rules.iterrows():
            if product_id in row['antecedents']:
                for cons in row['consequents']:
                    results.append({
                        'product_id': cons,
                        'source': 'association_rule',
                        'lift': round(float(row['lift']), 2),
                        'confidence': round(float(row['confidence']), 2),
                        'support': round(float(row['support']), 4),
                    })

    # 2. Check co-occurrence matrix
    cooc = b['cooccurrence']
    if len(cooc) > 0:
        matches = cooc[(cooc['product_1'] == product_id) | (cooc['product_2'] == product_id)]
        for _, row in matches.iterrows():
            other = row['product_2'] if row['product_1'] == product_id else row['product_1']
            if not any(r['product_id'] == other for r in results):
                results.append({
                    'product_id': other,
                    'source': 'co_occurrence',
                    'lift': round(float(row['lift']), 2),
                    'confidence': 0.0,
                    'support': 0.0,
                    'co_count': int(row['co_count']),
                })

    # Sort by lift descending
    results.sort(key=lambda x: x['lift'], reverse=True)

    # Enrich with category names
    cats = b['product_categories']
    for r in results:
        cat_row = cats[cats['product_id'] == r['product_id']]
        r['category'] = cat_row.iloc[0]['category'] if not cat_row.empty else 'unknown'

    return results[:top_n]


def get_top_bundles(top_n=10):
    """Return top co-occurring product pairs."""
    b = _load()
    cooc = b['cooccurrence']
    if len(cooc) == 0:
        return []

    cats = b['product_categories']
    bundles = []
    for _, row in cooc.head(top_n).iterrows():
        cat1 = cats[cats['product_id'] == row['product_1']]
        cat2 = cats[cats['product_id'] == row['product_2']]
        bundles.append({
            'product_1': row['product_1'],
            'product_2': row['product_2'],
            'category_1': cat1.iloc[0]['category'] if not cat1.empty else 'unknown',
            'category_2': cat2.iloc[0]['category'] if not cat2.empty else 'unknown',
            'co_count': int(row['co_count']),
            'lift': round(float(row['lift']), 2),
        })
    return bundles


def get_rules_count():
    """Return the number of association rules."""
    b = _load()
    return len(b['rules'])


def get_product_list():
    """Return list of products with categories (for dropdowns)."""
    b = _load()
    cats = b['product_categories']
    return cats.to_dict('records')
