from dataclasses import dataclass

from curation.manifest import freeze_session_manifest, read_session_manifest
from runtime import BusinessError, text, transaction


@dataclass(frozen=True)
class Session:
    session_id: str
    topic: str
    stopped: bool

    def as_dict(self):
        return {'session_id': self.session_id, 'topic': self.topic,
                'status': 'stopped' if self.stopped else 'open'}


def initialize_session_store(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY,
        topic TEXT NOT NULL,
        stopped INTEGER NOT NULL CHECK (stopped IN (0, 1))
    )''')


def read_session(conn, session_id):
    session_id = text(session_id, 'session_id')
    row = conn.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_session', 404, session_id=session_id)
    return Session(session_id, row['topic'], bool(row['stopped']))


def open_session(conn, fields):
    session_id = text(fields.get('session_id'), 'session_id')
    topic = text(fields.get('topic'), 'topic', maximum=300)
    with transaction(conn):
        conn.execute('''INSERT INTO sessions (session_id, topic, stopped) VALUES (?, ?, 0)
            ON CONFLICT (session_id) DO NOTHING''', (session_id, topic))
        session = read_session(conn, session_id)
        if session.topic != topic:
            raise BusinessError('session_conflict', 409, session_id=session_id)
        return session.as_dict()


def require_open_session(conn, session_id, topic):
    session = read_session(conn, session_id)
    if session.stopped:
        raise BusinessError('session_stopped', 409, session_id=session_id)
    if session.topic != topic:
        raise BusinessError('topic_mismatch', 409, session_id=session_id)
    return session


def stop_compilation(conn, fields):
    with transaction(conn):
        session = read_session(conn, fields.get('session_id'))
        if session.stopped:
            return read_session_manifest(conn, session.session_id).as_dict()
        conn.execute('UPDATE sessions SET stopped = 1 WHERE session_id = ?', (session.session_id,))
        return freeze_session_manifest(conn, session.session_id).as_dict()
