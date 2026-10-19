from dataclasses import dataclass


@dataclass(frozen=True)
class DocumentPermissions:
    """What one viewer may do with one document.

    The API exposes these flags only so a client can show or hide controls; every action is
    checked again when it is requested.
    """

    can_share: bool
    can_delete_document: bool
    can_moderate_comments: bool
