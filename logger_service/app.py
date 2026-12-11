import json
import os
from contextlib import closing

import psycopg2
from flask import Flask, Response, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, generate_latest
from psycopg2.extras import Json


def save_prediction(input_data, prediction, model_version):
    with closing(
        psycopg2.connect(
            host=os.environ["DB_HOST"],
            port=os.getenv("DB_PORT", "5432"),
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            sslmode=os.getenv("DB_SSLMODE", "require"),
            connect_timeout=3,
            application_name="logger-service",
        )
    ) as connection:
        with connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO predictions (input_data, prediction, model_version)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (Json(input_data, dumps=encode_json), Json(prediction, dumps=encode_json), model_version),
            )
            return cursor.fetchone()[0]


def encode_json(value):
    return json.dumps(value, allow_nan=False)


def create_app():
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    registry = CollectorRegistry()
    requests = Counter("logger_requests_total", "Requests to the log endpoint", ["status"], registry=registry)
    errors = Counter("logger_db_errors_total", "Failed writes to PostgreSQL", registry=registry)

    @app.get("/health")
    def health():
        return jsonify(status="ok", service="logger")

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)

    @app.post("/log")
    def log():
        event = request.get_json(silent=True)
        if not isinstance(event, dict):
            event = {}
        input_data = event.get("input_data")
        prediction = event.get("prediction")
        model_version = event.get("model_version")
        if not (
            isinstance(input_data, dict) and isinstance(prediction, dict)
            and isinstance(model_version, str) and 0 < len(model_version) <= 50
            and type(prediction.get("class")) is int
            and type(prediction.get("probability")) in (int, float)
            and 0 <= prediction["probability"] <= 1
        ):
            requests.labels(status="400").inc()
            return jsonify(error="Invalid prediction event"), 400

        try:
            prediction_id = save_prediction(input_data, prediction, model_version)
        except ValueError:
            requests.labels(status="400").inc()
            return jsonify(error="Event contains non-finite numbers"), 400
        except (KeyError, psycopg2.Error):
            errors.inc()
            requests.labels(status="503").inc()
            app.logger.exception("Could not save prediction")
            return jsonify(error="Prediction storage unavailable"), 503

        requests.labels(status="201").inc()
        return jsonify(status="logged", id=prediction_id), 201

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5001)
