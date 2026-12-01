from photos.revisions import find_revision
from proof.redaction import project_display
from runtime import BusinessError


def read_revision(conn, key):
    revision = find_revision(conn, key)
    if revision is None:
        raise BusinessError('unknown_revision', 404, **key.as_dict())
    return revision


def require_usable_revision(conn, key):
    revision = read_revision(conn, key)
    if not revision.available:
        raise BusinessError('revision_unavailable', 409, **key.as_dict())
    try:
        project_display(revision.artwork)
    except BusinessError:
        raise BusinessError('revision_not_displayable', 409, **key.as_dict()) from None
    return revision
