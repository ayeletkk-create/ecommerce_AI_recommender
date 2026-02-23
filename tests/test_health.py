"""Tests for the health check endpoint."""


def test_health_endpoint_returns_json(client):
    """Test that health endpoint returns JSON response."""
    response = client.get('/health')
    assert response.status_code in [200, 503]  # 503 acceptable if DB not available
    assert response.content_type == 'application/json'


def test_health_endpoint_has_required_fields(client):
    """Test that health endpoint returns required fields."""
    response = client.get('/health')
    data = response.get_json()
    assert 'status' in data
    assert 'database' in data
    assert 'models' in data


def test_health_status_field_valid(client):
    """Test that status field has valid value."""
    response = client.get('/health')
    data = response.get_json()
    assert data['status'] in ['healthy', 'degraded']
