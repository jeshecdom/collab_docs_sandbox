from flask import Blueprint, Response

from app.controllers.application_container_access import get_application_container
from app.controllers.require_authentication import get_authenticated_user, require_authentication
from app.controllers.server_sent_event_stream import ServerSentEventStream

events_blueprint = Blueprint("events", __name__)

# The spec's idle limit: a comment line is written when no event was sent for this long.
_HEARTBEAT_INTERVAL_SECONDS = 20


@events_blueprint.get("/<int:document_id>/events")
@require_authentication
def stream_document_events(document_id: int) -> Response:
    subscription = (
        get_application_container().document_event_service.subscribe_to_events_of_document(
            get_authenticated_user(), document_id
        )
    )
    response = Response(
        ServerSentEventStream(subscription, document_id, _HEARTBEAT_INTERVAL_SECONDS),
        mimetype="text/event-stream",
    )
    # Events must reach the client as they happen, not when a cache or proxy decides to flush.
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response
