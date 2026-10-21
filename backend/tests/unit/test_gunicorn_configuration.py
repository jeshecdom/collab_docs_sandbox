"""The process model of spec section 12, read from the file gunicorn loads."""

import runpy

from tests.database_helpers import BACKEND_DIRECTORY


def test_gunicorn_runs_two_gthread_workers_of_fifty_threads() -> None:
    configuration = runpy.run_path(str(BACKEND_DIRECTORY / "gunicorn.conf.py"))

    assert configuration["worker_class"] == "gthread"
    assert configuration["workers"] == 2
    assert configuration["threads"] == 50


def test_each_worker_builds_the_application_itself() -> None:
    """The listener thread of a preloaded application would not survive gunicorn's fork."""
    configuration = runpy.run_path(str(BACKEND_DIRECTORY / "gunicorn.conf.py"))

    assert configuration["preload_app"] is False
