from curation.pairs import PairSelection, select_pair
from curation.register import IssuedCard, allocate_issue_number, find_issue_request, store_issued_card
from proof.envelope import build_issue_envelope
from runtime import BusinessError, text, transaction


def issue_pair(conn, fields):
    request_id = text(fields.get('request_id'), 'request_id')
    selection = PairSelection.parse(fields)
    selection_fields = selection.as_dict()
    with transaction(conn):
        existing = find_issue_request(conn, request_id)
        if existing is not None:
            if existing.selection != selection_fields:
                raise BusinessError('request_conflict', 409, request_id=request_id)
            return existing.envelope.as_dict()
        left, right = select_pair(conn, selection)
        number = allocate_issue_number(conn)
        envelope = build_issue_envelope(f'card-{number}', selection.session_id, selection.topic, left, right)
        store_issued_card(conn, IssuedCard(number, request_id, selection_fields, envelope))
        return envelope.as_dict()
