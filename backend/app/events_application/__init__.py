"""The events service: the asynchronous application that holds the real-time event streams
(spec section 12), run apart from the REST API.

Start it with: uvicorn app.events_application:create_events_app --factory
"""

from app.events_application.application_factory import create_events_app

__all__ = ["create_events_app"]
