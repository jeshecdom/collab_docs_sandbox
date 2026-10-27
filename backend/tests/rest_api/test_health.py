from flask.testing import FlaskClient


def test_health_endpoint_reports_ok(api_client: FlaskClient) -> None:
    response = api_client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
