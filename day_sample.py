import argparse
import json
from pathlib import Path
from urllib.error import URLError

from runtime import request_json


def sample_photos():
    with Path(__file__).with_name('day-photographs.json').open(encoding='utf-8') as stream:
        return json.load(stream)


def initialize(workbench_url):
    return request_json(workbench_url, '/photos/sample', payload=sample_photos())


def main():
    parser = argparse.ArgumentParser(description='Load the photography class sample revisions')
    parser.add_argument('--workbench', default='http://127.0.0.1:8041')
    args = parser.parse_args()
    try:
        status, body = initialize(args.workbench)
    except (URLError, OSError, ValueError) as exc:
        parser.exit(1, f'Initialization failed: {exc}\n')
    print(json.dumps(body, ensure_ascii=False, sort_keys=True))
    if status != 200:
        parser.exit(1, f'Workbench returned HTTP {status}\n')


if __name__ == '__main__':
    main()
