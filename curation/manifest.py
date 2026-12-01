import json
from dataclasses import dataclass

from curation.register import list_issued_cards
from runtime import BusinessError, encode, object_value, text


@dataclass(frozen=True)
class SessionManifest:
    session_id: str
    card_ids: tuple[str, ...]

    @classmethod
    def parse(cls, value):
        fields = object_value(value, 'manifest')
        session_id = text(fields.get('session_id'), 'session_id')
        card_ids = fields.get('card_ids')
        if not isinstance(card_ids, list):
            raise BusinessError('invalid_field', field='card_ids')
        cards = tuple(text(card, 'card_id') for card in card_ids)
        if len(set(cards)) != len(cards):
            raise BusinessError('duplicate_manifest_card', 422)
        return cls(session_id, cards)

    def as_dict(self):
        return {'session_id': self.session_id, 'card_ids': list(self.card_ids)}


def initialize_manifest_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS session_manifests (
        session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
        card_ids TEXT NOT NULL
    )''')


def freeze_session_manifest(conn, session_id):
    cards = list_issued_cards(conn, session_id)
    conn.execute('INSERT INTO session_manifests (session_id, card_ids) VALUES (?, ?)', (session_id, encode(cards)))
    return SessionManifest(session_id, tuple(cards))


def read_session_manifest(conn, session_id):
    session_id = text(session_id, 'session_id')
    row = conn.execute('SELECT card_ids FROM session_manifests WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        known = conn.execute('SELECT 1 FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
        if known is None:
            raise BusinessError('unknown_session', 404, session_id=session_id)
        raise BusinessError('session_open', 409, session_id=session_id)
    return SessionManifest(session_id, tuple(json.loads(row['card_ids'])))
