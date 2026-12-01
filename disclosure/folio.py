import json
from dataclasses import dataclass

from curation.manifest import SessionManifest
from disclosure.coverage import missing_reveals, order_covered_reveals, reconcile_session_manifest
from disclosure.reveal import list_session_reveals
from runtime import BusinessError, encode, text, transaction


@dataclass(frozen=True)
class Folio:
    body: dict

    def as_dict(self):
        return self.body


def initialize_folio_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS folios (
        folio_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL UNIQUE,
        request_id TEXT NOT NULL UNIQUE,
        inputs TEXT NOT NULL,
        body TEXT NOT NULL
    )''')


def _close_inputs(fields):
    request_id = text(fields.get('request_id'), 'request_id')
    supplied = SessionManifest.parse(fields)
    return request_id, supplied, {'session_id': supplied.session_id, 'card_ids': sorted(supplied.card_ids)}


def _find_request(conn, request_id, inputs):
    row = conn.execute('SELECT inputs, body FROM folios WHERE request_id = ?', (request_id,)).fetchone()
    if row is None:
        return None
    if json.loads(row['inputs']) != inputs:
        raise BusinessError('request_conflict', 409, request_id=request_id)
    return Folio(json.loads(row['body']))


def find_folio_request(conn, fields):
    request_id, _, inputs = _close_inputs(fields)
    return _find_request(conn, request_id, inputs)


def find_closed_session(conn, session_id):
    row = conn.execute('SELECT body FROM folios WHERE session_id = ?', (session_id,)).fetchone()
    return None if row is None else Folio(json.loads(row['body']))


def close_session(conn, fields, authority):
    request_id, supplied, inputs = _close_inputs(fields)
    with transaction(conn):
        original = _find_request(conn, request_id, inputs)
        if original is not None:
            return original.as_dict()
        if find_closed_session(conn, supplied.session_id) is not None:
            raise BusinessError('session_already_closed', 409, session_id=supplied.session_id)
        manifest = reconcile_session_manifest(supplied, authority)
        reveals = list_session_reveals(conn, manifest.session_id)
        missing = missing_reveals(manifest, reveals)
        if missing:
            raise BusinessError('missing_reveals', 409, card_ids=missing)
        ordered = order_covered_reveals(manifest, reveals)
        folio_id = f'folio-{request_id}'
        body = {'kind': 'folio', 'folio_id': folio_id, 'session_id': manifest.session_id,
                'manifest': manifest.as_dict(), 'entries': [item.reference() for item in ordered]}
        conn.execute('''INSERT INTO folios (folio_id, session_id, request_id, inputs, body)
            VALUES (?, ?, ?, ?, ?)''', (folio_id, manifest.session_id, request_id, encode(inputs), encode(body)))
        return Folio(body).as_dict()


def read_folio(conn, folio_id):
    row = conn.execute('SELECT body FROM folios WHERE folio_id = ?', (folio_id,)).fetchone()
    return None if row is None else Folio(json.loads(row['body']))
