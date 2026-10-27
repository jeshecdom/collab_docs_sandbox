from typing import cast

from flask import current_app

from app.rest_api.container import ApplicationContainer

CONTAINER_EXTENSION_KEY = "container"


def get_application_container() -> ApplicationContainer:
    """The services of the running app, as wired by the composition root.

    Compromise: Flask has no constructor injection for view functions, so controllers look
    their service up here, at request time, instead of receiving it. They still never
    choose an implementation.
    """
    return cast(ApplicationContainer, current_app.extensions[CONTAINER_EXTENSION_KEY])
