"""The REST API: the synchronous Flask application that serves every request except the
real-time event streams."""

from app.rest_api.application_factory import create_app

# Exposed so that `flask --app app.rest_api run` finds the factory.
__all__ = ["create_app"]
