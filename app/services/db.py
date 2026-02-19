import os
import pandas as pd
import psycopg2
from psycopg2 import pool
from dotenv import load_dotenv

load_dotenv()

_connection_pool = None


def get_pool():
    global _connection_pool
    if _connection_pool is None:
        database_url = os.environ.get('DATABASE_URL')
        if not database_url:
            raise RuntimeError('DATABASE_URL environment variable is not set')
        _connection_pool = pool.SimpleConnectionPool(1, 5, database_url)
    return _connection_pool


def get_connection():
    return get_pool().getconn()


def release_connection(conn):
    get_pool().putconn(conn)


def query_df(sql, params=None):
    conn = get_connection()
    try:
        df = pd.read_sql_query(sql, conn, params=params)
        return df
    finally:
        release_connection(conn)


def query_df_readonly(sql, params=None):
    """Execute a SELECT query inside a READ ONLY transaction.

    Use this for AI-generated SQL to prevent any data modification
    even if the keyword blocklist is bypassed."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
        df = pd.read_sql_query(sql, conn, params=params)
        conn.rollback()
        return df
    finally:
        release_connection(conn)
