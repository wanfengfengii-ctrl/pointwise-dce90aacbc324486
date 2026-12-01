from runtime import BusinessError


def reconcile_session_manifest(supplied, authority):
    expected = set(authority.card_ids)
    received = set(supplied.card_ids)
    if supplied.session_id != authority.session_id or received != expected:
        raise BusinessError('manifest_mismatch', 409, session_id=authority.session_id,
                            missing=[card for card in authority.card_ids if card not in received],
                            extra=[card for card in supplied.card_ids if card not in expected])
    return authority


def missing_reveals(manifest, reveals):
    covered = {item.card_id for item in reveals}
    return [card for card in manifest.card_ids if card not in covered]


def order_covered_reveals(manifest, reveals):
    expected = set(manifest.card_ids)
    return sorted((item for item in reveals if item.card_id in expected), key=lambda item: item.sequence)
