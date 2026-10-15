"""Controllers: parse requests, call one service, serialize the response."""

from flask import Flask

from app.controllers.auth_controller import auth_blueprint
from app.controllers.error_handler import register_error_handlers
from app.controllers.health_controller import health_blueprint
from app.controllers.url_prefixes import API_V1_URL_PREFIX, AUTH_URL_PREFIX


def register_controllers(flask_app: Flask) -> None:
    flask_app.register_blueprint(health_blueprint, url_prefix=API_V1_URL_PREFIX)
    flask_app.register_blueprint(auth_blueprint, url_prefix=AUTH_URL_PREFIX)
    register_error_handlers(flask_app)
