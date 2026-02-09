"""Cluster Service — loads K-Means model and provides cluster lookups."""

import os
import joblib
import numpy as np
import pandas as pd

_bundle = None


def _load():
    global _bundle
    if _bundle is None:
        model_dir = os.environ.get(
            'MODEL_DIR',
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'models'),
        )
        _bundle = joblib.load(os.path.join(model_dir, 'cluster_model.pkl'))
    return _bundle


def get_cluster_summary():
    """Return cluster profiles with names and stats."""
    b = _load()
    profiles = b['cluster_profiles'].copy()
    profiles['name'] = profiles.index.map(b['cluster_names'])
    return profiles.reset_index()


def assign_cluster(recency, frequency, monetary):
    """Assign a single customer to a cluster given RFM values."""
    b = _load()
    scaled = b['scaler'].transform([[recency, frequency, monetary]])
    cluster_id = int(b['kmeans'].predict(scaled)[0])
    return {
        'cluster_id': cluster_id,
        'cluster_name': b['cluster_names'].get(cluster_id, f'Cluster {cluster_id}'),
    }


def get_customer_cluster(customer_unique_id):
    """Look up a customer's cluster from pre-computed RFM data."""
    b = _load()
    model_dir = os.environ.get(
        'MODEL_DIR',
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'models'),
    )
    all_rfm = pd.read_pickle(os.path.join(model_dir, 'all_customers_rfm.pkl'))
    row = all_rfm[all_rfm['customer_unique_id'] == customer_unique_id]
    if row.empty:
        return None

    r = row.iloc[0]
    result = assign_cluster(r['recency'], r['frequency'], r['monetary'])
    result['recency'] = float(r['recency'])
    result['frequency'] = int(r['frequency'])
    result['monetary'] = float(r['monetary'])
    return result


def get_model_info():
    """Return model metadata."""
    b = _load()
    return {
        'best_k': b['best_k'],
        'silhouette_score': round(b['silhouette_score'], 4),
    }
