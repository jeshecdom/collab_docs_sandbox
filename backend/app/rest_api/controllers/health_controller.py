from flask import Blueprint, jsonify
from flask.typing import ResponseReturnValue

health_blueprint = Blueprint("health", __name__)


@health_blueprint.get("/health")
def report_health() -> ResponseReturnValue:
    return jsonify({"status": "ok"})
