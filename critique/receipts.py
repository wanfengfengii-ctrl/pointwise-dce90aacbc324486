import json
from dataclasses import dataclass

from runtime import encode


@dataclass(frozen=True)
class CritiqueReceipt:
    body: dict

    @property
    def card_id(self):
        return self.body['card_id']

    @property
    def critique_id(self):
        return self.body['critique_id']

    def as_dict(self):
        return self.body


def initialize_critique_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS critique_receipts (
        card_id TEXT PRIMARY KEY REFERENCES received_pairs(card_id),
        critique_id TEXT NOT NULL UNIQUE,
        request_id TEXT NOT NULL UNIQUE,
        inputs TEXT NOT NULL,
        body TEXT NOT NULL
    )''')


def find_final_for_pair(conn, card_id):
    row = conn.execute('SELECT body FROM critique_receipts WHERE card_id = ?', (card_id,)).fetchone()
    return None if row is None else CritiqueReceipt(json.loads(row['body']))


def find_critique_request(conn, request_id):
    row = conn.execute('SELECT inputs, body FROM critique_receipts WHERE request_id = ?', (request_id,)).fetchone()
    return None if row is None else (json.loads(row['inputs']), CritiqueReceipt(json.loads(row['body'])))


def save_critique_receipt(conn, request_id, inputs, receipt):
    conn.execute('''INSERT INTO critique_receipts (card_id, critique_id, request_id, inputs, body)
        VALUES (?, ?, ?, ?, ?)''', (receipt.card_id, receipt.critique_id, request_id,
                                    encode(inputs), encode(receipt.as_dict())))
