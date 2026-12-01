import json
from dataclasses import dataclass

from proof.envelope import IssueEnvelope, validate_issue_envelope
from runtime import BusinessError, encode, text


@dataclass(frozen=True)
class IssuedCard:
    number: int
    request_id: str
    selection: dict
    envelope: IssueEnvelope


def initialize_card_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS issued_cards (
        number INTEGER PRIMARY KEY,
        card_id TEXT NOT NULL UNIQUE,
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        request_id TEXT NOT NULL UNIQUE,
        selection TEXT NOT NULL,
        envelope TEXT NOT NULL
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS issued_by_session ON issued_cards(session_id, number)')


def allocate_issue_number(conn):
    return conn.execute('SELECT COALESCE(MAX(number), 0) + 1 FROM issued_cards').fetchone()[0]


def _issued_card(row):
    return IssuedCard(row['number'], row['request_id'], json.loads(row['selection']),
                      validate_issue_envelope(json.loads(row['envelope'])))


def find_issue_request(conn, request_id):
    row = conn.execute('SELECT * FROM issued_cards WHERE request_id = ?', (request_id,)).fetchone()
    return None if row is None else _issued_card(row)


def store_issued_card(conn, card):
    conn.execute('''INSERT INTO issued_cards
        (number, card_id, session_id, request_id, selection, envelope) VALUES (?, ?, ?, ?, ?, ?)''',
        (card.number, card.envelope.card_id, card.envelope.session_id, card.request_id,
         encode(card.selection), encode(card.envelope.as_dict())))


def read_issued_card(conn, card_id):
    card_id = text(card_id, 'card_id')
    row = conn.execute('SELECT * FROM issued_cards WHERE card_id = ?', (card_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_card', 404, card_id=card_id)
    return _issued_card(row)


def list_issued_cards(conn, session_id):
    rows = conn.execute('SELECT card_id FROM issued_cards WHERE session_id = ? ORDER BY number', (session_id,))
    return [row['card_id'] for row in rows]
