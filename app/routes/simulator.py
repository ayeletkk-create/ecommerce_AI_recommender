import json
from flask import Blueprint, render_template, request, jsonify
from app.services import simulator_service, copurchase_service, cluster_service

simulator_bp = Blueprint('simulator', __name__)


@simulator_bp.route('/simulator')
def simulator_index():
    defaults = simulator_service.get_simulator_defaults()
    categories = copurchase_service.get_category_list()
    clusters = cluster_service.get_cluster_summary()
    cluster_list = clusters.to_dict('records') if hasattr(clusters, 'to_dict') else []

    return render_template('simulator.html',
        defaults=defaults,
        categories=categories,
        clusters=json.dumps(cluster_list, default=str),
        categories_json=json.dumps(categories),
    )


@simulator_bp.route('/api/simulate/bundle', methods=['POST'])
def simulate_bundle():
    data = request.get_json()
    result = simulator_service.simulate_bundle_promotion(
        data.get('category_1', ''),
        data.get('category_2', ''),
        float(data.get('discount_pct', 10)),
    )
    return jsonify(result)


@simulator_bp.route('/api/simulate/winback', methods=['POST'])
def simulate_winback():
    data = request.get_json()
    result = simulator_service.simulate_winback_campaign(
        float(data.get('p_alive_min', 0.15)),
        float(data.get('p_alive_max', 0.40)),
        float(data.get('reactivation_rate', 10)),
    )
    return jsonify(result)


@simulator_bp.route('/api/simulate/aov', methods=['POST'])
def simulate_aov():
    data = request.get_json()
    result = simulator_service.simulate_aov_growth(
        float(data.get('target_increase_pct', 10)),
    )
    return jsonify(result)


@simulator_bp.route('/api/simulate/cluster', methods=['POST'])
def simulate_cluster():
    data = request.get_json()
    result = simulator_service.simulate_cluster_investment(
        int(data.get('cluster_id', 0)),
        float(data.get('budget', 10000)),
    )
    return jsonify(result)
