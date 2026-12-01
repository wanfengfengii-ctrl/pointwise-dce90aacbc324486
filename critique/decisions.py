from critique.receipts import CritiqueReceipt, find_critique_request, find_final_for_pair, save_critique_receipt
from critique.rubric import parse_feedback, score_comparison
from disclosure.blind import validate_finish_blind
from proof.intake import read_received_pair
from runtime import BusinessError, text, transaction


def finish_critique(conn, fields):
    request_id = text(fields.get('request_id'), 'request_id')
    card_id = text(fields.get('card_id'), 'card_id')
    with transaction(conn):
        previous = find_critique_request(conn, request_id)
        if previous is not None and previous[1].card_id != card_id:
            raise BusinessError('request_conflict', 409, request_id=request_id)
        pair = read_received_pair(conn, card_id)
        try:
            scores, opinion = parse_feedback(fields, pair.labels)
        except BusinessError:
            if previous is not None:
                raise BusinessError('request_conflict', 409, request_id=request_id) from None
            raise
        inputs = {'card_id': pair.card_id, 'scores': scores, 'opinion': opinion}
        if previous is not None:
            old_inputs, original = previous
            if old_inputs != inputs:
                raise BusinessError('request_conflict', 409, request_id=request_id)
            return original.as_dict()
        blind = validate_finish_blind(conn, pair.card_id, fields)
        if find_final_for_pair(conn, pair.card_id) is not None:
            raise BusinessError('already_final', 409, card_id=pair.card_id)
        result = score_comparison(scores, pair.labels)
        body = {'critique_id': f'critique-{pair.card_id}',
                'card_id': pair.card_id, 'opinion': opinion, **result}
        if blind is not None:
            body['blind_id'] = blind['blind_id']
            body['learner_id'] = blind['learner_id']
        receipt = CritiqueReceipt(body)
        save_critique_receipt(conn, request_id, inputs, receipt)
        return receipt.as_dict()
