"""Strategy routes — AI Strategy Crew page with weekly and customer deep-dive modes."""

import json
from flask import Blueprint, render_template, request, jsonify
from app.services import strategy_service

strategy_bp = Blueprint('strategy', __name__)


@strategy_bp.route('/strategy')
def strategy_index():
    """Render the strategy page with latest reports (if any)."""
    latest_weekly = strategy_service.get_latest_report(mode='weekly')
    latest_customer = strategy_service.get_latest_report(mode='customer')
    repeat_customers = strategy_service.get_repeat_customers(limit=200)

    # Pre-serialize report data for JS
    weekly_structured_json = 'null'
    weekly_raw_json = 'null'
    if latest_weekly:
        if latest_weekly.get('structured_report'):
            weekly_structured_json = json.dumps(latest_weekly['structured_report'], default=str)
        if latest_weekly.get('final_report'):
            weekly_raw_json = json.dumps(latest_weekly['final_report'], default=str)

    return render_template('strategy.html',
        latest_weekly=latest_weekly,
        latest_customer=latest_customer,
        customers_json=json.dumps(repeat_customers, default=str),
        weekly_structured_json=weekly_structured_json,
        weekly_raw_json=weekly_raw_json,
    )


@strategy_bp.route('/api/strategy/generate', methods=['POST'])
def generate_weekly():
    """Start weekly strategy report generation."""
    report_id = strategy_service.generate_report()
    return jsonify({'report_id': report_id})


@strategy_bp.route('/api/strategy/generate-customer', methods=['POST'])
def generate_customer():
    """Start customer deep-dive report generation."""
    data = request.get_json()
    customer_id = data.get('customer_id', '')
    if not customer_id:
        return jsonify({'error': 'customer_id is required'}), 400
    report_id = strategy_service.generate_customer_report(customer_id)
    return jsonify({'report_id': report_id})


@strategy_bp.route('/api/strategy/status/<report_id>')
def strategy_status(report_id):
    """Poll for report generation status."""
    data = strategy_service.get_status(report_id)
    return jsonify(data)
