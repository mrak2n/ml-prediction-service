import json
import math
import os
from time import perf_counter
from contextlib import closing
from pathlib import Path

import psycopg2
from flask import Flask, Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from psycopg2.extras import Json

from model.load_model import load_model


DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[1] / "model" / "model.pkl"
MODEL_VERSION = "digits-rf-v1"


def save_prediction(features, result):
    with closing(
        psycopg2.connect(
            host=os.environ["DB_HOST"],
            port=os.getenv("DB_PORT", "5432"),
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            sslmode=os.getenv("DB_SSLMODE", "require"),
            connect_timeout=5,
            application_name="ml-app",
        )
    ) as connection:
        with connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO predictions (input_data, prediction, model_version)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (Json({"features": features}), Json(result), MODEL_VERSION),
            )
            return cursor.fetchone()[0]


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
    storage_errors = Counter("ml_db_errors_total", "Prediction storage errors", registry=registry)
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
        return jsonify(status="ok")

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
            prediction_id = save_prediction(features, result)
        except (KeyError, psycopg2.Error):
            storage_errors.inc()
            app.logger.exception("Could not save prediction")
            return jsonify(error="Prediction storage unavailable"), 503

        return jsonify(**result, id=prediction_id, model_version=MODEL_VERSION)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000)
