import json
import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread

from curation.workbench import WorkbenchHandler, serve_workbench
from day_sample import initialize
from disclosure.classroom import ClassroomHandler, serve_classroom
from runtime import request_json


class WithheldPosts:
    def __init__(self):
        self.pending = {}

    def hold(self, name, base, path, payload):
        if name in self.pending:
            raise ValueError('Delivery already held')
        self.pending[name] = (base, path, payload)

    def deliver(self, name):
        base, path, payload = self.pending.pop(name)
        return request_json(base, path, payload=payload)


class LocalService:
    def __init__(self, factory, handler, db_path):
        self.factory = factory
        self.db_path = db_path
        self.server = None
        self.thread = None
        self.port = 0
        self.lock = Lock()
        self.drop_path = None
        self.dropped = Event()
        service = self

        class ObservedHandler(handler):
            def send_json(self, status, body):
                with service.lock:
                    if status == 200 and self.command == 'POST' and self.path == service.drop_path:
                        service.drop_path = None
                        service.dropped.set()
                        self.close_connection = True
                        return
                super().send_json(status, body)

        self.handler = ObservedHandler

    @property
    def url(self):
        return f'http://127.0.0.1:{self.port}'

    def start(self):
        if self.server is not None:
            raise RuntimeError('Service already started')
        self.server = self.factory(self.db_path, self.port, handler=self.handler)
        self.port = self.server.server_port
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        if self.server is None:
            return
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            raise RuntimeError('Local HTTP service did not stop')
        self.server = None
        self.thread = None

    def reopen(self):
        self.stop()
        return self.start()

    def drop_next_success(self, path):
        with self.lock:
            if self.drop_path is not None:
                raise RuntimeError('Reply drop already armed')
            self.dropped.clear()
            self.drop_path = path


def photograph(photo_id, revision_id, credit, pixels, *, available=True):
    return {'photo_id': photo_id, 'revision_id': revision_id, 'credit': credit, 'available': available,
            'artwork': {'width': len(pixels[0]), 'height': len(pixels), 'pixels': pixels,
                        'metadata': {'source_note': 'private-test-source'}}}


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    marker = {'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
              'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
              'code_paths': code_paths, 'oracle': oracle}
    print('POINTWISE_SCENARIO ' + json.dumps(marker, ensure_ascii=False, sort_keys=True), flush=True)


class CourseCase(unittest.TestCase):
    session = 'saturday'
    topic = '光与构图'

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='photo-class-'))
        root = Path(directory)
        self.workbench = LocalService(serve_workbench, WorkbenchHandler, root / 'workbench.sqlite').start()
        self.addCleanup(self.workbench.stop)
        factory = partial(serve_classroom, workbench_url=self.workbench.url)
        self.classroom = LocalService(factory, ClassroomHandler, root / 'classroom.sqlite').start()
        self.addCleanup(self.classroom.stop)
        self.withheld = WithheldPosts()
        self.post(self.workbench, '/sessions/open', {'session_id': self.session, 'topic': self.topic})

    def response(self, call, status=200, error=None):
        actual, body = call
        self.assertEqual(actual, status, body)
        if error is not None:
            self.assertEqual(body.get('error'), error, body)
        return body

    def get(self, service, path, *, status=200, error=None, **query):
        return self.response(request_json(service.url, path, query=query), status, error)

    def post(self, service, path, body, *, status=200, error=None):
        return self.response(request_json(service.url, path, payload=body), status, error)

    def seed(self):
        return self.response(initialize(self.workbench.url))

    def pair(self, left='A', right='B', left_revision='1', right_revision='1', request_id='issue-ab'):
        return {'session_id': self.session, 'topic': self.topic, 'request_id': request_id,
                'left': {'photo_id': left, 'revision_id': left_revision},
                'right': {'photo_id': right, 'revision_id': right_revision}}

    def issue(self, **fields):
        return self.post(self.workbench, '/cards/issue', self.pair(**fields))

    def receive(self, envelope):
        return self.post(self.classroom, '/cards/receive', envelope)

    def feedback(self, card, left=(4, 0), right=(2, 2), *, request_id='critique-ab', opinion='Retain the highlights'):
        return {'card_id': card, 'request_id': request_id, 'opinion': opinion,
                'scores': {'甲': {'composition': left[0], 'light': left[1]},
                           '乙': {'composition': right[0], 'light': right[1]}}}

    def finish(self, card, **options):
        return self.post(self.classroom, '/critiques/finish', self.feedback(card, **options))

    def reveal(self, card, request_id, **expectation):
        return self.post(self.classroom, '/reveal', {'request_id': request_id, 'card_id': card}, **expectation)

    def stop_issue(self):
        return self.post(self.workbench, '/sessions/stop', {'session_id': self.session})

    def close_course(self, manifest, request_id='saturday-close', **expectation):
        return self.post(self.classroom, '/close', {**manifest, 'request_id': request_id}, **expectation)
