"""Legato retune planning.

A plan picks one candidate landing pitch for every selected press and produces
an ordered sequence of ``on``/``off`` output events that:

* never exceed the available voice capacity (distinct sounding pitches),
* keep every pitch shared by the initial and final state sounding throughout,
* sound every new pitch once and release every removed pitch once,
* keep each selected press covered at every step by its original pitch or by
  the landing pitch it was assigned.
"""


class NoRetunePlan(Exception):
    """Raised when no landing choices and execution order satisfy the rules."""


def plan_retune(initial, presses, capacity, retained=()):
    """Return ``(bindings, moves)`` for a feasible retune or raise.

    ``initial`` is the set of pitches currently sounding.  ``presses`` is a
    tuple of ``(press_id, original_pitch, candidates)`` tuples in request
    order; each candidate list is tried in order.  ``retained`` is the set of
    pitches held by presses not taking part in the retune: they keep sounding
    for the whole retune and constrain every intermediate state.
    """
    retained = frozenset(retained)
    initial = frozenset(initial)
    if len(initial) > capacity or not retained <= initial:
        raise NoRetunePlan

    def choose(index, chosen):
        if index == len(presses):
            final = retained | frozenset(chosen)
            if len(final) > capacity:
                return None
            moves = _solve_order(initial, final, presses, chosen, capacity, retained)
            if moves is None:
                return None
            return tuple(chosen), moves
        _press, _original, candidates = presses[index]
        for target in candidates:
            result = choose(index + 1, chosen + (target,))
            if result is not None:
                return result
        return None

    result = choose(0, ())
    if result is None:
        raise NoRetunePlan
    chosen, moves = result
    bindings = tuple((press_id, original, target)
                     for (press_id, original, _candidates), target in zip(presses, chosen))
    return bindings, moves


def _covered(originals, targets, sounding):
    return all(original in sounding or target in sounding
               for original, target in zip(originals, targets))


def _solve_order(initial, final, presses, chosen, capacity, retained):
    originals = tuple(original for _press, original, _candidates in presses)
    targets = tuple(chosen)
    if not _covered(originals, targets, initial):
        return None
    shared = initial & final
    onsets = sorted(final - initial)
    offsets = sorted(initial - final)
    memo = {}

    def search(sounding):
        if sounding == final:
            return ()
        if sounding in memo:
            return memo[sounding]
        moves = [('on', pitch) for pitch in onsets if pitch not in sounding]
        moves += [('off', pitch) for pitch in offsets if pitch in sounding]
        answer = None
        for kind, pitch in moves:
            if kind == 'on':
                next_state = set(sounding)
                next_state.add(pitch)
                if len(next_state) > capacity:
                    continue
            else:
                if pitch in shared or pitch in retained:
                    continue
                next_state = set(sounding)
                next_state.discard(pitch)
            if not _covered(originals, targets, next_state):
                continue
            tail = search(frozenset(next_state))
            if tail is not None:
                answer = ((pitch, kind),) + tail
                break
        memo[sounding] = answer
        return answer

    return search(initial)
