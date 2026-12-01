import hashlib
from dataclasses import dataclass

from photos.identity import parse_photo_key, same_photo, validate_credit
from proof.labels import SLOT_ORDER
from proof.layout import freeze_proof, serialize_anonymous_proof
from runtime import BusinessError, encode, object_value, text


@dataclass(frozen=True)
class IssueEnvelope:
    card_id: str
    session_id: str
    topic: str
    proof: dict
    sealed_sources: tuple[dict, dict]
    proof_hash: str

    def as_dict(self):
        return {'card_id': self.card_id, 'session_id': self.session_id, 'topic': self.topic,
                'proof': self.proof, 'sealed_sources': list(self.sealed_sources),
                'proof_hash': self.proof_hash}


def proof_fingerprint(proof):
    return hashlib.sha256(encode(proof).encode('ascii')).hexdigest()


def build_issue_envelope(card_id, session_id, topic, left, right):
    sources = tuple({'slot': slot, **revision.key.as_dict(), 'credit': revision.credit,
                     'artwork': revision.artwork}
                    for slot, revision in zip(SLOT_ORDER, (left, right)))
    proof = serialize_anonymous_proof(freeze_proof(card_id, left.artwork, right.artwork))
    return IssueEnvelope(card_id, session_id, topic, proof, sources, proof_fingerprint(proof))


def validate_issue_envelope(value):
    fields = object_value(value, 'envelope')
    if set(fields) != {'card_id', 'session_id', 'topic', 'proof', 'sealed_sources', 'proof_hash'}:
        raise BusinessError('invalid_envelope', 422)
    card_id = text(fields['card_id'], 'card_id')
    session_id = text(fields['session_id'], 'session_id')
    topic = text(fields['topic'], 'topic', maximum=300)
    sources = fields['sealed_sources']
    if not isinstance(sources, list) or len(sources) != len(SLOT_ORDER):
        raise BusinessError('invalid_envelope', 422)
    keys = []
    for expected_slot, raw_source in zip(SLOT_ORDER, sources):
        source = object_value(raw_source, 'sealed_source')
        if set(source) != {'slot', 'photo_id', 'revision_id', 'credit', 'artwork'} or source['slot'] != expected_slot:
            raise BusinessError('invalid_envelope', 422)
        keys.append(parse_photo_key(source))
        validate_credit(source['credit'])
    if same_photo(*keys):
        raise BusinessError('same_photo', 422)
    proof = serialize_anonymous_proof(freeze_proof(card_id, sources[0]['artwork'], sources[1]['artwork']))
    if encode(fields['proof']) != encode(proof) or fields['proof_hash'] != proof_fingerprint(proof):
        raise BusinessError('proof_mismatch', 422, card_id=card_id)
    return IssueEnvelope(card_id, session_id, topic, proof, tuple(sources), fields['proof_hash'])
