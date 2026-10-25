from starlette.requests import Request
from starlette.responses import Response

from app.controllers.bearer_token import read_bearer_token
from app.events_application.container_access import get_events_container
from app.events_application.server_sent_events import ServerSentEventResponse

# The spec's idle limit: a comment line is written when no event was sent for this long.
_HEARTBEAT_INTERVAL_SECONDS = 20


async def stream_document_events(request: Request) -> Response:
    container = get_events_container(request)
    access_token = read_bearer_token(request.headers.get("Authorization", ""))
    # A token check is a signature check with no database query, so it is done in place.
    user = container.access_token_authenticator.authenticate_access_token(access_token)
    document_id: int = request.path_params["document_id"]
    subscription = await container.document_event_service.subscribe_to_events_of_document(
        user, document_id
    )
    return ServerSentEventResponse(subscription, document_id, _HEARTBEAT_INTERVAL_SECONDS)
