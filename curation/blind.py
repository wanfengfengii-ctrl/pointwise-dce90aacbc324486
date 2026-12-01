"""编排台的学员署名窗口、盲评备妥办理与交卷核回。

状态约定：
- signed_claims：署名领取单。新单先落库；受已成立保护阻挡时为 pending（202），
  核回后以同号同参续办才签发原件；已签发单按办理号复领返回原件。
- blind_prepares：备妥办理号绑定首次输入。pending 表示对台状态未明（202），
  ready 表示备妥已成立且已登记讲评台，returned 表示正式原执已核回。
- blind_returns：核回记录，按备妥号幂等。
"""

import json
from http.client import HTTPException
from urllib.error import URLError

from curation.register import read_issued_card
from photos.identity import PhotoKey
from photos.revisions import find_revision
from runtime import (BusinessError, encode, object_value, request_json, text,
                     transaction)


def initialize_blind_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS signed_claims (
        request_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        learner_id TEXT NOT NULL,
        photo_id TEXT NOT NULL,
        revision_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'issued')),
        claim_id TEXT,
        body TEXT,
        block_request_id TEXT,
        seq INTEGER NOT NULL UNIQUE
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS claims_learner_session '
                 'ON signed_claims(session_id, learner_id)')
    conn.execute('''CREATE TABLE IF NOT EXISTS blind_prepares (
        request_id TEXT PRIMARY KEY,
        card_id TEXT NOT NULL,
        learner_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        blind_id TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'returned')),
        body TEXT,
        seq INTEGER NOT NULL UNIQUE
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS prepares_session_learner '
                 'ON blind_prepares(session_id, learner_id)')
    conn.execute('''CREATE TABLE IF NOT EXISTS blind_returns (
        blind_id TEXT PRIMARY KEY,
        critique_id TEXT NOT NULL,
        receipt TEXT NOT NULL
    )''')


def _next_seq(conn, table):
    return conn.execute(f'SELECT COALESCE(MAX(seq), 0) + 1 FROM {table}').fetchone()[0]


def _classroom_call(url, path, *, query=None, payload=None):
    if not url:
        return None
    try:
        return request_json(url, path, query=query, payload=payload, timeout=6)
    except (URLError, HTTPException, OSError, ValueError, RecursionError):
        return None


def _card_photo_ids(card):
    return [source['photo_id'] for source in card.envelope.sealed_sources]


def _active_protection(conn, session_id, learner_id, photo_id):
    """返回当前仍阻挡署名领取的已成立备妥（ready 且未核回）。"""
    rows = conn.execute('''SELECT * FROM blind_prepares
        WHERE session_id = ? AND learner_id = ? AND status = 'ready' ''',
        (session_id, learner_id)).fetchall()
    for row in rows:
        card = read_issued_card(conn, row['card_id'])
        if photo_id in _card_photo_ids(card):
            return row
    return None


def _assert_prepare_local_eligibility(conn, session_id, card_id, learner_id, request_id):
    card = read_issued_card(conn, card_id)
    photo_ids = _card_photo_ids(card)
    placeholders = ','.join('?' for _ in photo_ids)
    claimed = conn.execute(f'''SELECT request_id FROM signed_claims
        WHERE session_id = ? AND learner_id = ? AND status = 'issued'
          AND photo_id IN ({placeholders}) LIMIT 1''',
        (session_id, learner_id, *photo_ids)).fetchone()
    if claimed is not None:
        raise BusinessError('blind_claim_first', 409, card_id=card_id,
                             learner_id=learner_id, claim_request_id=claimed['request_id'])
    other_learner = conn.execute('''SELECT request_id FROM blind_prepares
        WHERE session_id = ? AND learner_id = ?
          AND status IN ('ready', 'returned') AND request_id != ? LIMIT 1''',
        (session_id, learner_id, request_id)).fetchone()
    if other_learner is not None:
        raise BusinessError('learner_prepare_exists', 409, session_id=session_id,
                             learner_id=learner_id, request_id=other_learner['request_id'])
    other_card = conn.execute('''SELECT request_id, learner_id FROM blind_prepares
        WHERE card_id = ? AND status IN ('ready', 'returned') AND request_id != ? LIMIT 1''',
        (card_id, request_id)).fetchone()
    if other_card is not None:
        raise BusinessError('card_prepare_exists', 409, card_id=card_id,
                             request_id=other_card['request_id'],
                             learner_id=other_card['learner_id'])


# ---------------------------------------------------------------- 署名窗口

def claim_signed(conn, fields):
    request_id = text(fields.get('request_id'), 'request_id')
    session_id = text(fields.get('session_id'), 'session_id')
    learner_id = text(fields.get('learner_id'), 'learner_id')
    photo_id = text(fields.get('photo_id'), 'photo_id')
    revision_id = text(fields.get('revision_id'), 'revision_id')
    params = (session_id, learner_id, photo_id, revision_id)

    row = conn.execute('SELECT * FROM signed_claims WHERE request_id = ?',
                      (request_id,)).fetchone()
    if row is not None:
        bound = (row['session_id'], row['learner_id'], row['photo_id'], row['revision_id'])
        if bound != params:
            raise BusinessError('request_conflict', 409, request_id=request_id)
        if row['status'] == 'issued':
            return json.loads(row['body'])
    else:
        revision = find_revision(conn, PhotoKey(photo_id, revision_id))
        if revision is None:
            raise BusinessError('unknown_revision', 404, photo_id=photo_id,
                                revision_id=revision_id)
        seq = _next_seq(conn, 'signed_claims')
        with transaction(conn):
            conn.execute('''INSERT INTO signed_claims
                (request_id, session_id, learner_id, photo_id, revision_id, status, seq)
                VALUES (?, ?, ?, ?, ?, 'pending', ?)''',
                (request_id, *params, seq))
        row = conn.execute('SELECT * FROM signed_claims WHERE request_id = ?',
                          (request_id,)).fetchone()

    blocker = _active_protection(conn, session_id, learner_id, photo_id)
    if blocker is not None:
        with transaction(conn):
            conn.execute('UPDATE signed_claims SET block_request_id = ? WHERE request_id = ?',
                         (blocker['request_id'], request_id))
        raise BusinessError('claim_pending', 202, request_id=request_id)

    revision = find_revision(conn, PhotoKey(photo_id, revision_id))
    if revision is None:
        raise BusinessError('unknown_revision', 404, photo_id=photo_id,
                            revision_id=revision_id)
    claim_id = f'claim-{row["seq"]}'
    body = {'claim_id': claim_id, 'photo_id': photo_id, 'revision_id': revision_id,
            'credit': revision.credit, 'artwork': revision.artwork}
    with transaction(conn):
        conn.execute('''UPDATE signed_claims
            SET status = 'issued', claim_id = ?, body = ?, block_request_id = NULL
            WHERE request_id = ?''', (claim_id, encode(body), request_id))
    return body


def read_claim(conn, args):
    request_id = text(args.get('request_id'), 'request_id')
    row = conn.execute('SELECT status, body FROM signed_claims WHERE request_id = ?',
                      (request_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_claim', 404, request_id=request_id)
    if row['status'] == 'issued':
        return json.loads(row['body'])
    raise BusinessError('claim_pending', 202, request_id=request_id)


# ---------------------------------------------------------------- 备妥办理

def prepare_blind(conn, fields, classroom_url):
    request_id = text(fields.get('request_id'), 'request_id')
    card_id = text(fields.get('card_id'), 'card_id')
    learner_id = text(fields.get('learner_id'), 'learner_id')

    existing = conn.execute('SELECT * FROM blind_prepares WHERE request_id = ?',
                           (request_id,)).fetchone()
    if existing is not None:
        if existing['card_id'] != card_id or existing['learner_id'] != learner_id:
            raise BusinessError('request_conflict', 409, request_id=request_id)
        if existing['status'] in ('ready', 'returned'):
            return json.loads(existing['body'])
        blind_id = existing['blind_id']
        session_id = existing['session_id']
        _assert_prepare_local_eligibility(conn, session_id, card_id, learner_id, request_id)
    else:
        card = read_issued_card(conn, card_id)
        session_id = card.envelope.session_id
        _assert_prepare_local_eligibility(conn, session_id, card_id, learner_id, request_id)
        seq = _next_seq(conn, 'blind_prepares')
        blind_id = f'blind-{seq}'
        with transaction(conn):
            conn.execute('''INSERT INTO blind_prepares
                (request_id, card_id, learner_id, session_id, blind_id, status, seq)
                VALUES (?, ?, ?, ?, ?, 'pending', ?)''',
                (request_id, card_id, learner_id, session_id, blind_id, seq))

    checked = _classroom_call(classroom_url, '/blind/status', query={'card_id': card_id})
    if checked is None:
        raise BusinessError('prepare_pending', 202, request_id=request_id)
    status, state = checked
    if status == 404 or (status == 200 and state.get('received') is False):
        raise BusinessError('blind_card_not_received', 409, card_id=card_id)
    if status != 200 or not isinstance(state, dict):
        raise BusinessError('prepare_pending', 202, request_id=request_id)
    if state.get('finalized'):
        raise BusinessError('already_final', 409, card_id=card_id)
    bind = state.get('bind')
    if isinstance(bind, dict) and bind.get('request_id') and bind['request_id'] != request_id:
        raise BusinessError('card_prepare_exists', 409, card_id=card_id,
                            request_id=bind['request_id'])

    registered = _classroom_call(classroom_url, '/blind/bind', payload={
        'request_id': request_id, 'blind_id': blind_id,
        'card_id': card_id, 'learner_id': learner_id})
    if registered is None:
        raise BusinessError('prepare_pending', 202, request_id=request_id)
    reg_status, reg_body = registered
    if reg_status != 200:
        if reg_status == 409 and isinstance(reg_body, dict):
            raise BusinessError(reg_body.get('error', 'blind_bound'), 409,
                                 card_id=card_id)
        raise BusinessError('prepare_pending', 202, request_id=request_id)

    result = {'blind_id': blind_id, 'card_id': card_id, 'learner_id': learner_id}
    with transaction(conn):
        conn.execute("UPDATE blind_prepares SET status = 'ready', body = ? WHERE request_id = ?",
                     (encode(result), request_id))
    return result


def read_prepare(conn, args):
    key = text(args.get('request_id'), 'request_id')
    row = conn.execute(
        'SELECT status, body FROM blind_prepares WHERE request_id = ? OR blind_id = ?',
        (key, key)).fetchone()
    if row is None:
        raise BusinessError('unknown_prepare', 404, request_id=key)
    if row['status'] == 'pending':
        raise BusinessError('prepare_pending', 202, request_id=key)
    return json.loads(row['body'])


# ---------------------------------------------------------------- 交卷核回

def return_blind(conn, fields, classroom_url):
    receipt = object_value(fields.get('receipt'), 'receipt')
    blind_id = receipt.get('blind_id')
    if not isinstance(blind_id, str) or not blind_id.strip():
        raise BusinessError('blind_mismatch', 409)
    prepare = conn.execute('SELECT * FROM blind_prepares WHERE blind_id = ?',
                          (blind_id,)).fetchone()
    if prepare is None:
        raise BusinessError('unknown_blind', 404, blind_id=blind_id)

    stored = conn.execute('SELECT critique_id, receipt FROM blind_returns WHERE blind_id = ?',
                         (blind_id,)).fetchone()
    if stored is not None:
        if encode(receipt) != stored['receipt']:
            raise BusinessError('receipt_mismatch', 409, blind_id=blind_id)
        return {'blind_id': blind_id, 'critique_id': stored['critique_id']}

    checked = _classroom_call(classroom_url, '/critiques/formal',
                              query={'card_id': prepare['card_id']})
    if checked is None:
        raise BusinessError('return_pending', 202, blind_id=blind_id)
    status, official = checked
    if status != 200 or not isinstance(official, dict):
        raise BusinessError('receipt_mismatch', 409, blind_id=blind_id)
    if encode(official) != encode(receipt):
        raise BusinessError('receipt_mismatch', 409, blind_id=blind_id)
    if official.get('card_id') != prepare['card_id'] or not official.get('critique_id'):
        raise BusinessError('receipt_mismatch', 409, blind_id=blind_id)

    result = {'blind_id': blind_id, 'critique_id': official['critique_id']}
    with transaction(conn):
        conn.execute('''INSERT INTO blind_returns (blind_id, critique_id, receipt)
            VALUES (?, ?, ?)''', (blind_id, result['critique_id'], encode(official)))
        conn.execute("UPDATE blind_prepares SET status = 'returned' WHERE request_id = ?",
                     (prepare['request_id'],))
    return result
