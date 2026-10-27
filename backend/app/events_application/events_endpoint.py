from starlette.requests import Request
from starlette.responses import Response

from app.events_application.container_access import get_events_container
from app.events_application.require_authentication import (
    get_authenticated_user,
    require_authentication,
)
from app.events_application.server_sent_events import ServerSentEventResponse

# The spec's idle limit: a comment line is written when no event was sent for this long.
_HEARTBEAT_INTERVAL_SECONDS = 20


@require_authentication
async def stream_document_events(request: Request) -> Response:
    document_id: int = request.path_params["document_id"]
    subscription = await get_events_container(
        request
    ).document_event_service.subscribe_to_events_of_document(
        get_authenticated_user(request), document_id
    )
    return ServerSentEventResponse(subscription, document_id, _HEARTBEAT_INTERVAL_SECONDS)
