import json
from dataclasses import dataclass

from photos.identity import PhotoKey
from runtime import BusinessError, encode, object_value
from photos.identity import parse_photo_key, validate_credit


@dataclass(frozen=True)
class PhotoRevision:
    key: PhotoKey
    credit: str
    artwork: dict
    available: bool

    @classmethod
    def parse(cls, fields):
        fields = object_value(fields, 'revision')
        key = parse_photo_key(fields)
        credit = validate_credit(fields.get('credit'))
        artwork = object_value(fields.get('artwork'), 'artwork')
        available = fields.get('available')
        if type(available) is not bool:
            raise BusinessError('invalid_field', field='available')
        return cls(key, credit, artwork, available)

    def as_dict(self):
        return {**self.key.as_dict(), 'credit': self.credit,
                'artwork': self.artwork, 'available': self.available}


def initialize_revision_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS photo_revisions (
        photo_id TEXT NOT NULL,
        revision_id TEXT NOT NULL,
        body TEXT NOT NULL,
        PRIMARY KEY (photo_id, revision_id)
    )''')


def find_revision(conn, key):
    row = conn.execute('''SELECT body FROM photo_revisions
        WHERE photo_id = ? AND revision_id = ?''', (key.photo_id, key.revision_id)).fetchone()
    return None if row is None else PhotoRevision.parse(json.loads(row['body']))


def insert_revision(conn, revision):
    cursor = conn.execute('''INSERT INTO photo_revisions (photo_id, revision_id, body)
        VALUES (?, ?, ?) ON CONFLICT (photo_id, revision_id) DO NOTHING''',
        (revision.key.photo_id, revision.key.revision_id, encode(revision.as_dict())))
    return cursor.rowcount == 1
