"""
Feature Engineering Script
Queries mart tables from Supabase and builds ML-ready feature sets:
  1. RFM features (for K-Means clustering)
  2. Co-purchase transaction baskets — product-level AND category-level
  3. CLV features (for BG/NBD + Gamma-Gamma)
  4. Synthetic product labels (readable names from attributes)
Saves DataFrames as CSV for inspection and as pickle for model training.
"""

import os
import sys
import pandas as pd
import numpy as np
from dotenv import load_dotenv

load_dotenv()

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.services.db import query_df

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'models')
os.makedirs(OUTPUT_DIR, exist_ok=True)


def build_rfm_features():
    """Build RFM matrix from mart.customer_agg for clustering."""
    print('\n=== 1. RFM Features ===')

    df = query_df("""
        SELECT
            customer_unique_id,
            orders_count,
            total_spend,
            avg_order_value,
            days_since_last_purchase,
            customer_tenure_days,
            top_category_english
        FROM mart.customer_agg
    """)
    print(f'  Total customers: {len(df):,}')

    repeat_count = len(df[df['orders_count'] >= 2])
    onetime_count = len(df[df['orders_count'] == 1])
    print(f'  Repeat customers (2+ orders): {repeat_count:,} ({100*repeat_count/len(df):.1f}%)')
    print(f'  One-time customers (1 order): {onetime_count:,} ({100*onetime_count/len(df):.1f}%)')

    # Build RFM columns for ALL customers (including one-time buyers)
    rfm = df[['customer_unique_id', 'days_since_last_purchase', 'orders_count', 'total_spend']].copy()
    rfm.columns = ['customer_unique_id', 'recency', 'frequency', 'monetary']

    # Remove any rows with NaN
    rfm = rfm.dropna()
    print(f'  RFM rows after dropna: {len(rfm):,}')

    print(f'\n  RFM Summary (all customers):')
    print(rfm[['recency', 'frequency', 'monetary']].describe().round(2).to_string())

    # Save — now includes ALL customers for clustering
    rfm.to_pickle(os.path.join(OUTPUT_DIR, 'rfm_features.pkl'))
    rfm.to_csv(os.path.join(OUTPUT_DIR, 'rfm_features.csv'), index=False)
    print(f'  Saved rfm_features.pkl ({len(rfm):,} rows — all customers)')

    # Also save as all_customers_rfm for backward compatibility
    rfm.to_pickle(os.path.join(OUTPUT_DIR, 'all_customers_rfm.pkl'))
    print(f'  Saved all_customers_rfm.pkl ({len(rfm):,} rows)')

    return rfm


def build_copurchase_baskets():
    """Build transaction baskets at BOTH product-level and category-level."""
    print('\n=== 2. Co-Purchase Baskets ===')

    df = query_df("""
        SELECT
            oif.order_id,
            oif.product_id,
            COALESCE(oif.product_category_name_english, 'unknown') AS category
        FROM mart.order_item_fact oif
    """)
    print(f'  Total order-item rows: {len(df):,}')

    # --- Multi-item orders ---
    items_per_order = df.groupby('order_id')['product_id'].count()
    multi_item_orders = items_per_order[items_per_order >= 2].index
    df_multi = df[df['order_id'].isin(multi_item_orders)]
    print(f'  Multi-item orders (2+ items): {len(multi_item_orders):,}')

    # === PRODUCT-LEVEL baskets (existing) ===
    product_counts = df['product_id'].value_counts()
    popular_products = product_counts[product_counts >= 5].index
    df_filtered = df_multi[df_multi['product_id'].isin(popular_products)]

    basket = df_filtered.groupby(['order_id', 'product_id']).size().unstack(fill_value=0)
    basket = (basket > 0)
    print(f'  Product basket: {basket.shape[0]:,} orders x {basket.shape[1]:,} products')

    basket.to_pickle(os.path.join(OUTPUT_DIR, 'copurchase_baskets.pkl'))

    # === CATEGORY-LEVEL baskets (NEW) ===
    # Deduplicate: one row per order-category
    df_cat = df_multi.drop_duplicates(subset=['order_id', 'category'])
    # Only keep orders with 2+ distinct categories
    cats_per_order = df_cat.groupby('order_id')['category'].count()
    multi_cat_orders = cats_per_order[cats_per_order >= 2].index
    df_cat = df_cat[df_cat['order_id'].isin(multi_cat_orders)]
    print(f'  Multi-category orders (2+ distinct categories): {len(multi_cat_orders):,}')

    cat_basket = df_cat.groupby(['order_id', 'category']).size().unstack(fill_value=0)
    cat_basket = (cat_basket > 0)
    if 'unknown' in cat_basket.columns:
        cat_basket = cat_basket.drop(columns=['unknown'])
    print(f'  Category basket: {cat_basket.shape[0]:,} orders x {cat_basket.shape[1]:,} categories')

    cat_basket.to_pickle(os.path.join(OUTPUT_DIR, 'category_baskets.pkl'))
    print(f'  Saved category_baskets.pkl')

    # Save product-category mapping
    product_cats = df.drop_duplicates('product_id')[['product_id', 'category']]
    product_cats.to_pickle(os.path.join(OUTPUT_DIR, 'product_categories.pkl'))
    print(f'  Saved product_categories.pkl ({len(product_cats):,} products)')

    return basket, cat_basket


def build_product_labels():
    """Build synthetic readable labels for products from available attributes."""
    print('\n=== 4. Synthetic Product Labels ===')

    df = query_df("""
        SELECT
            pa.product_id,
            COALESCE(pa.product_category_name_english, 'unknown') AS category,
            pa.avg_price,
            pa.orders_count,
            pr.product_weight_g,
            pr.product_length_cm,
            pr.product_height_cm,
            pr.product_width_cm
        FROM mart.product_agg pa
        JOIN raw.products pr ON pa.product_id = pr.product_id
    """)
    print(f'  Products loaded: {len(df):,}')

    # Assign size label from weight
    def size_label(weight_g):
        if pd.isna(weight_g):
            return ''
        if weight_g < 300:
            return 'Tiny'
        elif weight_g < 1000:
            return 'Small'
        elif weight_g < 5000:
            return 'Medium'
        elif weight_g < 20000:
            return 'Large'
        else:
            return 'X-Large'

    df['size'] = df['product_weight_g'].apply(size_label)

    # Assign sequential number within each category (best sellers first)
    df = df.sort_values(['category', 'orders_count'], ascending=[True, False])
    df['cat_rank'] = df.groupby('category').cumcount() + 1

    # Build label: "Category #N — R$XX — Size"
    def make_label(row):
        parts = [f"{row['category']} #{row['cat_rank']}"]
        if pd.notna(row['avg_price']) and row['avg_price'] > 0:
            parts.append(f"R${row['avg_price']:.0f}")
        if row['size']:
            parts.append(row['size'])
        return ' — '.join(parts)

    df['label'] = df.apply(make_label, axis=1)

    labels = df[['product_id', 'category', 'label', 'avg_price', 'orders_count', 'size']].copy()
    labels.to_pickle(os.path.join(OUTPUT_DIR, 'product_labels.pkl'))
    labels.to_csv(os.path.join(OUTPUT_DIR, 'product_labels.csv'), index=False)

    print(f'  Sample labels:')
    for _, row in labels.head(10).iterrows():
        print(f'    {row["label"]}')
    print(f'  Saved product_labels.pkl ({len(labels):,} products)')

    return labels


def build_clv_features():
    """Build CLV features from mart.order_fact for BG/NBD + Gamma-Gamma."""
    print('\n=== 3. CLV Features (BG/NBD + Gamma-Gamma) ===')

    df = query_df("""
        SELECT
            customer_unique_id,
            order_id,
            purchase_ts,
            order_total
        FROM mart.order_fact
        ORDER BY customer_unique_id, purchase_ts
    """)
    print(f'  Total delivered orders: {len(df):,}')

    max_date = pd.to_datetime(df['purchase_ts']).max()
    observation_end = pd.Timestamp(year=max_date.year, month=12, day=31, tz=max_date.tz)
    print(f'  Max transaction date: {max_date}')
    print(f'  Observation period ends (year-end): {observation_end}')

    customer_orders = df.groupby('customer_unique_id').agg(
        first_purchase=('purchase_ts', 'min'),
        last_purchase=('purchase_ts', 'max'),
        num_orders=('order_id', 'nunique'),
        total_revenue=('order_total', 'sum'),
        avg_order_value=('order_total', 'mean')
    ).reset_index()

    customer_orders['first_purchase'] = pd.to_datetime(customer_orders['first_purchase'])
    customer_orders['last_purchase'] = pd.to_datetime(customer_orders['last_purchase'])

    clv = pd.DataFrame({
        'customer_unique_id': customer_orders['customer_unique_id'],
        'frequency': customer_orders['num_orders'] - 1,
        'recency': (customer_orders['last_purchase'] - customer_orders['first_purchase']).dt.days.astype(float),
        'T': (observation_end - customer_orders['first_purchase']).dt.days.astype(float),
        'monetary_value': customer_orders['avg_order_value'].round(2),
        'total_revenue': customer_orders['total_revenue'].round(2),
    })

    print(f'\n  All customers: {len(clv):,}')
    print(f'  Repeat customers (frequency >= 1): {(clv["frequency"] >= 1).sum():,}')
    print(f'  One-time buyers (frequency == 0): {(clv["frequency"] == 0).sum():,}')
    print(f'  Repeat buyer rate: {100*(clv["frequency"] >= 1).sum()/len(clv):.1f}%')

    print(f'\n  CLV Summary (repeat customers only):')
    repeat_clv = clv[clv['frequency'] >= 1]
    print(repeat_clv[['frequency', 'recency', 'T', 'monetary_value']].describe().round(2).to_string())

    clv.to_pickle(os.path.join(OUTPUT_DIR, 'clv_features.pkl'))
    clv.to_csv(os.path.join(OUTPUT_DIR, 'clv_features.csv'), index=False)
    print(f'\n  Saved clv_features.pkl ({len(clv):,} rows)')

    return clv


def main():
    print('=' * 60)
    print('Feature Engineering Pipeline')
    print('=' * 60)

    rfm = build_rfm_features()
    baskets, cat_baskets = build_copurchase_baskets()
    clv = build_clv_features()
    labels = build_product_labels()

    print('\n' + '=' * 60)
    print('Feature Engineering Complete')
    print('=' * 60)
    print(f'  RFM features:        {len(rfm):,} rows')
    print(f'  Product basket:      {baskets.shape[0]:,} orders x {baskets.shape[1]:,} products')
    print(f'  Category basket:     {cat_baskets.shape[0]:,} orders x {cat_baskets.shape[1]:,} categories')
    print(f'  CLV features:        {len(clv):,} rows')
    print(f'  Product labels:      {len(labels):,} products')
    print(f'  All files saved to:  {OUTPUT_DIR}')


if __name__ == '__main__':
    main()
