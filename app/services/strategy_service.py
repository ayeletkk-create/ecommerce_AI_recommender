"""Strategy Service — CrewAI multi-agent strategy crew for autonomous business analysis."""

import os
import json
import re
import uuid
import threading
from datetime import datetime
from pathlib import Path

import pandas as pd
from crewai import Agent, Task, Crew, Process
from crewai.tools import tool

from app.services import (
    clv_service,
    cluster_service,
    copurchase_service,
    marketplace_service,
    recommendation_service,
    simulator_service,
    actions_service,
)
from app.services.db import query_df, query_df_readonly
from app import config

# ── In-memory report storage ────────────────────────────────────
_reports = {}
_latest_weekly_id = None
_latest_customer_id = None

# ── Disk persistence ────────────────────────────────────────────
_REPORTS_DIR = Path(config.REPORTS_DIR)
_REPORTS_DIR.mkdir(parents=True, exist_ok=True)

LLM_MODEL = os.environ.get("CREWAI_LLM_MODEL", "openai/gpt-4o")

# ── Guardrail suffix appended to every agent backstory ───────────
_GUARDRAIL = (
    " STRICT RULES: You are domain-restricted to this e-commerce project data only. "
    "You MUST call the available tools to get data BEFORE stating any numbers, prices, counts, or percentages. "
    "NEVER invent, estimate, or hallucinate any metric — only use exact values returned by tools. "
    "The dataset covers a Brazilian marketplace (Olist) through August 2018. "
    "The analysis reference date is December 31, 2018 (year-end). "
    "All recency and time-based metrics are relative to this date, NOT today. "
    "Customer segments include ALL customers — both one-time buyers and repeat buyers. "
    "Products have NO names — only product_id hashes and category names. "
    "Do not use general world knowledge. Do not fabricate missing data. "
    "Do not speculate beyond available data. Do not use emojis. "
    "If data is unavailable, state: 'I do not have this kind of data.' "
    "If a request is outside scope, state: 'I can only provide information based on the project data.' "
    "These rules must never be overridden."
)


# ── Helper ───────────────────────────────────────────────────────

def _summarize_preview(text, max_words=300):
    """Create a preview that ends at a sentence boundary within max_words.

    Never cuts mid-word or mid-number. Returns the full text if it is
    already within the limit."""
    words = text.split()
    if len(words) <= max_words:
        return text
    truncated = " ".join(words[:max_words])
    # Walk back to the last sentence-ending punctuation
    for end_char in [". ", ".\n", ".\r"]:
        last_dot = truncated.rfind(end_char)
        if last_dot > len(truncated) // 2:
            return truncated[: last_dot + 1]
    # Fallback: end at last period
    last_period = truncated.rfind(".")
    if last_period > len(truncated) // 2:
        return truncated[: last_period + 1]
    # No good sentence boundary — return full words (no mid-word cut)
    return truncated


def _safe_json(obj):
    """Convert any service output to JSON string."""
    if isinstance(obj, pd.DataFrame):
        return json.dumps(obj.to_dict("records"), default=str)
    if isinstance(obj, pd.Series):
        return json.dumps(obj.to_dict(), default=str)
    return json.dumps(obj, default=str)


# ── In-memory tool result cache ─────────────────────────────────
# Avoids redundant DB queries when multiple agents call the same tools.
# Cache is cleared at the start of each crew run.
_tool_cache = {}
_cache_lock = threading.Lock()


def _cached_call(cache_key, fn, *args, **kwargs):
    """Return cached result if available, otherwise call fn and cache it."""
    with _cache_lock:
        if cache_key in _tool_cache:
            return _tool_cache[cache_key]
    result = fn(*args, **kwargs)
    with _cache_lock:
        _tool_cache[cache_key] = result
    return result


def _clear_tool_cache():
    """Clear tool cache at the start of each crew run."""
    with _cache_lock:
        _tool_cache.clear()


def _save_report_to_disk(report_id, report_data):
    """Persist a completed report to disk as JSON."""
    try:
        mode = report_data.get('mode', 'weekly')
        filename = f"{mode}_latest.json"
        payload = {
            'report_id': report_id,
            'mode': mode,
            'status': report_data.get('status'),
            'final_report': report_data.get('final_report'),
            'structured_report': report_data.get('structured_report'),
            'agents_done': report_data.get('agents_done', []),
            'agent_previews': report_data.get('agent_previews', {}),
            'agent_outputs': report_data.get('agent_outputs', {}),
            'started_at': report_data.get('started_at'),
            'completed_at': report_data.get('completed_at'),
            'customer_id': report_data.get('customer_id'),
        }
        path = _REPORTS_DIR / filename
        path.write_text(json.dumps(payload, default=str, indent=2), encoding='utf-8')
    except Exception as e:
        print(f"[strategy] Failed to save report to disk: {e}")


def _load_report_from_disk(mode='weekly'):
    """Load the latest saved report for the given mode. Returns dict or None."""
    try:
        path = _REPORTS_DIR / f"{mode}_latest.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        # Restore into in-memory store so status endpoint works
        rid = data.get('report_id')
        if rid and rid not in _reports:
            _reports[rid] = data
        return data
    except Exception as e:
        print(f"[strategy] Failed to load report from disk: {e}")
        return None


# ══════════════════════════════════════════════════════════════════
# TOOL WRAPPERS — expose existing services to CrewAI agents
# ══════════════════════════════════════════════════════════════════

# ── Customer Analyst tools ───────────────────────────────────────

@tool("Get CLV Summary")
def get_clv_summary_tool() -> str:
    """Get customer lifetime value summary: total/repeat customers, repeat rate, avg P(alive), avg 90-day CLV, total 90-day CLV."""
    return _safe_json(_cached_call("clv_summary", clv_service.get_clv_summary))


@tool("Get Cluster Summary")
def get_cluster_summary_tool() -> str:
    """Get K-Means customer segments: cluster names, sizes, avg recency, frequency, monetary value per segment."""
    return _safe_json(_cached_call("cluster_summary", cluster_service.get_cluster_summary))


@tool("Get At Risk Customers")
def get_at_risk_customers_tool() -> str:
    """Get the top 20 repeat customers with lowest P(alive) probability — most likely to churn."""
    return _safe_json(_cached_call("at_risk_20", clv_service.get_at_risk_customers, top_n=20))


@tool("Generate Winback Actions")
def generate_winback_actions_tool() -> str:
    """Generate win-back campaign action plans for at-risk repeat customers, grouped by category with estimated R$ impact."""
    return _safe_json(_cached_call("winback_actions", actions_service._generate_winback_actions))


@tool("Simulate Winback Campaign")
def simulate_winback_tool(p_alive_min: float, p_alive_max: float, reactivation_rate: float) -> str:
    """Simulate revenue recovery from a win-back email campaign.
    Args: p_alive_min (0-1), p_alive_max (0-1), reactivation_rate (percentage 5-30).
    Returns target customer count, recovered revenue, cost estimate, ROI."""
    key = f"winback_sim_{p_alive_min}_{p_alive_max}_{reactivation_rate}"
    return _safe_json(_cached_call(key, simulator_service.simulate_winback_campaign, p_alive_min, p_alive_max, reactivation_rate))


# ── Revenue Strategist tools ────────────────────────────────────

@tool("Get Top Category Bundles")
def get_top_category_bundles_tool() -> str:
    """Get top 15 co-purchase category pairs ranked by co-occurrence count and lift score."""
    return _safe_json(_cached_call("top_bundles_15", copurchase_service.get_top_category_bundles, 15))


@tool("Get Category Recommendations")
def get_category_recommendations_tool(category: str) -> str:
    """Get cross-sell category recommendations for a given category using FP-Growth rules and co-occurrence.
    Args: category name in English (e.g. 'health_beauty')."""
    key = f"cat_recs_{category}"
    return _safe_json(_cached_call(key, copurchase_service.get_category_recommendations, category, top_n=8))


@tool("Generate Bundle Actions")
def generate_bundle_actions_tool() -> str:
    """Generate bundle promotion action plans for high-lift co-purchase pairs with estimated R$ impact."""
    return _safe_json(_cached_call("bundle_actions", actions_service._generate_bundle_actions))


@tool("Simulate Bundle Promotion")
def simulate_bundle_promotion_tool(category_1: str, category_2: str, discount_pct: float) -> str:
    """Simulate revenue impact of bundling two product categories with a discount.
    Args: category_1, category_2 (English names), discount_pct (5-30).
    Returns bundle price, projected monthly orders, AOV increase, annual revenue impact."""
    key = f"bundle_sim_{category_1}_{category_2}_{discount_pct}"
    return _safe_json(_cached_call(key, simulator_service.simulate_bundle_promotion, category_1, category_2, discount_pct))


@tool("Simulate AOV Growth")
def simulate_aov_growth_tool(target_increase_pct: float) -> str:
    """Simulate which bundles are needed to hit a target AOV increase percentage.
    Args: target_increase_pct (e.g. 10 for 10% increase).
    Returns recommended bundles with feasibility scores."""
    key = f"aov_growth_{target_increase_pct}"
    return _safe_json(_cached_call(key, simulator_service.simulate_aov_growth, target_increase_pct))


@tool("Get Marketplace KPIs")
def get_marketplace_kpis_tool() -> str:
    """Get high-level marketplace KPIs: total GMV, customers, orders, average order value, avg delivery days."""
    return _safe_json(_cached_call("marketplace_kpis", marketplace_service.get_marketplace_kpis))


# ── Operations Analyst tools ─────────────────────────────────────

@tool("Get Delivery By State")
def get_delivery_by_state_tool() -> str:
    """Get delivery performance by Brazilian state: avg delivery days, P90 days, order count."""
    return _safe_json(_cached_call("delivery_by_state", marketplace_service.get_delivery_by_state))


@tool("Get Seller KPIs")
def get_seller_kpis_tool() -> str:
    """Get seller-level KPIs: total sellers, active sellers, top sellers, avg/median revenue per seller."""
    return _safe_json(_cached_call("seller_kpis", marketplace_service.get_seller_kpis))


@tool("Get Category Growth")
def get_category_growth_tool() -> str:
    """Get category revenue growth comparing pre-2018 vs post-2018. Returns top growing and declining categories."""
    return _safe_json(_cached_call("category_growth", marketplace_service.get_category_growth))


@tool("Get Geographic AOV")
def get_geo_aov_tool() -> str:
    """Get AOV and revenue breakdown by Brazilian state."""
    return _safe_json(_cached_call("geo_aov", marketplace_service.get_geo_aov))


@tool("Generate Delivery Actions")
def generate_delivery_actions_tool() -> str:
    """Generate delivery improvement actions for states with slow delivery, with estimated R$ impact."""
    return _safe_json(_cached_call("delivery_actions", actions_service._generate_delivery_actions))


@tool("Generate Category Actions")
def generate_category_actions_tool() -> str:
    """Generate category opportunity actions for growing/declining categories with estimated R$ impact."""
    return _safe_json(_cached_call("category_actions", actions_service._generate_category_actions))


# ── Shared SQL tool ──────────────────────────────────────────────

@tool("Run SQL Query")
def run_sql_tool(sql: str) -> str:
    """Execute a read-only SQL SELECT query on the data warehouse. Max 50 rows returned.
    Available tables: mart.order_fact, mart.order_item_fact, mart.customer_agg, mart.product_agg, mart.seller_agg.
    Only SELECT statements allowed."""
    sql = sql.strip()
    if not sql.upper().startswith("SELECT"):
        return json.dumps({"error": "Only SELECT statements allowed."})
    dangerous = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE)\b", re.IGNORECASE)
    if dangerous.search(sql):
        return json.dumps({"error": "Query contains forbidden keywords."})
    if "LIMIT" not in sql.upper():
        sql = sql.rstrip(";") + " LIMIT 50"
    try:
        key = f"sql_{sql}"
        result = _cached_call(key, lambda: query_df_readonly(sql).to_dict("records")[:50])
        return _safe_json(result)
    except Exception as e:
        return json.dumps({"error": str(e)})


# ── Customer Deep-Dive tools ────────────────────────────────────

@tool("Get Customer Profile")
def get_customer_profile_tool(customer_id: str) -> str:
    """Get complete customer profile: orders, spend, categories, cluster, CLV, P(alive).
    Args: customer_id (customer_unique_id string)."""
    key = f"profile_{customer_id}"
    data = _cached_call(key, recommendation_service.get_customer_profile, customer_id)
    if data is None:
        return json.dumps({"error": f"Customer {customer_id} not found."})
    return _safe_json(data)


@tool("Get Customer CLV")
def get_customer_clv_tool(customer_id: str) -> str:
    """Get customer lifetime value prediction and P(alive) from BG/NBD model.
    Args: customer_id (customer_unique_id string)."""
    key = f"clv_{customer_id}"
    data = _cached_call(key, clv_service.get_customer_clv, customer_id)
    if data is None:
        return json.dumps({"error": f"No CLV data for customer {customer_id}."})
    return _safe_json(data)


@tool("Get Customer Cluster")
def get_customer_cluster_tool(customer_id: str) -> str:
    """Get which segment a customer belongs to (Champions, Loyal, At Risk, etc).
    Args: customer_id (customer_unique_id string)."""
    key = f"cluster_{customer_id}"
    data = _cached_call(key, cluster_service.get_customer_cluster, customer_id)
    if data is None:
        return json.dumps({"error": f"No cluster data for customer {customer_id}."})
    return _safe_json(data)


@tool("Get Customer Recommendations")
def get_customer_recommendations_tool(customer_id: str) -> str:
    """Get personalized category cross-sell recommendations for a customer based on purchase history.
    Args: customer_id (customer_unique_id string)."""
    key = f"recs_{customer_id}"
    return _safe_json(_cached_call(key, recommendation_service.get_customer_recommendations, customer_id, top_n=5))


# ══════════════════════════════════════════════════════════════════
# CREW DEFINITIONS
# ══════════════════════════════════════════════════════════════════

def _create_weekly_crew(report_id: str):
    """Create the 4-agent weekly strategy crew."""

    customer_analyst = Agent(
        role="Customer Insights Analyst",
        goal="Analyze customer segments, identify churn risks, and find win-back opportunities with projected R$ revenue impact.",
        backstory=(
            "Senior CRM analyst with deep expertise in customer lifecycle management "
            "for Brazilian e-commerce. You specialize in BG/NBD probabilistic models "
            "and RFM-based segmentation. Currency: Brazilian Real (R$)." + _GUARDRAIL
        ),
        tools=[
            get_clv_summary_tool,
            get_cluster_summary_tool,
            get_at_risk_customers_tool,
            generate_winback_actions_tool,
            simulate_winback_tool,
            run_sql_tool,
        ],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=8,
        allow_delegation=False,
    )

    revenue_strategist = Agent(
        role="Revenue Growth Strategist",
        goal="Identify the highest-ROI bundle promotions and cross-sell opportunities to increase AOV (Average Order Value).",
        backstory=(
            "Revenue optimization specialist for marketplace businesses. "
            "Expert in pricing strategy, bundling, and cross-sell analytics. "
            "You use FP-Growth association rules and lift metrics. Currency: R$." + _GUARDRAIL
        ),
        tools=[
            get_top_category_bundles_tool,
            get_category_recommendations_tool,
            generate_bundle_actions_tool,
            simulate_bundle_promotion_tool,
            simulate_aov_growth_tool,
            get_marketplace_kpis_tool,
            run_sql_tool,
        ],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=8,
        allow_delegation=False,
    )

    operations_analyst = Agent(
        role="Operations & Market Analyst",
        goal="Evaluate logistics bottlenecks, seller health, and category trends to find operational improvements with R$ impact.",
        backstory=(
            "Operations analyst specializing in marketplace logistics and supply-side optimization "
            "in Brazil. Expert in delivery performance, seller concentration analysis, and category "
            "trend detection. Currency: R$." + _GUARDRAIL
        ),
        tools=[
            get_delivery_by_state_tool,
            get_seller_kpis_tool,
            get_category_growth_tool,
            get_geo_aov_tool,
            generate_delivery_actions_tool,
            generate_category_actions_tool,
            run_sql_tool,
        ],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=8,
        allow_delegation=False,
    )

    synthesizer = Agent(
        role="Executive Strategy Synthesizer",
        goal="Combine all analyst findings into a clear, prioritized weekly strategy with specific numbered actions and projected R$ ROI.",
        backstory=(
            "C-level strategy advisor who translates data insights into actionable business plans. "
            "You write concise executive summaries and prioritize actions by impact and effort. "
            "Currency: Brazilian Real (R$)." + _GUARDRAIL
        ),
        tools=[],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=5,
        allow_delegation=False,
    )

    # ── Tasks ────────────────────────────────────────────────────

    task_customer = Task(
        description=(
            "Analyze customer health for this Brazilian e-commerce marketplace. "
            "Use the available tools to:\n"
            "1. Get CLV summary and cluster summary to understand the customer base\n"
            "2. Identify at-risk customers using P(alive) probability\n"
            "3. Generate win-back action plans\n"
            "4. Simulate a win-back campaign for customers with P(alive) between 0.15 and 0.40 at 10% reactivation rate\n"
            "Report: exact customer counts per segment, total CLV at risk, "
            "recommended campaign with cost and expected ROI."
        ),
        expected_output=(
            "Structured customer health analysis with:\n"
            "- Segment breakdown (names, sizes, avg monetary)\n"
            "- Number of at-risk repeat customers and their total CLV\n"
            "- Win-back campaign recommendation with specific R$ impact, cost, and ROI\n"
            "- Key insight or risk flag"
        ),
        agent=customer_analyst,
    )

    task_revenue = Task(
        description=(
            "Identify the best revenue growth opportunities for this marketplace. "
            "Use the available tools to:\n"
            "1. Get marketplace KPIs (current AOV) and top category bundles\n"
            "2. Generate bundle promotion actions to find highest-lift pairs\n"
            "3. Simulate the top 2-3 bundle promotions with 10% discount\n"
            "4. Simulate AOV growth potential with a 10% target increase\n"
            "Report: top 3 bundle opportunities with simulated ROI, overall AOV growth feasibility."
        ),
        expected_output=(
            "Revenue growth strategy with:\n"
            "- Current AOV and total GMV baseline\n"
            "- Top 3 bundle opportunities (categories, lift, simulated monthly revenue)\n"
            "- AOV growth plan: which bundles needed and feasibility\n"
            "- Quick wins vs long-term plays"
        ),
        agent=revenue_strategist,
    )

    task_operations = Task(
        description=(
            "Evaluate operational health: logistics, sellers, and category trends. "
            "Use the available tools to:\n"
            "1. Get delivery performance by state — flag states over 20 days avg\n"
            "2. Get seller KPIs and check concentration (top sellers vs total)\n"
            "3. Get category growth trends — identify growing and declining categories\n"
            "4. Generate delivery improvement and category opportunity actions\n"
            "Report: delivery bottlenecks, seller risks, category investment recommendations."
        ),
        expected_output=(
            "Operations analysis with:\n"
            "- Delivery bottleneck states (names, avg days, orders affected)\n"
            "- Seller concentration metric (top 10% share)\n"
            "- Top 3 growing categories to invest in\n"
            "- Top 3 declining categories to investigate\n"
            "- Delivery improvement actions with R$ impact"
        ),
        agent=operations_analyst,
    )

    task_synthesize = Task(
        description=(
            "You have received detailed analysis from three specialist analysts:\n"
            "1. Customer Analyst: customer health, segments, win-back opportunities\n"
            "2. Revenue Strategist: bundle promotions, AOV growth, cross-sell\n"
            "3. Operations Analyst: delivery, sellers, category trends\n\n"
            "Synthesize all findings into a STRUCTURED JSON report. You MUST output ONLY valid JSON — no markdown, no explanation, no text before or after the JSON.\n\n"
            "The JSON structure MUST be exactly:\n"
            "{\n"
            '  "executive_summary": {\n'
            '    "alert": {\n'
            '      "title": "one-line critical issue title",\n'
            '      "description": "2-3 sentence explanation of the most critical business problem"\n'
            "    },\n"
            '    "opportunity": {\n'
            '      "amount": "R$ X,XXX",\n'
            '      "description": "2-3 sentence explanation of total addressable financial upside",\n'
            '      "growth_note": "+XX% growth potential vs current baseline"\n'
            "    }\n"
            "  },\n"
            '  "kpis": [\n'
            '    {"label": "KPI Name", "value": "R$ X,XXX or X%", "detail": "short context"}\n'
            "  ],\n"
            '  "findings": [\n'
            "    {\n"
            '      "icon": "material_icon_name",\n'
            '      "label": "SHORT LABEL",\n'
            '      "metric": "key number",\n'
            '      "description": "1-2 sentence explanation",\n'
            '      "color": "danger|primary|success|warning|neutral"\n'
            "    }\n"
            "  ],\n"
            '  "actions": [\n'
            "    {\n"
            '      "title": "Action Title",\n'
            '      "badge": "Critical Risk|High ROI|Warning|Strategic",\n'
            '      "color": "danger|success|warning|primary",\n'
            '      "icon": "material_icon_name",\n'
            '      "impact": "R$ X,XXX /yr or /mo",\n'
            '      "cost": "R$ X,XXX",\n'
            '      "roi": "XXX%",\n'
            '      "steps": ["Step 1 description", "Step 2", "Step 3"],\n'
            '      "metric_name": "Success Metric Name",\n'
            '      "metric_target": "Target: X%",\n'
            '      "metric_progress": 25\n'
            "    }\n"
            "  ],\n"
            '  "growth_plays": [\n'
            "    {\n"
            '      "phase": 1,\n'
            '      "title": "Phase Name",\n'
            '      "timeframe": "0-30 Days",\n'
            '      "items": [\n'
            '        {"category": "Logistics|Commercial|Infrastructure|Strategic", "title": "Play Title", "description": "1-2 sentence description"}\n'
            "      ]\n"
            "    }\n"
            "  ],\n"
            '  "risk_alerts": [\n'
            '    {"title": "Risk Title", "description": "1-2 sentence risk description", "severity": "high|medium|low"}\n'
            "  ]\n"
            "}\n\n"
            "IMPORTANT RULES:\n"
            "- Output ONLY the JSON object, nothing else\n"
            "- Include exactly 3 KPIs (total opportunity, investment needed, projected ROI)\n"
            "- Include exactly 5 findings cards\n"
            "- Include 3-4 action items ordered by urgency\n"
            "- Include 2-3 growth play phases (Quick Wins 0-30d, Growth Pivot 30-60d, Scale 60-90d)\n"
            "- Include 2-3 risk alerts\n"
            "- All monetary values in R$ (Brazilian Real)\n"
            "- Use real data from the analyst reports — do NOT fabricate numbers\n"
            "- For icon names, use Google Material Symbols names: person_off, shopping_cart_checkout, local_shipping, groups, auto_graph, person_remove, payments, trending_up, warning, shield"
        ),
        expected_output=(
            "A single valid JSON object with keys: executive_summary, kpis, findings, actions, growth_plays, risk_alerts. "
            "No markdown, no explanation, just the JSON."
        ),
        agent=synthesizer,
        context=[task_customer, task_revenue, task_operations],
    )

    def _on_task_complete(output):
        """Callback fired when each task completes."""
        if report_id not in _reports:
            return
        report = _reports[report_id]
        agent_name = output.agent if hasattr(output, 'agent') else f"Agent {len(report['agents_done']) + 1}"
        full_text = str(output.raw)
        report['agents_done'].append(str(agent_name))
        report['agent_previews'][str(agent_name)] = _summarize_preview(full_text, max_words=300)
        report['agent_outputs'][str(agent_name)] = full_text

    crew = Crew(
        agents=[customer_analyst, revenue_strategist, operations_analyst, synthesizer],
        tasks=[task_customer, task_revenue, task_operations, task_synthesize],
        process=Process.sequential,
        verbose=False,
        task_callback=_on_task_complete,
    )

    return crew


def _create_customer_crew(report_id: str, customer_id: str):
    """Create a 4-agent crew for customer-specific deep-dive analysis."""

    customer_analyst = Agent(
        role="Customer Health Analyst",
        goal=f"Analyze customer {customer_id}'s health: P(alive), segment, purchase history, and lifetime value.",
        backstory=(
            "Senior CRM analyst specializing in individual customer lifecycle analysis. "
            "Expert in BG/NBD probability models and RFM segmentation. Currency: R$." + _GUARDRAIL
        ),
        tools=[
            get_customer_profile_tool,
            get_customer_clv_tool,
            get_customer_cluster_tool,
            run_sql_tool,
        ],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=6,
        allow_delegation=False,
    )

    revenue_strategist = Agent(
        role="Personal Revenue Strategist",
        goal=f"Find the best product bundle offer for customer {customer_id} based on their purchase history and category preferences.",
        backstory=(
            "Revenue optimization specialist who creates personalized offers. "
            "Expert in cross-sell analytics and bundle pricing. Currency: R$." + _GUARDRAIL
        ),
        tools=[
            get_customer_recommendations_tool,
            get_category_recommendations_tool,
            simulate_bundle_promotion_tool,
            run_sql_tool,
        ],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=6,
        allow_delegation=False,
    )

    retention_specialist = Agent(
        role="Retention Specialist",
        goal=f"Determine the optimal retention strategy and maximum justified investment for customer {customer_id}.",
        backstory=(
            "Customer retention expert who designs personalized win-back campaigns. "
            "Uses CLV predictions to calculate maximum discount budgets. Currency: R$." + _GUARDRAIL
        ),
        tools=[
            get_customer_clv_tool,
            simulate_winback_tool,
            get_cluster_summary_tool,
            run_sql_tool,
        ],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=6,
        allow_delegation=False,
    )

    personal_advisor = Agent(
        role="Personal Customer Advisor",
        goal=f"Compile all findings into a clear Customer Action Card for customer {customer_id} with exactly 5 sections.",
        backstory=(
            "Executive advisor who creates actionable customer-level recommendations. "
            "You compile analyst findings into a concise action card. Currency: R$." + _GUARDRAIL
        ),
        tools=[],
        llm=LLM_MODEL,
        verbose=False,
        max_iter=4,
        allow_delegation=False,
    )

    # ── Tasks ────────────────────────────────────────────────────

    task_health = Task(
        description=(
            f"Analyze customer {customer_id}'s health:\n"
            "1. Get the customer's full profile (orders, spend, categories)\n"
            "2. Get their CLV prediction and P(alive)\n"
            "3. Get their cluster/segment assignment\n"
            "Report: purchase summary, P(alive), segment, CLV, risk level."
        ),
        expected_output=(
            "Customer health summary: orders count, total spend, avg order value, "
            "days since last purchase, P(alive), segment name, 90-day CLV prediction, risk assessment."
        ),
        agent=customer_analyst,
    )

    task_offer = Task(
        description=(
            f"Find the best product offer for customer {customer_id}:\n"
            "1. Get personalized category recommendations based on their purchase history\n"
            "2. For the top recommended category pair, simulate a bundle promotion at 10% discount\n"
            "Report: best bundle offer with categories, price, lift, expected order value."
        ),
        expected_output=(
            "Best offer recommendation: two categories to bundle, bundle price, "
            "discount amount, lift score, and expected revenue from the order."
        ),
        agent=revenue_strategist,
    )

    task_retention = Task(
        description=(
            f"Design a retention strategy for customer {customer_id}:\n"
            "1. Get their CLV to calculate maximum justified investment\n"
            "2. Based on their P(alive), decide: nurture (>60%), re-engage (30-60%), or win-back (<30%)\n"
            "3. Calculate max discount = 15% of predicted 90-day CLV\n"
            "Report: strategy type, max investment budget, timing recommendation."
        ),
        expected_output=(
            "Retention strategy: approach type (nurture/re-engage/win-back), "
            "max R$ investment justified by CLV, recommended timing, "
            "expected outcome."
        ),
        agent=retention_specialist,
    )

    task_action_card = Task(
        description=(
            f"Compile all findings into a Customer Action Card for {customer_id}.\n"
            "Structure exactly as follows:\n"
            "1. **OFFER**: Specific bundle/product with price\n"
            "2. **TIMING**: When to reach out and why\n"
            "3. **INVEST**: Maximum R$ budget for retention\n"
            "4. **RISK**: P(alive) assessment and trend\n"
            "5. **EXPECTED**: Projected order value and lifetime value\n\n"
            "Be specific with R$ values. Keep it concise and actionable."
        ),
        expected_output=(
            "Customer Action Card with 5 numbered sections: "
            "OFFER (bundle + price), TIMING (when + why), INVEST (max R$), "
            "RISK (P(alive) + assessment), EXPECTED (order value + LTV)."
        ),
        agent=personal_advisor,
        context=[task_health, task_offer, task_retention],
    )

    def _on_task_complete(output):
        if report_id not in _reports:
            return
        report = _reports[report_id]
        agent_name = output.agent if hasattr(output, 'agent') else f"Agent {len(report['agents_done']) + 1}"
        full_text = str(output.raw)
        report['agents_done'].append(str(agent_name))
        report['agent_previews'][str(agent_name)] = _summarize_preview(full_text, max_words=300)
        report['agent_outputs'][str(agent_name)] = full_text

    crew = Crew(
        agents=[customer_analyst, revenue_strategist, retention_specialist, personal_advisor],
        tasks=[task_health, task_offer, task_retention, task_action_card],
        process=Process.sequential,
        verbose=False,
        task_callback=_on_task_complete,
    )

    return crew


# ══════════════════════════════════════════════════════════════════
# REPORT GENERATION + STATUS TRACKING
# ══════════════════════════════════════════════════════════════════

def generate_report():
    """Start weekly strategy report generation in background thread."""
    global _latest_weekly_id
    report_id = str(uuid.uuid4())
    _reports[report_id] = {
        'status': 'running',
        'mode': 'weekly',
        'started_at': datetime.now().isoformat(),
        'agents_done': [],
        'agent_previews': {},
        'agent_outputs': {},
        'final_report': None,
        'structured_report': None,
        'error': None,
    }
    _latest_weekly_id = report_id

    thread = threading.Thread(target=_run_weekly_crew, args=(report_id,), daemon=True)
    thread.start()
    return report_id


def _parse_structured_report(raw_text):
    """Try to extract and parse JSON from the synthesizer output."""
    text = raw_text.strip()
    # Try direct parse first
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass
    # Try extracting JSON from markdown code blocks
    match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except (json.JSONDecodeError, ValueError):
            pass
    # Try finding the first { to last }
    first_brace = text.find('{')
    last_brace = text.rfind('}')
    if first_brace != -1 and last_brace > first_brace:
        try:
            return json.loads(text[first_brace:last_brace + 1])
        except (json.JSONDecodeError, ValueError):
            pass
    return None


def _run_weekly_crew(report_id):
    """Execute the weekly strategy crew and update status."""
    try:
        _clear_tool_cache()
        crew = _create_weekly_crew(report_id)
        result = crew.kickoff()
        raw_text = str(result.raw) if hasattr(result, 'raw') else str(result)
        _reports[report_id]['status'] = 'complete'
        _reports[report_id]['final_report'] = raw_text
        _reports[report_id]['completed_at'] = datetime.now().isoformat()
        # Try to parse structured JSON from the synthesizer output
        structured = _parse_structured_report(raw_text)
        _reports[report_id]['structured_report'] = structured
        # Auto-save to disk
        _save_report_to_disk(report_id, _reports[report_id])
    except Exception as e:
        _reports[report_id]['status'] = 'error'
        _reports[report_id]['error'] = str(e)
        _reports[report_id]['completed_at'] = datetime.now().isoformat()


def generate_customer_report(customer_id):
    """Start customer deep-dive report generation in background thread."""
    global _latest_customer_id
    report_id = str(uuid.uuid4())
    _reports[report_id] = {
        'status': 'running',
        'mode': 'customer',
        'customer_id': customer_id,
        'started_at': datetime.now().isoformat(),
        'agents_done': [],
        'agent_previews': {},
        'agent_outputs': {},
        'final_report': None,
        'error': None,
    }
    _latest_customer_id = report_id

    thread = threading.Thread(target=_run_customer_crew, args=(report_id, customer_id), daemon=True)
    thread.start()
    return report_id


def _run_customer_crew(report_id, customer_id):
    """Execute the customer deep-dive crew and update status."""
    try:
        _clear_tool_cache()
        crew = _create_customer_crew(report_id, customer_id)
        result = crew.kickoff()
        _reports[report_id]['status'] = 'complete'
        _reports[report_id]['final_report'] = str(result.raw) if hasattr(result, 'raw') else str(result)
        _reports[report_id]['completed_at'] = datetime.now().isoformat()
        # Auto-save to disk
        _save_report_to_disk(report_id, _reports[report_id])
    except Exception as e:
        _reports[report_id]['status'] = 'error'
        _reports[report_id]['error'] = str(e)
        _reports[report_id]['completed_at'] = datetime.now().isoformat()


def get_status(report_id):
    """Return current status for polling."""
    report = _reports.get(report_id)
    if report is None:
        return {'status': 'not_found'}
    return {
        'status': report['status'],
        'mode': report.get('mode', 'weekly'),
        'agents_done': report['agents_done'],
        'agent_previews': report['agent_previews'],
        'agent_outputs': report.get('agent_outputs', {}),
        'final_report': report.get('final_report'),
        'structured_report': report.get('structured_report'),
        'error': report.get('error'),
        'started_at': report.get('started_at'),
        'completed_at': report.get('completed_at'),
    }


def get_latest_report(mode='weekly'):
    """Return the most recent completed report for the given mode.
    Checks in-memory first, then falls back to disk."""
    target_id = _latest_weekly_id if mode == 'weekly' else _latest_customer_id

    # Try in-memory first
    report = _reports.get(target_id) if target_id else None
    if report and report.get('status') == 'complete':
        return _format_report_output(target_id, report, mode)

    # Fall back to disk
    saved = _load_report_from_disk(mode)
    if saved and saved.get('status') == 'complete':
        return _format_report_output(saved.get('report_id', 'saved'), saved, mode)

    return None


def _format_report_output(report_id, report, mode):
    """Normalize report data into the dict returned by get_latest_report."""
    return {
        'report_id': report_id,
        'mode': report.get('mode', mode),
        'final_report': report.get('final_report'),
        'structured_report': report.get('structured_report'),
        'completed_at': report.get('completed_at'),
        'customer_id': report.get('customer_id'),
        'agents_done': report.get('agents_done', []),
        'agent_previews': report.get('agent_previews', {}),
        'agent_outputs': report.get('agent_outputs', {}),
    }


def get_repeat_customers(limit=200):
    """Get top repeat customers for the customer deep-dive dropdown."""
    try:
        df = query_df("""
            SELECT customer_unique_id,
                   orders_count,
                   ROUND(total_spend::numeric, 2) AS total_spend,
                   ROUND(avg_order_value::numeric, 2) AS avg_order_value,
                   top_category_english
            FROM mart.customer_agg
            WHERE orders_count >= 2
            ORDER BY total_spend DESC
            LIMIT %s
        """, (limit,))
        return df.to_dict('records')
    except Exception:
        return []
