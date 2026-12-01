import argparse

from curation.blind import (initialize_blind_store, prepare_blind, read_claim,
                            read_prepare, claim_signed, return_blind)
from curation.issuance import issue_pair
from curation.manifest import initialize_manifest_store, read_session_manifest
from curation.pairs import preview_pair
from curation.register import initialize_card_store, list_issued_cards, read_issued_card
from curation.sessions import initialize_session_store, open_session, read_session, stop_compilation
from photos.identity import parse_photo_key
from photos.intake import initialize_sample_photos, register_photo
from photos.lookup import read_revision
from photos.revisions import initialize_revision_store
from runtime import JsonHandler, LoopbackServer, loopback_url


def session_cards(conn, fields):
    session = read_session(conn, fields.get('session_id'))
    return {'session_id': session.session_id, 'card_ids': list_issued_cards(conn, session.session_id)}


class WorkbenchHandler(JsonHandler):
    get_routes = {
        '/photos/revision': lambda conn, args: read_revision(conn, parse_photo_key(args)).as_dict(),
        '/sessions': lambda conn, args: read_session(conn, args.get('session_id')).as_dict(),
        '/sessions/cards': session_cards,
        '/sessions/manifest': lambda conn, args: read_session_manifest(conn, args.get('session_id')).as_dict(),
        '/cards/envelope': lambda conn, args: read_issued_card(conn, args.get('card_id')).envelope.as_dict(),
        '/signed/claim': read_claim,
        '/blind/prepare': read_prepare,
    }
    post_routes = {
        '/photos/register': register_photo,
        '/photos/sample': initialize_sample_photos,
        '/sessions/open': open_session,
        '/sessions/stop': stop_compilation,
        '/cards/preview': preview_pair,
        '/cards/issue': issue_pair,
        '/signed/claim': claim_signed,
        '/blind/prepare': prepare_blind,
        '/blind/return': return_blind,
    }

    def routes(self, method):
        routes = super().routes(method)
        if method == 'POST':
            return {**routes,
                    '/blind/prepare': self.blind_prepare,
                    '/blind/return': self.blind_return}
        return routes

    def blind_prepare(self, conn, fields):
        return prepare_blind(conn, fields, self.server.settings.get('classroom_url'))

    def blind_return(self, conn, fields):
        return return_blind(conn, fields, self.server.settings.get('classroom_url'))


def serve_workbench(db_path, port=8041, *, handler=WorkbenchHandler, classroom_url=None):
    stores = (initialize_revision_store, initialize_session_store,
              initialize_card_store, initialize_manifest_store, initialize_blind_store)
    settings = {}
    if classroom_url:
        settings['classroom_url'] = loopback_url(classroom_url)
    return LoopbackServer(port, handler, db_path, 0x50485742, stores, **settings)


def main():
    parser = argparse.ArgumentParser(description='Run the photography curation workbench')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8041)
    parser.add_argument('--classroom', default='http://127.0.0.1:8042',
                        help='同课讲评台地址，用于盲评备妥核对与绑定')
    args = parser.parse_args()
    with serve_workbench(args.db, args.port, classroom_url=args.classroom) as server:
        print(f'Workbench listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
