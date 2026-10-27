"""Flask application factory."""

import os

from flask import Flask

from app.rest_api.container import build_application_container
from app.rest_api.controllers import register_controllers
from app.rest_api.controllers.application_container_access import CONTAINER_EXTENSION_KEY
from app.settings import Settings


def create_app(settings: Settings | None = None) -> Flask:
    """Build the Flask app; `settings` is injectable so tests need no environment."""
    resolved_settings = settings or Settings.from_environment(os.environ)

    flask_app = Flask(__name__)
    flask_app.config["MAX_CONTENT_LENGTH"] = resolved_settings.max_upload_bytes
    flask_app.extensions[CONTAINER_EXTENSION_KEY] = build_application_container(resolved_settings)

    register_controllers(flask_app)
    return flask_app
