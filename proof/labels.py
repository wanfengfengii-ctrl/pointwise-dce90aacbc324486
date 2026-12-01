from runtime import BusinessError


SLOT_ORDER = ('left', 'right')


def assign_slot_labels():
    return {'left': '甲', 'right': '乙'}


def slot_for_label(labels_by_slot, label):
    for slot in SLOT_ORDER:
        if labels_by_slot[slot] == label:
            return slot
    raise BusinessError('unknown_slot_label', 422, label=label)
