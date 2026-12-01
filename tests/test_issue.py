from http.client import RemoteDisconnected

from runtime import request_json
from tests.support import CourseCase, photograph


class IssueTests(CourseCase):
    def test_frozen_pair(self):
        self.seed()
        issued = self.issue()
        card = issued['card_id']
        newer_b = photograph('B', '2', '周禾补交', [[9, 10], [11, 12]])
        self.assertEqual(self.post(self.workbench, '/photos/register', newer_b), newer_b)
        self.workbench.reopen()
        self.assertEqual(self.seed()['inserted'], [])
        original = self.get(self.workbench, '/cards/envelope', card_id=card)
        self.assertEqual(original, issued)
        self.assertEqual(original['proof']['slots'][1]['display']['pixels'], [[33, 144], [63, 230]])
        source = original['sealed_sources'][1]
        self.assertEqual((source['photo_id'], source['revision_id'], source['credit']), ('B', '1', '周禾'))
        self.assertEqual(self.get(self.workbench, '/photos/revision', photo_id='B', revision_id='2'), newer_b)

    def test_preflight(self):
        self.seed()
        unused = photograph('D', '1', '方辰', [[30]], available=False)
        missing_pixels = photograph('E', '1', '傅宁', [[40]])
        del missing_pixels['artwork']['pixels']
        invalid_pixel = photograph('F', '1', '沈青', [[True]])
        for photo in (unused, missing_pixels, invalid_pixel):
            self.post(self.workbench, '/photos/register', photo)
        for photo_id, error in (('D', 'revision_unavailable'), ('E', 'revision_not_displayable'),
                                ('F', 'revision_not_displayable')):
            for route in ('/cards/preview', '/cards/issue'):
                with self.subTest(photo=photo_id, route=route):
                    self.post(self.workbench, route, self.pair(right=photo_id), status=409, error=error)
        wrong_topic = {**self.pair(), 'topic': '另一课题'}
        self.post(self.workbench, '/cards/preview', wrong_topic, status=409, error='topic_mismatch')
        preview = self.post(self.workbench, '/cards/preview', self.pair())
        self.assertEqual([slot['label'] for slot in preview['slots']], ['甲', '乙'])
        self.assertEqual(self.get(self.workbench, '/sessions/cards', session_id=self.session)['card_ids'], [])
        issued = self.issue()
        self.assertEqual(issued['proof']['slots'], preview['slots'])
        self.assertEqual(self.get(self.workbench, '/sessions/cards', session_id=self.session)['card_ids'],
                         [issued['card_id']])

    def test_reseed(self):
        local_b = photograph('B', '1', '现场署名', [[17]], available=False)
        later_b = photograph('B', '2', '现场补交', [[99]])
        for photo in (local_b, later_b):
            self.assertEqual(self.post(self.workbench, '/photos/register', photo), photo)
        first = self.seed()
        self.assertEqual(first['retained'], [{'photo_id': 'B', 'revision_id': '1'}])
        self.assertEqual(first['inserted'], [{'photo_id': 'A', 'revision_id': '1'}, {'photo_id': 'C', 'revision_id': '1'}])
        issued = self.issue(right_revision='2')
        self.workbench.reopen()
        second = self.seed()
        self.assertEqual(second['inserted'], [])
        self.assertEqual([key['photo_id'] for key in second['retained']], ['A', 'B', 'C'])
        self.assertEqual(self.get(self.workbench, '/photos/revision', photo_id='B', revision_id='1'), local_b)
        self.assertEqual(self.get(self.workbench, '/photos/revision', photo_id='B', revision_id='2'), later_b)
        self.assertEqual(self.get(self.workbench, '/cards/envelope', card_id=issued['card_id']), issued)
        self.post(self.workbench, '/photos/register', {**local_b, 'credit': '异件'}, status=409, error='revision_conflict')
        self.post(self.workbench, '/photos/register', {'photo_id': 'G', 'revision_id': '1'},
                  status=400, error='invalid_field')
        self.get(self.workbench, '/photos/revision', photo_id='G', revision_id='1', status=404, error='unknown_revision')

    def test_issue_retry(self):
        self.seed()
        self.workbench.drop_next_success('/cards/issue')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.workbench.url, '/cards/issue', payload=self.pair())
        self.assertTrue(self.workbench.dropped.is_set())
        manifest = self.stop_issue()
        self.assertEqual(manifest['card_ids'], ['card-1'])
        original = self.get(self.workbench, '/cards/envelope', card_id='card-1')
        self.workbench.reopen()
        self.assertEqual(self.issue(), original)
        self.post(self.workbench, '/cards/issue', self.pair(left='B', right='A'),
                  status=409, error='request_conflict')
        self.post(self.workbench, '/cards/issue', self.pair(request_id='new-request'),
                  status=409, error='session_stopped')
        self.assertEqual(self.stop_issue(), manifest)

    def test_same_photo(self):
        self.seed()
        self.post(self.workbench, '/photos/register', photograph('A', '2', '林岚', [[200]]))
        for path in ('/cards/preview', '/cards/issue'):
            with self.subTest(path=path):
                self.post(self.workbench, path, self.pair(right='A', right_revision='2'),
                          status=422, error='same_photo')
        self.assertEqual(self.get(self.workbench, '/sessions/cards', session_id=self.session)['card_ids'], [])
