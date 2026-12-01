import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from curation.workbench import WorkbenchHandler, serve_workbench
from day_sample import sample_photos
from disclosure.classroom import ClassroomHandler, serve_classroom
from runtime import request_json
from tests.support import LocalService, photograph


SESSION = 'saturday'
TOPIC = '光与构图'


class BlindCourseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='blind-unit-'))
        root = Path(directory)
        self.workbench = LocalService(serve_workbench, WorkbenchHandler,
                                     root / 'workbench.sqlite').start()
        self.addCleanup(self.workbench.stop)
        classroom_factory = partial(serve_classroom, workbench_url=self.workbench.url)
        self.classroom = LocalService(classroom_factory, ClassroomHandler,
                                      root / 'classroom.sqlite').start()
        self.addCleanup(self.classroom.stop)
        # The workbench learns the classroom address once its ephemeral port is known.
        self.workbench.server.settings['classroom_url'] = self.classroom.url
        self.post(self.workbench, '/photos/sample', sample_photos())
        self.post(self.workbench, '/photos/register',
                  photograph('B', '2', '周禾补交', [[9, 10], [11, 12]]))
        self.post(self.workbench, '/sessions/open',
                  {'session_id': SESSION, 'topic': TOPIC})

    def post(self, service, path, body, *, status=200):
        code, data = request_json(service.url, path, payload=body, timeout=8)
        self.assertEqual(code, status, (path, status, code, data))
        return data

    def get(self, service, path, *, status=200, **query):
        code, data = request_json(service.url, path, query=query, timeout=8)
        self.assertEqual(code, status, (path, status, code, data))
        return data

    def open_session(self, session_id, topic=TOPIC):
        self.post(self.workbench, '/sessions/open', {'session_id': session_id, 'topic': topic})

    def issue_receive(self, left='A', right='B', request_id='issue-ab',
                      session=SESSION, topic=TOPIC, receive=True):
        selection = {'session_id': session, 'topic': topic, 'request_id': request_id,
                     'left': {'photo_id': left, 'revision_id': '1'},
                     'right': {'photo_id': right, 'revision_id': '1'}}
        envelope = self.post(self.workbench, '/cards/issue', selection)
        if receive:
            self.post(self.classroom, '/cards/receive', envelope)
        return envelope['card_id']

    def claim_body(self, learner, photo, rev='1', key=None, session=SESSION):
        return {'session_id': session, 'learner_id': learner, 'photo_id': photo,
                'revision_id': rev, 'request_id': key or f'claim-{learner}-{photo}-{rev}'}

    def prepare_body(self, learner, card, key):
        return {'card_id': card, 'learner_id': learner, 'request_id': key}

    def finish_body(self, card, request_id='finish-1', *, blind=None, learner=None,
                    opinion=None):
        body = {'card_id': card, 'request_id': request_id,
                'scores': {'甲': {'composition': 4, 'light': 0},
                           '乙': {'composition': 2, 'light': 2}}}
        if opinion is not None:
            body['opinion'] = opinion
        if blind is not None:
            body['blind_id'] = blind
        if learner is not None:
            body['learner_id'] = learner
        return body

    def test_claim_first_blocks_prepare_but_other_learner_can_prepare(self):
        card = self.issue_receive()
        named = self.post(self.workbench, '/signed/claim',
                          self.claim_body('jia', 'B', '2', key='jia-b2'))
        self.assertEqual(set(named), {'claim_id', 'photo_id', 'revision_id', 'credit', 'artwork'})
        self.assertEqual((named['photo_id'], named['revision_id'], named['credit']),
                         ('B', '2', '周禾补交'))
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('jia', card, 'blind-jia'), status=409)
        ready = self.post(self.workbench, '/blind/prepare',
                          self.prepare_body('yi', card, 'blind-yi'))
        self.assertEqual(set(ready), {'blind_id', 'card_id', 'learner_id'})
        self.assertEqual(ready['card_id'], card)
        self.assertEqual(ready['learner_id'], 'yi')
        self.assertEqual(self.get(self.classroom, '/blind/prepare',
                                  request_id='blind-yi'), ready)
        self.assertEqual(self.get(self.workbench, '/blind/prepare',
                                  request_id='blind-yi'), ready)
        self.assertEqual(self.get(self.workbench, '/blind/prepare',
                                  request_id=ready['blind_id']), ready)
        changed = self.prepare_body('yi-changed', card, 'blind-yi')
        self.post(self.workbench, '/blind/prepare', changed, status=409)

    def test_protected_finish_return_and_claim_release(self):
        card = self.issue_receive()
        ready = self.post(self.workbench, '/blind/prepare',
                          self.prepare_body('yi', card, 'blind-yi'))
        blind_id = ready['blind_id']

        self.post(self.classroom, '/critiques/finish',
                  self.finish_body(card), status=409)
        self.post(self.classroom, '/critiques/finish',
                  self.finish_body(card, blind=blind_id, learner='jia'), status=409)

        submit = self.finish_body(card, 'submit-ab', blind=blind_id, learner='yi')
        receipt = self.post(self.classroom, '/critiques/finish', submit)
        self.assertEqual(receipt['difference'], 0)
        self.assertEqual(receipt['direction'], 'tie')
        self.assertEqual((receipt['blind_id'], receipt['learner_id']), (blind_id, 'yi'))
        self.assertEqual(self.post(self.classroom, '/critiques/finish', submit), receipt)
        self.assertEqual(self.get(self.classroom, '/critiques/formal', card_id=card), receipt)

        waiting = self.claim_body('yi', 'B', '2', key='yi-b2')
        for body in (waiting, self.claim_body('yi', 'A', '1', key='yi-a1')):
            withheld = self.post(self.workbench, '/signed/claim', body, status=202)
            self.assertNotIn('credit', withheld)
            self.assertNotIn('artwork', withheld)
        pending = self.get(self.workbench, '/signed/claim', status=202, request_id='yi-b2')
        self.assertNotIn('credit', pending)
        self.post(self.workbench, '/signed/claim',
                  self.claim_body('yi', 'C', '1', key='yi-c1'))

        self.post(self.workbench, '/blind/return',
                 {'receipt': {**receipt, 'learner_id': 'jia'}}, status=409)
        self.post(self.workbench, '/signed/claim', waiting, status=202)

        returned = self.post(self.workbench, '/blind/return', {'receipt': receipt})
        self.assertEqual(returned, {'blind_id': blind_id, 'critique_id': receipt['critique_id']})
        self.assertEqual(self.post(self.workbench, '/blind/return', {'receipt': receipt}),
                         returned)

        released = self.post(self.workbench, '/signed/claim', waiting)
        self.assertEqual((released['photo_id'], released['revision_id'], released['credit']),
                         ('B', '2', '周禾补交'))
        self.assertEqual(self.get(self.workbench, '/signed/claim', request_id='yi-b2'), released)
        self.post(self.workbench, '/signed/claim',
                  {**waiting, 'revision_id': '1'}, status=409)

        self.post(self.workbench, '/signed/claim',
                  self.claim_body('yi', 'B', 'missing', key='missing-rev'), status=404)
        self.get(self.workbench, '/signed/claim', request_id='nope', status=404)
        self.get(self.workbench, '/blind/prepare', request_id='nope', status=404)
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('', card, 'empty-learner'), status=400)
        self.post(self.workbench, '/blind/return', {'receipt': 'not-an-object'}, status=400)
        self.post(self.workbench, '/blind/return',
                  {'receipt': {'blind_id': 'blind-ghost', 'card_id': card,
                               'critique_id': 'critique-x'}}, status=404)

    def test_one_prepare_per_learner_per_session_and_one_bind_per_card(self):
        card_ab = self.issue_receive(request_id='issue-ab')
        card_bc = self.issue_receive(left='B', right='C', request_id='issue-bc')
        ready = self.post(self.workbench, '/blind/prepare',
                          self.prepare_body('yi', card_ab, 'p-yi-ab'))
        self.assertTrue(ready['blind_id'])
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('yi', card_bc, 'p-yi-bc'), status=409)
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('bing', card_ab, 'p-bing-ab'), status=409)
        # Other learners and unrelated photos proceed.
        claimed = self.post(self.workbench, '/signed/claim',
                            self.claim_body('bing', 'C', '1', key='bing-c1'))
        self.assertEqual(claimed['photo_id'], 'C')

    def test_prepare_requires_received_and_unfinalized_card(self):
        missing_card = self.issue_receive(request_id='issue-not-received', receive=False)
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('yi', missing_card, 'p-not-received'), status=409)

        card = self.issue_receive(request_id='issue-final')
        self.post(self.classroom, '/critiques/finish',
                  self.finish_body(card, 'ordinary-final'))
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('bing', card, 'p-after-final'), status=409)
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('yi', 'card-does-not-exist', 'p-unknown'), status=404)

    def test_claim_protection_is_scoped_to_session(self):
        card_s1 = self.issue_receive(request_id='issue-s1')
        self.post(self.workbench, '/signed/claim',
                  self.claim_body('jia', 'B', '2', key='jia-s1-b2', session=SESSION))
        self.post(self.workbench, '/blind/prepare',
                  self.prepare_body('jia', card_s1, 'jia-s1-prepare'), status=409)

        other_session = 'sunday'
        self.open_session(other_session)
        card_s2 = self.issue_receive(request_id='issue-s2', session=other_session)
        ready = self.post(self.workbench, '/blind/prepare',
                          self.prepare_body('jia', card_s2, 'jia-s2-prepare'))
        self.assertEqual(ready['learner_id'], 'jia')
        submit = self.finish_body(card_s2, 'jia-s2-finish',
                                  blind=ready['blind_id'], learner='jia')
        receipt = self.post(self.classroom, '/critiques/finish', submit)
        self.assertEqual(receipt['blind_id'], ready['blind_id'])

    def test_restart_both_services_replays_original_records(self):
        card = self.issue_receive()
        ready = self.post(self.workbench, '/blind/prepare',
                          self.prepare_body('yi', card, 'blind-yi'))
        submit = self.finish_body(card, 'submit-ab', blind=ready['blind_id'], learner='yi')
        receipt = self.post(self.classroom, '/critiques/finish', submit)

        self.classroom.reopen()
        self.assertEqual(self.post(self.classroom, '/critiques/finish', submit), receipt)
        self.assertEqual(self.get(self.classroom, '/blind/prepare',
                                  request_id='blind-yi'), ready)

        self.workbench.reopen()
        self.workbench.server.settings['classroom_url'] = self.classroom.url
        self.assertEqual(self.post(self.workbench, '/blind/prepare',
                                   self.prepare_body('yi', card, 'blind-yi')), ready)
        waiting = self.claim_body('yi', 'B', '2', key='yi-b2')
        self.post(self.workbench, '/signed/claim', waiting, status=202)
        self.get(self.workbench, '/signed/claim', status=202, request_id='yi-b2')
        returned = self.post(self.workbench, '/blind/return', {'receipt': receipt})
        self.assertEqual(returned['blind_id'], ready['blind_id'])
        self.assertEqual(self.post(self.workbench, '/blind/return', {'receipt': receipt}),
                         returned)
        released = self.post(self.workbench, '/signed/claim', waiting)
        self.assertEqual((released['revision_id'], released['credit']), ('2', '周禾补交'))
        self.assertEqual(self.get(self.workbench, '/signed/claim', request_id='yi-b2'), released)


if __name__ == '__main__':
    unittest.main()
