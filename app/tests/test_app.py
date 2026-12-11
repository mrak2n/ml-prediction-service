from unittest.mock import Mock

import pytest

import app.app as prediction_service


@pytest.fixture
def model():
    estimator = Mock(n_features_in_=64)
    estimator.predict.return_value = [1]
    estimator.predict_proba.return_value = [[0.10, 0.85, 0.05]]
    return estimator


@pytest.fixture
def log_prediction(monkeypatch):
    save = Mock(return_value=42)
    monkeypatch.setattr(prediction_service, "log_prediction", save)
    return save


@pytest.fixture
def client(model, log_prediction):
    application = prediction_service.create_app(model)
    application.config["TESTING"] = True
    return application.test_client()


def test_health(client, model, log_prediction):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "service": "prediction"}
    model.predict.assert_not_called()
    log_prediction.assert_not_called()


@pytest.mark.parametrize("document", [
    {},
    [],
    {"features": []},
    {"features": [0.0] * 63},
    {"features": ["invalid"] + [0.0] * 63},
    {"features": [True] + [0.0] * 63},
    {"features": [float("inf")] + [0.0] * 63},
])
def test_predict_rejects_bad_features(client, model, log_prediction, document):
    response = client.post("/predict", json=document)

    assert response.status_code == 400
    assert response.get_json() == {"error": "features must contain 64 finite numbers"}
    model.predict.assert_not_called()
    log_prediction.assert_not_called()


def test_predict_returns_saved_result(client, model, log_prediction):
    features = [float(index) for index in range(64)]

    response = client.post("/predict", json={"features": features})

    assert response.status_code == 200
    assert response.get_json() == {
        "class": 1,
        "id": 42,
        "model_version": prediction_service.MODEL_VERSION,
        "probability": 0.85,
    }
    model.predict.assert_called_once_with([features])
    log_prediction.assert_called_once_with(features, {"class": 1, "probability": 0.85})


def test_predict_reports_storage_failure(client, log_prediction):
    log_prediction.side_effect = OSError("connection unavailable")

    response = client.post("/predict", json={"features": [1.0] * 64})

    assert response.status_code == 200
    assert response.get_json()["id"] is None
    assert response.get_json()["storage_status"] == "unconfirmed"
    assert b"ml_logger_errors_total 1.0" in client.get("/metrics").data
