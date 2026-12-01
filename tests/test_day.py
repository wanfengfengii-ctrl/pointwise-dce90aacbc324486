import unittest
from http.client import RemoteDisconnected

from runtime import request_json
from tests.support import CourseCase, photograph, scenario


class DayTests(CourseCase):
    def test_saturday_http_day(self):
        self.assertEqual([photo['photo_id'] for photo in self.seed()['inserted']], ['A', 'B', 'C'])
        selections = [self.pair(), self.pair(left='B', right='C', request_id='issue-bc')]
        cards = []
        for selection in selections:
            preview = self.post(self.workbench, '/cards/preview', selection)
            issued = self.post(self.workbench, '/cards/issue', selection)
            self.assertEqual(preview['slots'], issued['proof']['slots'])
            cards.append(issued['card_id'])
        ab, bc = cards
        revised = photograph('B', '2', '周禾补交版', [[140, 210], [64, 30]])
        self.assertEqual(self.post(self.workbench, '/photos/register', revised), revised)
        for card, expected_left, expected_right in ((ab, 18, 33), (bc, 33, 5)):
            original = self.get(self.workbench, '/cards/envelope', card_id=card)
            anonymous = self.receive(original)
            self.assertEqual([slot['display']['pixels'][0][0] for slot in anonymous['slots']],
                             [expected_left, expected_right])
        partial = self.feedback(ab, right=(2, None))
        self.post(self.classroom, '/critiques/draft', partial)
        self.post(self.classroom, '/critiques/finish', partial, status=422, error='incomplete_scores')
        self.reveal(ab, 'show-ab', status=409, error='missing_critique')
        tie = self.finish(ab)
        second_feedback = self.feedback(bc, left=(1, 1), right=(3, 4), request_id='critique-bc')
        self.classroom.drop_next_success('/critiques/finish')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.classroom.url, '/critiques/finish', payload=second_feedback)
        self.assertTrue(self.classroom.dropped.is_set())
        first_bc = self.get(self.classroom, '/critiques/formal', card_id=bc)
        self.assertEqual((first_bc['difference'], first_bc['direction']), (-5, 'right'))
        reveal_bc = self.reveal(bc, 'show-bc')
        reveal_ab = self.reveal(ab, 'show-ab')
        self.assertEqual([slot['total'] for slot in tie['slots']], [4, 4])
        self.assertEqual((tie['difference'], tie['direction']), (0, 'tie'))
        self.assertEqual(reveal_ab['critique'], tie)
        self.assertEqual(reveal_bc['critique'], first_bc)
        manifest = self.stop_issue()
        self.assertEqual(manifest['card_ids'], [ab, bc])
        folio = self.close_course(manifest)
        self.workbench.reopen()
        self.classroom.reopen()
        reopened = self.get(self.classroom, '/items', item_id=folio['folio_id'])
        self.assertEqual(reopened, folio)
        self.assertEqual(self.post(self.classroom, '/critiques/finish', second_feedback), first_bc)
        evidence = [self.get(self.classroom, '/items', item_id=entry['reveal_id']) for entry in reopened['entries']]
        self.assertEqual(evidence, [reveal_bc, reveal_ab])
        self.assertEqual([entry['critique_id'] for entry in reopened['entries']], [first_bc['critique_id'], tie['critique_id']])
        actual = {'cards': [item['card_id'] for item in evidence],
                  'differences': [item['critique']['difference'] for item in evidence],
                  'shared_revisions': [evidence[0]['slots'][0]['revision_id'], evidence[1]['slots'][1]['revision_id']],
                  'shared_credits': [evidence[0]['slots'][0]['credit'], evidence[1]['slots'][1]['credit']]}
        expected = {'cards': [bc, ab], 'differences': [-5, 0], 'shared_revisions': ['1', '1'],
                    'shared_credits': ['周禾', '周禾']}
        self.assertEqual(actual, expected)
        scenario('v7', {'issued': [ab, bc], 'reveal_order': [bc, ab], 'B_revision_after_issue': '2',
                        'scores_ab': [[4, 0], [2, 2]], 'scores_bc': [[1, 1], [3, 4]]},
                 expected, actual, {'folio_id': folio['folio_id'], 'critique_differences': [-5, 0]},
                 {'folio_id': reopened['folio_id'], 'critique_differences': actual['differences']},
                 ['curation/issuance.py', 'proof/intake.py', 'critique/rubric.py', 'disclosure/reveal.py',
                  'disclosure/folio.py', 'disclosure/readback.py'],
                 'Hand addition gives B–C 2 versus 7 and A–B 4 versus 4. The itinerary reveals the second signed card first and both cards selected B/1.')
        print('Saturday folio: ' + reopened['folio_id'] + ' | ' + ' → '.join(actual['cards']))
        print('A–B 4:4, B–C 2:7. Both cards retain B/1 by 周禾.')


if __name__ == '__main__':
    unittest.main()
