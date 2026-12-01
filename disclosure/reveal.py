import json
from dataclasses import dataclass

from critique.receipts import find_final_for_pair
from disclosure.provenance import resolve_reveal_slots
from proof.intake import read_received_pair
from runtime import BusinessError, encode, text, transaction


@dataclass(frozen=True)
class RevealItem:
    sequence: int
    body: dict

    @property
    def card_id(self):
        return self.body['card_id']

    def reference(self):
        return {'card_id': self.card_id, 'reveal_id': self.body['reveal_id'],
                'critique_id': self.body['critique']['critique_id']}

    def as_dict(self):
        return self.body


def initialize_reveal_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS reveal_items (
        sequence INTEGER PRIMARY KEY,
        reveal_id TEXT NOT NULL UNIQUE,
        card_id TEXT NOT NULL UNIQUE REFERENCES received_pairs(card_id),
        session_id TEXT NOT NULL,
        body TEXT NOT NULL
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS reveal_requests (
        request_id TEXT PRIMARY KEY,
        card_id TEXT NOT NULL REFERENCES reveal_items(card_id)
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS reveals_by_session ON reveal_items(session_id, sequence)')


def _reveal_item(row):
    return None if row is None else RevealItem(row['sequence'], json.loads(row['body']))


def find_reveal_for_pair(conn, card_id):
    row = conn.execute('SELECT sequence, body FROM reveal_items WHERE card_id = ?', (card_id,)).fetchone()
    return _reveal_item(row)


def reveal_pair(conn, fields):
    request_id = text(fields.get('request_id'), 'request_id')
    card_id = text(fields.get('card_id'), 'card_id')
    with transaction(conn):
        request = conn.execute('SELECT card_id FROM reveal_requests WHERE request_id = ?', (request_id,)).fetchone()
        if request is not None:
            if request['card_id'] != card_id:
                raise BusinessError('request_conflict', 409, request_id=request_id)
            return find_reveal_for_pair(conn, card_id).as_dict()
        existing = find_reveal_for_pair(conn, card_id)
        if existing is None:
            pair = read_received_pair(conn, card_id)
            receipt = find_final_for_pair(conn, card_id)
            if receipt is None:
                raise BusinessError('missing_critique', 409, card_ids=[card_id])
            slots = resolve_reveal_slots(pair, receipt)
            sequence = conn.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM reveal_items').fetchone()[0]
            reveal_id = f'reveal-{sequence}'
            body = {'kind': 'reveal', 'reveal_id': reveal_id, 'card_id': card_id,
                    'session_id': pair.envelope.session_id, 'topic': pair.envelope.topic,
                    'sequence': sequence, 'slots': [slot.as_dict() for slot in slots],
                    'critique': receipt.as_dict()}
            conn.execute('''INSERT INTO reveal_items (sequence, reveal_id, card_id, session_id, body)
                VALUES (?, ?, ?, ?, ?)''', (sequence, reveal_id, card_id, pair.envelope.session_id, encode(body)))
            existing = RevealItem(sequence, body)
        conn.execute('INSERT INTO reveal_requests (request_id, card_id) VALUES (?, ?)', (request_id, card_id))
        return existing.as_dict()


def read_reveal(conn, reveal_id):
    row = conn.execute('SELECT sequence, body FROM reveal_items WHERE reveal_id = ?', (reveal_id,)).fetchone()
    return _reveal_item(row)


def list_session_reveals(conn, session_id):
    rows = conn.execute('SELECT sequence, body FROM reveal_items WHERE session_id = ? ORDER BY sequence', (session_id,))
    return [_reveal_item(row) for row in rows]
