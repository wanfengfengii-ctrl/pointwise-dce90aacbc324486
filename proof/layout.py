from dataclasses import dataclass

from proof.labels import SLOT_ORDER, assign_slot_labels
from proof.redaction import project_display


@dataclass(frozen=True)
class ProofSlot:
    slot: str
    label: str
    display: dict


@dataclass(frozen=True)
class AnonymousProof:
    card_id: str | None
    slots: tuple[ProofSlot, ProofSlot]


def build_slots(left, right):
    labels = assign_slot_labels()
    return tuple(ProofSlot(slot, labels[slot], project_display(artwork))
                 for slot, artwork in zip(SLOT_ORDER, (left, right)))


def freeze_proof(card_id, left, right):
    return AnonymousProof(card_id, build_slots(left, right))


def serialize_anonymous_proof(proof):
    body = {'slots': [{'slot': slot.slot, 'label': slot.label,
                       'display': project_display(slot.display)} for slot in proof.slots]}
    if proof.card_id is not None:
        body['card_id'] = proof.card_id
    return body
