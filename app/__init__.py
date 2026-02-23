import os
from flask import Flask


def create_app():
    app = Flask(__name__)

    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key')
    app.config['DATABASE_URL'] = os.environ.get('DATABASE_URL')
    app.config['MODEL_DIR'] = os.environ.get('MODEL_DIR', os.path.join(os.path.dirname(os.path.dirname(__file__)), 'models'))

    # Jinja2 helpers
    @app.template_filter('brl')
    def brl_format(value):
        """Format number as Brazilian Real currency."""
        try:
            return f"R${float(value):,.2f}"
        except (ValueError, TypeError):
            return "R$0.00"

    @app.template_filter('pct')
    def pct_format(value):
        """Format decimal as percentage."""
        try:
            return f"{float(value):.1f}%"
        except (ValueError, TypeError):
            return "0.0%"

    from app.routes.dashboard import dashboard_bp
    from app.routes.products import products_bp
    from app.routes.customers import customers_bp
    from app.routes.marketplace import marketplace_bp
    from app.routes.chat import chat_bp
    from app.routes.bundles import bundles_bp
    from app.routes.actions import actions_bp
    from app.routes.simulator import simulator_bp
    from app.routes.strategy import strategy_bp
    from app.routes.health import health_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(customers_bp)
    app.register_blueprint(marketplace_bp)
    app.register_blueprint(bundles_bp)
    app.register_blueprint(actions_bp)
    app.register_blueprint(simulator_bp)
    app.register_blueprint(strategy_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(health_bp)

    return app
