from proof.labels import SLOT_ORDER, slot_for_label
from runtime import BusinessError, object_value, text


CRITERIA = ('composition', 'light')


def validate_score(value, slot, criterion):
    if value is not None and (type(value) is not int or not 0 <= value <= 4):
        raise BusinessError('invalid_score', 422, slot=slot, criterion=criterion)
    return value


def parse_feedback(fields, labels):
    raw_scores = object_value(fields.get('scores'), 'scores')
    opinion = text(fields.get('opinion', ''), 'opinion', blank=True, maximum=2000)
    scores = {slot: dict.fromkeys(CRITERIA) for slot in SLOT_ORDER}
    for label, per_label in raw_scores.items():
        slot = slot_for_label(labels, label)
        per_label = object_value(per_label, label)
        for criterion, value in per_label.items():
            if criterion not in CRITERIA:
                raise BusinessError('unknown_criterion', 422, criterion=criterion)
            scores[slot][criterion] = validate_score(value, slot, criterion)
    return scores, opinion


def require_complete_scores(scores):
    missing = [[slot, criterion] for slot in SLOT_ORDER for criterion in CRITERIA
               if scores[slot][criterion] is None]
    if missing:
        raise BusinessError('incomplete_scores', 422, missing=missing)


def score_comparison(scores, labels):
    require_complete_scores(scores)
    slots = [{'slot': slot, 'label': labels[slot], 'scores': scores[slot],
              'total': sum(scores[slot].values())} for slot in SLOT_ORDER]
    difference = slots[0]['total'] - slots[1]['total']
    direction = 'left' if difference > 0 else 'right' if difference < 0 else 'tie'
    return {'slots': slots, 'difference': difference, 'direction': direction}
