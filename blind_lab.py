import argparse
import json
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection, HTTPException, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.parse import urlsplit

from day_sample import sample_photos
from runtime import request_json
from tests.support import photograph


SESSION = "saturday"
TOPIC = "光与构图"
FINISH = "/critiques/finish"
PREPARE = "/blind/prepare"
CLAIM = "/signed/claim"
RETURN = "/blind/return"


def check(condition, evidence):
    if not condition:
        raise AssertionError(evidence)


def url(port):
    return f"http://127.0.0.1:{port}"


@contextmanager
def relay():
    link = SimpleNamespace(target=None, drop=None, lost=[])

    class Forward(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def transfer(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else None
            upstream = HTTPConnection("127.0.0.1", link.target, timeout=4)
            try:
                headers = {"Content-Type": self.headers["Content-Type"]} if body is not None else {}
                upstream.request(self.command, self.path, body, headers)
                response = upstream.getresponse()
                status, data = response.status, response.read()
            except (OSError, HTTPException):
                self.close_connection = True
                return
            finally:
                upstream.close()
            if link.drop == "all" or (link.drop == "success" and status == 200):
                link.lost.append((status, json.loads(data)))
                self.close_connection = True
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = transfer
        do_POST = transfer

    with ThreadingHTTPServer(("127.0.0.1", 0), Forward) as server:
        link.url = url(server.server_port)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield link
        finally:
            server.shutdown()
            thread.join()


def start(stack, module, database, *settings):
    command = [sys.executable, "-B", "-m", module, "--db", str(database), "--port", "0", *settings]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)

    def stop():
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        process.stdout.close()

    stack.callback(stop)
    startup = Queue()
    Thread(target=lambda: startup.put(process.stdout.readline()), daemon=True).start()
    line = startup.get(timeout=10).strip()
    check(line and "listening on " in line, (command, line, process.poll()))
    port = urlsplit(line.rsplit(" ", 1)[-1]).port
    check(bool(port), line)
    return port, stop


def call(base, path, payload=None, *, status=200, **query):
    code, body = request_json(base, path, payload=payload, query=query, timeout=8)
    check(code == status, (path, status, code, body))
    return body


def issue(workbench, classroom, left="A", right="B"):
    envelope = call(workbench, "/cards/issue", {
        "session_id": SESSION, "topic": TOPIC, "request_id": f"issue-{left}{right}",
        "left": {"photo_id": left, "revision_id": "1"},
        "right": {"photo_id": right, "revision_id": "1"},
    })
    call(classroom, "/cards/receive", envelope)
    return envelope["card_id"]


def seed(workbench, classroom):
    call(workbench, "/photos/sample", sample_photos())
    call(workbench, "/sessions/open", {"session_id": SESSION, "topic": TOPIC})
    card = issue(workbench, classroom)
    call(workbench, "/photos/register", photograph("B", "2", "周禾补交", [[9, 10], [11, 12]]))
    return card


def scores(card, request_id="submit-ab"):
    return {"request_id": request_id, "card_id": card,
            "scores": {"甲": {"composition": 4, "light": 0}, "乙": {"composition": 2, "light": 2}}}


def close_and_read(workbench, classroom, card, receipt, *other_cards):
    for card_id in (card, *other_cards):
        call(classroom, "/reveal", {"card_id": card_id, "request_id": f"show-{card_id}"})
    manifest = call(workbench, "/sessions/stop", {"session_id": SESSION})
    folio = call(classroom, "/close", {**manifest, "request_id": "blind-lab-folio"})
    frozen = call(classroom, "/items", item_id=folio["folio_id"])
    check(frozen == folio, frozen)
    entry = next(item for item in frozen["entries"] if item["card_id"] == card)
    event = call(classroom, "/items", item_id=entry["reveal_id"])
    check(entry["critique_id"] == receipt["critique_id"] and event["critique"] == receipt, event)
    check([slot["revision_id"] for slot in event["slots"]] == ["1", "1"], event)
    print("讲评册", folio["folio_id"], "仍引用", receipt["critique_id"], "和 A/1、B/1")


def baseline(workbench, classroom):
    card = seed(workbench, classroom)
    named = call(workbench, "/photos/revision", photo_id="B", revision_id="2")
    check(named["credit"] == "周禾补交", named)
    final = call(classroom, FINISH, scores(card))
    check(final["difference"] == 0, final)
    check(call(classroom, "/critiques/formal", card_id=card) == final, final)
    print("V1 署名", named["credit"], "（B/2），旧定稿入口仍可交卷，分差", final["difference"])
    close_and_read(workbench, classroom, card, final)


def claim(learner, photo, rev, key):
    return {"session_id": SESSION, "learner_id": learner, "photo_id": photo,
            "revision_id": rev, "request_id": key}


def prepare(learner, card, key):
    return {"learner_id": learner, "card_id": card, "request_id": key}


def lose_success(link, path, payload):
    deadline = monotonic() + 12
    link.lost.clear()
    link.drop = "success"
    try:
        while monotonic() < deadline:
            try:
                call(link.url, path, payload, status=202)
            except RemoteDisconnected:
                check(bool(link.lost), (path, "连接断开，但夹具未扣到成功应答"))
                return link.lost[-1][1]
            sleep(0.04)
    finally:
        link.drop = None
    raise AssertionError((path, "办理未进入成功状态"))


def protected(stack, root, to_workbench, to_classroom, client, stop_workbench, stop_classroom):
    workbench, classroom = url(to_workbench.target), url(to_classroom.target)
    card = seed(workbench, classroom)
    named = call(workbench, CLAIM, claim("jia", "B", "2", "jia-b2"))
    check(named["credit"] == "周禾补交" and named["revision_id"] == "2", named)
    call(workbench, PREPARE, prepare("jia", card, "blind-jia"), status=409)
    call(classroom, "/critiques/formal", status=404, card_id=card)

    enroll = prepare("yi", card, "blind-yi")
    to_workbench.drop = to_classroom.drop = "all"
    try:
        code, body = request_json(workbench, PREPARE, payload=enroll, timeout=8)
        check(code in (200, 202), (code, body))
    finally:
        to_workbench.drop = to_classroom.drop = None
    print("备妥请求期扣留的对台响应数", len(to_workbench.lost) + len(to_classroom.lost))
    client.target = to_workbench.target
    ready = lose_success(client, PREPARE, enroll)
    blind_id = ready["blind_id"]
    stop_workbench()
    received = call(classroom, PREPARE, request_id=enroll["request_id"])
    check(received["blind_id"] == blind_id, received)
    ordinary = scores(card)
    call(classroom, FINISH, ordinary, status=409)
    submit = {**ordinary, "blind_id": blind_id, "learner_id": "yi"}
    call(classroom, FINISH, {**submit, "learner_id": "jia"}, status=409)
    client.target = to_classroom.target
    receipt = lose_success(client, FINISH, submit)
    check(receipt["card_id"] == card and receipt["blind_id"] == blind_id and
          receipt["learner_id"] == "yi" and receipt["difference"] == 0, receipt)
    stop_classroom()
    to_classroom.target, _ = start(stack, "disclosure.classroom", root / "classroom.sqlite",
                                   "--workbench", to_workbench.url)
    classroom = url(to_classroom.target)
    check(call(classroom, FINISH, submit) == receipt, receipt)
    call(classroom, FINISH, {**submit, "opinion": "changed"}, status=409)
    call(classroom, FINISH, {**submit, "request_id": "second-submit"}, status=409)

    to_workbench.target, _ = start(stack, "curation.workbench", root / "workbench.sqlite",
                                   "--classroom", to_classroom.url)
    workbench = url(to_workbench.target)
    check(call(workbench, PREPARE, enroll) == ready, ready)
    waiting = claim("yi", "B", "2", "yi-b2")
    for body in (waiting, claim("yi", "A", "1", "yi-a1")):
        withheld = call(workbench, CLAIM, body, status=202)
        check("credit" not in withheld and "artwork" not in withheld, withheld)
    pending = call(workbench, CLAIM, status=202, request_id=waiting["request_id"])
    check("credit" not in pending and "artwork" not in pending, pending)
    check(call(workbench, CLAIM, claim("yi", "C", "1", "yi-c1"))["photo_id"] == "C", "C/1")
    check(call(workbench, CLAIM, claim("jia", "B", "2", "jia-b2-again"))["credit"] == named["credit"], named)
    call(workbench, RETURN, {"receipt": {**receipt, "learner_id": "jia"}}, status=409)
    call(workbench, CLAIM, waiting, status=202)
    returned = call(workbench, RETURN, {"receipt": receipt})
    check(returned["blind_id"] == blind_id and returned["critique_id"] == receipt["critique_id"], returned)
    check(call(workbench, RETURN, {"receipt": receipt}) == returned, returned)
    released = call(workbench, CLAIM, waiting)
    check(released["credit"] == named["credit"] and released["revision_id"] == "2", released)
    check(call(workbench, CLAIM, request_id=waiting["request_id"]) == released, released)
    call(workbench, CLAIM, {**waiting, "revision_id": "1"}, status=409)
    call(workbench, CLAIM, claim("yi", "B", "missing", "missing"), status=404)
    call(workbench, PREPARE, prepare("", card, "empty-learner"), status=400)

    ordinary_card = issue(workbench, classroom, "B", "C")
    call(classroom, FINISH, scores(ordinary_card, "ordinary-bc"))
    call(workbench, PREPARE, prepare("bing", ordinary_card, "blind-bing"), status=409)
    call(workbench, CLAIM, claim("bing", "B", "2", "bing-b2"))
    print("甲失格，乙离线交卷", receipt["critique_id"], "，核回后乙才领取 B/2")
    close_and_read(workbench, classroom, card, receipt, ordinary_card)


def main():
    parser = argparse.ArgumentParser(description="Run the photography blind review HTTP exercise")
    parser.add_argument("--feature", action="store_true")
    args = parser.parse_args()
    with ExitStack() as stack:
        root = Path(stack.enter_context(TemporaryDirectory(prefix="blind-lab-")))
        to_workbench = stack.enter_context(relay())
        to_classroom = stack.enter_context(relay())
        client = stack.enter_context(relay())
        options = ("--classroom", to_classroom.url) if args.feature else ()
        to_workbench.target, stop_workbench = start(stack, "curation.workbench", root / "workbench.sqlite", *options)
        to_classroom.target, stop_classroom = start(stack, "disclosure.classroom", root / "classroom.sqlite",
                                                    "--workbench", to_workbench.url)
        if args.feature:
            protected(stack, root, to_workbench, to_classroom, client, stop_workbench, stop_classroom)
        else:
            baseline(url(to_workbench.target), url(to_classroom.target))


if __name__ == "__main__":
    main()
