# ecommerce-ai-recommender
AI-powered product recommendation system using CrewAI

## Data Pipeline

A 3-layer warehouse structure (raw → staging → mart) for the Olist e-commerce dataset in Supabase/Postgres.

### Architecture

```
raw.*     → 1:1 CSV mapping, minimal constraints
stg.*     → Cleaned views with parsing, validation, deduplication
mart.*    → Analytics-ready fact/aggregate tables for ML
meta.*    → ETL run tracking and data quality results
```

### Prerequisites

- Python 3.8+ with `psycopg2` installed
- Supabase project (or any Postgres 13+)
- Olist CSV files in `olist files/` directory

```bash
pip install psycopg2-binary
```

### How to Run

#### Step 1: Get Your Supabase Connection String

From your Supabase dashboard:
1. Go to **Settings** → **Database**
2. Copy the **Connection string** (URI format)
3. Replace `[YOUR-PASSWORD]` with your database password

```bash
export DATABASE_URL="postgresql://postgres.[project-ref]:[password]@aws-0-[region].pooler.supabase.com:6543/postgres"
```

#### Step 2: Create Schemas and Meta Tables

```bash
psql "$DATABASE_URL" -f sql/00_schemas.sql
```

#### Step 3: Create Raw Tables

```bash
psql "$DATABASE_URL" -f sql/01_raw_tables.sql
```

#### Step 4: Load CSV Data

```bash
# Set environment variables
export DATABASE_URL="postgresql://..."
export DATA_DIR="./olist files"  # Optional, defaults to ./olist files

# Run the loader
python scripts/01_load_raw.py
```

Expected output:
```
2024-01-15 10:30:00 - INFO - Data directory: olist files
2024-01-15 10:30:00 - INFO - Starting raw data load...
2024-01-15 10:30:01 - INFO - Loading olist_customers_dataset.csv -> raw.customers
2024-01-15 10:30:02 - INFO -   Loaded 99,441 rows into raw.customers
...
2024-01-15 10:30:45 - INFO - TOTAL: 1,556,425 rows
```

#### Step 5: Create Staging Views

```bash
psql "$DATABASE_URL" -f sql/02_staging_clean.sql
```

#### Step 6: Run Data Quality Checks

```bash
psql "$DATABASE_URL" -f sql/03_validation_checks.sql
```

View results:
```sql
SELECT check_name, severity, bad_row_count,
       CASE WHEN bad_row_count = 0 THEN 'PASS' ELSE severity END AS status
FROM meta.data_quality_results
WHERE run_id = (SELECT MAX(run_id) FROM meta.etl_runs WHERE run_type = 'validation')
ORDER BY bad_row_count DESC;
```

#### Step 7: Build Mart Tables

```bash
psql "$DATABASE_URL" -f sql/04_mart_tables.sql
```

### Verification Checklist

After running the full pipeline:

```sql
-- Check raw table counts
SELECT 'raw.orders' AS tbl, COUNT(*) FROM raw.orders
UNION ALL SELECT 'raw.customers', COUNT(*) FROM raw.customers
UNION ALL SELECT 'raw.order_items', COUNT(*) FROM raw.order_items
UNION ALL SELECT 'raw.products', COUNT(*) FROM raw.products;

-- Check mart table counts (delivered orders only)
SELECT 'mart.order_fact' AS tbl, COUNT(*) FROM mart.order_fact
UNION ALL SELECT 'mart.order_item_fact', COUNT(*) FROM mart.order_item_fact
UNION ALL SELECT 'mart.customer_agg', COUNT(*) FROM mart.customer_agg
UNION ALL SELECT 'mart.product_agg', COUNT(*) FROM mart.product_agg;

-- Verify payment reconciliation (should be mostly exact matches)
SELECT
    CASE WHEN ABS(payment_diff) < 0.01 THEN 'exact' ELSE 'diff' END AS match,
    COUNT(*) AS orders
FROM mart.order_fact
GROUP BY 1;
```

Expected results:
- `raw.orders`: ~99,441 rows
- `raw.order_items`: ~112,650 rows
- `mart.order_fact`: ~96,000 rows (delivered orders only)
- Payment diff: >97% exact matches

### File Structure

```
sql/
├── 00_schemas.sql          # Schemas + meta tables
├── 01_raw_tables.sql       # Raw table definitions
├── 02_staging_clean.sql    # Staging views
├── 03_validation_checks.sql # Data quality checks
└── 04_mart_tables.sql      # Mart fact/agg tables

scripts/
└── 01_load_raw.py          # Python CSV loader
```

### Known Dataset Quirks

1. **Geolocation duplicates**: Multiple lat/lng per zip prefix (averaged in `stg.geo_zip_prefix`)
2. **Multiple payments**: Some orders have split payments (aggregated in `stg.payments_by_order`)
3. **Typo in products**: Column `product_name_lenght` preserved in raw, fixed in staging
4. **Null timestamps**: Non-delivered orders have NULL delivery dates (filtered in mart)
5. **Portuguese text**: Category names translated via `raw.category_translation`
