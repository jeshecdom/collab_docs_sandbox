"""The process model of spec section 12, read from the file gunicorn loads."""

import runpy

from tests.database_helpers import BACKEND_DIRECTORY


def test_gunicorn_runs_two_gthread_workers_of_eight_threads() -> None:
    configuration = runpy.run_path(str(BACKEND_DIRECTORY / "gunicorn.conf.py"))

    assert configuration["worker_class"] == "gthread"
    assert configuration["workers"] == 2
    assert configuration["threads"] == 8
