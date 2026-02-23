"""Health check endpoint for monitoring."""

from flask import Blueprint, jsonify
import os

health_bp = Blueprint('health', __name__)


@health_bp.route('/health')
def health_check():
    """Health check endpoint for Railway monitoring."""
    status = {
        'status': 'healthy',
        'database': 'unknown',
        'models': 'unknown'
    }

    # Check database connectivity
    try:
        from app.services.db import get_connection, release_connection
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
        release_connection(conn)
        status['database'] = 'connected'
    except Exception as e:
        status['database'] = f'error: {str(e)}'
        status['status'] = 'degraded'

    # Check if models directory exists and has files
    model_dir = os.environ.get('MODEL_DIR', 'models')
    if os.path.exists(model_dir) and any(f.endswith('.pkl') for f in os.listdir(model_dir)):
        status['models'] = 'available'
    else:
        status['models'] = 'missing'
        status['status'] = 'degraded'

    http_status = 200 if status['status'] == 'healthy' else 503
    return jsonify(status), http_status
