"""CLV Service — loads BG/NBD + Gamma-Gamma predictions and provides lookups."""

import os
import joblib
import numpy as np
import pandas as pd

_predictions = None
_repeat_predictions = None
_bgf_params = None
_ggf_params = None


def _model_dir():
    return os.environ.get(
        'MODEL_DIR',
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'models'),
    )


def _load():
    global _predictions, _repeat_predictions, _bgf_params, _ggf_params
    if _predictions is None:
        md = _model_dir()
        _predictions = pd.read_pickle(os.path.join(md, 'clv_predictions.pkl'))
        _repeat_predictions = pd.read_pickle(os.path.join(md, 'clv_repeat_predictions.pkl'))
        _bgf_params = joblib.load(os.path.join(md, 'clv_bgf_model.pkl'))
        _ggf_params = joblib.load(os.path.join(md, 'clv_ggf_model.pkl'))


def get_customer_clv(customer_id):
    """Get CLV predictions for a specific customer."""
    _load()
    row = _predictions[_predictions.index == customer_id]
    if row.empty:
        # Try matching by customer_unique_id column if index doesn't match
        if 'customer_unique_id' in _predictions.columns:
            row = _predictions[_predictions['customer_unique_id'] == customer_id]
        if row.empty:
            return None

    r = row.iloc[0]
    result = {
        'frequency': int(r['frequency']),
        'recency': float(r['recency']),
        'T': float(r['T']),
        'monetary_value': float(r.get('monetary_value', 0)),
        'p_alive': round(float(r.get('p_alive', 0)), 4),
        'predicted_purchases_90d': round(float(r.get('predicted_purchases_90d', 0)), 2),
    }

    # Add CLV if available (repeat customer)
    repeat_row = _repeat_predictions[_repeat_predictions.index == customer_id]
    if repeat_row.empty and 'customer_unique_id' in _repeat_predictions.columns:
        repeat_row = _repeat_predictions[_repeat_predictions['customer_unique_id'] == customer_id]
    if not repeat_row.empty:
        rr = repeat_row.iloc[0]
        result['expected_avg_profit'] = round(float(rr.get('expected_avg_profit', 0)), 2)
        result['predicted_clv_90d'] = round(float(rr.get('predicted_clv_90d', 0)), 2)

    return result


def get_alive_distribution():
    """Return P(alive) distribution data for histogram."""
    _load()
    p_alive = _predictions['p_alive'].dropna()
    bins = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.01]
    labels = ['0-10%', '10-20%', '20-30%', '30-40%', '40-50%',
              '50-60%', '60-70%', '70-80%', '80-90%', '90-100%']
    counts = pd.cut(p_alive, bins=bins, labels=labels).value_counts().sort_index()
    return {'labels': counts.index.tolist(), 'values': counts.values.tolist()}


def get_clv_summary():
    """Return summary statistics for the dashboard."""
    _load()
    total_customers = len(_predictions)
    repeat_customers = len(_repeat_predictions)
    avg_p_alive = round(float(_predictions['p_alive'].mean()), 4)
    pct_alive = round(100 * float((_predictions['p_alive'] > 0.5).sum()) / total_customers, 1)
    avg_clv_90d = round(float(_repeat_predictions['predicted_clv_90d'].mean()), 2) if 'predicted_clv_90d' in _repeat_predictions.columns else 0
    total_clv_90d = round(float(_repeat_predictions['predicted_clv_90d'].sum()), 0) if 'predicted_clv_90d' in _repeat_predictions.columns else 0

    return {
        'total_customers': total_customers,
        'repeat_customers': repeat_customers,
        'repeat_rate': round(100 * repeat_customers / total_customers, 1),
        'avg_p_alive': avg_p_alive,
        'pct_alive_above_50': pct_alive,
        'avg_clv_90d': avg_clv_90d,
        'total_clv_90d': total_clv_90d,
        'model_type': _bgf_params.get('type', 'unknown'),
    }


def get_at_risk_customers(top_n=20):
    """Return repeat customers with lowest P(alive)."""
    _load()
    repeat = _predictions[_predictions['frequency'] >= 1].copy()
    repeat = repeat.sort_values('p_alive', ascending=True)
    rows = []
    for idx, r in repeat.head(top_n).iterrows():
        customer_id = r.get('customer_unique_id', idx) if 'customer_unique_id' in repeat.columns else idx
        rows.append({
            'customer_id': customer_id,
            'frequency': int(r['frequency']),
            'recency': float(r['recency']),
            'p_alive': round(float(r['p_alive']), 4),
        })
    return rows
