"""gunicorn settings (spec section 12). Start with: gunicorn "app:create_app()".

Every open event stream occupies one thread for as long as it lasts, so 2 workers of 50
threads support roughly 100 simultaneous streams, which is enough for v1.

`preload_app` stays off on purpose: each worker must build the application itself, because
the thread that listens for database notifications cannot survive a fork.
"""

worker_class = "gthread"
workers = 2
threads = 50
preload_app = False
