from typing import cast

from starlette.requests import Request

from app.events_application.container import EventsContainer

CONTAINER_STATE_KEY = "container"


def get_events_container(request: Request) -> EventsContainer:
    """The services of the running application, as wired by the composition root.

    Compromise: Starlette has no constructor injection for endpoint functions, so they look
    their services up here, at request time, instead of receiving them. They still never
    choose an implementation.
    """
    return cast(EventsContainer, getattr(request.app.state, CONTAINER_STATE_KEY))
