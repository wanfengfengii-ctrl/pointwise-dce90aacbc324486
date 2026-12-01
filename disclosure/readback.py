from disclosure.folio import read_folio
from disclosure.reveal import read_reveal
from runtime import BusinessError, text


def read_item(conn, item_id):
    item_id = text(item_id, 'item_id', maximum=126)
    if item_id.startswith('reveal-'):
        item = read_reveal(conn, item_id)
    elif item_id.startswith('folio-'):
        item = read_folio(conn, item_id)
    else:
        item = None
    if item is None:
        raise BusinessError('unknown_item', 404, item_id=item_id)
    return item.as_dict()
