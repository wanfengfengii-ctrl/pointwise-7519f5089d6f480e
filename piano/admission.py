from dataclasses import asdict, dataclass
from hashlib import sha256

from lesson.sessions import connect, lesson_gate, require_open
from piano.journal import PianoOutcome, find_outcome, next_acceptance_number, record_outcome
from piano.keys import (
    active_press_rows,
    apply_press,
    has_active_presses,
    has_key_holders,
    release_press,
    retune_press,
)
from piano.outputs import OutputEvent, append_outputs, read_outputs
from piano.pedal import apply_pedal, clear_sustain, has_sustained_keys, is_sustained, sustain_if_down
from piano.planning import NoRetunePlan, plan_retune
from piano.retune import find_retune, record_retune
from score.drafts import Problem, json_text


@dataclass(frozen=True)
class PianoAction:
    lesson: str
    request: str
    source: str
    action: str
    seat: str | None = None
    key: int | None = None
    pitch: int | None = None
    press: str | None = None

    @property
    def fingerprint(self):
        return sha256(json_text(asdict(self)).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class CloseSnapshot:
    held: bool
    sustained: bool
    outputs: tuple[OutputEvent, ...]


def _apply_remote(db, action):
    lesson = action.lesson
    if action.action == 'press':
        pitch = action.pitch
        sustained = is_sustained(db, lesson, pitch)
        sounding = sustained or has_key_holders(db, lesson, pitch)
        apply_press(db, lesson, action.request, action.seat, action.key, pitch)
        if sustained:
            clear_sustain(db, lesson, pitch)
        return ([] if sounding else [(pitch, 'on')]), None
    actual = release_press(db, lesson, action.press, action.seat, action.key)
    if actual is None:
        return [], 'press_not_active'
    if has_key_holders(db, lesson, actual) or sustain_if_down(db, lesson, actual):
        return [], None
    return [(actual, 'off')], None


def _admit(storage, action, apply):
    lesson = action.lesson
    fingerprint = action.fingerprint
    with lesson_gate(storage, lesson), connect(storage.piano, write=True) as piano:
        prior = find_outcome(piano, lesson, action.source, action.request)
        if prior is not None:
            if prior.fingerprint != fingerprint:
                raise Problem('request_conflict', 409)
            return prior
        with connect(storage.office) as office:
            require_open(office, lesson)
        acceptance = next_acceptance_number(piano, lesson)
        changes, error = apply(piano, action)
        numbers = append_outputs(piano, lesson, acceptance, action.source, action.request, changes)
        status = 'rejected' if error else 'applied'
        return record_outcome(piano, PianoOutcome(
            lesson, action.source, action.request, fingerprint, acceptance, status, numbers, error,
        ))


def admit_remote(storage, action):
    return _admit(storage, action, _apply_remote)


def _apply_local_pedal(db, action):
    released = apply_pedal(db, action.lesson, action.action)
    return [(pitch, 'off') for pitch in released], None


def admit_pedal(storage, action):
    return _admit(storage, action, _apply_local_pedal)


@dataclass(frozen=True)
class RetuneIntent:
    lesson: str
    request: str
    capacity: int
    targets: dict
    fingerprint: str


def _pedal_is_down(db, lesson):
    position = db.execute('SELECT down FROM pedal_positions WHERE lesson = ?', (lesson,)).fetchone()
    return position is not None and bool(position['down'])


def admit_retune(storage, intent):
    lesson = intent.lesson
    with lesson_gate(storage, lesson), connect(storage.piano, write=True) as piano:
        prior = find_retune(piano, lesson)
        if prior is not None:
            if prior['request'] != intent.request:
                raise Problem('retune_already_exists', 409)
            if prior['fingerprint'] != intent.fingerprint:
                raise Problem('request_conflict', 409)
            return prior['receipt']
        with connect(storage.office) as office:
            require_open(office, lesson)
        if _pedal_is_down(piano, lesson):
            raise Problem('pedal_down', 409)
        rows = active_press_rows(piano, lesson)
        held = {row['press']: dict(seat=row['seat'], key=row['input_key'], pitch=row['pitch'])
                for row in rows}
        presses = []
        for press, candidates in intent.targets.items():
            current = held.get(press)
            if current is None:
                raise Problem('press_not_active', 409)
            presses.append((press, current['pitch'], tuple(candidates)))
        selected = set(intent.targets)
        retained = {row['pitch'] for row in rows if row['press'] not in selected}
        initial = {row['pitch'] for row in rows}
        try:
            bindings, moves = plan_retune(initial, presses, intent.capacity, retained)
        except NoRetunePlan:
            raise Problem('no_retune_solution', 409) from None
        for press, _original, target in bindings:
            retune_press(piano, lesson, press, target)
        acceptance = next_acceptance_number(piano, lesson)
        output_ids = append_outputs(piano, lesson, acceptance, 'retune', intent.request, moves)
        binding_map = {
            press: {'from_pitch': original, 'to_pitch': target}
            for press, original, target in bindings
        }
        receipt = {
            'lesson': lesson,
            'source': 'retune',
            'request': intent.request,
            'status': 'applied',
            'acceptance': acceptance,
            'output_ids': list(output_ids),
            'bindings': binding_map,
        }
        record_outcome(piano, PianoOutcome(
            lesson, 'retune', intent.request, intent.fingerprint, acceptance,
            'applied', output_ids, None,
        ))
        record_retune(piano, lesson, intent.request, intent.fingerprint, acceptance,
                      output_ids, binding_map, receipt)
        return receipt


def read_retune_receipt(storage, lesson):
    with connect(storage.piano) as piano:
        prior = find_retune(piano, lesson)
    return None if prior is None else prior['receipt']


def read_close_snapshot(storage, lesson):
    with connect(storage.piano) as db:
        held = has_active_presses(db, lesson)
        sustained = has_sustained_keys(db, lesson)
        outputs = () if held or sustained else read_outputs(db, lesson)
        return CloseSnapshot(held, sustained, outputs)
