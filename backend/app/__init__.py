from app.application_factory import create_app

# Exposed so that `flask --app app run` finds the factory.
__all__ = ["create_app"]
