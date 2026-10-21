"""Real-time events (spec section 12).

This package is not a service. Its interfaces import nothing from `services/` or
`repositories/`, so both can depend on it without an import cycle. Only the `postgres`
subpackage reaches into repositories, and only the composition root chooses it.
"""
