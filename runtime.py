import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class BusinessError(Exception):
    def __init__(self, code, status=400, **details):
        super().__init__(code)
        self.status = status
        self.body = {'error': code, **details}


def text(value, field, *, blank=False, maximum=120):
    if not isinstance(value, str) or len(value) > maximum or (not blank and not value.strip()):
        raise BusinessError('invalid_field', field=field)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise BusinessError('invalid_field', field=field) from None
    return value


def object_value(value, field):
    if not isinstance(value, dict):
        raise BusinessError('invalid_field', field=field)
    return value


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


def decode(raw):
    value = json.loads(raw)
    encode(value)
    return value


@contextmanager
def database(path):
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn):
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


class LoopbackServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, port, handler, db_path, role, stores, **settings):
        with database(db_path) as conn, transaction(conn):
            current_role = conn.execute('PRAGMA application_id').fetchone()[0]
            if current_role not in (0, role):
                raise ValueError('Database belongs to the other service')
            conn.execute(f'PRAGMA application_id = {role}')
            for initialize in stores:
                initialize(conn)
        self.db_path = db_path
        self.settings = settings
        super().__init__(('127.0.0.1', port), handler)


class JsonHandler(BaseHTTPRequestHandler):
    get_routes = {}
    post_routes = {}
    max_body = 4 * 1024 * 1024

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self.dispatch('GET')

    def do_POST(self):
        self.dispatch('POST')

    def parse_query(self, query):
        values = parse_qs(query, keep_blank_values=True, max_num_fields=20)
        if any(len(group) != 1 for group in values.values()):
            raise BusinessError('repeated_query_field')
        return {key: group[0] for key, group in values.items()}

    def read_body(self):
        if self.headers.get_content_type() != 'application/json':
            raise BusinessError('expected_json', 415)
        length = int(self.headers.get('Content-Length', '0'))
        if length > self.max_body:
            raise BusinessError('body_too_large', 413)
        if length < 1:
            raise BusinessError('invalid_json')
        raw_body = self.rfile.read(length)
        if len(raw_body) != length:
            raise BusinessError('invalid_json')
        return object_value(decode(raw_body), 'body')

    def routes(self, method):
        return self.get_routes if method == 'GET' else self.post_routes

    def dispatch(self, method):
        try:
            target = urlsplit(self.path)
            operation = self.routes(method).get(target.path)
            if operation is None:
                raise BusinessError('unknown_route', 404)
            args = self.parse_query(target.query) if method == 'GET' else self.read_body()
        except (ValueError, RecursionError):
            self.send_json(400, {'error': 'invalid_request'})
            return
        except BusinessError as exc:
            self.send_json(exc.status, exc.body)
            return
        try:
            with database(self.server.db_path) as conn:
                body = operation(conn, args)
        except BusinessError as exc:
            self.send_json(exc.status, exc.body)
        except sqlite3.OperationalError as exc:
            if getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_BUSY:
                self.send_json(503, {'error': 'database_busy'})
            else:
                raise
        else:
            self.send_json(200, body)

    def send_json(self, status, body):
        data = encode(body).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


def loopback_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.hostname != '127.0.0.1'
            or parsed.username is not None or parsed.port is None
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
        raise ValueError('Expected an http://127.0.0.1:PORT URL')
    return f'http://127.0.0.1:{parsed.port}'


def request_json(base, path, *, payload=None, query=None, timeout=3):
    url = loopback_url(base) + path
    if query:
        url += '?' + urlencode(query)
    data = None if payload is None else encode(payload).encode('ascii')
    headers = {} if data is None else {'Content-Type': 'application/json'}
    request = Request(url, data=data, headers=headers)
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        status = response.getcode()
        body = decode(response.read())
    if not isinstance(body, dict):
        raise ValueError('Expected a JSON object response')
    return status, body
