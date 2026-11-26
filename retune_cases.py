from contextlib import closing
from http.client import HTTPConnection
from tempfile import TemporaryDirectory

from desk.dispatch import post_json
from lesson.http import serve
from score.drafts import json_text
from seed import read_examples


LESSON = "evening"
KEYS = {"A1": ("A", 4, 60), "B1": ("B", 9, 60), "A2": ("A", 6, 62)}
FIRST_67 = [("on", 67), ("off", 62), ("on", 65), ("off", 60)]
FIRST_65 = [("on", 65), ("off", 60), ("on", 67), ("off", 62)]


def expect(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def call(live, path, body, status=200):
    port = live.piano_port if path.startswith("/piano/") else live.office_port
    actual, result = post_json(port, path, body)
    expect((path, body, result), actual, status)
    return result


def prepare(live):
    score, sample = read_examples()
    call(live, "/score/release", score)
    call(live, "/lesson/open", sample["open"])


def desk(live, press, *, release=False):
    seat, key, _ = KEYS[press]
    body = dict(lesson=LESSON, seat=seat, key=key, request=press, action="press")
    if release:
        body.update(request=f"up-{press}", action="release", press=press)
    outcome = call(live, "/desk/action", body)
    expect(body, outcome["status"], "applied")
    return outcome["output_ids"]


def retune_body(capacity, targets):
    return dict(lesson=LESSON, request="shift-chord", capacity=capacity, targets=targets)


def expect_receipt(body, actual, acceptance, output_ids, destinations):
    bindings = {press: dict(from_pitch=KEYS[press][2], to_pitch=pitch)
                for press, pitch in destinations.items()}
    expected = dict(lesson=LESSON, source="retune", request=body["request"], status="applied",
                    acceptance=acceptance, output_ids=output_ids, bindings=bindings)
    expect("retune receipt", actual, expected)


def seal(live):
    return call(live, "/lesson/close", dict(lesson=LESSON, request="finish"))["record"]


def read(live, record):
    return call(live, "/review/read", dict(record=record))


def show(case, record):
    print(json_text(dict(case=case, retune=record["retune"], timeline=record["timeline"],
                         pairs=record["pairs"])))


def trio(directory, alternatives):
    body = retune_body(3, {"A1": [65], "B1": alternatives, "A2": [67]})
    with serve(directory) as live:
        prepare(live)
        expect("original onset outputs", [desk(live, p) for p in KEYS], [[1], [], [2]])
        call(live, "/piano/retune", dict(body, capacity=2), 409)
        receipt = call(live, "/piano/retune", body)
        target = receipt["bindings"]["B1"]["to_pitch"]
        if target not in (65, 67) or target not in alternatives:
            raise AssertionError(f"invalid B1 binding: {target!r}")
        expect_receipt(body, receipt, 4, [3, 4, 5, 6], {"A1": 65, "B1": target, "A2": 67})
        by_release = [[7], [], [8]] if target == 67 else [[], [7], [8]]
        expect("original-key releases", [desk(live, p, release=True) for p in KEYS], by_release)
        record = read(live, seal(live))
        expect("frozen retune", record["retune"], receipt)
        timeline = record["timeline"]
        expect("output sequence", [e["number"] for e in timeline], list(range(1, 9)))
        moves = [(e["kind"], e["pitch"]) for e in timeline[2:6]]
        allowed = [FIRST_67] if target == 67 else [FIRST_67, FIRST_65]
        if moves not in allowed:
            raise AssertionError(f"invalid execution for B1 -> {target}: {moves!r}")
        expect("retune event identity", [(e["acceptance"], e["source"], e["request"]) for e in timeline[2:6]],
               [(4, "retune", body["request"])] * 4)
        release_65 = "up-A1" if target == 67 else "up-B1"
        expect("surrounding outputs", [(e["kind"], e["pitch"], e["request"]) for e in timeline[:2] + timeline[6:]],
               [("on", 60, "A1"), ("on", 62, "A2"), ("off", 65, release_65), ("off", 67, "up-A2")])
        show("forced" if alternatives == [64, 67] else "ambiguous", record)


def discard_reply(live, body):
    with closing(HTTPConnection("127.0.0.1", live.piano_port, timeout=12)) as client:
        client.request("POST", "/piano/retune", body=json_text(body), headers={"Content-Type": "application/json"})
        with client.getresponse() as response:
            expect("retune committed before discarding its response body", response.status, 200)


def silent_swap(directory):
    body = retune_body(2, {"A1": [62], "A2": [60]})
    with serve(directory) as live:
        prepare(live)
        expect("original onset outputs", [desk(live, p) for p in ("A1", "A2")], [[1], [2]])
        discard_reply(live, body)
    with serve(directory) as live:
        receipt = call(live, "/piano/retune", body)
        expect_receipt(body, receipt, 3, [], {"A1": 62, "A2": 60})
        call(live, "/piano/retune", dict(body, capacity=3), 409)
        call(live, "/piano/retune", dict(body, request="another-shift"), 409)
        expect("original-key releases", [desk(live, p, release=True) for p in ("A1", "A2")], [[3], [4]])
        record_id = seal(live)
        report = read(live, record_id)
    with serve(directory) as live:
        expect("retune replay after close", call(live, "/piano/retune", body), receipt)
        fixed = read(live, record_id)
        expect("record after restart", fixed, report)
        expect("frozen zero-output retune", fixed["retune"], receipt)
        expect("sounds", [(e["pitch"], e["kind"], e["request"]) for e in fixed["timeline"]],
               [(60, "on", "A1"), (62, "on", "A2"), (62, "off", "up-A1"), (60, "off", "up-A2")])
        expect("pitch pairing", [(p["pitch"], p["on_number"], p["off_number"]) for p in fixed["pairs"]],
               [(60, 1, 4), (62, 2, 3)])
        show("silent-swap", fixed)


def main():
    for alternatives in ([65, 67], [64, 67]):
        with TemporaryDirectory(prefix="retune-trio-") as directory:
            trio(directory, alternatives)
    with TemporaryDirectory(prefix="retune-swap-") as directory:
        silent_swap(directory)


if __name__ == "__main__":
    main()
