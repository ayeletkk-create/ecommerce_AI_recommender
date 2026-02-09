"""
Feature Engineering Script
Queries mart tables from Supabase and builds ML-ready feature sets:
  1. RFM features (for K-Means clustering)
  2. Co-purchase transaction baskets (for FP-Growth + co-occurrence)
  3. CLV features (for BG/NBD + Gamma-Gamma)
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

    # Filter to repeat customers only (orders_count >= 2)
    repeat = df[df['orders_count'] >= 2].copy()
    print(f'  Repeat customers (2+ orders): {len(repeat):,} ({100*len(repeat)/len(df):.1f}%)')

    # Build RFM columns
    rfm = repeat[['customer_unique_id', 'days_since_last_purchase', 'orders_count', 'total_spend']].copy()
    rfm.columns = ['customer_unique_id', 'recency', 'frequency', 'monetary']

    # Remove any rows with NaN
    rfm = rfm.dropna()
    print(f'  RFM rows after dropna: {len(rfm):,}')

    print(f'\n  RFM Summary:')
    print(rfm[['recency', 'frequency', 'monetary']].describe().round(2).to_string())

    # Save
    rfm.to_pickle(os.path.join(OUTPUT_DIR, 'rfm_features.pkl'))
    rfm.to_csv(os.path.join(OUTPUT_DIR, 'rfm_features.csv'), index=False)
    print(f'  Saved rfm_features.pkl ({len(rfm):,} rows)')

    # Also save ALL customers for cluster assignment later
    all_rfm = df[['customer_unique_id', 'days_since_last_purchase', 'orders_count', 'total_spend']].copy()
    all_rfm.columns = ['customer_unique_id', 'recency', 'frequency', 'monetary']
    all_rfm = all_rfm.dropna()
    all_rfm.to_pickle(os.path.join(OUTPUT_DIR, 'all_customers_rfm.pkl'))
    print(f'  Saved all_customers_rfm.pkl ({len(all_rfm):,} rows)')

    return rfm


def build_copurchase_baskets():
    """Build transaction baskets from mart.order_item_fact for co-purchase analysis."""
    print('\n=== 2. Co-Purchase Baskets ===')

    # Get orders with multiple items
    df = query_df("""
        SELECT
            oif.order_id,
            oif.product_id,
            COALESCE(oif.product_category_name_english, 'unknown') AS category
        FROM mart.order_item_fact oif
    """)
    print(f'  Total order-item rows: {len(df):,}')

    # Count items per order
    items_per_order = df.groupby('order_id')['product_id'].count()
    multi_item_orders = items_per_order[items_per_order >= 2].index
    df_multi = df[df['order_id'].isin(multi_item_orders)]
    print(f'  Multi-item orders (2+ items): {len(multi_item_orders):,}')
    print(f'  Items in multi-item orders: {len(df_multi):,}')

    # Filter products with >= 5 total sales
    product_counts = df['product_id'].value_counts()
    popular_products = product_counts[product_counts >= 5].index
    df_filtered = df_multi[df_multi['product_id'].isin(popular_products)]
    print(f'  Products with 5+ sales: {len(popular_products):,}')
    print(f'  Filtered rows: {len(df_filtered):,}')

    # Build one-hot basket (sparse)
    basket = df_filtered.groupby(['order_id', 'product_id']).size().unstack(fill_value=0)
    basket = (basket > 0)  # Convert to boolean
    print(f'  Basket shape: {basket.shape[0]:,} orders x {basket.shape[1]:,} products')

    # Save
    basket.to_pickle(os.path.join(OUTPUT_DIR, 'copurchase_baskets.pkl'))
    print(f'  Saved copurchase_baskets.pkl')

    # Save product-category mapping
    product_cats = df.drop_duplicates('product_id')[['product_id', 'category']]
    product_cats.to_pickle(os.path.join(OUTPUT_DIR, 'product_categories.pkl'))
    print(f'  Saved product_categories.pkl ({len(product_cats):,} products)')

    return basket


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

    # Use the max purchase_ts as the "now" reference point for the dataset
    observation_end = pd.to_datetime(df['purchase_ts']).max()
    print(f'  Observation period ends: {observation_end}')

    # Group by customer
    customer_orders = df.groupby('customer_unique_id').agg(
        first_purchase=('purchase_ts', 'min'),
        last_purchase=('purchase_ts', 'max'),
        num_orders=('order_id', 'nunique'),
        total_revenue=('order_total', 'sum'),
        avg_order_value=('order_total', 'mean')
    ).reset_index()

    customer_orders['first_purchase'] = pd.to_datetime(customer_orders['first_purchase'])
    customer_orders['last_purchase'] = pd.to_datetime(customer_orders['last_purchase'])

    # Build lifetimes-compatible features
    # frequency: number of REPEAT purchases (total - 1)
    # recency: days between first and last purchase
    # T: days between first purchase and observation end
    # monetary_value: average order value (for repeat customers)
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

    # Save all customers (BG/NBD can handle frequency=0)
    clv.to_pickle(os.path.join(OUTPUT_DIR, 'clv_features.pkl'))
    clv.to_csv(os.path.join(OUTPUT_DIR, 'clv_features.csv'), index=False)
    print(f'\n  Saved clv_features.pkl ({len(clv):,} rows)')

    return clv


def main():
    print('=' * 60)
    print('Feature Engineering Pipeline')
    print('=' * 60)

    rfm = build_rfm_features()
    baskets = build_copurchase_baskets()
    clv = build_clv_features()

    print('\n' + '=' * 60)
    print('Feature Engineering Complete')
    print('=' * 60)
    print(f'  RFM features:      {len(rfm):,} rows')
    print(f'  Co-purchase basket: {baskets.shape[0]:,} orders x {baskets.shape[1]:,} products')
    print(f'  CLV features:      {len(clv):,} rows')
    print(f'  All files saved to: {OUTPUT_DIR}')


if __name__ == '__main__':
    main()
