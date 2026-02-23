"""Pytest fixtures for Flask application testing."""

import pytest
import os


@pytest.fixture
def app():
    """Create application for testing."""
    # Set test environment variables
    os.environ['SECRET_KEY'] = 'test-secret-key'
    os.environ['FLASK_ENV'] = 'testing'

    from app import create_app
    app = create_app()
    app.config['TESTING'] = True

    yield app


@pytest.fixture
def client(app):
    """Create test client."""
    return app.test_client()
