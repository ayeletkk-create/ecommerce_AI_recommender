"""Co-Purchase Service — loads FP-Growth rules and co-occurrence at both product and category level."""

import os
import joblib
import pandas as pd

_product_bundle = None
_category_bundle = None
_product_labels = None


def _model_dir():
    return os.environ.get(
        'MODEL_DIR',
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'models'),
    )


def _load_product():
    global _product_bundle
    if _product_bundle is None:
        _product_bundle = joblib.load(os.path.join(_model_dir(), 'copurchase_rules.pkl'))
    return _product_bundle


def _load_category():
    global _category_bundle
    if _category_bundle is None:
        _category_bundle = joblib.load(os.path.join(_model_dir(), 'category_rules.pkl'))
    return _category_bundle


def _load_labels():
    global _product_labels
    if _product_labels is None:
        _product_labels = pd.read_pickle(os.path.join(_model_dir(), 'product_labels.pkl'))
    return _product_labels


def get_product_label(product_id):
    """Get synthetic readable label for a product."""
    labels = _load_labels()
    row = labels[labels['product_id'] == product_id]
    if row.empty:
        return product_id[:16] + '...'
    return row.iloc[0]['label']


def get_product_recommendations(product_id, top_n=5):
    """Get recommended products for a given product_id using rules + co-occurrence."""
    b = _load_product()
    labels = _load_labels()
    results = []

    # 1. Check association rules
    rules = b['rules']
    if len(rules) > 0:
        for _, row in rules.iterrows():
            if product_id in row['antecedents']:
                for cons in row['consequents']:
                    label_row = labels[labels['product_id'] == cons]
                    results.append({
                        'product_id': cons,
                        'label': label_row.iloc[0]['label'] if not label_row.empty else cons[:16],
                        'category': label_row.iloc[0]['category'] if not label_row.empty else 'unknown',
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
                label_row = labels[labels['product_id'] == other]
                results.append({
                    'product_id': other,
                    'label': label_row.iloc[0]['label'] if not label_row.empty else other[:16],
                    'category': label_row.iloc[0]['category'] if not label_row.empty else 'unknown',
                    'source': 'co_occurrence',
                    'lift': round(float(row['lift']), 2),
                    'confidence': 0.0,
                    'co_count': int(row['co_count']),
                })

    results.sort(key=lambda x: x['lift'], reverse=True)
    return results[:top_n]


# === CATEGORY-LEVEL ===

def get_category_recommendations(category, top_n=8):
    """Get recommended categories for a given category using rules + co-occurrence."""
    b = _load_category()
    results = []

    # 1. Check association rules
    rules = b['rules']
    if len(rules) > 0:
        for _, row in rules.iterrows():
            if category in row['antecedents']:
                for cons in row['consequents']:
                    results.append({
                        'category': cons,
                        'source': 'association_rule',
                        'lift': round(float(row['lift']), 2),
                        'confidence': round(float(row['confidence']), 2),
                        'support': round(float(row['support']), 4),
                    })

    # 2. Check co-occurrence
    cooc = b['cooccurrence']
    if len(cooc) > 0:
        matches = cooc[(cooc['category_1'] == category) | (cooc['category_2'] == category)]
        for _, row in matches.iterrows():
            other = row['category_2'] if row['category_1'] == category else row['category_1']
            if not any(r['category'] == other for r in results):
                results.append({
                    'category': other,
                    'source': 'co_occurrence',
                    'lift': round(float(row['lift']), 2),
                    'confidence': 0.0,
                    'co_count': int(row['co_count']),
                })

    results.sort(key=lambda x: x['lift'], reverse=True)
    return results[:top_n]


def get_top_category_bundles(top_n=15):
    """Return top co-occurring category pairs."""
    b = _load_category()
    cooc = b['cooccurrence']
    if len(cooc) == 0:
        return []

    bundles = []
    for _, row in cooc.head(top_n).iterrows():
        bundles.append({
            'category_1': row['category_1'],
            'category_2': row['category_2'],
            'co_count': int(row['co_count']),
            'lift': round(float(row['lift']), 2),
        })
    return bundles


def get_category_list():
    """Return list of categories that appear in category rules."""
    b = _load_category()
    cooc = b['cooccurrence']
    cats = set(cooc['category_1'].tolist() + cooc['category_2'].tolist())
    return sorted(cats)


def get_category_rules_count():
    """Return the number of category association rules."""
    b = _load_category()
    return len(b['rules'])


def get_product_rules_count():
    """Return the number of product association rules."""
    b = _load_product()
    return len(b['rules'])
