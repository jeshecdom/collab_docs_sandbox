"""Controllers: parse requests, call one service, serialize the response."""

from flask import Flask

from app.controllers.auth_controller import auth_blueprint
from app.controllers.comments_controller import comments_blueprint
from app.controllers.document_shares_controller import document_shares_blueprint
from app.controllers.documents_controller import documents_blueprint
from app.controllers.error_handler import register_error_handlers
from app.controllers.events_controller import events_blueprint
from app.controllers.health_controller import health_blueprint
from app.controllers.url_prefixes import (
    API_V1_URL_PREFIX,
    AUTH_URL_PREFIX,
    DOCUMENTS_URL_PREFIX,
)


def register_controllers(flask_app: Flask) -> None:
    flask_app.register_blueprint(health_blueprint, url_prefix=API_V1_URL_PREFIX)
    flask_app.register_blueprint(auth_blueprint, url_prefix=AUTH_URL_PREFIX)
    flask_app.register_blueprint(documents_blueprint, url_prefix=DOCUMENTS_URL_PREFIX)
    flask_app.register_blueprint(document_shares_blueprint, url_prefix=DOCUMENTS_URL_PREFIX)
    flask_app.register_blueprint(comments_blueprint, url_prefix=DOCUMENTS_URL_PREFIX)
    flask_app.register_blueprint(events_blueprint, url_prefix=DOCUMENTS_URL_PREFIX)
    register_error_handlers(flask_app)
