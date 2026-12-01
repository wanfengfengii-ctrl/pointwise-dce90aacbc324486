import argparse
from http.client import HTTPException
from urllib.error import URLError

from critique.decisions import finish_critique
from critique.drafts import initialize_draft_store, read_draft, save_draft
from critique.receipts import find_final_for_pair, initialize_critique_store
from curation.manifest import SessionManifest
from disclosure.blind import (blind_status, initialize_blind_store,
                              read_blind_prepare, register_blind_bind)
from disclosure.folio import close_session, find_folio_request, initialize_folio_store
from disclosure.readback import read_item
from disclosure.reveal import initialize_reveal_store, reveal_pair
from proof.intake import initialize_intake_store, read_anonymous_pair, read_received_pair, receive_pair
from runtime import BusinessError, JsonHandler, LoopbackServer, loopback_url, request_json


def fetch_final_manifest(workbench_url, session_id):
    try:
        status, body = request_json(workbench_url, '/sessions/manifest', query={'session_id': session_id})
    except (URLError, HTTPException, OSError, ValueError, RecursionError):
        raise BusinessError('curation_unavailable', 503) from None
    if status == 404 and body.get('error') == 'unknown_session':
        raise BusinessError('unknown_session', 404, session_id=session_id)
    if status == 409 and body.get('error') == 'session_open':
        raise BusinessError('session_open', 409, session_id=session_id)
    if status != 200:
        raise BusinessError('curation_unavailable', 503)
    try:
        manifest = SessionManifest.parse(body)
    except BusinessError:
        raise BusinessError('invalid_authority_manifest', 502) from None
    if manifest.session_id != session_id:
        raise BusinessError('invalid_authority_manifest', 502)
    return manifest


def formal_critique(conn, fields):
    pair = read_received_pair(conn, fields.get('card_id'))
    receipt = find_final_for_pair(conn, pair.card_id)
    if receipt is None:
        raise BusinessError('missing_critique', 404, card_ids=[pair.card_id])
    return receipt.as_dict()


class ClassroomHandler(JsonHandler):
    get_routes = {
        '/cards/anonymous': lambda conn, args: read_anonymous_pair(conn, args.get('card_id')),
        '/critiques/draft': lambda conn, args: read_draft(conn, args.get('card_id')).as_dict(),
        '/critiques/formal': formal_critique,
        '/items': lambda conn, args: read_item(conn, args.get('item_id')),
        '/blind/prepare': read_blind_prepare,
        '/blind/status': blind_status,
    }
    post_routes = {
        '/cards/receive': receive_pair,
        '/critiques/draft': save_draft,
        '/critiques/finish': finish_critique,
        '/reveal': reveal_pair,
        '/blind/bind': register_blind_bind,
    }

    def routes(self, method):
        if method == 'POST':
            return {**self.post_routes, '/close': self.close_course}
        return super().routes(method)

    def close_course(self, conn, fields):
        original = find_folio_request(conn, fields)
        if original is not None:
            return original.as_dict()
        manifest = fetch_final_manifest(self.server.settings['workbench_url'], fields['session_id'])
        return close_session(conn, fields, manifest)


def serve_classroom(db_path, port=8042, *, workbench_url, handler=ClassroomHandler):
    stores = (initialize_intake_store, initialize_draft_store, initialize_critique_store,
              initialize_reveal_store, initialize_folio_store, initialize_blind_store)
    return LoopbackServer(port, handler, db_path, 0x50484352, stores,
                          workbench_url=loopback_url(workbench_url))


def main():
    parser = argparse.ArgumentParser(description='Run the photography critique classroom')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8042)
    parser.add_argument('--workbench', default='http://127.0.0.1:8041')
    args = parser.parse_args()
    with serve_classroom(args.db, args.port, workbench_url=args.workbench) as server:
        print(f'Classroom listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
