import unittest

from piano.planning import NoRetunePlan, plan_retune


def simulate(initial, moves):
    sounding = set(initial)
    for pitch, kind in moves:
        if kind == 'on':
            assert pitch not in sounding, ('duplicate onset', pitch)
            sounding.add(pitch)
        else:
            assert pitch in sounding, ('orphan off', pitch)
            sounding.discard(pitch)
        yield frozenset(sounding)


class PlanningTests(unittest.TestCase):
    def assert_valid(self, initial, presses, capacity, retained=()):
        bindings, moves = plan_retune(initial, presses, capacity, retained)
        states = list(simulate(initial, moves))
        # Capacity holds at every step, including the initial state.
        self.assertLessEqual(len(initial), capacity)
        self.assertTrue(all(len(state) <= capacity for state in states))
        # Every pitch changes state exactly once, shared pitches never move.
        chosen = {press: target for press, _original, target in bindings}
        final = set(retained) | set(chosen.values())
        self.assertEqual(states[-1], final)
        onset_pitches = [p for p, kind in moves if kind == 'on']
        offset_pitches = [p for p, kind in moves if kind == 'off']
        self.assertEqual(sorted(onset_pitches), sorted(final - set(initial)))
        self.assertEqual(sorted(offset_pitches), sorted(set(initial) - final))
        self.assertEqual(len(onset_pitches), len(set(onset_pitches)))
        self.assertEqual(len(offset_pitches), len(set(offset_pitches)))
        # Each selected press is always covered by its original or target pitch.
        all_states = [frozenset(initial)] + states[:-1]
        for press, original, _candidates in presses:
            target = chosen[press]
            self.assertTrue(all(original in state or target in state for state in all_states))
        # Retained pitches sound from start to finish.
        self.assertTrue(all(set(retained) <= state for state in all_states))
        return bindings, moves

    def test_forced_trio(self):
        presses = (('A1', 60, (65,)), ('B1', 60, (64, 67)), ('A2', 62, (67,)))
        bindings, moves = self.assert_valid({60, 62}, presses, 3)
        self.assertEqual(dict((p, t) for p, _o, t in bindings),
                         {'A1': 65, 'B1': 67, 'A2': 67})
        self.assertEqual(moves, ((67, 'on'), (62, 'off'), (65, 'on'), (60, 'off')))

    def test_first_feasible_candidate_wins(self):
        presses = (('B1', 60, (65, 67)),)
        bindings, _moves = self.assert_valid({60}, presses, 2)
        self.assertEqual(bindings, (('B1', 60, 65),))

    def test_later_candidate_used_when_first_blocks(self):
        # With a single voice the press cannot move away at all, so the only
        # feasible landing is the identity candidate (second in the list).
        presses = (('A1', 60, (65, 60)),)
        bindings, moves = plan_retune({60}, presses, 1)
        self.assertEqual(bindings, (('A1', 60, 60),))
        self.assertEqual(moves, ())
        # With room to spare the first candidate becomes the chosen landing.
        bindings, moves = self.assert_valid({60}, presses, 2)
        self.assertEqual(bindings, (('A1', 60, 65),))
        self.assertEqual(moves, ((65, 'on'), (60, 'off')))

    def test_capacity_too_small_for_initial(self):
        presses = (('A1', 60, (65,)),)
        with self.assertRaises(NoRetunePlan):
            plan_retune({60, 62}, presses, 1)

    def test_final_state_over_capacity(self):
        presses = (('A1', 60, (65,)), ('A2', 62, (67,)))
        with self.assertRaises(NoRetunePlan):
            plan_retune({60, 62}, presses, 1)

    def test_retained_pitch_prevents_release(self):
        # A1 moves off 60 while an unlisted press keeps 60: 60 must stay on.
        presses = (('A1', 60, (65,)),)
        bindings, moves = self.assert_valid({60}, presses, 2, retained={60})
        self.assertEqual(moves, ((65, 'on'),))
        self.assertEqual(bindings, (('A1', 60, 65),))

    def test_retained_pitch_can_make_plan_infeasible(self):
        # Retained 60 plus the two new targets need three voices but cap is two.
        presses = (('A1', 60, (65,)), ('A2', 62, (67,)))
        with self.assertRaises(NoRetunePlan):
            plan_retune({60, 62}, presses, 2, retained={60})

    def test_silent_swap_emits_nothing(self):
        presses = (('A1', 60, (62,)), ('A2', 62, (60,)))
        bindings, moves = plan_retune({60, 62}, presses, 2)
        self.assertEqual(moves, ())
        self.assertEqual(dict((p, t) for p, _o, t in bindings), {'A1': 62, 'A2': 60})

    def test_identity_target_is_silent(self):
        presses = (('A1', 60, (60,)),)
        _bindings, moves = plan_retune({60}, presses, 1)
        self.assertEqual(moves, ())

    def test_shared_original_press_keeps_pitch_sounding(self):
        # Two presses on 60; only B1 moves, 60 remains held by A1.
        presses = (('B1', 60, (65,)),)
        bindings, moves = self.assert_valid({60}, presses, 2, retained={60})
        self.assertEqual(moves, ((65, 'on'),))
        self.assertEqual(bindings, (('B1', 60, 65),))

    def test_coverage_blocks_release_before_onset(self):
        # With a single voice, A1 cannot leave 60 before 65 is sounding, so no plan.
        presses = (('A1', 60, (65,)),)
        with self.assertRaises(NoRetunePlan):
            plan_retune({60}, presses, 1)


if __name__ == '__main__':
    unittest.main()
