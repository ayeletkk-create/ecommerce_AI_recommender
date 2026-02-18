"""
Cluster K-Selection Report
==========================
Analyst-grade evaluation of K-Means clustering on RFM features.

Reproduces the exact scaling and feature pipeline from production training,
then sweeps K=2..12 with multiple quality metrics, stability analysis,
and visual diagnostics to support human decision-making on optimal K.

Data source: models/rfm_features.pkl (repeat customers only, 2+ orders)
Matches: scripts/03_train_models.py — train_clustering()

Usage:
    python scripts/analysis/cluster_k_selection_report.py
"""

import os
import sys
import warnings
import numpy as np
import pandas as pd

warnings.filterwarnings('ignore')

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
MODEL_DIR = os.path.join(PROJECT_ROOT, 'models')
OUTPUT_DIR = os.path.join(PROJECT_ROOT, 'outputs')
FIGURE_DIR = os.path.join(OUTPUT_DIR, 'figures')

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(FIGURE_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Configuration (mirrors production training)
# ---------------------------------------------------------------------------
K_MIN = 2
K_MAX = 12
PRIMARY_WINDOW = range(2, 9)      # original training range
RANDOM_STATE = 42
N_INIT = 10                        # matches train_clustering()
STABILITY_SEEDS = list(range(10))  # seeds 0..9 for ARI stability test
SMALL_CLUSTER_THRESHOLD = 0.02     # warn if any cluster < 2% of customers

# ---------------------------------------------------------------------------
# 1. Load Data  (same artifact as production)
# ---------------------------------------------------------------------------
print('=' * 70)
print('CLUSTER K-SELECTION REPORT')
print('=' * 70)

rfm_path = os.path.join(MODEL_DIR, 'rfm_features.pkl')
if not os.path.exists(rfm_path):
    print(f'\nERROR: {rfm_path} not found.')
    print('Run  python scripts/02_feature_engineering.py  first.')
    sys.exit(1)

rfm = pd.read_pickle(rfm_path)

# ---  Pipeline summary (from 02_feature_engineering.py) ---
# Source:        mart.customer_agg
# Filter:        orders_count >= 2  (repeat customers only)
# Columns used:  days_since_last_purchase -> recency
#                orders_count             -> frequency
#                total_spend              -> monetary
# NaN handling:  dropna()
# Feature order: [recency, frequency, monetary]

FEATURE_COLS = ['recency', 'frequency', 'monetary']
features = rfm[FEATURE_COLS].values

print(f'\nData loaded: {rfm.shape[0]:,} repeat customers, {rfm.shape[1]} columns')
print(f'Feature order: {FEATURE_COLS}')

# ---------------------------------------------------------------------------
# 2. Sanity Checks (pre-scaling)
# ---------------------------------------------------------------------------
print('\n--- Pre-Scaling Sanity Checks ---')
print(f'Shape:          {features.shape}')
print(f'Missing values: {pd.DataFrame(features, columns=FEATURE_COLS).isna().sum().to_dict()}')
print()

pre_stats = pd.DataFrame(features, columns=FEATURE_COLS).describe().T[['min', 'max', 'mean', 'std']]
pre_stats = pre_stats.round(2)
print(pre_stats.to_string())

# ---------------------------------------------------------------------------
# 3. Scaling (StandardScaler — identical to train_clustering())
# ---------------------------------------------------------------------------
from sklearn.preprocessing import StandardScaler

scaler = StandardScaler()
scaled = scaler.fit_transform(features)

print('\n--- Post-Scaling Sanity Checks ---')
post_stats = pd.DataFrame(scaled, columns=FEATURE_COLS).describe().T[['min', 'max', 'mean', 'std']]
post_stats = post_stats.round(4)
print(post_stats.to_string())
print('  (mean should be ~0, std should be ~1)')

# ---------------------------------------------------------------------------
# 4. K Sweep
# ---------------------------------------------------------------------------
from sklearn.cluster import KMeans
from sklearn.metrics import (
    silhouette_score,
    calinski_harabasz_score,
    davies_bouldin_score,
)

print(f'\n--- K Sweep: K={K_MIN}..{K_MAX} ---')
print(f'    KMeans params: random_state={RANDOM_STATE}, n_init={N_INIT}')

sweep_rows = []
all_labels = {}       # k -> labels array
all_profiles = []     # per-cluster profiles for each k

for k in range(K_MIN, K_MAX + 1):
    km = KMeans(n_clusters=k, random_state=RANDOM_STATE, n_init=N_INIT)
    labels = km.fit_predict(scaled)
    all_labels[k] = labels

    sil = silhouette_score(scaled, labels)
    ch = calinski_harabasz_score(scaled, labels)
    db = davies_bouldin_score(scaled, labels)
    inertia = km.inertia_

    # Cluster sizes
    unique, counts = np.unique(labels, return_counts=True)
    sizes = dict(zip(unique.astype(int), counts.astype(int)))
    min_pct = min(counts) / len(labels)

    sweep_rows.append({
        'k': k,
        'silhouette': round(sil, 4),
        'inertia': round(inertia, 2),
        'calinski_harabasz': round(ch, 2),
        'davies_bouldin': round(db, 4),
        'min_cluster_pct': round(min_pct, 4),
        'in_primary_window': k in PRIMARY_WINDOW,
    })

    # Per-cluster profile
    rfm_tmp = rfm.copy()
    rfm_tmp['cluster'] = labels
    for cid in sorted(sizes.keys()):
        cl_data = rfm_tmp[rfm_tmp['cluster'] == cid]
        all_profiles.append({
            'k': k,
            'cluster': cid,
            'size': sizes[cid],
            'pct': round(sizes[cid] / len(labels), 4),
            'mean_recency': round(cl_data['recency'].mean(), 2),
            'mean_frequency': round(cl_data['frequency'].mean(), 2),
            'mean_monetary': round(cl_data['monetary'].mean(), 2),
            'median_recency': round(cl_data['recency'].median(), 2),
            'median_frequency': round(cl_data['frequency'].median(), 2),
            'median_monetary': round(cl_data['monetary'].median(), 2),
        })

    marker = ' *' if k in PRIMARY_WINDOW else ''
    print(f'  K={k:2d}  sil={sil:.4f}  CH={ch:>10.2f}  DB={db:.4f}  '
          f'inertia={inertia:>10.0f}  min_cluster={min_pct:.1%}{marker}')

sweep_df = pd.DataFrame(sweep_rows)
profiles_df = pd.DataFrame(all_profiles)

# Cluster sizes table (one row per k, columns = cluster ids)
size_rows = []
for k in range(K_MIN, K_MAX + 1):
    row = {'k': k}
    subset = profiles_df[profiles_df['k'] == k]
    for _, r in subset.iterrows():
        row[f'cluster_{r["cluster"]}_size'] = r['size']
        row[f'cluster_{r["cluster"]}_pct'] = r['pct']
    size_rows.append(row)
sizes_df = pd.DataFrame(size_rows)

# Save CSVs
sweep_df.to_csv(os.path.join(OUTPUT_DIR, 'cluster_k_sweep_metrics.csv'), index=False)
sizes_df.to_csv(os.path.join(OUTPUT_DIR, 'cluster_k_sweep_cluster_sizes.csv'), index=False)
profiles_df.to_csv(os.path.join(OUTPUT_DIR, 'cluster_k_sweep_cluster_profiles.csv'), index=False)

# ---------------------------------------------------------------------------
# 5. Stability Analysis (ARI across random seeds)
# ---------------------------------------------------------------------------
from sklearn.metrics import adjusted_rand_score

# Top 3 by silhouette
ranked = sweep_df.sort_values('silhouette', ascending=False)
top3_sil = ranked['k'].head(3).tolist()

# Business-preferred candidates in [4..7]
biz_candidates = [k for k in [4, 5, 6, 7] if k not in top3_sil]
test_ks = sorted(set(top3_sil + biz_candidates[:1]))  # top 3 + 1 biz if missing

print(f'\n--- Stability Analysis (ARI, seeds {STABILITY_SEEDS[0]}..{STABILITY_SEEDS[-1]}) ---')
print(f'    Testing K values: {test_ks}')

stability_rows = []
for k in test_ks:
    label_runs = []
    for seed in STABILITY_SEEDS:
        km = KMeans(n_clusters=k, random_state=seed, n_init=N_INIT)
        label_runs.append(km.fit_predict(scaled))

    # Pairwise ARI between all seed pairs
    ari_scores = []
    for i in range(len(label_runs)):
        for j in range(i + 1, len(label_runs)):
            ari_scores.append(adjusted_rand_score(label_runs[i], label_runs[j]))

    mean_ari = np.mean(ari_scores)
    std_ari = np.std(ari_scores)
    stability_rows.append({
        'k': k,
        'mean_ari': round(mean_ari, 4),
        'std_ari': round(std_ari, 4),
        'min_ari': round(min(ari_scores), 4),
        'max_ari': round(max(ari_scores), 4),
        'n_runs': len(STABILITY_SEEDS),
    })
    print(f'  K={k:2d}  ARI mean={mean_ari:.4f}  std={std_ari:.4f}  '
          f'range=[{min(ari_scores):.4f}, {max(ari_scores):.4f}]')

stability_df = pd.DataFrame(stability_rows)
stability_df.to_csv(os.path.join(OUTPUT_DIR, 'cluster_k_stability.csv'), index=False)

# ---------------------------------------------------------------------------
# 6. Visualizations
# ---------------------------------------------------------------------------
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

plt.rcParams.update({
    'figure.facecolor': 'white',
    'axes.facecolor': 'white',
    'font.size': 11,
    'axes.titlesize': 13,
    'axes.labelsize': 11,
})

ks = sweep_df['k'].values

# --- A) Silhouette ---
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(ks, sweep_df['silhouette'], 'o-', color='#2563eb', linewidth=2, markersize=7)
best_sil_k = sweep_df.loc[sweep_df['silhouette'].idxmax(), 'k']
best_sil_v = sweep_df['silhouette'].max()
ax.axvline(best_sil_k, color='#dc2626', linestyle='--', alpha=0.6, label=f'Best K={best_sil_k}')
ax.annotate(f'K={best_sil_k}\n{best_sil_v:.4f}',
            xy=(best_sil_k, best_sil_v), xytext=(best_sil_k + 0.8, best_sil_v),
            fontsize=10, fontweight='bold', color='#dc2626',
            arrowprops=dict(arrowstyle='->', color='#dc2626'))
ax.set_xlabel('Number of Clusters (K)')
ax.set_ylabel('Silhouette Score')
ax.set_title('Silhouette Score vs K')
ax.set_xticks(ks)
ax.legend()
ax.grid(True, alpha=0.3)
fig.tight_layout()
fig.savefig(os.path.join(FIGURE_DIR, 'A_silhouette_vs_k.png'), dpi=150)
plt.close(fig)

# --- B) Inertia (Elbow) ---
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(ks, sweep_df['inertia'], 's-', color='#059669', linewidth=2, markersize=7)
ax.set_xlabel('Number of Clusters (K)')
ax.set_ylabel('Inertia (Within-Cluster Sum of Squares)')
ax.set_title('Elbow Method — Inertia vs K')
ax.set_xticks(ks)
ax.grid(True, alpha=0.3)
# Mark diminishing returns
inertia_vals = sweep_df['inertia'].values
deltas = np.diff(inertia_vals)
second_deltas = np.diff(deltas)
if len(second_deltas) > 0:
    elbow_idx = np.argmax(second_deltas) + 2  # +2 because we lost 2 from double diff
    elbow_k = ks[elbow_idx]
    ax.axvline(elbow_k, color='#f59e0b', linestyle='--', alpha=0.6, label=f'Elbow ~ K={elbow_k}')
    ax.legend()
fig.tight_layout()
fig.savefig(os.path.join(FIGURE_DIR, 'B_inertia_elbow.png'), dpi=150)
plt.close(fig)

# --- C) Calinski-Harabasz ---
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(ks, sweep_df['calinski_harabasz'], 'D-', color='#7c3aed', linewidth=2, markersize=7)
best_ch_k = sweep_df.loc[sweep_df['calinski_harabasz'].idxmax(), 'k']
ax.axvline(best_ch_k, color='#dc2626', linestyle='--', alpha=0.6, label=f'Best K={best_ch_k}')
ax.set_xlabel('Number of Clusters (K)')
ax.set_ylabel('Calinski-Harabasz Index')
ax.set_title('Calinski-Harabasz Index vs K (higher = better)')
ax.set_xticks(ks)
ax.legend()
ax.grid(True, alpha=0.3)
fig.tight_layout()
fig.savefig(os.path.join(FIGURE_DIR, 'C_calinski_harabasz_vs_k.png'), dpi=150)
plt.close(fig)

# --- D) Davies-Bouldin ---
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(ks, sweep_df['davies_bouldin'], '^-', color='#ea580c', linewidth=2, markersize=7)
best_db_k = sweep_df.loc[sweep_df['davies_bouldin'].idxmin(), 'k']
ax.axvline(best_db_k, color='#dc2626', linestyle='--', alpha=0.6, label=f'Best K={best_db_k}')
ax.set_xlabel('Number of Clusters (K)')
ax.set_ylabel('Davies-Bouldin Index')
ax.set_title('Davies-Bouldin Index vs K (lower = better)')
ax.set_xticks(ks)
ax.legend()
ax.grid(True, alpha=0.3)
fig.tight_layout()
fig.savefig(os.path.join(FIGURE_DIR, 'D_davies_bouldin_vs_k.png'), dpi=150)
plt.close(fig)

# --- E) Cluster Size Distribution Heatmap ---
fig, ax = plt.subplots(figsize=(12, 6))
size_matrix = []
max_k = K_MAX
for k in range(K_MIN, K_MAX + 1):
    row = []
    subset = profiles_df[profiles_df['k'] == k].sort_values('cluster')
    for _, r in subset.iterrows():
        row.append(r['pct'])
    # Pad to max_k columns
    while len(row) < max_k:
        row.append(0)
    size_matrix.append(row)

size_arr = np.array(size_matrix)
im = ax.imshow(size_arr, cmap='YlOrRd', aspect='auto', vmin=0, vmax=1)
ax.set_yticks(range(len(range(K_MIN, K_MAX + 1))))
ax.set_yticklabels([f'K={k}' for k in range(K_MIN, K_MAX + 1)])
ax.set_xticks(range(max_k))
ax.set_xticklabels([f'C{i}' for i in range(max_k)])
ax.set_xlabel('Cluster ID')
ax.set_title('Cluster Size Distribution (% of customers)')
# Annotate cells with values
for i in range(size_arr.shape[0]):
    for j in range(size_arr.shape[1]):
        val = size_arr[i, j]
        if val > 0:
            color = 'white' if val > 0.4 else 'black'
            ax.text(j, i, f'{val:.0%}', ha='center', va='center', fontsize=8, color=color)
fig.colorbar(im, ax=ax, label='Fraction of Customers')
fig.tight_layout()
fig.savefig(os.path.join(FIGURE_DIR, 'E_cluster_size_heatmap.png'), dpi=150)
plt.close(fig)

# --- F) Scatter plots for candidate Ks ---
from sklearn.decomposition import PCA

# Candidate Ks: top 3 by silhouette + best business K in [4..7]
biz_best_k = None
for k in [5, 4, 6, 7]:
    if k not in top3_sil:
        biz_best_k = k
        break
candidate_ks = sorted(set(top3_sil + ([biz_best_k] if biz_best_k else [])))

pca = PCA(n_components=2)
pca_2d = pca.fit_transform(scaled)
pca_var = pca.explained_variance_ratio_

colors_pool = ['#2563eb', '#dc2626', '#059669', '#f59e0b', '#7c3aed',
               '#ec4899', '#14b8a6', '#f97316', '#6366f1', '#84cc16',
               '#06b6d4', '#e11d48']

for k in candidate_ks:
    labels_k = all_labels[k]
    fig = plt.figure(figsize=(18, 5.5))
    gs = GridSpec(1, 3, figure=fig, width_ratios=[1, 1, 1])

    # F.1 — 3D scatter
    ax3d = fig.add_subplot(gs[0, 0], projection='3d')
    for cid in range(k):
        mask = labels_k == cid
        ax3d.scatter(scaled[mask, 0], scaled[mask, 1], scaled[mask, 2],
                     s=12, alpha=0.5, color=colors_pool[cid % len(colors_pool)],
                     label=f'C{cid}')
    ax3d.set_xlabel('Recency (scaled)')
    ax3d.set_ylabel('Frequency (scaled)')
    ax3d.set_zlabel('Monetary (scaled)')
    ax3d.set_title(f'K={k} — 3D RFM Scatter')
    ax3d.legend(fontsize=8, loc='upper left')

    # F.2 — 2D PCA
    ax2d = fig.add_subplot(gs[0, 1])
    for cid in range(k):
        mask = labels_k == cid
        ax2d.scatter(pca_2d[mask, 0], pca_2d[mask, 1],
                     s=12, alpha=0.5, color=colors_pool[cid % len(colors_pool)],
                     label=f'C{cid}')
    ax2d.set_xlabel(f'PC1 ({pca_var[0]:.1%} var)')
    ax2d.set_ylabel(f'PC2 ({pca_var[1]:.1%} var)')
    ax2d.set_title(f'K={k} — PCA Projection')
    ax2d.legend(fontsize=8)
    ax2d.grid(True, alpha=0.3)

    # F.3 — Centroid radar-style bar chart
    ax_bar = fig.add_subplot(gs[0, 2])
    subset = profiles_df[profiles_df['k'] == k].sort_values('cluster')
    x_pos = np.arange(len(FEATURE_COLS))
    width = 0.8 / k
    for i, (_, row) in enumerate(subset.iterrows()):
        means = [row['mean_recency'], row['mean_frequency'], row['mean_monetary']]
        # Scale to relative values for visualization
        max_vals = [subset['mean_recency'].max(), subset['mean_frequency'].max(), subset['mean_monetary'].max()]
        rel_vals = [m / mx if mx > 0 else 0 for m, mx in zip(means, max_vals)]
        ax_bar.bar(x_pos + i * width, rel_vals, width,
                   color=colors_pool[i % len(colors_pool)],
                   label=f'C{int(row["cluster"])} (n={int(row["size"])})', alpha=0.8)
    ax_bar.set_xticks(x_pos + width * (k - 1) / 2)
    ax_bar.set_xticklabels(['Recency', 'Frequency', 'Monetary'])
    ax_bar.set_ylabel('Relative to cluster max')
    ax_bar.set_title(f'K={k} — Cluster Centroids (normalized)')
    ax_bar.legend(fontsize=7, loc='upper right')
    ax_bar.grid(True, alpha=0.3, axis='y')

    fig.suptitle(f'K={k} Cluster Analysis', fontsize=14, fontweight='bold', y=1.02)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGURE_DIR, f'F_cluster_scatter_K{k}.png'), dpi=150, bbox_inches='tight')
    plt.close(fig)

# --- Stability bar chart ---
fig, ax = plt.subplots(figsize=(8, 5))
stab_ks = stability_df['k'].values
ax.bar(stab_ks, stability_df['mean_ari'], color='#2563eb', alpha=0.8, width=0.6)
ax.errorbar(stab_ks, stability_df['mean_ari'], yerr=stability_df['std_ari'],
            fmt='none', color='black', capsize=4)
ax.set_xlabel('Number of Clusters (K)')
ax.set_ylabel('Mean Adjusted Rand Index')
ax.set_title('Cluster Stability (ARI across 10 random seeds)')
ax.set_xticks(stab_ks)
ax.set_ylim(0, 1.05)
ax.grid(True, alpha=0.3, axis='y')
for i, row in stability_df.iterrows():
    ax.text(row['k'], row['mean_ari'] + row['std_ari'] + 0.02,
            f'{row["mean_ari"]:.3f}', ha='center', fontsize=9, fontweight='bold')
fig.tight_layout()
fig.savefig(os.path.join(FIGURE_DIR, 'G_stability_ari.png'), dpi=150)
plt.close(fig)

# --- Combined 4-metric dashboard ---
fig, axes = plt.subplots(2, 2, figsize=(14, 10))
ax1, ax2, ax3, ax4 = axes.flat

ax1.plot(ks, sweep_df['silhouette'], 'o-', color='#2563eb', linewidth=2)
ax1.set_title('Silhouette (higher = better)')
ax1.set_xlabel('K')
ax1.set_ylabel('Score')
ax1.set_xticks(ks)
ax1.grid(True, alpha=0.3)

ax2.plot(ks, sweep_df['inertia'], 's-', color='#059669', linewidth=2)
ax2.set_title('Inertia / Elbow (lower = tighter)')
ax2.set_xlabel('K')
ax2.set_ylabel('Inertia')
ax2.set_xticks(ks)
ax2.grid(True, alpha=0.3)

ax3.plot(ks, sweep_df['calinski_harabasz'], 'D-', color='#7c3aed', linewidth=2)
ax3.set_title('Calinski-Harabasz (higher = better)')
ax3.set_xlabel('K')
ax3.set_ylabel('Score')
ax3.set_xticks(ks)
ax3.grid(True, alpha=0.3)

ax4.plot(ks, sweep_df['davies_bouldin'], '^-', color='#ea580c', linewidth=2)
ax4.set_title('Davies-Bouldin (lower = better)')
ax4.set_xlabel('K')
ax4.set_ylabel('Score')
ax4.set_xticks(ks)
ax4.grid(True, alpha=0.3)

fig.suptitle('K-Means Quality Metrics Dashboard', fontsize=15, fontweight='bold')
fig.tight_layout(rect=[0, 0, 1, 0.96])
fig.savefig(os.path.join(FIGURE_DIR, 'H_metrics_dashboard.png'), dpi=150)
plt.close(fig)

# ---------------------------------------------------------------------------
# 7. Decision Support Report
# ---------------------------------------------------------------------------
print('\n' + '=' * 70)
print('K-SELECTION DECISION REPORT')
print('=' * 70)

# Ranked table
print('\n--- All K values ranked by Silhouette (descending) ---')
ranked = sweep_df.sort_values('silhouette', ascending=False).copy()
ranked['rank'] = range(1, len(ranked) + 1)
ranked_display = ranked[['rank', 'k', 'silhouette', 'calinski_harabasz',
                         'davies_bouldin', 'inertia', 'min_cluster_pct']].copy()
ranked_display.columns = ['Rank', 'K', 'Silhouette', 'Calinski-Harabasz',
                           'Davies-Bouldin', 'Inertia', 'Min Cluster %']
ranked_display['Min Cluster %'] = (ranked_display['Min Cluster %'] * 100).round(1).astype(str) + '%'
print(ranked_display.to_string(index=False))

# Warnings
print('\n--- Warnings ---')
warnings_found = False

# Check small clusters
for _, row in sweep_df.iterrows():
    if row['min_cluster_pct'] < SMALL_CLUSTER_THRESHOLD:
        print(f'  [!] K={int(row["k"])}: smallest cluster is {row["min_cluster_pct"]:.1%} '
              f'(< {SMALL_CLUSTER_THRESHOLD:.0%} threshold)')
        warnings_found = True

# Check silhouette plateau
sil_vals = sweep_df.sort_values('k')['silhouette'].values
for i in range(1, len(sil_vals)):
    if abs(sil_vals[i] - sil_vals[i - 1]) < 0.005:
        k1 = int(sweep_df.sort_values('k').iloc[i - 1]['k'])
        k2 = int(sweep_df.sort_values('k').iloc[i]['k'])
        print(f'  [~] Silhouette plateau between K={k1} and K={k2} '
              f'(delta={abs(sil_vals[i] - sil_vals[i-1]):.4f}). Simpler K may suffice.')
        warnings_found = True

# Check imbalance
for _, row in sweep_df.iterrows():
    k = int(row['k'])
    subset = profiles_df[profiles_df['k'] == k]
    max_pct = subset['pct'].max()
    min_pct = subset['pct'].min()
    if max_pct / max(min_pct, 0.001) > 10:
        print(f'  [!] K={k}: highly imbalanced — largest cluster is {max_pct:.1%}, '
              f'smallest is {min_pct:.1%} (ratio {max_pct/max(min_pct, 0.001):.0f}x)')
        warnings_found = True

if not warnings_found:
    print('  No warnings.')

# Recommendations
print('\n--- Recommendations ---')

# Best by silhouette
best_sil_row = sweep_df.loc[sweep_df['silhouette'].idxmax()]
print(f'\n  1. BEST BY SILHOUETTE:  K={int(best_sil_row["k"])}')
print(f'     Silhouette = {best_sil_row["silhouette"]:.4f}')
print(f'     Calinski-Harabasz = {best_sil_row["calinski_harabasz"]:.2f}')
print(f'     Davies-Bouldin = {best_sil_row["davies_bouldin"]:.4f}')
stab_row = stability_df[stability_df['k'] == int(best_sil_row['k'])]
if not stab_row.empty:
    print(f'     Stability (ARI) = {stab_row.iloc[0]["mean_ari"]:.4f}')
print(f'     Best statistical separation between clusters.')

# Best business simplicity (smallest K within 2% of best silhouette)
sil_threshold = best_sil_row['silhouette'] * 0.98
simple_candidates = sweep_df[
    (sweep_df['silhouette'] >= sil_threshold) &
    (sweep_df['k'] >= 3) &
    (sweep_df['k'] <= 7)
].sort_values('k')

if not simple_candidates.empty:
    simple_row = simple_candidates.iloc[0]
    print(f'\n  2. BEST BUSINESS SIMPLICITY:  K={int(simple_row["k"])}')
    print(f'     Silhouette = {simple_row["silhouette"]:.4f} '
          f'({(simple_row["silhouette"]/best_sil_row["silhouette"] - 1)*100:+.1f}% vs best)')
    print(f'     Fewer segments = easier to operationalize, name, and target.')
    print(f'     Recommended if silhouette difference is small (<2%).')
else:
    print(f'\n  2. BEST BUSINESS SIMPLICITY:  no candidate within 2% of best silhouette in K=3..7')

# Best balanced sizes
balance_scores = []
for _, row in sweep_df.iterrows():
    k = int(row['k'])
    if k < 3:
        continue
    subset = profiles_df[profiles_df['k'] == k]
    # Coefficient of variation of cluster sizes (lower = more balanced)
    cv = subset['size'].std() / subset['size'].mean() if subset['size'].mean() > 0 else 999
    balance_scores.append({'k': k, 'cv': cv, 'silhouette': row['silhouette']})

balance_df = pd.DataFrame(balance_scores)
# Filter to reasonable silhouette (top 60%)
sil_60 = balance_df['silhouette'].quantile(0.4)
good_balance = balance_df[balance_df['silhouette'] >= sil_60].sort_values('cv')

if not good_balance.empty:
    bal_row = good_balance.iloc[0]
    print(f'\n  3. BEST BALANCED SIZES:  K={int(bal_row["k"])}')
    print(f'     Size CV = {bal_row["cv"]:.3f} (lower = more balanced)')
    print(f'     Silhouette = {bal_row["silhouette"]:.4f}')
    print(f'     Most even distribution of customers across segments.')
    print(f'     Recommended if all segments need actionable size.')

# Tradeoff summary
print(f'\n--- Tradeoffs ---')
print(f'  - Lower K (2-3): cleaner separation, but segments too broad for targeting.')
print(f'    Each segment covers too many distinct behaviors.')
print(f'  - Medium K (4-6): good balance of granularity and actionability.')
print(f'    Each segment can have a distinct name, strategy, and budget.')
print(f'  - Higher K (7+): more granular, but risk of:')
print(f'    (a) tiny clusters with too few customers to act on,')
print(f'    (b) adjacent clusters that are hard to distinguish,')
print(f'    (c) lower stability across random seeds.')
print(f'  - Silhouette measures cluster tightness, not business value.')
print(f'    K=2 often wins on silhouette but is useless for marketing.')
print(f'  - Consider: can your team operationalize K distinct strategies?')
print(f'    If yes for K=5 but not K=7, choose K=5.')

# Detailed profiles for candidate Ks
print(f'\n--- Cluster Profiles for Candidate K values ---')
for k in candidate_ks:
    print(f'\n  K={k}:')
    subset = profiles_df[profiles_df['k'] == k].sort_values('mean_monetary', ascending=False)
    name_pool = ['Champions', 'Loyal', 'Potential Loyal', 'At Risk',
                 'Hibernating', 'New', 'About to Sleep', 'Lost',
                 'Niche High', 'Niche Low', 'Outliers', 'Micro']
    for i, (_, row) in enumerate(subset.iterrows()):
        name = name_pool[min(i, len(name_pool) - 1)]
        print(f'    C{int(row["cluster"])} "{name}" — '
              f'n={int(row["size"])} ({row["pct"]:.0%}) | '
              f'R={row["mean_recency"]:.0f}d  F={row["mean_frequency"]:.1f}  '
              f'M=R${row["mean_monetary"]:.0f}')

# ---------------------------------------------------------------------------
# 8. Integration Note
# ---------------------------------------------------------------------------
print(f'\n--- Integration Note ---')
print(f'  Current policy (03_train_models.py): max(silhouette) over K=2..8')
print(f'  Suggested improvement:')
print(f'    1. Expand sweep to K=2..10')
print(f'    2. Filter out K < 3 (too coarse for business use)')
print(f'    3. Filter out K where any cluster < 2% of customers')
print(f'    4. Among remaining, pick smallest K within 2% of best silhouette')
print(f'    5. Verify stability (ARI > 0.85) before accepting')
print(f'  This balances statistical quality with business actionability.')

# ---------------------------------------------------------------------------
# 9. Output Summary
# ---------------------------------------------------------------------------
print(f'\n{"=" * 70}')
print(f'OUTPUT FILES')
print(f'{"=" * 70}')
print(f'  CSVs:')
print(f'    {os.path.join(OUTPUT_DIR, "cluster_k_sweep_metrics.csv")}')
print(f'    {os.path.join(OUTPUT_DIR, "cluster_k_sweep_cluster_sizes.csv")}')
print(f'    {os.path.join(OUTPUT_DIR, "cluster_k_sweep_cluster_profiles.csv")}')
print(f'    {os.path.join(OUTPUT_DIR, "cluster_k_stability.csv")}')
print(f'  Figures:')
for fname in sorted(os.listdir(FIGURE_DIR)):
    if fname.endswith('.png'):
        print(f'    {os.path.join(FIGURE_DIR, fname)}')
print(f'\nDone.')
