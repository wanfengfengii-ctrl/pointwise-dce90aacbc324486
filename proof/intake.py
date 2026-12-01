import json
from dataclasses import dataclass

from proof.envelope import IssueEnvelope, validate_issue_envelope
from proof.layout import freeze_proof, serialize_anonymous_proof
from runtime import BusinessError, encode, text, transaction


@dataclass(frozen=True)
class ReceivedPair:
    envelope: IssueEnvelope

    @property
    def card_id(self):
        return self.envelope.card_id

    @property
    def labels(self):
        return {item['slot']: item['label'] for item in self.envelope.proof['slots']}

    def anonymous(self):
        left, right = self.envelope.proof['slots']
        return serialize_anonymous_proof(freeze_proof(self.card_id, left['display'], right['display']))


def initialize_intake_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS received_pairs (
        card_id TEXT PRIMARY KEY,
        envelope TEXT NOT NULL
    )''')


def _find_received_pair(conn, card_id):
    row = conn.execute('SELECT envelope FROM received_pairs WHERE card_id = ?', (card_id,)).fetchone()
    if row is None:
        return None
    return ReceivedPair(validate_issue_envelope(json.loads(row['envelope'])))


def receive_pair(conn, fields):
    envelope = validate_issue_envelope(fields)
    frozen = encode(envelope.as_dict())
    with transaction(conn):
        received = _find_received_pair(conn, envelope.card_id)
        if received is None:
            conn.execute('INSERT INTO received_pairs (card_id, envelope) VALUES (?, ?)', (envelope.card_id, frozen))
            received = ReceivedPair(envelope)
        elif encode(received.envelope.as_dict()) != frozen:
            raise BusinessError('receipt_conflict', 409, card_id=envelope.card_id)
        return received.anonymous()


def read_received_pair(conn, card_id):
    card_id = text(card_id, 'card_id')
    pair = _find_received_pair(conn, card_id)
    if pair is None:
        raise BusinessError('unknown_card', 404, card_id=card_id)
    return pair


def read_anonymous_pair(conn, card_id):
    return read_received_pair(conn, card_id).anonymous()
