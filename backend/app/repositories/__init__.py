"""Repositories: the only code that uses SQLAlchemy. They return domain objects.

An id that no row can have, because it is outside the range the database stores, behaves like
an id that does not exist: lookups find nothing and deletes remove nothing, instead of failing.
"""
