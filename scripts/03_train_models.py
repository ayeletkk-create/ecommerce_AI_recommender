"""
Model Training Script
Trains all ML models using features from 02_feature_engineering.py:
  1. K-Means clustering (RFM-based)
  2. Co-purchase analysis — product-level (FP-Growth + co-occurrence)
  3. Co-purchase analysis — CATEGORY-level (FP-Growth + co-occurrence)
  4. CLV + Alive probability (BG/NBD + Gamma-Gamma)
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

    scaler = StandardScaler()
    scaled = scaler.fit_transform(features)

    print('  Testing K from 2 to 8...')
    results = []
    for k in range(2, 9):
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(scaled)
        sil = silhouette_score(scaled, labels)
        inertia = km.inertia_
        results.append({'k': k, 'silhouette': sil, 'inertia': inertia})
        print(f'    K={k}: silhouette={sil:.4f}, inertia={inertia:.0f}')

    # Print silhouette results for reference
    best_sil = max(results, key=lambda x: x['silhouette'])
    print(f'  Best silhouette at K={best_sil["k"]} ({best_sil["silhouette"]:.4f})')

    # Use K=5 for meaningful business segmentation across all customers
    best_k = 5
    sil_at_k = next(r['silhouette'] for r in results if r['k'] == best_k)
    print(f'  Using K={best_k} (silhouette={sil_at_k:.4f}) for business segmentation')

    final_km = KMeans(n_clusters=best_k, random_state=42, n_init=10)
    rfm['cluster'] = final_km.fit_predict(scaled)

    cluster_profiles = rfm.groupby('cluster').agg(
        size=('customer_unique_id', 'count'),
        avg_recency=('recency', 'mean'),
        avg_frequency=('frequency', 'mean'),
        avg_monetary=('monetary', 'mean')
    ).round(2)

    cluster_profiles = cluster_profiles.sort_values('avg_monetary', ascending=False)

    # Compute percentile thresholds from the full dataset for naming
    rec_p33 = rfm['recency'].quantile(0.33)
    rec_p66 = rfm['recency'].quantile(0.66)
    mon_median = rfm['monetary'].median()
    mon_p75 = rfm['monetary'].quantile(0.75)

    # Smart naming based on cluster characteristics
    cluster_names = {}
    used_names = set()
    for cluster_id, row in cluster_profiles.iterrows():
        avg_freq = row['avg_frequency']
        avg_rec = row['avg_recency']
        avg_mon = row['avg_monetary']

        if avg_freq > 1.5:
            name = 'Champions'
        elif avg_freq > 1.1:
            name = 'Loyal' if avg_rec <= rec_p66 else 'At Risk'
        elif avg_mon >= mon_p75:
            name = 'Big Spenders'
        elif avg_rec <= rec_p33:
            name = 'Recent Customers'
        elif avg_rec <= rec_p66:
            name = 'Promising'
        elif avg_rec > rec_p66 and avg_mon < mon_median:
            name = 'Hibernating'
        else:
            name = 'Need Attention'

        # Ensure unique names — append recency qualifier if conflict
        if name in used_names:
            if avg_rec > rec_p66:
                name = 'Hibernating' if name != 'Hibernating' else 'Lost'
            else:
                name = 'About to Sleep'
        used_names.add(name)
        cluster_names[cluster_id] = name

    cluster_profiles['name'] = cluster_profiles.index.map(cluster_names)
    print(f'\n  Cluster Profiles:')
    print(cluster_profiles.to_string())

    model_bundle = {
        'scaler': scaler,
        'kmeans': final_km,
        'cluster_names': cluster_names,
        'cluster_profiles': cluster_profiles,
        'best_k': best_k,
        'silhouette_score': sil_at_k,
    }
    joblib.dump(model_bundle, os.path.join(MODEL_DIR, 'cluster_model.pkl'))
    print(f'\n  Saved cluster_model.pkl (K={best_k}, silhouette={sil_at_k:.4f})')

    return model_bundle


def train_copurchase():
    """Train product-level co-purchase analysis: FP-Growth + co-occurrence."""
    print('\n=== 2. Co-Purchase Analysis — Product Level ===')
    from mlxtend.frequent_patterns import fpgrowth, association_rules

    basket = pd.read_pickle(os.path.join(MODEL_DIR, 'copurchase_baskets.pkl'))
    product_cats = pd.read_pickle(os.path.join(MODEL_DIR, 'product_categories.pkl'))
    print(f'  Basket: {basket.shape[0]:,} orders x {basket.shape[1]:,} products')

    # --- FP-Growth ---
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

    model_bundle = {
        'rules': rules,
        'cooccurrence': cooc_df,
        'product_categories': product_cats,
    }
    joblib.dump(model_bundle, os.path.join(MODEL_DIR, 'copurchase_rules.pkl'))
    print(f'\n  Saved copurchase_rules.pkl ({len(rules)} rules, {len(cooc_df):,} co-occurrence pairs)')

    return model_bundle


def train_category_copurchase():
    """Train CATEGORY-level co-purchase analysis: FP-Growth + co-occurrence."""
    print('\n=== 3. Co-Purchase Analysis — Category Level ===')
    from mlxtend.frequent_patterns import fpgrowth, association_rules

    cat_basket = pd.read_pickle(os.path.join(MODEL_DIR, 'category_baskets.pkl'))
    print(f'  Category basket: {cat_basket.shape[0]:,} orders x {cat_basket.shape[1]:,} categories')

    # --- FP-Growth on categories (much denser, higher support expected) ---
    rules = pd.DataFrame()
    for min_sup in [0.02, 0.01, 0.005, 0.003]:
        print(f'\n  Running FP-Growth (min_support={min_sup})...')
        frequent = fpgrowth(cat_basket, min_support=min_sup, use_colnames=True)
        print(f'  Frequent itemsets found: {len(frequent):,}')

        if len(frequent) > 1:
            rules = association_rules(frequent, metric='lift', min_threshold=1.0, num_itemsets=len(frequent))
            rules = rules[rules['confidence'] >= 0.05]
            rules = rules.sort_values('lift', ascending=False)
            print(f'  Association rules (confidence >= 0.05): {len(rules):,}')
            if len(rules) >= 20:
                break
        else:
            rules = pd.DataFrame()

    if len(rules) > 0:
        print(f'\n  Top 15 Category Rules by Lift:')
        for _, row in rules.head(15).iterrows():
            ante = ', '.join(sorted(row['antecedents']))
            cons = ', '.join(sorted(row['consequents']))
            print(f'    {ante}  ->  {cons}  (lift={row["lift"]:.2f}, conf={row["confidence"]:.2f}, sup={row["support"]:.4f})')
    else:
        print('  No category rules found.')

    # --- Category co-occurrence ---
    print('\n  Building category co-occurrence matrix...')
    cooc = {}
    cat_freq = cat_basket.sum()

    for _, row in cat_basket.iterrows():
        cats = list(row[row].index)
        if len(cats) < 2:
            continue
        for c1, c2 in combinations(cats, 2):
            pair = tuple(sorted([c1, c2]))
            cooc[pair] = cooc.get(pair, 0) + 1

    cooc_list = []
    for (c1, c2), count in cooc.items():
        freq1 = cat_freq.get(c1, 1)
        freq2 = cat_freq.get(c2, 1)
        lift = count / (freq1 * freq2 / len(cat_basket))
        cooc_list.append({
            'category_1': c1,
            'category_2': c2,
            'co_count': count,
            'lift': round(lift, 4)
        })

    cooc_df = pd.DataFrame(cooc_list).sort_values('co_count', ascending=False)
    print(f'  Category co-occurrence pairs: {len(cooc_df):,}')

    if len(cooc_df) > 0:
        print(f'\n  Top 15 Category Pairs:')
        for _, row in cooc_df.head(15).iterrows():
            print(f'    {row["category_1"]}  +  {row["category_2"]}  (count={row["co_count"]}, lift={row["lift"]:.2f})')

    model_bundle = {
        'rules': rules,
        'cooccurrence': cooc_df,
    }
    joblib.dump(model_bundle, os.path.join(MODEL_DIR, 'category_rules.pkl'))
    print(f'\n  Saved category_rules.pkl ({len(rules)} rules, {len(cooc_df):,} co-occurrence pairs)')

    return model_bundle


def train_clv():
    """Train BG/NBD + Gamma-Gamma CLV models using lifetimes utilities."""
    print('\n=== 4. CLV + Alive Probability (BG/NBD + Gamma-Gamma) ===')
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

    max_date = pd.to_datetime(transactions['date']).max()
    observation_end = pd.Timestamp(year=max_date.year, month=12, day=31)
    print(f'  Max transaction date: {max_date}')
    print(f'  Observation period ends (year-end): {observation_end}')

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
    cat_bundle = train_category_copurchase()
    bgf, ggf = train_clv()

    print('\n' + '=' * 60)
    print('Model Training Complete')
    print('=' * 60)
    print(f'  Clustering: K={cluster_bundle["best_k"]}, silhouette={cluster_bundle["silhouette_score"]:.4f}')
    print(f'  Product co-purchase: {len(copurchase_bundle["rules"])} rules, {len(copurchase_bundle["cooccurrence"]):,} pairs')
    print(f'  Category co-purchase: {len(cat_bundle["rules"])} rules, {len(cat_bundle["cooccurrence"]):,} pairs')
    print(f'  CLV: {"BG/NBD" if bgf else "Heuristic"} + Gamma-Gamma fitted')
    print(f'  All models saved to: {MODEL_DIR}')


if __name__ == '__main__':
    main()
