from dataclasses import asdict, dataclass

from proof.labels import SLOT_ORDER
from runtime import BusinessError


@dataclass(frozen=True)
class RevealedSlot:
    slot: str
    label: str
    photo_id: str
    revision_id: str
    credit: str
    display: dict
    scores: dict
    total: int

    def as_dict(self):
        return asdict(self)


def resolve_reveal_slots(pair, receipt):
    evidence = receipt.as_dict()['slots']
    proof_slots = pair.envelope.proof['slots']
    sources = pair.envelope.sealed_sources
    if (receipt.card_id != pair.card_id
            or tuple(item['slot'] for item in evidence) != SLOT_ORDER
            or tuple(item['slot'] for item in proof_slots) != SLOT_ORDER
            or tuple(item['slot'] for item in sources) != SLOT_ORDER):
        raise BusinessError('reveal_evidence_mismatch', 409, card_id=pair.card_id)
    result = []
    for proof, source, score in zip(proof_slots, sources, evidence):
        if proof['label'] != score['label']:
            raise BusinessError('reveal_evidence_mismatch', 409, card_id=pair.card_id)
        result.append(RevealedSlot(proof['slot'], proof['label'], source['photo_id'], source['revision_id'],
                                   source['credit'], proof['display'], score['scores'], score['total']))
    return tuple(result)
