"""gunicorn settings of the REST API (spec section 12).

Start with: gunicorn -c gunicorn.conf.py "app.rest_api:create_app()"

The REST API serves only short requests, so a few threads per worker are enough. The event
streams, which stay open for as long as a document is on screen, are held by the events service
(`app/events_service/`), not by gunicorn.
"""

worker_class = "gthread"
workers = 2
threads = 8
