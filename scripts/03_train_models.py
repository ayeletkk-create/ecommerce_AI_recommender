"""
Model Training Script
Trains all ML models using features from 02_feature_engineering.py:
  1. K-Means clustering (RFM-based)
  2. Co-purchase analysis (FP-Growth + co-occurrence)
  3. CLV + Alive probability (BG/NBD + Gamma-Gamma)
Saves trained models as .pkl files to models/ directory.
"""

import os
import sys
import warnings
import numpy as np
import pandas as pd
import joblib
from itertools import combinations

warnings.filterwarnings('ignore')

MODEL_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'models')


def train_clustering():
    """Train RFM-based K-Means clustering model."""
    print('\n=== 1. Customer Clustering (RFM + K-Means) ===')
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import silhouette_score

    rfm = pd.read_pickle(os.path.join(MODEL_DIR, 'rfm_features.pkl'))
    features = rfm[['recency', 'frequency', 'monetary']].values

    # Scale features
    scaler = StandardScaler()
    scaled = scaler.fit_transform(features)

    # Find optimal K using silhouette score
    print('  Testing K from 2 to 8...')
    results = []
    for k in range(2, 9):
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(scaled)
        sil = silhouette_score(scaled, labels)
        inertia = km.inertia_
        results.append({'k': k, 'silhouette': sil, 'inertia': inertia})
        print(f'    K={k}: silhouette={sil:.4f}, inertia={inertia:.0f}')

    # Select best K by silhouette score
    best = max(results, key=lambda x: x['silhouette'])
    best_k = best['k']
    print(f'  Best K: {best_k} (silhouette={best["silhouette"]:.4f})')

    # Train final model
    final_km = KMeans(n_clusters=best_k, random_state=42, n_init=10)
    rfm['cluster'] = final_km.fit_predict(scaled)

    # Analyze clusters and assign descriptive names
    cluster_profiles = rfm.groupby('cluster').agg(
        size=('customer_unique_id', 'count'),
        avg_recency=('recency', 'mean'),
        avg_frequency=('frequency', 'mean'),
        avg_monetary=('monetary', 'mean')
    ).round(2)

    # Name clusters based on RFM characteristics
    # Sort by monetary descending to assign meaningful names
    cluster_profiles = cluster_profiles.sort_values('avg_monetary', ascending=False)
    name_pool = ['Champions', 'Loyal', 'Potential Loyal', 'At Risk', 'Hibernating', 'New', 'About to Sleep', 'Lost']
    cluster_names = {}
    for i, (cluster_id, _) in enumerate(cluster_profiles.iterrows()):
        cluster_names[cluster_id] = name_pool[min(i, len(name_pool) - 1)]

    cluster_profiles['name'] = cluster_profiles.index.map(cluster_names)
    print(f'\n  Cluster Profiles:')
    print(cluster_profiles.to_string())

    # Save model bundle
    model_bundle = {
        'scaler': scaler,
        'kmeans': final_km,
        'cluster_names': cluster_names,
        'cluster_profiles': cluster_profiles,
        'best_k': best_k,
        'silhouette_score': best['silhouette'],
    }
    joblib.dump(model_bundle, os.path.join(MODEL_DIR, 'cluster_model.pkl'))
    print(f'\n  Saved cluster_model.pkl (K={best_k}, silhouette={best["silhouette"]:.4f})')

    return model_bundle


def train_copurchase():
    """Train co-purchase analysis: FP-Growth association rules + co-occurrence matrix."""
    print('\n=== 2. Co-Purchase Analysis (FP-Growth + Co-occurrence) ===')
    from mlxtend.frequent_patterns import fpgrowth, association_rules

    basket = pd.read_pickle(os.path.join(MODEL_DIR, 'copurchase_baskets.pkl'))
    product_cats = pd.read_pickle(os.path.join(MODEL_DIR, 'product_categories.pkl'))
    print(f'  Basket: {basket.shape[0]:,} orders x {basket.shape[1]:,} products')

    # --- FP-Growth ---
    # Try progressively lower support thresholds
    rules = pd.DataFrame()
    for min_sup in [0.005, 0.003, 0.002, 0.001]:
        print(f'\n  Running FP-Growth (min_support={min_sup})...')
        frequent = fpgrowth(basket, min_support=min_sup, use_colnames=True)
        print(f'  Frequent itemsets found: {len(frequent):,}')

        if len(frequent) > 1:
            rules = association_rules(frequent, metric='lift', min_threshold=1.0, num_itemsets=len(frequent))
            rules = rules[rules['confidence'] >= 0.1]
            rules = rules.sort_values('lift', ascending=False)
            print(f'  Association rules (confidence >= 0.1): {len(rules):,}')

            if len(rules) >= 10:
                break
        else:
            rules = pd.DataFrame()

    if len(rules) > 0:
        print(f'\n  Top 10 Rules by Lift:')
        for _, row in rules.head(10).iterrows():
            ante = list(row['antecedents'])
            cons = list(row['consequents'])
            print(f'    {ante} -> {cons}  (lift={row["lift"]:.2f}, conf={row["confidence"]:.2f}, sup={row["support"]:.4f})')
    else:
        print('  No rules found at any threshold. Using co-occurrence only.')

    # --- Co-occurrence Matrix ---
    print('\n  Building co-occurrence matrix...')
    cooc = {}
    product_freq = basket.sum()

    for _, row in basket.iterrows():
        items = list(row[row].index)
        if len(items) < 2:
            continue
        for p1, p2 in combinations(items, 2):
            pair = tuple(sorted([p1, p2]))
            cooc[pair] = cooc.get(pair, 0) + 1

    # Convert to DataFrame
    cooc_list = []
    for (p1, p2), count in cooc.items():
        freq1 = product_freq.get(p1, 1)
        freq2 = product_freq.get(p2, 1)
        lift = count / (freq1 * freq2 / len(basket))
        cooc_list.append({
            'product_1': p1,
            'product_2': p2,
            'co_count': count,
            'lift': round(lift, 4)
        })

    cooc_df = pd.DataFrame(cooc_list).sort_values('co_count', ascending=False)
    print(f'  Co-occurrence pairs: {len(cooc_df):,}')

    if len(cooc_df) > 0:
        print(f'\n  Top 10 Co-occurring Products:')
        for _, row in cooc_df.head(10).iterrows():
            print(f'    {row["product_1"][:12]}... + {row["product_2"][:12]}...  (count={row["co_count"]}, lift={row["lift"]:.2f})')

    # Save
    model_bundle = {
        'rules': rules,
        'cooccurrence': cooc_df,
        'product_categories': product_cats,
    }
    joblib.dump(model_bundle, os.path.join(MODEL_DIR, 'copurchase_rules.pkl'))
    print(f'\n  Saved copurchase_rules.pkl ({len(rules)} rules, {len(cooc_df):,} co-occurrence pairs)')

    return model_bundle


def train_clv():
    """Train BG/NBD + Gamma-Gamma CLV models using lifetimes utilities."""
    print('\n=== 3. CLV + Alive Probability (BG/NBD + Gamma-Gamma) ===')
    from lifetimes import BetaGeoFitter, GammaGammaFitter
    from lifetimes.utils import summary_data_from_transaction_data

    sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
    from app.services.db import query_df

    print('  Loading transaction data from database...')
    transactions = query_df("""
        SELECT
            customer_unique_id AS customer_id,
            purchase_ts::date AS date,
            order_total AS monetary_value
        FROM mart.order_fact
        WHERE order_total > 0
    """)
    print(f'  Transactions loaded: {len(transactions):,}')

    observation_end = pd.to_datetime(transactions['date']).max()
    print(f'  Observation period ends: {observation_end}')

    rfm_data = summary_data_from_transaction_data(
        transactions,
        customer_id_col='customer_id',
        datetime_col='date',
        monetary_value_col='monetary_value',
        observation_period_end=observation_end,
        freq='D'
    )
    print(f'  Unique customers: {len(rfm_data):,}')
    print(f'  Repeat customers (frequency >= 1): {(rfm_data["frequency"] >= 1).sum():,}')

    # --- BG/NBD Model ---
    # Fit on repeat customers only for stable convergence
    repeat_data = rfm_data[rfm_data['frequency'] >= 1].copy()
    print(f'\n  Fitting BG/NBD on {len(repeat_data):,} repeat customers...')

    bgf = None
    for pen in [0.001, 0.01, 0.1, 1.0]:
        try:
            bgf = BetaGeoFitter(penalizer_coef=pen)
            bgf.fit(repeat_data['frequency'], repeat_data['recency'], repeat_data['T'])
            print(f'  Converged with penalizer_coef={pen}')
            break
        except Exception as e:
            print(f'  penalizer_coef={pen} failed: {str(e)[:60]}')
            bgf = None

    if bgf is not None:
        print(f'  BG/NBD parameters:')
        print(f'    r={bgf.params_["r"]:.4f}, alpha={bgf.params_["alpha"]:.4f}')
        print(f'    a={bgf.params_["a"]:.4f}, b={bgf.params_["b"]:.4f}')

        # Predict for ALL customers
        rfm_data['predicted_purchases_90d'] = bgf.conditional_expected_number_of_purchases_up_to_time(
            90, rfm_data['frequency'], rfm_data['recency'], rfm_data['T']
        )
        rfm_data['p_alive'] = bgf.conditional_probability_alive(
            rfm_data['frequency'], rfm_data['recency'], rfm_data['T']
        )
        bgf_type = 'model'
    else:
        print('\n  WARNING: BG/NBD failed. Using heuristic P(alive) fallback.')
        rfm_data['p_alive'] = np.where(
            rfm_data['frequency'] >= 1,
            np.clip(1.0 - (rfm_data['T'] - rfm_data['recency']) / np.maximum(rfm_data['T'], 1), 0.05, 0.95),
            0.05
        )
        rfm_data['predicted_purchases_90d'] = np.where(
            rfm_data['frequency'] >= 1,
            rfm_data['frequency'] / np.maximum(rfm_data['T'], 1) * 90,
            0.0
        )
        bgf_type = 'heuristic'

    print(f'\n  P(alive) Distribution:')
    print(f'    Mean: {rfm_data["p_alive"].mean():.4f}')
    print(f'    Median: {rfm_data["p_alive"].median():.4f}')
    print(f'    > 0.5: {(rfm_data["p_alive"] > 0.5).sum():,} ({100*(rfm_data["p_alive"] > 0.5).sum()/len(rfm_data):.1f}%)')

    # --- Gamma-Gamma Model ---
    repeat = rfm_data[(rfm_data['frequency'] >= 1) & (rfm_data['monetary_value'] > 0)].copy()
    print(f'\n  Fitting Gamma-Gamma model ({len(repeat):,} repeat customers)...')

    ggf = GammaGammaFitter(penalizer_coef=0.01)
    ggf.fit(repeat['frequency'], repeat['monetary_value'])
    print(f'  Gamma-Gamma parameters:')
    print(f'    p={ggf.params_["p"]:.4f}, q={ggf.params_["q"]:.4f}, v={ggf.params_["v"]:.4f}')

    repeat['expected_avg_profit'] = ggf.conditional_expected_average_profit(
        repeat['frequency'], repeat['monetary_value']
    )
    repeat['predicted_clv_90d'] = repeat['predicted_purchases_90d'] * repeat['expected_avg_profit']

    print(f'\n  CLV Summary (repeat customers):')
    print(f'    Avg expected profit: R${repeat["expected_avg_profit"].mean():.2f}')
    print(f'    Avg 90-day CLV: R${repeat["predicted_clv_90d"].mean():.2f}')
    print(f'    Total 90-day CLV: R${repeat["predicted_clv_90d"].sum():,.0f}')

    # Save model parameters (lifetimes objects have unpicklable lambdas)
    bgf_params = {
        'type': 'model' if bgf is not None else 'heuristic',
        'params': dict(bgf.params_) if bgf is not None else {},
        'penalizer_coef': bgf.penalizer_coef if bgf is not None else 0,
    }
    ggf_params = {
        'params': dict(ggf.params_),
        'penalizer_coef': ggf.penalizer_coef,
    }
    joblib.dump(bgf_params, os.path.join(MODEL_DIR, 'clv_bgf_model.pkl'))
    joblib.dump(ggf_params, os.path.join(MODEL_DIR, 'clv_ggf_model.pkl'))
    rfm_data.to_pickle(os.path.join(MODEL_DIR, 'clv_predictions.pkl'))
    repeat.to_pickle(os.path.join(MODEL_DIR, 'clv_repeat_predictions.pkl'))

    print(f'\n  Saved clv_bgf_model.pkl ({bgf_type})')
    print(f'  Saved clv_ggf_model.pkl (Gamma-Gamma)')
    print(f'  Saved clv_predictions.pkl ({len(rfm_data):,} rows)')
    print(f'  Saved clv_repeat_predictions.pkl ({len(repeat):,} rows)')

    return bgf, ggf


def main():
    print('=' * 60)
    print('Model Training Pipeline')
    print('=' * 60)

    cluster_bundle = train_clustering()
    copurchase_bundle = train_copurchase()
    bgf, ggf = train_clv()

    print('\n' + '=' * 60)
    print('Model Training Complete')
    print('=' * 60)
    print(f'  Clustering: K={cluster_bundle["best_k"]}, silhouette={cluster_bundle["silhouette_score"]:.4f}')
    print(f'  Co-purchase: {len(copurchase_bundle["rules"])} rules, {len(copurchase_bundle["cooccurrence"]):,} pairs')
    print(f'  CLV: {"BG/NBD" if bgf else "Heuristic"} + Gamma-Gamma fitted')
    print(f'  All models saved to: {MODEL_DIR}')


if __name__ == '__main__':
    main()
