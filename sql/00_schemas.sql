-- ============================================================================
-- 00_schemas.sql
-- Creates the 4-layer schema structure and meta tables for ETL tracking
-- ============================================================================

-- ----------------------------------------------------------------------------
-- SCHEMAS
-- ----------------------------------------------------------------------------

-- Raw layer: 1:1 mapping of CSV files, minimal transformations
CREATE SCHEMA IF NOT EXISTS raw;

-- Staging layer: cleaned, validated, and standardized data
CREATE SCHEMA IF NOT EXISTS stg;

-- Mart layer: analytics-ready fact and aggregate tables for ML
CREATE SCHEMA IF NOT EXISTS mart;

-- Meta layer: ETL run tracking and data quality results
CREATE SCHEMA IF NOT EXISTS meta;

-- ----------------------------------------------------------------------------
-- META TABLES
-- ----------------------------------------------------------------------------

-- Track each ETL run
CREATE TABLE IF NOT EXISTS meta.etl_runs (
    run_id          SERIAL PRIMARY KEY,
    run_type        TEXT NOT NULL,              -- 'raw_load', 'staging_build', 'mart_build', 'validation'
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'running',  -- 'running', 'success', 'failed'
    rows_loaded     INTEGER,
    error_message   TEXT,
    metadata        JSONB                       -- flexible field for additional info
);

-- Store data quality check results
CREATE TABLE IF NOT EXISTS meta.data_quality_results (
    id              SERIAL PRIMARY KEY,
    run_id          INTEGER REFERENCES meta.etl_runs(run_id),
    check_name      TEXT NOT NULL,              -- e.g., 'uniqueness_orders_order_id'
    table_name      TEXT NOT NULL,              -- e.g., 'raw.orders'
    check_type      TEXT NOT NULL,              -- 'uniqueness', 'null', 'range', 'referential'
    severity        TEXT NOT NULL,              -- 'warn', 'fail'
    bad_row_count   INTEGER NOT NULL DEFAULT 0,
    total_row_count INTEGER,
    sample_query    TEXT,                       -- SQL to retrieve sample bad rows
    checked_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Index for efficient lookups
CREATE INDEX IF NOT EXISTS idx_dq_results_run_id ON meta.data_quality_results(run_id);
CREATE INDEX IF NOT EXISTS idx_dq_results_check_name ON meta.data_quality_results(check_name);
CREATE INDEX IF NOT EXISTS idx_dq_results_severity ON meta.data_quality_results(severity);

-- ----------------------------------------------------------------------------
-- HELPER FUNCTION: Start a new ETL run
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION meta.start_etl_run(p_run_type TEXT)
RETURNS INTEGER AS $$
DECLARE
    v_run_id INTEGER;
BEGIN
    INSERT INTO meta.etl_runs (run_type, status)
    VALUES (p_run_type, 'running')
    RETURNING run_id INTO v_run_id;

    RETURN v_run_id;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------------
-- HELPER FUNCTION: Complete an ETL run
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION meta.complete_etl_run(
    p_run_id INTEGER,
    p_status TEXT DEFAULT 'success',
    p_rows_loaded INTEGER DEFAULT NULL,
    p_error_message TEXT DEFAULT NULL
)
RETURNS VOID AS $$
BEGIN
    UPDATE meta.etl_runs
    SET finished_at = NOW(),
        status = p_status,
        rows_loaded = p_rows_loaded,
        error_message = p_error_message
    WHERE run_id = p_run_id;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------------
-- HELPER FUNCTION: Log a data quality check result
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION meta.log_dq_check(
    p_run_id INTEGER,
    p_check_name TEXT,
    p_table_name TEXT,
    p_check_type TEXT,
    p_severity TEXT,
    p_bad_row_count INTEGER,
    p_total_row_count INTEGER DEFAULT NULL,
    p_sample_query TEXT DEFAULT NULL
)
RETURNS VOID AS $$
BEGIN
    INSERT INTO meta.data_quality_results (
        run_id, check_name, table_name, check_type,
        severity, bad_row_count, total_row_count, sample_query
    )
    VALUES (
        p_run_id, p_check_name, p_table_name, p_check_type,
        p_severity, p_bad_row_count, p_total_row_count, p_sample_query
    );
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- END OF 00_schemas.sql
-- ============================================================================
