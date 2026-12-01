"""讲评台侧的盲评备妥绑定。

编排台在备妥成功时把本笔办理（办理号、备妥号、卡、学员）登记到讲评台原库；
讲评台凭该绑定校验受保护的正式交卷，并在编排台停机后仍可按办理号查到备妥号。
"""

import json

from critique.receipts import find_final_for_pair
from proof.intake import _find_received_pair
from runtime import BusinessError, encode, text, transaction


def initialize_blind_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS blind_binds (
        request_id TEXT PRIMARY KEY,
        blind_id TEXT NOT NULL UNIQUE,
        card_id TEXT NOT NULL,
        learner_id TEXT NOT NULL,
        body TEXT NOT NULL
    )''')
    conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS blind_binds_card_unique '
                 'ON blind_binds(card_id)')


def _bind_dict(row):
    return {'request_id': row['request_id'], 'blind_id': row['blind_id'],
            'card_id': row['card_id'], 'learner_id': row['learner_id']}


def bind_for_card(conn, card_id):
    row = conn.execute('SELECT * FROM blind_binds WHERE card_id = ?', (card_id,)).fetchone()
    return None if row is None else _bind_dict(row)


def register_blind_bind(conn, fields):
    request_id = text(fields.get('request_id'), 'request_id')
    blind_id = text(fields.get('blind_id'), 'blind_id')
    card_id = text(fields.get('card_id'), 'card_id')
    learner_id = text(fields.get('learner_id'), 'learner_id')
    body = {'blind_id': blind_id, 'card_id': card_id, 'learner_id': learner_id}
    with transaction(conn):
        row = conn.execute('SELECT * FROM blind_binds WHERE request_id = ?', (request_id,)).fetchone()
        if row is not None:
            old = json.loads(row['body'])
            if (old['blind_id'], old['card_id'], old['learner_id']) != (blind_id, card_id, learner_id):
                raise BusinessError('request_conflict', 409, request_id=request_id)
            return old
        clash = conn.execute(
            'SELECT request_id FROM blind_binds WHERE blind_id = ? OR card_id = ?',
            (blind_id, card_id)).fetchone()
        if clash is not None:
            raise BusinessError('blind_bound', 409, card_id=card_id, blind_id=blind_id)
        conn.execute('''INSERT INTO blind_binds
            (request_id, blind_id, card_id, learner_id, body) VALUES (?, ?, ?, ?, ?)''',
            (request_id, blind_id, card_id, learner_id, encode(body)))
        return body


def read_blind_prepare(conn, args):
    key = text(args.get('request_id'), 'request_id')
    row = conn.execute(
        'SELECT body FROM blind_binds WHERE request_id = ? OR blind_id = ?', (key, key)).fetchone()
    if row is None:
        raise BusinessError('unknown_prepare', 404, request_id=key)
    return json.loads(row['body'])


def blind_status(conn, args):
    card_id = text(args.get('card_id'), 'card_id')
    received = _find_received_pair(conn, card_id) is not None
    receipt = find_final_for_pair(conn, card_id)
    return {'card_id': card_id, 'received': received,
            'finalized': receipt is not None, 'bind': bind_for_card(conn, card_id)}


def validate_finish_blind(conn, card_id, fields):
    """校验正式交卷携带的备妥凭据。

    保护已成立（本卡存在备妥绑定）时，首办必须携带与绑定吻合的 blind_id 和
    learner_id；没有绑定的普通卡走原定稿入口。返回生效的绑定或 None。
    """
    has_blind_fields = 'blind_id' in fields or 'learner_id' in fields
    blind_id = fields.get('blind_id')
    learner_id = fields.get('learner_id')
    if has_blind_fields:
        if (not isinstance(blind_id, str) or not blind_id.strip()
                or not isinstance(learner_id, str) or not learner_id.strip()):
            raise BusinessError('invalid_field', 400, field='blind_id/learner_id')
    bind = bind_for_card(conn, card_id)
    if bind is not None:
        if (not has_blind_fields or blind_id != bind['blind_id']
                or learner_id != bind['learner_id']):
            raise BusinessError('blind_mismatch', 409, card_id=card_id)
        return bind
    if has_blind_fields:
        raise BusinessError('blind_mismatch', 409, card_id=card_id)
    return None
