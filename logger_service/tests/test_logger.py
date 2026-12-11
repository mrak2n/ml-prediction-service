from unittest.mock import Mock

import psycopg2
import pytest

import logger_service.app as logger_service


@pytest.fixture
def client():
    app = logger_service.create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_health(client):
    assert client.get("/health").get_json() == {"service": "logger", "status": "ok"}


def test_log_rejects_missing_fields(client):
    assert client.post("/log", json={}).status_code == 400


@pytest.fixture
def event():
    return {
        "input_data": {"features": [1.0] * 64},
        "prediction": {"class": 0, "probability": 0.99},
        "model_version": "digits-rf-v1",
    }


def test_log_returns_id(client, event, monkeypatch):
    save = Mock(return_value=37)
    monkeypatch.setattr(logger_service, "save_prediction", save)
    response = client.post("/log", json=event)
    assert response.status_code == 201
    assert response.get_json() == {"status": "logged", "id": 37}
    save.assert_called_once_with(event["input_data"], event["prediction"], event["model_version"])
    assert b'logger_requests_total{status="201"} 1.0' in client.get("/metrics").data


def test_log_handles_db_failure(client, event, monkeypatch):
    save = Mock(side_effect=psycopg2.OperationalError("unavailable"))
    monkeypatch.setattr(logger_service, "save_prediction", save)
    assert client.post("/log", json=event).status_code == 503
    assert b"logger_db_errors_total 1.0" in client.get("/metrics").data
