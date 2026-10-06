"""Composition root: the only module that chooses concrete implementations.

It is empty of services on purpose in M0; later milestones add repositories,
services and the event broadcaster here and nowhere else.
"""

from dataclasses import dataclass

from app.settings import Settings


@dataclass(frozen=True)
class ApplicationContainer:
    settings: Settings


def build_application_container(settings: Settings) -> ApplicationContainer:
    return ApplicationContainer(settings=settings)
