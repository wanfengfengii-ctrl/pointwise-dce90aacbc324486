from http.client import RemoteDisconnected

from runtime import request_json
from tests.support import CourseCase, photograph, scenario


class DisclosureTests(CourseCase):
    def test_missing_review(self):
        self.seed()
        issue = self.issue()
        card = issue['card_id']
        self.receive(issue)
        body = self.feedback(card)
        del body['scores']['乙']['light']
        draft = self.post(self.classroom, '/critiques/draft', body)
        self.assertIsNone(draft['scores']['right']['light'])
        rejected = self.post(self.classroom, '/critiques/finish', body, status=422, error='incomplete_scores')
        self.assertEqual(rejected['missing'], [['right', 'light']])
        self.get(self.classroom, '/critiques/formal', card_id=card, status=404, error='missing_critique')
        self.assertEqual(self.reveal(card, 'show-ab', status=409, error='missing_critique')['card_ids'], [card])
        self.get(self.classroom, '/items', item_id='reveal-1', status=404, error='unknown_item')
        body['scores']['乙']['light'] = 2
        formal = self.post(self.classroom, '/critiques/finish', body)
        revelation = self.reveal(card, 'show-ab')
        self.assertEqual(revelation['sequence'], 1)
        self.assertEqual(revelation['critique'], formal)
        self.assertEqual([slot['credit'] for slot in revelation['slots']], ['林岚', '周禾'])

    def test_closed_folio(self):
        self.seed()
        ab = self.issue()
        bc = self.issue(left='B', right='C', request_id='issue-bc')
        self.post(self.workbench, '/photos/register', photograph('B', '2', '周禾新版', [[66]]))
        for issued in (ab, bc):
            self.receive(issued)
        formal_ab = self.finish(ab['card_id'])
        formal_bc = self.finish(bc['card_id'], left=(2, 1), right=(1, 1), request_id='critique-bc')
        self.classroom.drop_next_success('/reveal')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.classroom.url, '/reveal', payload={'card_id': bc['card_id'], 'request_id': 'show-bc'})
        self.assertTrue(self.classroom.dropped.is_set())
        lost = self.get(self.classroom, '/items', item_id='reveal-1')
        self.classroom.reopen()
        reveal_bc = self.reveal(bc['card_id'], 'show-bc')
        self.assertEqual(reveal_bc, lost)
        self.reveal(ab['card_id'], 'show-bc', status=409, error='request_conflict')
        reveal_ab = self.reveal(ab['card_id'], 'show-ab')
        self.assertEqual([reveal_bc['sequence'], reveal_ab['sequence']], [1, 2])
        self.assertEqual(self.reveal(ab['card_id'], 'show-ab-alias'), reveal_ab)
        manifest = self.stop_issue()
        self.assertEqual(manifest['card_ids'], [ab['card_id'], bc['card_id']])
        folio = self.close_course(manifest)
        references = [
            {'card_id': bc['card_id'], 'reveal_id': reveal_bc['reveal_id'], 'critique_id': formal_bc['critique_id']},
            {'card_id': ab['card_id'], 'reveal_id': reveal_ab['reveal_id'], 'critique_id': formal_ab['critique_id']},
        ]
        self.assertEqual(folio['entries'], references)
        self.assertEqual(folio['manifest'], manifest)
        self.workbench.stop()
        self.classroom.reopen()
        stored = self.get(self.classroom, '/items', item_id=folio['folio_id'])
        self.assertEqual(stored, folio)
        self.assertEqual(self.close_course({**manifest, 'card_ids': manifest['card_ids'][::-1]}), folio)
        self.close_course({**manifest, 'card_ids': [ab['card_id']]}, status=409, error='request_conflict')
        reopened_reveals = [self.get(self.classroom, '/items', item_id=entry['reveal_id'])
                            for entry in stored['entries']]
        self.assertEqual(reopened_reveals, [reveal_bc, reveal_ab])
        shared_b = [reopened_reveals[0]['slots'][0], reopened_reveals[1]['slots'][1]]
        self.assertEqual([(slot['photo_id'], slot['revision_id'], slot['credit']) for slot in shared_b],
                         [('B', '1', '周禾'), ('B', '1', '周禾')])
        self.get(self.classroom, '/items', item_id='reveal-3', status=404, error='unknown_item')
        self.get(self.classroom, '/items', item_id='folio-unrecorded', status=404, error='unknown_item')
        expected_cards = [bc['card_id'], ab['card_id']]
        scenario('v7', {'signed': manifest['card_ids'], 'reveal_requests': expected_cards},
                 expected_cards, [entry['card_id'] for entry in folio['entries']],
                 {'entries': references, 'shared_revisions': ['1', '1']},
                 {'entries': stored['entries'], 'shared_revisions': [slot['revision_id'] for slot in shared_b]},
                 ['disclosure/reveal.py', 'disclosure/provenance.py', 'disclosure/coverage.py',
                  'disclosure/folio.py', 'disclosure/readback.py'],
                 'The itinerary asks to reveal B–C first and A–B second. Both cards were signed for B/1 before B/2 was registered.')

    def test_incomplete_folio(self):
        self.seed()
        ab = self.issue()
        bc = self.issue(left='B', right='C', request_id='issue-bc')
        self.withheld.hold('bc', self.classroom.url, '/cards/receive', bc)
        supplied = {'session_id': self.session, 'card_ids': [ab['card_id'], bc['card_id']]}
        self.close_course(supplied, status=409, error='session_open')
        self.get(self.workbench, '/sessions/manifest', session_id=self.session, status=409, error='session_open')
        self.receive(ab)
        self.finish(ab['card_id'])
        self.reveal(ab['card_id'], 'show-ab')
        manifest = self.stop_issue()
        self.assertEqual(manifest, supplied)
        self.workbench.reopen()
        self.assertEqual(self.get(self.workbench, '/sessions/manifest', session_id=self.session), manifest)
        self.post(self.workbench, '/cards/issue', self.pair(request_id='late'), status=409, error='session_stopped')
        self.get(self.classroom, '/cards/anonymous', card_id=bc['card_id'], status=404, error='unknown_card')
        missing = self.close_course(manifest, status=409, error='missing_reveals')
        self.assertEqual(missing['card_ids'], [bc['card_id']])
        truncated = {**manifest, 'card_ids': [ab['card_id']]}
        mismatch = self.close_course(truncated, status=409, error='manifest_mismatch')
        self.assertEqual(mismatch['missing'], [bc['card_id']])
        self.assertEqual(mismatch['extra'], [])
        self.get(self.classroom, '/items', item_id='folio-saturday-close', status=404, error='unknown_item')
        self.response(self.withheld.deliver('bc'))
        self.assertEqual(self.close_course(manifest, status=409, error='missing_reveals')['card_ids'], [bc['card_id']])
        self.finish(bc['card_id'], request_id='critique-bc')
        self.reveal(bc['card_id'], 'show-bc')
        folio = self.close_course(manifest)
        self.assertEqual([entry['card_id'] for entry in folio['entries']], [ab['card_id'], bc['card_id']])
