# Primary keys are BIGINT. An id from a URL beyond this range cannot belong to any row, and
# sending it to PostgreSQL would fail with a numeric overflow instead of finding nothing.
_LARGEST_IDENTIFIER = 2**63 - 1


def are_possible_identifiers(*identifiers: int) -> bool:
    """Whether every given id is within the range the database can store.

    Repository methods that look up, list or delete by id call this first and answer as if the
    row did not exist when it returns False, so callers never need to know about the limit.
    """
    return all(0 < identifier <= _LARGEST_IDENTIFIER for identifier in identifiers)
