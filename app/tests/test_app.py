from unittest.mock import Mock

import psycopg2
import pytest

import app.app as prediction_service


@pytest.fixture
def model():
    estimator = Mock(n_features_in_=13)
    estimator.predict.return_value = [1]
    estimator.predict_proba.return_value = [[0.10, 0.85, 0.05]]
    return estimator


@pytest.fixture
def save_prediction(monkeypatch):
    save = Mock(return_value=42)
    monkeypatch.setattr(prediction_service, "save_prediction", save)
    return save


@pytest.fixture
def client(model, save_prediction):
    application = prediction_service.create_app(model)
    application.config["TESTING"] = True
    return application.test_client()


def test_health(client, model, save_prediction):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    model.predict.assert_not_called()
    save_prediction.assert_not_called()


@pytest.mark.parametrize("document", [
    {},
    [],
    {"features": []},
    {"features": [0.0] * 12},
    {"features": ["invalid"] + [0.0] * 12},
    {"features": [True] + [0.0] * 12},
    {"features": [float("inf")] + [0.0] * 12},
])
def test_predict_rejects_bad_features(client, model, save_prediction, document):
    response = client.post("/predict", json=document)

    assert response.status_code == 400
    assert response.get_json() == {"error": "features must contain 13 finite numbers"}
    model.predict.assert_not_called()
    save_prediction.assert_not_called()


def test_predict_returns_saved_result(client, model, save_prediction):
    features = [float(index) for index in range(13)]

    response = client.post("/predict", json={"features": features})

    assert response.status_code == 200
    assert response.get_json() == {
        "class": 1,
        "id": 42,
        "model_version": prediction_service.MODEL_VERSION,
        "probability": 0.85,
    }
    model.predict.assert_called_once_with([features])
    save_prediction.assert_called_once_with(features, {"class": 1, "probability": 0.85})


def test_predict_reports_storage_failure(client, save_prediction):
    save_prediction.side_effect = psycopg2.OperationalError("connection unavailable")

    response = client.post("/predict", json={"features": [1.0] * 13})

    assert response.status_code == 503
    assert response.get_json() == {"error": "Prediction storage unavailable"}
