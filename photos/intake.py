from photos.revisions import PhotoRevision, find_revision, insert_revision
from runtime import BusinessError, encode, transaction


def register_photo(conn, fields):
    revision = PhotoRevision.parse(fields)
    with transaction(conn):
        if insert_revision(conn, revision):
            return revision.as_dict()
        existing = find_revision(conn, revision.key)
        if encode(existing.as_dict()) != encode(revision.as_dict()):
            raise BusinessError('revision_conflict', 409, **revision.key.as_dict())
        return existing.as_dict()


def initialize_sample_photos(conn, fields):
    photos = fields.get('photos')
    if not isinstance(photos, list):
        raise BusinessError('invalid_field', field='photos')
    revisions = [PhotoRevision.parse(value) for value in photos]
    keys = [revision.key for revision in revisions]
    if len(set(keys)) != len(keys):
        raise BusinessError('duplicate_sample_revision')
    inserted, retained = [], []
    with transaction(conn):
        for revision in revisions:
            destination = inserted if insert_revision(conn, revision) else retained
            destination.append(revision.key.as_dict())
    return {'inserted': inserted, 'retained': retained}
