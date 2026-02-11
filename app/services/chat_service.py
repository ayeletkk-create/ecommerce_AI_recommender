"""Chat Service — Claude API integration with tool use for business advisor chat."""

import os
import json
import re
import anthropic
import pandas as pd
from app.services import marketplace_service, recommendation_service, clv_service, cluster_service
from app.services.db import query_df

# ---------------------------------------------------------------------------
# Tool definitions — each maps to an existing service function
# ---------------------------------------------------------------------------
TOOLS = [
    {
        "name": "get_marketplace_kpis",
        "description": "Get high-level marketplace KPIs: total GMV, customers, orders, AOV, avg delivery days.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_seller_kpis",
        "description": "Get seller-level KPIs: total sellers, active sellers (10+ orders), top sellers (100+ orders), avg/median revenue per seller.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_category_growth",
        "description": "Get category revenue growth comparing pre-2018 vs post-2018. Returns top growing and top declining categories with growth percentages.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_top_categories",
        "description": "Get top product categories ranked by revenue, with items sold, order count, and revenue share percentage.",
        "input_schema": {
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
    {
        "name": "get_monthly_gmv",
        "description": "Get monthly GMV trend over time with total GMV, order count, and AOV per month.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_delivery_by_state",
        "description": "Get delivery performance by Brazilian state: avg delivery days, P90 delivery days, order count. Identifies slow/fast delivery states.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_category_recommendations",
        "description": "Get cross-sell category recommendations for a given category. Shows which categories are frequently bought together (FP-Growth rules + co-occurrence).",
        "input_schema": {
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
    {
        "name": "get_clv_summary",
        "description": "Get Customer Lifetime Value summary: total/repeat customers, repeat rate, avg P(alive), pct with P(alive)>50%, avg 90-day CLV, total 90-day CLV.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_cluster_summary",
        "description": "Get customer segmentation (K-Means clustering) summary: cluster names, sizes, avg recency, avg frequency, avg monetary value per segment.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "run_custom_sql",
        "description": (
            "Execute a read-only SQL query against the data warehouse. "
            "Available tables: mart.order_fact (order_id, customer_unique_id, purchase_ts, delivery_days, items_count, order_total, payment_total), "
            "mart.order_item_fact (order_id, customer_unique_id, purchase_ts, product_id, product_category_name_english, price, freight_value), "
            "mart.customer_agg (customer_unique_id, orders_count, total_spend, avg_order_value, days_since_last_purchase, customer_tenure_days, top_category_english), "
            "mart.product_agg (product_id, product_category_name_english, orders_count, items_sold, buyers_count, revenue_total, avg_price), "
            "mart.seller_agg (seller_id, seller_city, seller_state, orders_count, items_sold, revenue_total). "
            "Only SELECT statements allowed. Results limited to 50 rows."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "The SQL SELECT query to execute.",
                },
            },
            "required": ["sql"],
        },
    },
]

# ---------------------------------------------------------------------------
# System prompt — primes the AI as a business advisor
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are an expert e-commerce business advisor analyzing a Brazilian online marketplace (Olist dataset, data through August 2018).

KEY BUSINESS CONTEXT:
- ~96,478 delivered orders from ~93,358 unique customers
- 97% are one-time buyers, only 3% repeat (2,801 customers) — major retention problem
- 90% single-item orders — minimal cross-selling/bundling happening
- 2,970 sellers, top 10% generate ~67% of revenue (concentration risk)
- Customer Lifetime Value (CLV) predictions via BG/NBD + Gamma-Gamma models
- Customer segments via K-Means: Champions, Loyal, Potential Loyal, At Risk, Hibernating, New
- Category cross-sell recommendations via FP-Growth association rules
- Currency: Brazilian Real (R$)

YOUR ROLE:
You are a trusted business consultant. When the user asks a question:
1. Use the available tools to fetch relevant data — do NOT guess numbers
2. Provide specific, data-backed answers with exact figures
3. Explain WHY the numbers matter for the business
4. End with 1-3 concrete, actionable recommendations
5. Be conversational and direct — like a smart colleague, not a formal report

GUIDELINES:
- Always use tools to look up data rather than making assumptions
- Format currency as R$ (e.g., R$142.50)
- Keep answers concise but informative (150-400 words)
- If you don't have enough data to answer, say so honestly
- Use bullet points and bold text for readability
- When recommending actions, be specific (e.g., "target the 187 At Risk customers" not "improve retention")
"""

# ---------------------------------------------------------------------------
# Tool execution — dispatches to existing services
# ---------------------------------------------------------------------------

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
            return marketplace_service.get_marketplace_kpis()

        elif tool_name == "get_seller_kpis":
            return marketplace_service.get_seller_kpis()

        elif tool_name == "get_category_growth":
            return marketplace_service.get_category_growth()

        elif tool_name == "get_top_categories":
            top_n = tool_input.get("top_n", 10)
            return {"categories": marketplace_service.get_top_categories(top_n)}

        elif tool_name == "get_monthly_gmv":
            return marketplace_service.get_monthly_gmv()

        elif tool_name == "get_delivery_by_state":
            return {"states": marketplace_service.get_delivery_by_state()}

        elif tool_name == "get_category_recommendations":
            category = tool_input.get("category", "")
            top_n = tool_input.get("top_n", 8)
            recs = recommendation_service.get_category_recommendations(category, top_n)
            return {"category": category, "recommendations": recs}

        elif tool_name == "get_clv_summary":
            return clv_service.get_clv_summary()

        elif tool_name == "get_cluster_summary":
            summary = cluster_service.get_cluster_summary()
            return {"clusters": _safe_serialize(summary)}

        elif tool_name == "run_custom_sql":
            sql = tool_input.get("sql", "").strip()
            # Safety: only allow SELECT
            if not sql.upper().startswith("SELECT"):
                return {"error": "Only SELECT statements are allowed."}
            # Safety: reject dangerous keywords
            dangerous = re.compile(
                r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE)\b",
                re.IGNORECASE,
            )
            if dangerous.search(sql):
                return {"error": "Query contains forbidden keywords. Only SELECT is allowed."}
            # Auto-add LIMIT if missing
            if "LIMIT" not in sql.upper():
                sql = sql.rstrip(";") + " LIMIT 50"
            df = query_df(sql)
            records = df.to_dict("records")
            # Truncate large results
            if len(records) > 50:
                records = records[:50]
            return {"rows": records, "row_count": len(records)}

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
    _sessions[session_id] = history[-MAX_HISTORY:]


def clear_session(session_id: str):
    _sessions.pop(session_id, None)


# ---------------------------------------------------------------------------
# Main chat function
# ---------------------------------------------------------------------------

def send_message(user_message: str, conversation_history: list | None = None) -> dict:
    """Send a user message to Claude, handle tool use loop, return response.

    Returns dict with keys: response, conversation_history, tokens_used.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return {
            "response": "Chat is not configured. Please set ANTHROPIC_API_KEY in your environment.",
            "conversation_history": conversation_history or [],
            "tokens_used": 0,
        }

    client = anthropic.Anthropic(api_key=api_key)

    if conversation_history is None:
        conversation_history = []

    # Add user message
    conversation_history.append({"role": "user", "content": user_message})

    total_tokens = 0
    max_iterations = 5

    for _ in range(max_iterations):
        try:
            response = client.messages.create(
                model="claude-sonnet-4-5-20250929",
                max_tokens=4000,
                temperature=0.7,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=conversation_history,
            )
        except anthropic.BadRequestError as e:
            error_msg = str(e)
            if "credit balance" in error_msg.lower():
                return {
                    "response": "The Anthropic API account has insufficient credits. Please add credits at console.anthropic.com to use the chat advisor.",
                    "conversation_history": conversation_history,
                    "tokens_used": 0,
                }
            return {
                "response": f"API error: {error_msg}",
                "conversation_history": conversation_history,
                "tokens_used": 0,
            }
        except anthropic.AuthenticationError:
            return {
                "response": "Invalid API key. Please check your ANTHROPIC_API_KEY in the .env file.",
                "conversation_history": conversation_history,
                "tokens_used": 0,
            }
        except anthropic.APIError as e:
            return {
                "response": f"AI service temporarily unavailable. Please try again in a moment. ({e})",
                "conversation_history": conversation_history,
                "tokens_used": 0,
            }
        total_tokens += response.usage.input_tokens + response.usage.output_tokens

        # Append assistant response to history
        conversation_history.append(
            {"role": "assistant", "content": response.content}
        )

        # Done — extract text
        if response.stop_reason == "end_turn":
            text = ""
            for block in response.content:
                if block.type == "text":
                    text += block.text
            return {
                "response": text,
                "conversation_history": conversation_history,
                "tokens_used": total_tokens,
            }

        # Tool use — execute tools and loop
        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = execute_tool(block.name, block.input)
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result, default=str),
                        }
                    )
            conversation_history.append({"role": "user", "content": tool_results})
            continue

    # Max iterations exhausted
    return {
        "response": "I needed too many data lookups to answer this question. Could you try rephrasing it more specifically?",
        "conversation_history": conversation_history,
        "tokens_used": total_tokens,
    }
