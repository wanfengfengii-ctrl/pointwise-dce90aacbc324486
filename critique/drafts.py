import json
from dataclasses import dataclass

from critique.receipts import find_final_for_pair
from critique.rubric import parse_feedback
from proof.intake import read_received_pair
from runtime import BusinessError, encode, transaction


@dataclass(frozen=True)
class CritiqueDraft:
    card_id: str
    scores: dict
    opinion: str

    def as_dict(self):
        return {'card_id': self.card_id, 'scores': self.scores, 'opinion': self.opinion}


def initialize_draft_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS critique_drafts (
        card_id TEXT PRIMARY KEY REFERENCES received_pairs(card_id),
        body TEXT NOT NULL
    )''')


def save_draft(conn, fields):
    with transaction(conn):
        pair = read_received_pair(conn, fields.get('card_id'))
        if find_final_for_pair(conn, pair.card_id) is not None:
            raise BusinessError('already_final', 409, card_id=pair.card_id)
        scores, opinion = parse_feedback(fields, pair.labels)
        draft = CritiqueDraft(pair.card_id, scores, opinion)
        conn.execute('''INSERT INTO critique_drafts (card_id, body) VALUES (?, ?)
            ON CONFLICT (card_id) DO UPDATE SET body = excluded.body''',
            (pair.card_id, encode(draft.as_dict())))
        return draft.as_dict()


def read_draft(conn, card_id):
    pair = read_received_pair(conn, card_id)
    row = conn.execute('SELECT body FROM critique_drafts WHERE card_id = ?', (pair.card_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_draft', 404, card_id=pair.card_id)
    return CritiqueDraft(**json.loads(row['body']))
