import math
import os
from contextlib import closing
from pathlib import Path

import psycopg2
from flask import Flask, jsonify, request
from psycopg2.extras import Json

from model.load_model import load_model


DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[1] / "model" / "model.pkl"
MODEL_VERSION = "wine-rf-v1"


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
    if model is None:
        model = load_model(os.getenv("MODEL_PATH", str(DEFAULT_MODEL_PATH)))
    app = Flask(__name__)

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

        try:
            prediction_id = save_prediction(features, result)
        except (KeyError, psycopg2.Error):
            app.logger.exception("Could not save prediction")
            return jsonify(error="Prediction storage unavailable"), 503

        return jsonify(**result, id=prediction_id, model_version=MODEL_VERSION)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000)


LAB5_NEGATIVE_CONTROL=1
