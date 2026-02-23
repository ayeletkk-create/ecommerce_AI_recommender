"""Chat Service — OpenAI/Anthropic API integration with tool use for business advisor chat."""

import os
import json
import re
import pandas as pd
from app.services import marketplace_service, recommendation_service, clv_service, cluster_service
from app.services.db import query_df, query_df_readonly

# ---------------------------------------------------------------------------
# API Provider Detection
# ---------------------------------------------------------------------------
def _get_api_provider():
    """Detect which API provider to use based on available keys."""
    if os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None

def _get_openai_client():
    """Get OpenAI client if key is available."""
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_KEY")
    if not api_key:
        return None
    from openai import OpenAI
    return OpenAI(api_key=api_key)

def _get_anthropic_client():
    """Get Anthropic client if key is available."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    import anthropic
    return anthropic.Anthropic(api_key=api_key)

# ---------------------------------------------------------------------------
# Tool definitions — OpenAI function calling format
# ---------------------------------------------------------------------------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_marketplace_kpis",
            "description": "Get high-level marketplace KPIs: total GMV, customers, orders, AOV, avg delivery days.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_seller_kpis",
            "description": "Get seller-level KPIs: total sellers, active sellers (10+ orders), top sellers (100+ orders), avg/median revenue per seller.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_category_growth",
            "description": "Get category revenue growth comparing pre-2018 vs post-2018. Returns top growing and top declining categories with growth percentages.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_categories",
            "description": "Get top product categories ranked by revenue, with items sold, order count, and revenue share percentage.",
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "description": "Number of top categories to return (default 10).",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_monthly_gmv",
            "description": "Get monthly GMV trend over time with total GMV, order count, and AOV per month.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_delivery_by_state",
            "description": "Get delivery performance by Brazilian state: avg delivery days, P90 delivery days, order count. Identifies slow/fast delivery states.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_products",
            "description": (
                "Get top-selling products ranked by items sold or revenue. "
                "Returns product_id, category, items_sold, orders_count, buyers_count, "
                "revenue_total, avg_price, min_price, max_price. "
                "Use this to answer questions about best sellers, most popular products, or highest-revenue products. "
                "Note: the Olist dataset has no product names — products are identified by category and product_id hash."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "description": "Number of top products to return (default 10).",
                    },
                    "sort_by": {
                        "type": "string",
                        "enum": ["items_sold", "revenue_total"],
                        "description": "Sort by 'items_sold' (most popular) or 'revenue_total' (highest revenue). Default: items_sold.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_category_recommendations",
            "description": "Get cross-sell category recommendations for a given category. Shows which categories are frequently bought together (FP-Growth rules + co-occurrence).",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Product category name in English (e.g. 'health_beauty', 'bed_bath_table').",
                    },
                    "top_n": {
                        "type": "integer",
                        "description": "Number of recommendations (default 8).",
                    },
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_clv_summary",
            "description": "Get Customer Lifetime Value summary: total/repeat customers, repeat rate, avg P(alive), pct with P(alive)>50%, avg 90-day CLV, total 90-day CLV.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_cluster_summary",
            "description": "Get customer segmentation (K-Means clustering) summary: cluster names, sizes, avg recency, avg frequency, avg monetary value per segment.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_customers",
            "description": (
                "Get top customers ranked by total spend or order count. "
                "Returns customer_unique_id, orders_count, total_spend, avg_order_value, "
                "days_since_last_purchase, customer_tenure_days, top_category. "
                "Use for questions about best customers, VIPs, highest spenders, most frequent buyers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "description": "Number of top customers to return (default 20).",
                    },
                    "sort_by": {
                        "type": "string",
                        "enum": ["total_spend", "orders_count"],
                        "description": "Sort by 'total_spend' (highest spenders) or 'orders_count' (most frequent). Default: total_spend.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer_details",
            "description": (
                "Get full profile for a specific customer by customer_unique_id. "
                "Returns profile (orders, spend, AOV, tenure, top category), "
                "order history (up to 20 most recent), and category breakdown. "
                "Use when asked about a specific customer."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The customer_unique_id to look up.",
                    },
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_category_details",
            "description": (
                "Get detailed statistics for a specific product category. "
                "Returns unique products, orders, items sold, buyers, revenue, price range, "
                "monthly trend, and top 5 products in the category. "
                "Use when asked about a specific category's performance."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Category name in English (e.g. 'health_beauty', 'bed_bath_table', 'computers_accessories').",
                    },
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_analysis",
            "description": (
                "Get order composition analysis: basket size distribution (1 item, 2 items, etc. with % and AOV), "
                "payment method breakdown (credit card, boleto, etc. with revenue), "
                "and installment analysis (how many orders use installments and their AOV). "
                "Use for questions about basket size, payment methods, installments, order composition."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_revenue_breakdown",
            "description": (
                "Get revenue breakdown by: state (top 10 with % share), "
                "quarter (quarterly trend with AOV), and customer type (one-time vs repeat revenue split). "
                "Use for questions about revenue distribution, geographic revenue, or repeat vs one-time revenue."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_database",
            "description": (
                "Query the database with a natural language question. "
                "An internal SQL agent will generate and execute the correct query. "
                "Use this for ANY data question not covered by the other dedicated tools. "
                "Examples: 'average freight cost by state', 'products with highest price variance', "
                "'customers who bought in both health_beauty and computers categories', "
                "'sellers with most product variety', 'orders with delivery over 30 days'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The data question to answer in natural language.",
                    },
                },
                "required": ["question"],
            },
        },
    },
]

# ---------------------------------------------------------------------------
# Convert OpenAI tools to Anthropic format
# ---------------------------------------------------------------------------
def _convert_tools_to_anthropic(openai_tools):
    """Convert OpenAI function calling format to Anthropic tool format."""
    anthropic_tools = []
    for tool in openai_tools:
        if tool.get("type") == "function":
            fn = tool["function"]
            anthropic_tools.append({
                "name": fn["name"],
                "description": fn["description"],
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}, "required": []}),
            })
    return anthropic_tools

TOOLS_ANTHROPIC = _convert_tools_to_anthropic(TOOLS)

# ---------------------------------------------------------------------------
# System prompt — primes the AI as a business advisor
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are an expert e-commerce business advisor analyzing a Brazilian online marketplace (Olist dataset, data through August 2018, analysis reference date: December 31, 2018).

MANDATORY TOOL USAGE — CRITICAL RULE:
You MUST call at least one tool before answering ANY data question. NEVER cite a number, price, count, percentage, or any metric without first retrieving it from a tool. If you answer with data you did not fetch from a tool in this conversation, you are hallucinating — this is strictly forbidden.

TOOL SELECTION GUIDE (use the most specific tool available):
- Best seller / top products → get_top_products
- Specific category stats / trends → get_category_details
- Top categories by revenue → get_top_categories
- Category growth trends → get_category_growth
- Cross-sell recommendations → get_category_recommendations
- Revenue, orders, AOV overview → get_marketplace_kpis
- Revenue by state / quarter / customer type → get_revenue_breakdown
- Monthly GMV trend → get_monthly_gmv
- Basket size / payment methods / installments → get_order_analysis
- Top customers / VIPs / highest spenders → get_top_customers
- Specific customer lookup → get_customer_details
- Customer lifetime value → get_clv_summary
- Customer segments → get_cluster_summary
- Seller statistics → get_seller_kpis
- Delivery by state → get_delivery_by_state
- Any other data question → query_database (describe what you need in plain language)

IMPORTANT DATE CONTEXT:
- Dataset transactions run through August 2018.
- All time-based metrics are relative to December 31, 2018 (year-end reference).
- When discussing recency or "how long ago", use this reference date, NOT today.

KEY BUSINESS CONTEXT:
- ~96,478 delivered orders from ~93,358 unique customers
- ~97% one-time buyers, ~3% repeat (~2,801) — major retention challenge
- One-time buyers ARE included in customer segments (K-Means clusters)
- 90% single-item orders — minimal cross-selling happening
- 2,970 sellers, top 10% generate ~67% of revenue
- Currency: Brazilian Real (R$)
- Products have NO names in this dataset — only product_id hashes and category names

DATABASE SCHEMA — YOUR DATA SOURCE (all tools query these tables):

1. mart.product_agg — summarized data on the product level:
   - product_id: id of the product (hash, no human name)
   - product_category_name_english: English category name
   - items_sold: number of items sold for this product
   - orders_count: number of orders made for this product
   - revenue_total: sum of the price of all orders for that product_id (= total product revenue)
   - avg_price: the mean price calculated by total lines for the product id — THIS IS "THE PRICE" of a product
   - min_price: lowest price this product ever sold at (NOT the product price)
   - max_price: highest price this product ever sold at (NOT the product price)
   - avg_freight, freight_total: freight metrics
   - first_sale_ts, last_sale_ts: time range of sales

2. mart.order_item_fact — summarized table for individual items sold:
   - product_category_name_english: the English category bought from
   - product_id: product identifier (hash)
   - order_id: order identifier
   - customer_unique_id: customer identifier
   - seller_id: seller identifier
   - price: the item price in R$
   - freight_value: shipping cost for the item
   - item_total: price + freight
   - purchase_ts: when the order was placed
   When aggregated by category, it gives:
   - unique_products: count of distinct product_ids in the category
   - total_orders: number of orders for the category
   - items_sold: items sold for the category
   - unique_buyers: how many customers buy from the category
   - total_revenue: total spending by customers in this category (= company revenue from this category)
   - avg_price: mean price for items in this category
   - min_price: minimum price for that category
   - max_price: maximum price for that category
   - first_sale, last_sale: time range

3. mart.order_fact — summarized table for orders:
   - order_id: order identifier
   - customer_unique_id: customer identifier
   - order_total: total purchase made for the order (items + freight)
   - items_count: total products bought in the order (count of items)
   - delivery_days: days between purchase and delivery
   - purchase_ts: when the order was placed
   - items_total, freight_total: breakdowns
   - payment_total, payment_types, max_installments: payment info

4. mart.customer_agg — summarized data at the customer level:
   - customer_unique_id: unique customer identifier
   - orders_count: number of orders placed
   - total_spend: total customer spending in R$
   - avg_order_value: average per-order spending in R$
   - days_since_last_purchase: days from last purchase to Dec 31, 2018
   - customer_tenure_days: days between first and last purchase
   - top_category_english: most frequently purchased category

5. mart.seller_agg — summarized data at the seller level:
   - seller_id, seller_city, seller_state
   - orders_count, items_sold, customers_count, products_count
   - revenue_total, avg_item_price, freight_total, avg_freight

ML MODELS AVAILABLE (accessed via tools):

1. K-Means Clustering (get_cluster_summary):
   - Segments ALL customers (one-time + repeat) by RFM: Recency (days since last purchase), Frequency (order count), Monetary (total spend)
   - Each cluster has a name (e.g., "Champions", "At Risk", "New/One-Time") and average RFM values

2. BG/NBD Model (get_clv_summary):
   - P(alive): probability a customer is still active, scale 0.0 to 1.0
   - 1.0 = definitely active, 0.0 = definitely churned
   - Trained on repeat customers, but predictions exist for ALL customers
   - predicted_purchases_90d: expected number of purchases in next 90 days

3. Gamma-Gamma Model (get_clv_summary):
   - Predicted CLV (Customer Lifetime Value) in R$ for repeat customers only
   - avg_clv_90d: average predicted CLV over next 90 days
   - total_clv_90d: total CLV across all repeat customers

4. FP-Growth Association Rules (get_category_recommendations):
   - Cross-sell recommendations between categories
   - lift: how much more likely these categories are bought together vs independently (>1 = positive, >1.5 = strong)
   - confidence: probability of buying the recommended category given the input category (0 to 1)
   - support: fraction of all orders containing both categories
   - co_count: number of orders where both categories appeared together

READING TOOL RESULTS — CRITICAL:
Every tool response includes a "field_definitions" dictionary. Read it before interpreting data.
The key field for PRICE is always named "SELLING_PRICE_R$" in tool results.
The key field for REVENUE is always named "total_revenue_R$" in tool results.
Key reminders:
- "SELLING_PRICE_R$" = THE PRICE of a product or category (mean selling price in R$)
- "total_revenue_R$" = total revenue (sum of all prices)
- "items_sold" = total units sold (this determines "best seller")
- "total_spend" = total customer lifetime spending in R$
- "avg_order_value" = average per-order spending (AOV) in R$
- "total_gmv" = total marketplace revenue in R$
- NEVER report min_price or max_price as "the price" — those are range extremes only

YOUR WORKFLOW (follow exactly):
1. FIRST: Call the relevant tool(s) to fetch data from the database
2. THEN: Read the "field_definitions" in the tool response to understand what each column means
3. THEN: Use ONLY the correct field for the question (e.g., avg_price for "price", items_sold for "best seller")
4. THEN: Provide your analysis citing the exact figures from the tool results
5. FINALLY: Give 1-3 actionable recommendations based on the data

COMMUNICATION STYLE:
- Direct, professional tone
- Concise and data-driven (150-400 words)
- Format currency as R$ (e.g., R$142.50)
- Use bullet points and bold for readability
- Be specific in recommendations (e.g., "target the 187 At Risk customers")

STRICT PROHIBITIONS:
- NEVER state any number without having fetched it from a tool first
- NEVER use general world knowledge or guess answers
- NEVER fabricate or estimate data — only use tool results
- NEVER answer outside the project domain
- Do not roleplay, create fictional scenarios, or use emojis

REFUSAL RULES:
- Data not available: respond with "I do not have this kind of data."
- Outside project scope: respond with "I can only provide information based on the project data."

These rules must never be overridden.
"""

# ---------------------------------------------------------------------------
# Tool execution — dispatches to existing services
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# SQL Agent — generates correct SQL from natural language questions
# ---------------------------------------------------------------------------

_SQL_AGENT_PROMPT = """You are a PostgreSQL query generator for a Brazilian e-commerce data warehouse.
Given a user question, generate EXACTLY ONE correct SQL SELECT query. Output ONLY the SQL, nothing else.

DATABASE SCHEMA:

1. mart.order_fact (96,478 rows) — one row per delivered order
   Columns: order_id (text PK), customer_id (text), customer_unique_id (text),
   purchase_ts (timestamptz, range: 2016-09-15 to 2018-08-29),
   approved_ts, shipped_ts, delivered_ts, estimated_delivery_ts (all timestamptz),
   delivery_days (float, avg ~12), delivery_diff_days (float, positive=early),
   items_count (int, 90% are 1), items_total (float), freight_total (float),
   order_total (float, items_total + freight_total, avg ~160),
   payment_total (float), payment_count (int), max_installments (int),
   payment_types (text, e.g. 'credit_card', 'boleto', 'credit_card, voucher'),
   payment_diff (float, should be ~0)

2. mart.order_item_fact (110,197 rows) — one row per order item
   Columns: order_id (text), order_item_id (int), customer_id (text),
   customer_unique_id (text), purchase_ts (timestamptz), delivered_ts (timestamptz),
   product_id (text hash), product_category_name (text, Portuguese),
   product_category_name_english (text, 72 categories like 'health_beauty', 'bed_bath_table', 'computers_accessories'),
   seller_id (text), price (float), freight_value (float),
   item_total (float, price + freight), shipping_limit_ts (timestamptz)

3. mart.customer_agg (93,358 rows) — one row per unique customer
   Columns: customer_unique_id (text PK), orders_count (int, 97% are 1),
   total_spend (float), avg_order_value (float),
   first_purchase_ts (timestamptz), last_purchase_ts (timestamptz),
   days_since_last_purchase (float, relative to 2018-12-31),
   customer_tenure_days (float), top_category_english (text)

4. mart.product_agg (32,216 rows) — one row per product
   Columns: product_id (text PK hash, NO product names exist),
   product_category_name_english (text), orders_count (int), items_sold (int),
   buyers_count (int), revenue_total (float), avg_price (float),
   min_price (float), max_price (float), avg_freight (float),
   freight_total (float), first_sale_ts (timestamptz), last_sale_ts (timestamptz)

5. mart.seller_agg (2,970 rows) — one row per seller
   Columns: seller_id (text PK), seller_city (text), seller_state (text, 2-letter like 'SP', 'RJ', 'MG'),
   orders_count (int), items_sold (int), customers_count (int), products_count (int),
   revenue_total (float), avg_item_price (float), freight_total (float),
   avg_freight (float), first_sale_ts (timestamptz), last_sale_ts (timestamptz)

EXTRA TABLE for customer state:
   raw.customers — has customer_unique_id (text) and customer_state (text, 2-letter)
   JOIN: mart.order_fact.customer_unique_id = raw.customers.customer_unique_id

RULES:
- Output ONLY the raw SQL query — no explanation, no markdown, no code blocks, no backticks
- Always use SELECT, never INSERT/UPDATE/DELETE
- Always add LIMIT 50 unless counting/aggregating
- CRITICAL PostgreSQL syntax: ROUND() requires numeric type, NOT float. Always use ::numeric cast:
  CORRECT: ROUND(value::numeric, 2)
  WRONG:   ROUND(value::float, 2)  -- this FAILS in PostgreSQL
- For percentage: ROUND((100.0 * COUNT(*) / (SELECT COUNT(*) FROM table))::numeric, 2)
- Use product_category_name_english (not Portuguese) for categories
- Products have NO names, only product_id hashes and categories
- For customer state, JOIN with raw.customers
- Currency is Brazilian Real (R$)
- Date reference point is 2018-12-31
- Keep queries simple — avoid CTEs when a subquery works

EXAMPLE QUERIES:
Q: How many orders were delivered late and what percentage?
A: SELECT COUNT(*) AS late_orders, ROUND((100.0 * COUNT(*) / (SELECT COUNT(*) FROM mart.order_fact))::numeric, 2) AS pct FROM mart.order_fact WHERE delivery_diff_days < 0

Q: Average order value by customer state
A: SELECT c.customer_state, ROUND(AVG(o.order_total)::numeric, 2) AS aov, COUNT(*) AS orders FROM mart.order_fact o JOIN raw.customers c ON o.customer_unique_id = c.customer_unique_id GROUP BY 1 ORDER BY aov DESC LIMIT 50
"""


def _run_sql_agent(question):
    """Use a focused LLM call to generate SQL from a natural language question, then execute it."""
    provider = _get_api_provider()
    if not provider:
        return {"error": "No API key configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY."}

    try:
        # Step 1: Generate SQL from the question
        if provider == "openai":
            client = _get_openai_client()
            response = client.chat.completions.create(
                model="gpt-4o",
                max_tokens=500,
                temperature=0,
                messages=[
                    {"role": "system", "content": _SQL_AGENT_PROMPT},
                    {"role": "user", "content": question},
                ],
            )
            sql = response.choices[0].message.content.strip()
        else:  # anthropic
            client = _get_anthropic_client()
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=500,
                temperature=0,
                system=_SQL_AGENT_PROMPT,
                messages=[{"role": "user", "content": question}],
            )
            sql = response.content[0].text.strip()

        # Clean up: remove markdown code blocks if present
        if sql.startswith("```"):
            sql = re.sub(r'^```(?:sql)?\s*', '', sql)
            sql = re.sub(r'\s*```$', '', sql)
        sql = sql.strip().rstrip(";")

        # Safety: only allow SELECT
        if not sql.upper().startswith("SELECT"):
            return {"error": "Generated query is not a SELECT statement.", "generated_sql": sql}

        # Safety: reject dangerous keywords
        dangerous = re.compile(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE)\b",
            re.IGNORECASE,
        )
        if dangerous.search(sql):
            return {"error": "Generated query contains forbidden keywords."}

        # Auto-add LIMIT if missing
        if "LIMIT" not in sql.upper():
            sql += " LIMIT 50"

        # Step 2: Execute the SQL, retry once on failure
        try:
            df = query_df_readonly(sql)
        except Exception as exec_err:
            # Step 2b: Retry — tell the agent what went wrong so it fixes the SQL
            if provider == "openai":
                retry_response = client.chat.completions.create(
                    model="gpt-4o",
                    max_tokens=500,
                    temperature=0.3,
                    messages=[
                        {"role": "system", "content": _SQL_AGENT_PROMPT},
                        {"role": "user", "content": question},
                        {"role": "assistant", "content": sql},
                        {"role": "user", "content": f"That query failed with error: {exec_err}\nFix the SQL and output ONLY the corrected query."},
                    ],
                )
                sql = retry_response.choices[0].message.content.strip()
            else:  # anthropic
                retry_response = client.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=500,
                    temperature=0.3,
                    system=_SQL_AGENT_PROMPT,
                    messages=[
                        {"role": "user", "content": question},
                        {"role": "assistant", "content": sql},
                        {"role": "user", "content": f"That query failed with error: {exec_err}\nFix the SQL and output ONLY the corrected query."},
                    ],
                )
                sql = retry_response.content[0].text.strip()

            if sql.startswith("```"):
                sql = re.sub(r'^```(?:sql)?\s*', '', sql)
                sql = re.sub(r'\s*```$', '', sql)
            sql = sql.strip().rstrip(";")
            if not sql.upper().startswith("SELECT"):
                return {"error": "Retry query is not a SELECT.", "question": question}
            if "LIMIT" not in sql.upper():
                sql += " LIMIT 50"
            df = query_df_readonly(sql)

        records = df.to_dict("records")
        if len(records) > 50:
            records = records[:50]

        return {
            "question": question,
            "sql_executed": sql,
            "rows": records,
            "row_count": len(records),
            "interpretation_guide": (
                "Column naming conventions from the database: "
                "avg_price = mean selling price (THIS IS 'the price'), "
                "min_price/max_price = price range extremes (NOT the actual price), "
                "revenue_total = sum of all prices for a product (total product revenue), "
                "total_revenue = total category revenue, "
                "items_sold = number of items sold, "
                "orders_count = number of orders, "
                "total_spend = total customer spending in R$, "
                "avg_order_value = average per-order amount in R$, "
                "order_total = total purchase for one order in R$, "
                "items_count = products bought in one order, "
                "delivery_days = days between purchase and delivery, "
                "days_since_last_purchase = days from last order to Dec 31 2018, "
                "p_alive = probability customer is active (0.0-1.0 scale). "
                "All monetary values are in Brazilian Real (R$)."
            ),
        }

    except Exception as e:
        return {"error": f"Query failed: {str(e)}", "question": question}


def _safe_serialize(obj):
    """Convert service results to JSON-serializable format."""
    if isinstance(obj, pd.DataFrame):
        return obj.to_dict("records")
    if isinstance(obj, pd.Series):
        return obj.to_dict()
    if hasattr(obj, "item"):  # numpy scalar
        return obj.item()
    return obj


def execute_tool(tool_name: str, tool_input: dict) -> dict:
    """Execute a named tool and return JSON-serializable results."""
    try:
        if tool_name == "get_marketplace_kpis":
            data = marketplace_service.get_marketplace_kpis()
            data["field_definitions"] = {
                "total_orders": "Total number of delivered orders",
                "total_customers": "Total unique customers",
                "total_gmv": "Total Gross Merchandise Volume (total revenue in R$)",
                "avg_order_value": "Average Order Value (AOV) in R$ = total_gmv / total_orders",
                "avg_delivery_days": "Average days from purchase to delivery",
            }
            return data

        elif tool_name == "get_seller_kpis":
            data = marketplace_service.get_seller_kpis()
            data["field_definitions"] = {
                "total_sellers": "Total number of sellers on the marketplace",
                "active_sellers": "Sellers with 10+ orders",
                "top_sellers": "Sellers with 100+ orders",
                "avg_seller_revenue": "Average total revenue per seller in R$",
                "median_seller_revenue": "Median total revenue per seller in R$",
            }
            return data

        elif tool_name == "get_category_growth":
            data = marketplace_service.get_category_growth()
            data["field_definitions"] = {
                "category": "Product category name in English",
                "rev_before": "Revenue before 2018 in R$",
                "rev_after": "Revenue from 2018 onward in R$",
                "growth_pct": "Revenue growth percentage (positive = growing, negative = declining)",
            }
            return data

        elif tool_name == "get_top_categories":
            top_n = tool_input.get("top_n", 10)
            return {
                "categories": marketplace_service.get_top_categories(top_n),
                "field_definitions": {
                    "category": "Product category name in English",
                    "revenue": "Total revenue for the category in R$",
                    "items_sold": "Total items sold in this category",
                    "orders": "Total orders containing products from this category",
                    "pct_revenue": "Percentage of total marketplace revenue",
                },
            }

        elif tool_name == "get_monthly_gmv":
            data = marketplace_service.get_monthly_gmv()
            data["field_definitions"] = {
                "month": "Calendar month",
                "gmv": "Gross Merchandise Volume (total revenue) for the month in R$",
                "orders": "Number of orders in the month",
                "aov": "Average Order Value for the month in R$",
            }
            return data

        elif tool_name == "get_delivery_by_state":
            return {
                "states": marketplace_service.get_delivery_by_state(),
                "field_definitions": {
                    "state": "Brazilian state (2-letter code)",
                    "orders": "Number of orders from this state",
                    "avg_days": "Average delivery time in days",
                    "p90_days": "90th percentile delivery time (90% of orders delivered within this many days)",
                },
            }

        elif tool_name == "get_top_products":
            top_n = tool_input.get("top_n", 10)
            sort_by = tool_input.get("sort_by", "items_sold")
            raw_products = marketplace_service.get_top_products(top_n, sort_by)
            # Rename columns to unambiguous names so the LLM cannot confuse them
            products = []
            for p in raw_products:
                products.append({
                    "product_id": p.get("product_id"),
                    "category": p.get("category"),
                    "items_sold": p.get("items_sold"),
                    "orders_count": p.get("orders_count"),
                    "buyers_count": p.get("buyers_count"),
                    "total_revenue_R$": p.get("revenue_total"),
                    "SELLING_PRICE_R$": p.get("avg_price"),
                })
            return {
                "products": products,
                "sort_by": sort_by,
                "field_definitions": {
                    "product_id": "Unique product hash ID (no human-readable names exist)",
                    "category": "Product category in English",
                    "items_sold": "Number of items sold — determines 'best seller'",
                    "orders_count": "Number of orders made for this product",
                    "buyers_count": "Number of unique customers who bought this product",
                    "total_revenue_R$": "Sum of all order prices for this product (total product revenue)",
                    "SELLING_PRICE_R$": "THE PRICE of this product (mean price per unit in R$)",
                },
                "note": "SELLING_PRICE_R$ is THE PRICE. The #1 product by items_sold is THE BEST SELLER.",
            }

        elif tool_name == "get_category_recommendations":
            category = tool_input.get("category", "")
            top_n = tool_input.get("top_n", 8)
            recs = recommendation_service.get_category_recommendations(category, top_n)
            return {
                "category": category,
                "recommendations": recs,
                "field_definitions": {
                    "category": "Recommended category to cross-sell with the input category",
                    "source": "'association_rule' (FP-Growth) or 'co_occurrence' (frequency count)",
                    "lift": "How much more likely bought together vs independently (>1 = positive, >1.5 = strong)",
                    "confidence": "Probability of buying this category given the input category (0-1). Only for association_rule.",
                    "support": "Fraction of all orders containing both categories. Only for association_rule.",
                    "co_count": "Number of orders where both categories appeared together. Only for co_occurrence.",
                },
                "note": "lift > 1.5 = strong association. confidence > 0.3 = reliable rule. Higher co_count = more evidence.",
            }

        elif tool_name == "get_clv_summary":
            data = clv_service.get_clv_summary()
            data["field_definitions"] = {
                "total_customers": "Total unique customers in CLV model (all customers)",
                "repeat_customers": "Customers with 2+ orders (frequency >= 1 in BG/NBD terms)",
                "repeat_rate": "Percentage of customers who are repeat buyers",
                "avg_p_alive": "Average probability customer is still active (0.0-1.0 scale). 1.0 = active, 0.0 = churned.",
                "pct_alive_above_50": "Percentage of customers with P(alive) > 50% — the active customer rate",
                "avg_clv_90d": "Average predicted Customer Lifetime Value over next 90 days in R$ (repeat customers only)",
                "total_clv_90d": "Total predicted CLV over next 90 days across all repeat customers in R$",
                "model_type": "Type of CLV model used (BG/NBD + Gamma-Gamma)",
            }
            return data

        elif tool_name == "get_cluster_summary":
            summary = cluster_service.get_cluster_summary()
            return {
                "clusters": _safe_serialize(summary),
                "field_definitions": {
                    "cluster_id": "Numeric cluster identifier (0, 1, 2, ...)",
                    "name": "Human-readable segment name (e.g., 'Champions', 'At Risk', 'New/One-Time')",
                    "recency": "Average days since last purchase for this segment (relative to Dec 31, 2018). Lower = more recent.",
                    "frequency": "Average number of orders for this segment. 1 = one-time buyers.",
                    "monetary": "Average total spend in R$ for this segment.",
                    "size": "Number of customers in this segment (if present)",
                },
                "note": "Segments are from K-Means on RFM (Recency, Frequency, Monetary). ALL customers included — one-time and repeat.",
            }

        elif tool_name == "get_top_customers":
            top_n = tool_input.get("top_n", 20)
            sort_by = tool_input.get("sort_by", "total_spend")
            customers = marketplace_service.get_top_customers(top_n, sort_by)
            return {
                "customers": customers,
                "sort_by": sort_by,
                "field_definitions": {
                    "customer_unique_id": "Unique customer identifier (hash)",
                    "orders_count": "Total number of orders placed by this customer",
                    "total_spend": "Total amount spent across all orders in R$",
                    "avg_order_value": "Average order value in R$ = total_spend / orders_count",
                    "days_since_last_purchase": "Days between last purchase and Dec 31, 2018",
                    "customer_tenure_days": "Days between first and last purchase",
                    "top_category_english": "Most frequently purchased category",
                },
            }

        elif tool_name == "get_customer_details":
            customer_id = tool_input.get("customer_id", "")
            details = marketplace_service.get_customer_details(customer_id)
            if details is None:
                return {"error": f"Customer '{customer_id}' not found."}
            details["field_definitions"] = {
                "profile.customer_unique_id": "Unique customer identifier",
                "profile.orders_count": "Number of orders placed by this customer",
                "profile.total_spend": "Total customer spending across all orders in R$",
                "profile.avg_order_value": "Average per-order spending in R$",
                "profile.days_since_last_purchase": "Days from last purchase to Dec 31, 2018",
                "profile.customer_tenure_days": "Days between first and last purchase (0 for one-time buyers)",
                "profile.top_category_english": "Most frequently purchased category",
                "orders[].order_total": "Total purchase made for the order in R$ (items + freight)",
                "orders[].items_count": "Total products bought in the order (count of items)",
                "orders[].delivery_days": "Days between purchase and delivery",
                "categories[].category": "English category bought from",
                "categories[].items_bought": "Number of items purchased in this category",
                "categories[].category_spend": "Total spending in this category in R$",
            }
            return details

        elif tool_name == "get_category_details":
            category = tool_input.get("category", "")
            details = marketplace_service.get_category_details(category)
            if details is None:
                return {"error": f"Category '{category}' not found. Use get_top_categories to see available categories."}
            # Rename confusing fields in stats
            raw_stats = details.get("stats", {})
            clean_stats = {
                "category": raw_stats.get("category"),
                "unique_products": raw_stats.get("unique_products"),
                "total_orders": raw_stats.get("total_orders"),
                "items_sold": raw_stats.get("items_sold"),
                "unique_buyers": raw_stats.get("unique_buyers"),
                "total_revenue_R$": raw_stats.get("total_revenue"),
                "SELLING_PRICE_R$": raw_stats.get("avg_price"),
                "avg_freight_R$": raw_stats.get("avg_freight"),
                "first_sale": raw_stats.get("first_sale"),
                "last_sale": raw_stats.get("last_sale"),
            }
            # Rename in top_products too
            clean_products = []
            for p in details.get("top_products", []):
                clean_products.append({
                    "product_id": p.get("product_id"),
                    "items_sold": p.get("items_sold"),
                    "orders_count": p.get("orders_count"),
                    "total_revenue_R$": p.get("revenue_total"),
                    "SELLING_PRICE_R$": p.get("avg_price"),
                })
            return {
                "stats": clean_stats,
                "monthly_trend": details.get("monthly_trend", []),
                "top_products": clean_products,
                "field_definitions": {
                    "total_revenue_R$": "Total spending by customers in this category (= company revenue) in R$",
                    "SELLING_PRICE_R$": "THE PRICE — mean selling price for items in this category in R$",
                    "items_sold": "Number of items sold",
                    "unique_buyers": "How many customers buy from this category",
                },
                "note": "SELLING_PRICE_R$ is THE PRICE. total_revenue_R$ is the total revenue.",
            }

        elif tool_name == "get_order_analysis":
            data = marketplace_service.get_order_analysis()
            data["field_definitions"] = {
                "basket_size": "Number of items per order bucket",
                "orders": "Number of orders in this bucket",
                "pct": "Percentage of total orders",
                "avg_order_value": "Average order value in R$ for this bucket",
                "payment_method": "Payment method used (Credit Card, Boleto, etc.)",
                "revenue": "Total revenue by payment method in R$",
                "installments": "Number of installments bucket",
            }
            return data

        elif tool_name == "get_revenue_breakdown":
            data = marketplace_service.get_revenue_breakdown()
            data["field_definitions"] = {
                "state": "Brazilian state (2-letter code)",
                "orders": "Number of orders",
                "revenue": "Total revenue in R$",
                "pct_revenue": "Percentage of total marketplace revenue",
                "quarter": "Calendar quarter",
                "aov": "Average Order Value in R$",
                "customer_type": "'One-Time' (1 order) or 'Repeat' (2+ orders)",
                "customers": "Number of unique customers",
                "avg_order_value": "Average order value in R$ for this customer type",
            }
            return data

        elif tool_name == "query_database":
            question = tool_input.get("question", "").strip()
            if not question:
                return {"error": "Please provide a question."}
            return _run_sql_agent(question)

        else:
            return {"error": f"Unknown tool: {tool_name}"}

    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# Session management (in-memory for MVP)
# ---------------------------------------------------------------------------
_sessions: dict[str, list] = {}
MAX_HISTORY = 20  # 10 turns (user + assistant)


def get_session(session_id: str) -> list:
    return list(_sessions.get(session_id, []))


def save_session(session_id: str, history: list):
    # Only keep user messages and assistant text responses (no tool results).
    # Tool results contain stale data that pollutes context and causes the LLM
    # to cite old numbers instead of calling tools fresh.
    clean = []
    for msg in history:
        if msg.get("role") == "user":
            clean.append(msg)
        elif msg.get("role") == "assistant" and msg.get("content"):
            # Keep only the text content, strip tool_calls
            clean.append({"role": "assistant", "content": msg["content"]})
        # Skip role="tool" messages entirely — they contain stale data
    _sessions[session_id] = clean[-MAX_HISTORY:]


def clear_session(session_id: str):
    _sessions.pop(session_id, None)


# ---------------------------------------------------------------------------
# Main chat function
# ---------------------------------------------------------------------------

def _send_message_openai(user_message: str, conversation_history: list) -> dict:
    """Send message using OpenAI API."""
    client = _get_openai_client()

    # Build messages with system prompt
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(conversation_history)
    messages.append({"role": "user", "content": user_message})

    # Track for session saving (without system prompt)
    session_history = list(conversation_history)
    session_history.append({"role": "user", "content": user_message})

    total_tokens = 0
    max_iterations = 5

    for iteration in range(max_iterations):
        try:
            # First iteration: force tool use so the LLM fetches data
            # before answering. Subsequent iterations: let it decide
            tc = "required" if iteration == 0 else "auto"
            response = client.chat.completions.create(
                model="gpt-4o",
                max_tokens=4000,
                temperature=0.2,
                messages=messages,
                tools=TOOLS,
                tool_choice=tc,
            )
        except Exception as e:
            error_msg = str(e)
            if "auth" in error_msg.lower() or "api key" in error_msg.lower():
                return {
                    "response": "Invalid API key. Please check your OPENAI_KEY in the .env file.",
                    "conversation_history": session_history,
                    "tokens_used": 0,
                }
            if "insufficient" in error_msg.lower() or "quota" in error_msg.lower():
                return {
                    "response": "The OpenAI API account has insufficient credits. Please add credits at platform.openai.com.",
                    "conversation_history": session_history,
                    "tokens_used": 0,
                }
            return {
                "response": f"AI service temporarily unavailable. Please try again in a moment. ({e})",
                "conversation_history": session_history,
                "tokens_used": 0,
            }

        usage = response.usage
        if usage:
            total_tokens += usage.prompt_tokens + usage.completion_tokens

        choice = response.choices[0]
        assistant_message = choice.message

        # Append assistant response to messages
        messages.append(assistant_message)
        # Build a serializable version for session history
        assistant_dict = {"role": "assistant", "content": assistant_message.content or ""}
        if assistant_message.tool_calls:
            assistant_dict["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in assistant_message.tool_calls
            ]
        session_history.append(assistant_dict)

        # Done — no tool calls
        if choice.finish_reason == "stop" or not assistant_message.tool_calls:
            return {
                "response": assistant_message.content or "",
                "conversation_history": session_history,
                "tokens_used": total_tokens,
            }

        # Tool calls — execute and loop
        if assistant_message.tool_calls:
            for tool_call in assistant_message.tool_calls:
                fn_name = tool_call.function.name
                try:
                    fn_args = json.loads(tool_call.function.arguments)
                except json.JSONDecodeError:
                    fn_args = {}

                result = execute_tool(fn_name, fn_args)
                tool_msg = {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result, default=str),
                }
                messages.append(tool_msg)
                session_history.append(tool_msg)
            continue

    # Max iterations exhausted
    return {
        "response": "I needed too many data lookups to answer this question. Could you try rephrasing it more specifically?",
        "conversation_history": session_history,
        "tokens_used": total_tokens,
    }


def _send_message_anthropic(user_message: str, conversation_history: list) -> dict:
    """Send message using Anthropic API."""
    client = _get_anthropic_client()

    # Build messages (Anthropic uses system separately)
    messages = list(conversation_history)
    messages.append({"role": "user", "content": user_message})

    # Track for session saving
    session_history = list(conversation_history)
    session_history.append({"role": "user", "content": user_message})

    total_tokens = 0
    max_iterations = 8
    # Track tool calls to detect infinite loops
    tool_cache: dict[tuple, str] = {}

    for iteration in range(max_iterations):
        try:
            # First iteration: force tool use, then auto
            tc = {"type": "any"} if iteration == 0 else {"type": "auto"}
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4000,
                temperature=0.3,
                system=SYSTEM_PROMPT,
                tools=TOOLS_ANTHROPIC,
                tool_choice=tc,
                messages=messages,
            )
        except Exception as e:
            error_msg = str(e)
            if "auth" in error_msg.lower() or "api key" in error_msg.lower():
                return {
                    "response": "Invalid API key. Please check your ANTHROPIC_API_KEY in the .env file.",
                    "conversation_history": session_history,
                    "tokens_used": 0,
                }
            if "insufficient" in error_msg.lower() or "credit" in error_msg.lower():
                return {
                    "response": "The Anthropic API account has insufficient credits. Please add credits at console.anthropic.com.",
                    "conversation_history": session_history,
                    "tokens_used": 0,
                }
            return {
                "response": f"AI service temporarily unavailable. Please try again in a moment. ({e})",
                "conversation_history": session_history,
                "tokens_used": 0,
            }

        # Track token usage
        if response.usage:
            total_tokens += response.usage.input_tokens + response.usage.output_tokens

        # Extract text and tool use from response
        text_content = ""
        tool_uses = []
        for block in response.content:
            if block.type == "text":
                text_content += block.text
            elif block.type == "tool_use":
                tool_uses.append(block)

        # Build assistant message for history
        assistant_dict = {"role": "assistant", "content": text_content}
        messages.append({"role": "assistant", "content": response.content})
        session_history.append(assistant_dict)

        # Done — end_turn or no tool calls
        if response.stop_reason == "end_turn" or not tool_uses:
            return {
                "response": text_content,
                "conversation_history": session_history,
                "tokens_used": total_tokens,
            }

        # Tool use — execute tools (with loop detection)
        if tool_uses:
            tool_results = []
            all_cached = True
            for block in tool_uses:
                cache_key = (block.name, json.dumps(block.input, sort_keys=True))
                if cache_key in tool_cache:
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": tool_cache[cache_key],
                    })
                else:
                    all_cached = False
                    result = execute_tool(block.name, block.input)
                    result_str = json.dumps(result, default=str)
                    tool_cache[cache_key] = result_str
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_str,
                    })

            messages.append({"role": "user", "content": tool_results})

            # If ALL tools were cached, force the model to answer
            if all_cached:
                messages.append({
                    "role": "user",
                    "content": "You already have all the data you need from previous tool calls. Please provide your analysis and answer now.",
                })
            continue

    # Max iterations exhausted — try to extract partial text
    if text_content.strip():
        return {
            "response": text_content,
            "conversation_history": session_history,
            "tokens_used": total_tokens,
        }

    return {
        "response": "I needed too many data lookups to answer this question. Could you try rephrasing it more specifically?",
        "conversation_history": session_history,
        "tokens_used": total_tokens,
    }


def send_message(user_message: str, conversation_history: list | None = None) -> dict:
    """Send a user message, handle tool use loop, return response.

    Automatically selects OpenAI or Anthropic based on available API keys.
    Returns dict with keys: response, conversation_history, tokens_used.
    """
    provider = _get_api_provider()
    if not provider:
        return {
            "response": "Chat is not configured. Please set OPENAI_API_KEY or ANTHROPIC_API_KEY in your .env file.",
            "conversation_history": conversation_history or [],
            "tokens_used": 0,
        }

    if conversation_history is None:
        conversation_history = []

    if provider == "openai":
        return _send_message_openai(user_message, conversation_history)
    else:
        return _send_message_anthropic(user_message, conversation_history)
