from hashlib import sha256

from piano.admission import PianoAction, RetuneIntent, admit_pedal, admit_remote, admit_retune
from score.drafts import Problem, fields, identifier, input_key, integer, json_text
from score.transpose import HIGHEST_PITCH, LOWEST_PITCH


def handle_remote_action(storage, body):
    fields(body, ('lesson', 'request', 'seat', 'key', 'pitch', 'action', 'press'))
    action = body['action']
    if action == 'release':
        press = identifier(body['press'])
    elif action == 'press' and body['press'] is None:
        press = None
    else:
        raise Problem('invalid_action')
    pitch = integer(body['pitch'])
    if not LOWEST_PITCH <= pitch <= HIGHEST_PITCH:
        raise Problem('pitch_out_of_range')
    intent = PianoAction(
        lesson=identifier(body['lesson']), request=identifier(body['request']), source='desk', action=action,
        seat=identifier(body['seat']), key=input_key(body['key']), pitch=pitch, press=press,
    )
    outcome = admit_remote(storage, intent)
    return 200, {'intent': body, 'outcome': outcome.public()}


def handle_pedal(storage, body):
    fields(body, ('lesson', 'request', 'action'))
    action = body['action']
    if action not in ('up', 'down'):
        raise Problem('invalid_action')
    intent = PianoAction(identifier(body['lesson']), identifier(body['request']), 'pedal', action)
    return 200, admit_pedal(storage, intent).public()


def handle_retune(storage, body):
    fields(body, ('lesson', 'request', 'capacity', 'targets'))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    capacity = integer(body['capacity'])
    if capacity < 1:
        raise Problem('invalid_capacity')
    raw_targets = body['targets']
    if not isinstance(raw_targets, dict) or not 1 <= len(raw_targets) <= 6:
        raise Problem('invalid_targets')
    targets = {}
    for press, candidates in raw_targets.items():
        press_id = identifier(press)
        if not isinstance(candidates, list) or not 1 <= len(candidates) <= 2:
            raise Problem('invalid_targets')
        pitches = []
        for pitch in candidates:
            value = integer(pitch)
            if not LOWEST_PITCH <= value <= HIGHEST_PITCH:
                raise Problem('pitch_out_of_range')
            pitches.append(value)
        targets[press_id] = pitches
    fingerprint = sha256(json_text({
        'lesson': lesson,
        'request': request,
        'capacity': capacity,
        'targets': targets,
    }).encode('utf-8')).hexdigest()
    intent = RetuneIntent(lesson, request, capacity, targets, fingerprint)
    return 200, admit_retune(storage, intent)
