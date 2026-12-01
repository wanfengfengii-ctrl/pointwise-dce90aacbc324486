from dataclasses import dataclass

from curation.sessions import require_open_session
from photos.identity import PhotoKey, parse_photo_key, same_photo
from photos.lookup import require_usable_revision
from proof.layout import freeze_proof, serialize_anonymous_proof
from runtime import BusinessError, text, transaction


@dataclass(frozen=True)
class PairSelection:
    session_id: str
    topic: str
    left: PhotoKey
    right: PhotoKey

    @classmethod
    def parse(cls, fields):
        return cls(text(fields.get('session_id'), 'session_id'),
                   text(fields.get('topic'), 'topic', maximum=300),
                   parse_photo_key(fields.get('left')), parse_photo_key(fields.get('right')))

    def as_dict(self):
        return {'session_id': self.session_id, 'topic': self.topic,
                'left': self.left.as_dict(), 'right': self.right.as_dict()}


def select_pair(conn, selection):
    require_open_session(conn, selection.session_id, selection.topic)
    if same_photo(selection.left, selection.right):
        raise BusinessError('same_photo', 422, photo_id=selection.left.photo_id)
    return (require_usable_revision(conn, selection.left),
            require_usable_revision(conn, selection.right))


def preview_pair(conn, fields):
    selection = PairSelection.parse(fields)
    with transaction(conn):
        left, right = select_pair(conn, selection)
        proof = freeze_proof(None, left.artwork, right.artwork)
        return {'session_id': selection.session_id, 'topic': selection.topic,
                **serialize_anonymous_proof(proof)}
