import hashlib
import json
from copy import deepcopy
from http.client import RemoteDisconnected

from runtime import request_json
from tests.support import CourseCase, scenario


def totals(receipt):
    return {'totals': [slot['total'] for slot in receipt['slots']],
            'difference': receipt['difference'], 'direction': receipt['direction']}


class ReviewTests(CourseCase):
    def test_exact_tie(self):
        self.seed()
        issue = self.issue()
        card = issue['card_id']
        self.receive(issue)
        anonymous = self.get(self.classroom, '/cards/anonymous', card_id=card)
        self.assertEqual(anonymous, {
            'card_id': card, 'slots': [
                {'slot': 'left', 'label': '甲', 'display': {'width': 2, 'height': 2, 'pixels': [[18, 42], [105, 210]]}},
                {'slot': 'right', 'label': '乙', 'display': {'width': 2, 'height': 2, 'pixels': [[33, 144], [63, 230]]}},
            ]})
        saved_proof = json.dumps(anonymous, ensure_ascii=False)
        for private_value in ('林岚', '周禾', 'private-A-v1', 'private-B-v1', 'photo_id', 'revision_id'):
            self.assertNotIn(private_value, saved_proof)
        inputs = self.feedback(card)
        review = self.post(self.classroom, '/critiques/finish', inputs)
        expected = {'totals': [4, 4], 'difference': 0, 'direction': 'tie'}
        self.assertEqual(totals(review), expected)
        revealed = self.reveal(card, 'tie-reveal')
        self.assertEqual(revealed['critique'], review)
        self.assertEqual([slot['photo_id'] for slot in revealed['slots']], ['A', 'B'])
        scenario('v3', inputs['scores'], expected, totals(review),
                 {**expected, 'photos': ['A', 'B']},
                 {**totals(revealed['critique']), 'photos': [slot['photo_id'] for slot in revealed['slots']]},
                 ['proof/redaction.py', 'critique/rubric.py', 'critique/decisions.py', 'disclosure/provenance.py'],
                 'Hand addition gives 4 + 0 = 4 and 2 + 2 = 4. The signed difference is zero. The issued left and right sources are A and B.')

    def test_draft_and_scores(self):
        self.seed()
        issue = self.issue()
        card = issue['card_id']
        self.receive(issue)
        incomplete = self.feedback(card, left=(0, None), right=(4, 4))
        del incomplete['scores']['乙']['light']
        draft = self.post(self.classroom, '/critiques/draft', incomplete)
        self.assertEqual(draft['scores'], {'left': {'composition': 0, 'light': None},
                                          'right': {'composition': 4, 'light': None}})
        self.assertEqual(self.get(self.classroom, '/critiques/draft', card_id=card), draft)
        update = self.feedback(card, left=(1, 0), right=(4, None), opinion='Recheck the shadows')
        saved_update = self.post(self.classroom, '/critiques/draft', update)
        self.assertEqual(saved_update['scores']['left'], {'composition': 1, 'light': 0})
        self.assertEqual(saved_update['opinion'], 'Recheck the shadows')
        for invalid in (True, -1, 5, 4.0, '4'):
            with self.subTest(value=repr(invalid)):
                body = self.feedback(card, left=(invalid, 0))
                for path in ('/critiques/draft', '/critiques/finish'):
                    self.post(self.classroom, path, body, status=422, error='invalid_score')
        self.assertEqual(self.get(self.classroom, '/critiques/draft', card_id=card), saved_update)
        bad_label = {**update, 'scores': {'丙': {'light': 0}}}
        self.post(self.classroom, '/critiques/draft', bad_label, status=422, error='unknown_slot_label')
        bad_criterion = {**update, 'scores': {'甲': {'sharpness': 0}}}
        self.post(self.classroom, '/critiques/finish', bad_criterion, status=422, error='unknown_criterion')
        missing = self.post(self.classroom, '/critiques/finish', incomplete, status=422, error='incomplete_scores')
        self.assertEqual(missing['missing'], [['left', 'light'], ['right', 'light']])
        review = self.finish(card, left=(0, 0), right=(4, 4))
        self.assertEqual(totals(review), {'totals': [0, 8], 'difference': -8, 'direction': 'right'})
        self.post(self.classroom, '/critiques/draft', update, status=409, error='already_final')
        self.assertEqual(self.get(self.classroom, '/critiques/formal', card_id=card), review)

    def test_direction(self):
        self.seed()
        ab = self.issue()
        bc = self.issue(left='B', right='C', request_id='issue-bc')
        for card in (ab, bc):
            self.receive(card)
        right = self.finish(ab['card_id'], left=(4, 0), right=(2, 3))
        left = self.finish(bc['card_id'], left=(2, 3), right=(4, 0), request_id='critique-bc')
        self.assertEqual(totals(right), {'totals': [4, 5], 'difference': -1, 'direction': 'right'})
        self.assertEqual(totals(left), {'totals': [5, 4], 'difference': 1, 'direction': 'left'})
        self.assertEqual(self.reveal(bc['card_id'], 'show-bc')['slots'][0]['photo_id'], 'B')

    def test_intake_conflict(self):
        self.seed()
        issue = self.issue()
        card = issue['card_id']
        invalid = deepcopy(issue)
        invalid['proof']['slots'].reverse()
        self.post(self.classroom, '/cards/receive', invalid, status=422, error='proof_mismatch')
        self.get(self.classroom, '/cards/anonymous', card_id=card, status=404, error='unknown_card')
        original = self.receive(issue)
        reordered = dict(reversed(list(issue.items())))
        self.assertEqual(self.receive(reordered), original)
        alternative = self.issue(left='B', right='A', request_id='reverse-issue')
        alternative['card_id'] = card
        alternative['proof']['card_id'] = card
        canonical = json.dumps(alternative['proof'], sort_keys=True, separators=(',', ':'), ensure_ascii=True)
        alternative['proof_hash'] = hashlib.sha256(canonical.encode('ascii')).hexdigest()
        self.post(self.classroom, '/cards/receive', alternative, status=409, error='receipt_conflict')
        self.classroom.reopen()
        self.assertEqual(self.get(self.classroom, '/cards/anonymous', card_id=card), original)
        formal = self.finish(card, left=(4, 3), right=(1, 0))
        self.assertEqual(totals(formal), {'totals': [7, 1], 'difference': 6, 'direction': 'left'})
        self.assertEqual(self.reveal(card, 'show-original')['slots'][0]['photo_id'], 'A')

    def test_readback_after_retry(self):
        self.seed()
        envelope = self.issue()
        card = envelope['card_id']
        self.receive(envelope)
        body = self.feedback(card)
        self.classroom.drop_next_success('/critiques/finish')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.classroom.url, '/critiques/finish', payload=body)
        self.assertTrue(self.classroom.dropped.is_set())
        original = self.get(self.classroom, '/critiques/formal', card_id=card)
        self.classroom.reopen()
        self.assertEqual(self.post(self.classroom, '/critiques/finish', body), original)
        self.assertEqual(totals(original), {'totals': [4, 4], 'difference': 0, 'direction': 'tie'})
        for changed in (self.feedback(card, left=(3, 0)), self.feedback(card, opinion='Changed opinion')):
            self.post(self.classroom, '/critiques/finish', changed, status=409, error='request_conflict')
        self.post(self.classroom, '/critiques/finish', {**body, 'request_id': 'another-request'},
                  status=409, error='already_final')
        self.assertEqual(self.get(self.classroom, '/critiques/formal', card_id=card), original)
