import json
import math
import os
from time import perf_counter
from pathlib import Path
from urllib.request import Request, urlopen

from flask import Flask, Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest

from model.load_model import load_model


DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[1] / "model" / "model.pkl"
MODEL_VERSION = "digits-rf-v1"


def log_prediction(features, result):
    event = {"input_data": {"features": features}, "prediction": result, "model_version": MODEL_VERSION}
    outbound = Request(
        os.getenv("LOGGER_URL", "http://logger-service:5001/log"),
        data=json.dumps(event).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(outbound, timeout=5) as response:
        payload = json.load(response)
        prediction_id = payload.get("id") if isinstance(payload, dict) else None
        if response.status != 201 or type(prediction_id) is not int or prediction_id <= 0:
            raise ValueError("Invalid response from logger-service")
        return prediction_id


def create_app(model=None):
    model_path = None
    if model is None:
        model_path = Path(os.getenv("MODEL_PATH", str(DEFAULT_MODEL_PATH)))
        model = load_model(model_path)
    app = Flask(__name__)
    registry = CollectorRegistry()
    requests = Counter("ml_prediction_requests_total", "Prediction HTTP requests", ["status"], registry=registry)
    predictions = Counter(
        "ml_predictions_total", "Computed predictions", ["model_version", "predicted_class"], registry=registry
    )
    latency = Histogram("ml_prediction_latency_seconds", "Prediction request latency", registry=registry)
    storage_errors = Counter("ml_logger_errors_total", "Logger delivery errors", registry=registry)
    accuracy = Gauge(
        "ml_model_validation_accuracy", "Accuracy on the labelled holdout set", ["model_version"], registry=registry
    )
    model_info = Gauge("ml_model_info", "Loaded model version", ["version"], registry=registry)
    model_info.labels(version=MODEL_VERSION).set(1)
    if model_path is not None:
        evaluation = model_path.with_suffix(".json")
        if evaluation.is_file():
            accuracy.labels(model_version=MODEL_VERSION).set(json.loads(evaluation.read_text())["accuracy"])

    @app.before_request
    def begin_prediction():
        if request.endpoint == "predict":
            g.prediction_started = perf_counter()

    @app.after_request
    def observe_prediction(response):
        if "prediction_started" in g:
            requests.labels(status=str(response.status_code)).inc()
            latency.observe(perf_counter() - g.prediction_started)
        return response

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)

    @app.get("/health")
    def health():
        return jsonify(status="ok", service="prediction")

    @app.post("/predict")
    def predict():
        data = request.get_json(silent=True)
        features = data.get("features") if isinstance(data, dict) else None
        feature_count = model.n_features_in_
        bad_features = {"error": f"features must contain {feature_count} finite numbers"}

        if not isinstance(features, list) or len(features) != feature_count:
            return jsonify(bad_features), 400
        if not all(type(value) in (int, float) for value in features):
            return jsonify(bad_features), 400

        try:
            if not all(math.isfinite(value) for value in features):
                return jsonify(bad_features), 400
            result = {
                "class": int(model.predict([features])[0]),
                "probability": float(max(model.predict_proba([features])[0])),
            }
        except (OverflowError, ValueError):
            return jsonify(bad_features), 400

        predictions.labels(model_version=MODEL_VERSION, predicted_class=str(result["class"])).inc()

        try:
            prediction_id = log_prediction(features, result)
        except (OSError, ValueError):
            storage_errors.inc()
            app.logger.warning("Prediction delivery to logger-service was unconfirmed", exc_info=True)
            return jsonify(**result, id=None, model_version=MODEL_VERSION, storage_status="unconfirmed")

        return jsonify(**result, id=prediction_id, model_version=MODEL_VERSION)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000)
