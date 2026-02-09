# E-commerce AI Recommendation System — Implementation Prompt

You are building a smart product recommendation system designed to increase Average Order Value (AOV) for e-commerce businesses. The system translates historical purchase data into actionable business insights, probabilistic predictions, and intelligent recommendations.

## Project State — What Already Exists

The data pipeline is **fully built and operational** on Supabase PostgreSQL:

### Database (Supabase PostgreSQL)
- **Raw layer** (`raw.*`): 9 tables loaded from Olist CSV files (~1.56M rows total)
- **Staging layer** (`stg.*`): 8 cleaned/enriched views
- **Mart layer** (`mart.*`): 5 analytics-ready tables:
  - `mart.order_fact` — one row per delivered order (order_id, customer_id, customer_unique_id, purchase_ts, delivery_days, items_count, items_total, freight_total, order_total, payment_total, payment_count, max_installments, payment_types, payment_diff)
  - `mart.order_item_fact` — one row per order item (order_id, order_item_id, customer_unique_id, purchase_ts, product_id, product_category_name_english, seller_id, price, freight_value, item_total)
  - `mart.customer_agg` — customer-level aggregates (customer_unique_id, orders_count, total_spend, avg_order_value, first_purchase_ts, last_purchase_ts, days_since_last_purchase, customer_tenure_days, top_category_english)
  - `mart.product_agg` — product-level aggregates (product_id, product_category_name_english, orders_count, items_sold, buyers_count, revenue_total, avg_price, min_price, max_price, avg_freight)
  - `mart.seller_agg` — seller-level aggregates (seller_id, seller_city, seller_state, orders_count, items_sold, customers_count, revenue_total)
- **Meta layer** (`meta.*`): ETL run tracking and data quality results

### Existing Files
- `sql/00_schemas.sql` through `sql/04_mart_tables.sql` — complete SQL pipeline
- `scripts/01_load_raw.py` — CSV loader using psycopg2 COPY
- `.env.example` — DATABASE_URL template for Supabase connection
- `requirements.txt` — currently only psycopg2-binary and python-dotenv
- `olist files/` — 9 CSV source files (246MB)

### Connection
- Database: Supabase PostgreSQL via `DATABASE_URL` environment variable
- Format: `postgresql://postgres:[PASSWORD]@db.[PROJECT-REF].supabase.co:5432/postgres`

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.11 |
| Database | Supabase PostgreSQL (existing) |
| ML/Data | pandas, scikit-learn, mlxtend, lifetimes |
| Visualization | matplotlib, seaborn (analysis), Plotly (dashboard charts) |
| Web Framework | Flask + Jinja2 (server-rendered) |
| Frontend | HTML + CSS + JavaScript (vanilla) + Plotly.js |
| Deployment | Railway (Flask app) + Supabase (database) |
| Model Storage | joblib .pkl files served from the app |

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────┐
│                    RAILWAY                           │
│  ┌─────────────────────────────────────────────┐    │
│  │            Flask Application                 │    │
│  │  ┌──────────┐  ┌──────────┐  ┌───────────┐ │    │
│  │  │Dashboard │  │Product   │  │Customer   │ │    │
│  │  │Routes    │  │Recommend │  │Profile    │ │    │
│  │  └────┬─────┘  └────┬─────┘  └─────┬─────┘ │    │
│  │       │              │              │        │    │
│  │  ┌────▼──────────────▼──────────────▼────┐  │    │
│  │  │          Service Layer                │  │    │
│  │  │  ┌─────────┐ ┌────────────┐           │  │    │
│  │  │  │Co-      │ │CLV + Alive │           │  │    │
│  │  │  │Purchase │ │Probability │           │  │    │
│  │  │  └─────────┘ └────────────┘           │  │    │
│  │  │  ┌─────────┐ ┌────────┐              │  │    │
│  │  │  │Cluster  │ │Ranking │              │  │    │
│  │  │  │Service  │ │Engine  │              │  │    │
│  │  │  └─────────┘ └────────┘              │  │    │
│  │  └──────────────────┬────────────────────┘  │    │
│  │                     │                        │    │
│  │  ┌──────────────────▼────────────────────┐  │    │
│  │  │     Pre-trained Models (.pkl)          │  │    │
│  │  │  co_purchase_rules.pkl                 │  │    │
│  │  │  cluster_model.pkl                     │  │    │
│  │  │  clv_bgf_model.pkl (BG/NBD)           │  │    │
│  │  │  clv_ggf_model.pkl (Gamma-Gamma)      │  │    │
│  │  └───────────────────────────────────────┘  │    │
│  └─────────────────────────────────────────────┘    │
└──────────────────────┬──────────────────────────────┘
                       │ DATABASE_URL
              ┌────────▼────────┐
              │   SUPABASE      │
              │   PostgreSQL    │
              │   (mart tables) │
              └─────────────────┘
```

---

## Target Folder Structure

```
ecommerce-ai-recommender/
├── app/
│   ├── __init__.py                  # Flask app factory
│   ├── config.py                    # Configuration (env vars, paths)
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── dashboard.py             # Main dashboard routes
│   │   ├── products.py              # Product recommendation routes
│   │   └── customers.py             # Customer profile routes
│   ├── services/
│   │   ├── __init__.py
│   │   ├── db.py                    # Database connection (psycopg2 pool)
│   │   ├── copurchase_service.py    # Co-purchase / association rules
│   │   ├── cluster_service.py       # RFM + K-Means clustering
│   │   ├── clv_service.py           # CLV + P(alive) via BG/NBD + Gamma-Gamma
│   │   └── recommendation_service.py # Ranking engine (combines all)
│   ├── templates/
│   │   ├── base.html                # Base template with nav
│   │   ├── dashboard.html           # KPI dashboard
│   │   ├── products.html            # Product recommendations
│   │   └── customers.html           # Customer profile
│   └── static/
│       ├── css/
│       │   └── style.css            # Custom styles
│       └── js/
│           └── main.js              # Chart interactions
├── scripts/
│   ├── 01_load_raw.py               # EXISTING — CSV loader
│   ├── 02_feature_engineering.py    # NEW — Build ML feature tables
│   ├── 03_train_models.py           # NEW — Train all ML models
│   └── 04_generate_recommendations.py # NEW — Pre-compute recommendations
├── models/                           # NEW — Saved trained models
│   └── .gitkeep
├── notebooks/                        # NEW — EDA and experimentation
│   └── 01_eda_exploration.ipynb
├── sql/
│   ├── 00_schemas.sql               # EXISTING
│   ├── 01_raw_tables.sql            # EXISTING
│   ├── 02_staging_clean.sql         # EXISTING
│   ├── 03_validation_checks.sql     # EXISTING
│   ├── 04_mart_tables.sql           # EXISTING
│   └── 05_ml_feature_tables.sql     # NEW — ML-specific feature tables
├── tests/
│   ├── __init__.py
│   ├── test_services.py
│   └── test_routes.py
├── .env.example                      # EXISTING (update with new vars)
├── .gitignore                        # EXISTING (update)
├── requirements.txt                  # EXISTING (update with all deps)
├── Procfile                          # NEW — Railway deployment
├── runtime.txt                       # NEW — Python version
└── run.py                            # NEW — Flask entry point
```

---

## Implementation Phases

### PHASE 1: Feature Engineering & ML Data Preparation
**File: `scripts/02_feature_engineering.py`**
**File: `sql/05_ml_feature_tables.sql`**

Create ML-ready feature sets by querying the mart tables:

#### 1.1 RFM Features (for clustering)
Query `mart.customer_agg` to build RFM matrix:
- **Recency**: `days_since_last_purchase`
- **Frequency**: `orders_count`
- **Monetary**: `total_spend`

Preprocessing:
- Remove customers with only 1 order (insufficient data for patterns)
- Apply `StandardScaler` to normalize RFM values
- Store scaled features for clustering

#### 1.2 Co-Purchase Transaction Matrix
Query `mart.order_item_fact` to build:
- **Transaction basket**: group products by `order_id` (one-hot encoded)
- Filter: only products with >= 5 total sales (avoid noise)
- Filter: only orders with >= 2 items (single-item orders have no co-purchase signal)
- Output: sparse boolean DataFrame (rows=orders, cols=products)

#### 1.3 CLV + Alive Probability Features (BG/NBD + Gamma-Gamma)
Query `mart.order_fact` grouped by `customer_unique_id`:
- `frequency`: number of repeat purchases (orders_count - 1)
- `recency`: time between first and last purchase (in days)
- `T`: time between first purchase and analysis date (in days)
- `monetary_value`: average order value (for Gamma-Gamma model)
- Filter: only customers with frequency >= 1 (at least 2 purchases)

---

### PHASE 2: Model Training
**File: `scripts/03_train_models.py`**

#### 2.1 Customer Clustering (RFM + K-Means)
```python
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score
```
- Scale RFM features with `StandardScaler`
- Test K from 2 to 8, select optimal K using silhouette score + elbow method
- Train final K-Means model
- Assign cluster labels and create descriptive names:
  - e.g., "Champions" (high R, high F, high M)
  - "At Risk" (low R, high F, high M)
  - "New Customers" (high R, low F, low M)
  - "Lost" (low R, low F, low M)
- Save: `models/cluster_model.pkl` (contains scaler + kmeans + label mapping)

#### 2.2 Co-Purchase Analysis (FP-Growth + Co-occurrence)
```python
from mlxtend.frequent_patterns import fpgrowth, association_rules
```
**FP-Growth Association Rules:**
- Run FP-Growth with `min_support=0.02`
- Generate rules with `min_confidence=0.3`
- Filter by `lift > 1.5`
- Store top rules per product

**Co-occurrence Matrix:**
- For each product pair in the same order, count co-occurrences
- Normalize by individual product frequency
- Store as product-to-product similarity matrix

- Save: `models/copurchase_rules.pkl` (rules DataFrame + co-occurrence matrix)

#### 2.3 CLV + Alive Probability (BG/NBD + Gamma-Gamma)
```python
from lifetimes import BetaGeoFitter, GammaGammaFitter
```
**BG/NBD Model (Purchase Frequency + Alive Probability):**
- Fit BetaGeoFitter on frequency, recency, T
- Predict: `conditional_expected_number_of_purchases_up_to_time()` for 90/180/365 days
- Predict: `conditional_probability_alive()` per customer — **this replaces churn prediction**
  - P(alive) close to 1.0 = active customer
  - P(alive) close to 0.0 = likely churned/one-time buyer
- This is the ideal approach for marketplace data where ~96% of customers are one-time buyers
- Save: `models/clv_bgf_model.pkl`

**Gamma-Gamma Model (Monetary Value):**
- Fit GammaGammaFitter on frequency, monetary_value (repeat customers only, frequency >= 1)
- Predict: `conditional_expected_average_profit()` per customer
- Combined CLV = expected_purchases x expected_avg_profit
- Save: `models/clv_ggf_model.pkl`

**Important note on Olist data:** ~96.4% of customers are one-time buyers (marketplace nature).
The BG/NBD model naturally handles this — it assigns low P(alive) to one-time buyers and
calibrated probabilities to repeat buyers. This is why we use BG/NBD instead of binary
churn classification (which would fail with 96:4 class imbalance).

#### 2.4 Recommendation Ranking Engine
Define scoring function that combines all signals:
```
final_score = (
    0.40 * co_purchase_lift_normalized +
    0.30 * cluster_affinity_score +
    0.20 * popularity_score +
    0.10 * price_similarity_score
)
```
- For a given product: get top co-purchased products from association rules
- For a given customer: get their cluster, find popular products in that cluster
- Weight by P(alive) from BG/NBD — prioritize recommendations for "alive" customers
- Rank candidates by final_score
- Return top 5 recommendations with confidence scores
- Save: `models/recommendation_weights.pkl` (weights + product lookup tables)

---

### PHASE 3: Flask Web Application
**Directory: `app/`**

#### 3.1 App Factory & Configuration
**`app/__init__.py`** — Flask app factory pattern:
- Load environment variables
- Initialize database connection pool
- Load pre-trained models into memory on startup
- Register route blueprints

**`app/config.py`**:
- `DATABASE_URL` from env
- `MODEL_DIR` path to models/
- `SECRET_KEY` for Flask sessions

**`run.py`** — Entry point:
```python
from app import create_app
app = create_app()
if __name__ == '__main__':
    app.run(debug=True, port=5000)
```

#### 3.2 Database Service
**`app/services/db.py`**:
- Connection pool using psycopg2 (SimpleConnectionPool or ThreadedConnectionPool)
- Context manager for safe connection handling
- Helper: `query_df(sql, params)` — returns pandas DataFrame
- Reuse `DATABASE_URL` from environment

#### 3.3 Service Layer
Each service loads its model on init and exposes prediction methods:

**`copurchase_service.py`**:
- `get_recommendations(product_id, top_n=5)` — list of {product_id, product_name, category, lift, confidence}
- `get_top_bundles(top_n=10)` — most common product pairs

**`cluster_service.py`**:
- `get_customer_cluster(customer_unique_id)` — {cluster_id, cluster_name, cluster_stats}
- `get_cluster_summary()` — all clusters with size, avg_spend, top_categories
- `get_cluster_kpis(cluster_id)` — detailed KPIs per cluster

**`clv_service.py`** (also handles alive/churn probability via BG/NBD):
- `predict_clv(customer_unique_id, days=365)` — {expected_purchases, expected_clv, p_alive}
- `get_alive_probability(customer_unique_id)` — P(alive) from BG/NBD (replaces churn)
- `get_at_risk_customers(top_n=20)` — customers with lowest P(alive) among repeat buyers
- `get_avg_clv()` — average CLV across all customers
- `get_clv_distribution()` — CLV histogram data for dashboard
- `get_alive_distribution()` — P(alive) histogram for dashboard

**`recommendation_service.py`** (orchestrator):
- `get_product_recommendations(product_id, top_n=5)` — ranked list with scores
- `get_customer_recommendations(customer_unique_id, top_n=5)` — personalized recommendations
- `get_recommendation_impact(product_id, cluster_id)` — expected AOV impact

#### 3.4 Route Blueprints

**`routes/dashboard.py`** — Main Dashboard (`/`):
Template renders KPI cards + charts:
- Current AOV (from mart.order_fact: AVG(order_total))
- AOV Growth Potential (estimated from recommendations)
- Top Bundles (from co-purchase service)
- Active Customer Rate (from CLV service: % with P(alive) > 0.5 among repeat buyers)
- Average CLV (from CLV service)
- Geographic Distribution (orders by state from mart.order_fact + raw.customers)
- Average Delivery Time (from mart.order_fact: AVG(delivery_days))
- Cancellation/Refund Rate (from stg.orders_clean: non-delivered orders)
- Cluster Distribution (from cluster service: cluster sizes + key metrics)

All charts rendered with Plotly.js (server sends JSON data, client renders interactive charts).

**`routes/products.py`** — Product Recommendations (`/products`):
- Product selector (dropdown/search from mart.product_agg)
- On product selection (`/products/<product_id>`):
  - Complementary products (from co-purchase rules)
  - Association strength (lift, confidence scores)
  - Recommendation ranking per cluster
  - Cluster population size for each recommendation

**`routes/customers.py`** — Customer Profile (`/customers`):
- Customer selector (dropdown/search from mart.customer_agg)
- On customer selection (`/customers/<customer_unique_id>`):
  - Purchase profile: all order history, total_spend, avg_order_value, orders_count
  - Preferred categories (from mart.order_item_fact grouped by category)
  - P(alive) / activity probability (from BG/NBD model — replaces churn prediction)
  - Cluster assignment and cluster characteristics
  - Personalized product recommendations
  - Predicted CLV (next 90/180/365 days)

#### 3.5 Templates (Jinja2 + HTML/CSS/JS)

**`templates/base.html`**:
- Clean, professional layout with sidebar navigation
- Responsive design (CSS Grid/Flexbox)
- Include Plotly.js CDN
- Navigation: Dashboard | Products | Customers
- Color scheme: professional business dashboard (dark sidebar, light content area)

**`templates/dashboard.html`**:
- KPI cards row (AOV, CLV, Active Customer Rate, Top Bundles count)
- Charts section:
  - AOV trend over time (Plotly line chart)
  - Cluster distribution (Plotly pie/donut chart)
  - Top 10 product bundles (Plotly horizontal bar chart)
  - P(alive) distribution (Plotly histogram — from BG/NBD model)
  - Geographic heatmap (orders by state — Plotly choropleth or bar chart)

**`templates/products.html`**:
- Product search/dropdown at top
- Results panel:
  - Product info card (name, category, price, sales count)
  - Recommended products table (product, category, lift, confidence, score)
  - Visual: relationship strength chart (Plotly radar or bar)

**`templates/customers.html`**:
- Customer search/dropdown at top
- Results panel:
  - Customer profile card (orders, spend, tenure, cluster)
  - Purchase history table (recent orders)
  - Category preferences chart (Plotly pie)
  - P(alive) indicator (gauge chart — probability customer is still active)
  - CLV prediction display
  - Personalized recommendations list

---

### PHASE 4: Deployment on Railway

#### 4.1 Deployment Files

**`Procfile`**:
```
web: gunicorn run:app --bind 0.0.0.0:$PORT --workers 2
```

**`runtime.txt`**:
```
python-3.11.6
```

**`requirements.txt`** (complete):
```
# Web Framework
Flask==3.1.0
gunicorn==23.0.0

# Database
psycopg2-binary>=2.9.0

# Data & ML
pandas>=2.0.0
numpy>=1.24.0
scikit-learn>=1.3.0
mlxtend>=0.23.0
lifetimes>=0.11.2
scipy>=1.11.0

# Visualization
matplotlib>=3.7.0
seaborn>=0.13.0
plotly>=5.17.0

# Utilities
python-dotenv>=1.0.0
joblib>=1.3.0
```

#### 4.2 Environment Variables (Railway Dashboard)
```
DATABASE_URL=postgresql://postgres:[PASSWORD]@db.[REF].supabase.co:5432/postgres
FLASK_ENV=production
SECRET_KEY=[generate-random-key]
MODEL_DIR=./models
```

#### 4.3 Deployment Steps
1. Push code to GitHub
2. Connect GitHub repo to Railway
3. Set environment variables in Railway dashboard
4. Railway auto-detects Python, installs dependencies, runs Procfile
5. Get public URL

---

## Implementation Order (Step by Step)

Execute these phases **in order**. Each phase builds on the previous one.

### Step 1: Update project dependencies
- Update `requirements.txt` with all libraries listed above
- Create `Procfile`, `runtime.txt`, `run.py`
- Update `.gitignore` to include: `models/*.pkl`, `__pycache__/`, `*.pyc`, `.env`
- Create empty directories: `app/`, `models/`, `notebooks/`, `tests/`

### Step 2: Feature Engineering (`scripts/02_feature_engineering.py`)
- Connect to Supabase using DATABASE_URL
- Query mart tables and build all feature sets (RFM, co-purchase transactions, CLV/alive features)
- Save intermediate DataFrames for inspection
- Print summary statistics

### Step 3: Model Training (`scripts/03_train_models.py`)
- Train all 3 models (clustering, co-purchase, CLV+alive via BG/NBD+Gamma-Gamma)
- Print evaluation metrics for each model (silhouette score for clustering, support/confidence/lift for rules, model summary for BG/NBD)
- Save all models to `models/` directory as .pkl files
- Generate training report with key metrics

### Step 4: Flask App — Core Structure
- Create app factory (`app/__init__.py`)
- Create config (`app/config.py`)
- Create database service (`app/services/db.py`)
- Create `run.py` entry point
- Verify: `python run.py` starts and shows a basic page

### Step 5: Flask App — Service Layer
- Implement all 4 services (copurchase, cluster, clv+alive, recommendation)
- Each service loads its model and exposes query methods
- Test each service independently

### Step 6: Flask App — Routes & Templates
- Build base template with navigation
- Implement dashboard route + template with all KPIs and charts
- Implement product route + template with recommendation display
- Implement customer route + template with profile and predictions
- Verify: full app works locally with `python run.py`

### Step 7: Deploy to Railway
- Ensure all files committed to GitHub
- Configure Railway with environment variables
- Deploy and verify public URL works
- Test all pages function correctly with production database

---

## Constraints & Guidelines

1. **Use existing mart tables** — do NOT modify the existing SQL pipeline (sql/00 through sql/04). Build ML features by querying mart tables from Python.
2. **Models are pre-trained** — train offline via scripts, load at Flask startup. No training at request time.
3. **No review data in MVP** — skip stg.reviews_clean for now.
4. **No geolocation enrichment** — use city/state from raw tables for basic geographic stats, don't modify mart tables.
5. **No real-time** — batch predictions, refreshed by re-running training scripts.
6. **No deep learning** — scikit-learn, mlxtend, lifetimes only.
7. **Server-rendered** — Flask serves HTML via Jinja2. JavaScript only for Plotly chart interactivity and dropdowns.
8. **Keep it simple** — this is an MVP/demo. Prioritize working features over perfection.
9. **Professional UI** — clean, business-grade dashboard. Not fancy, but polished and readable.
10. **Hebrew-friendly** — the UI is in English, but keep in mind the end user may prefer RTL. For MVP, English is fine.
