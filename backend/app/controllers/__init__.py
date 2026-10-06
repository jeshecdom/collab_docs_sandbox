"""Controllers: parse requests, call one service, serialize the response."""

from flask import Flask

from app.controllers.health_controller import health_blueprint

API_V1_URL_PREFIX = "/api/v1"


def register_controllers(flask_app: Flask) -> None:
    flask_app.register_blueprint(health_blueprint, url_prefix=API_V1_URL_PREFIX)
