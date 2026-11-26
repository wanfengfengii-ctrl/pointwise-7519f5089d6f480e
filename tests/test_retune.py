from desk.dispatch import post_json
from piano.admission import read_retune_receipt
from lesson.sessions import connect
from tests.support import ClassroomTest


class RetuneTests(ClassroomTest):
    def retune(self, body, *, status=200):
        code, answer = post_json(self.live.piano_port, '/piano/retune', body)
        self.assertEqual(code, status, (body, answer))
        return answer

    @staticmethod
    def body(**overrides):
        data = {
            'lesson': 'evening',
            'request': 'shift-chord',
            'capacity': 3,
            'targets': {'A1': [65], 'B1': [64, 67], 'A2': [67]},
        }
        data.update(overrides)
        return data

    def press_trio(self, lesson='evening'):
        self.prepare()
        if lesson != 'evening':
            self.office('/lesson/open', {'lesson': lesson, 'revision': 'R1', 'seats': ['A', 'B']})
        self.action('A1', lesson=lesson)
        self.action('B1', seat='B', key=9, lesson=lesson)
        self.action('A2', key=6, lesson=lesson)

    def test_forced_plan_and_original_key_release(self):
        self.press_trio()
        receipt = self.retune(self.body())
        self.assertEqual(receipt, {
            'lesson': 'evening', 'source': 'retune', 'request': 'shift-chord',
            'status': 'applied', 'acceptance': 4, 'output_ids': [3, 4, 5, 6],
            'bindings': {
                'A1': {'from_pitch': 60, 'to_pitch': 65},
                'B1': {'from_pitch': 60, 'to_pitch': 67},
                'A2': {'from_pitch': 62, 'to_pitch': 67},
            },
        })
        # Releases still arrive with the original seat/key/press identity.
        off_a1 = self.release('up-A1', 'A1')
        self.assert_applied(off_a1, 5, [7])
        self.assert_applied(self.release('up-B1', 'B1', seat='B', key=9), 6, [])
        self.assert_applied(self.release('up-A2', 'A2', key=6), 7, [8])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual(record['retune'], receipt)
        self.assertEqual([(e['pitch'], e['kind']) for e in record['timeline'][2:6]],
                         [(67, 'on'), (62, 'off'), (65, 'on'), (60, 'off')])

    def test_same_id_same_params_replays_full_receipt(self):
        self.press_trio()
        first = self.retune(self.body())
        self.live.restart_piano()
        self.assertEqual(self.retune(self.body()), first)
        self.assertEqual(self.retune(self.body()), first)

    def test_same_id_changed_params_conflicts(self):
        self.press_trio()
        first = self.retune(self.body())
        self.assertEqual(self.retune(self.body(capacity=2), status=409),
                         {'error': 'request_conflict'})
        self.assertEqual(self.retune(self.body(request='shift-chord',
                                                targets={'A1': [66], 'B1': [64, 67], 'A2': [67]}),
                                     status=409), {'error': 'request_conflict'})
        # Nothing moved on the failed attempts.
        self.assertEqual(self.retune(self.body()), first)

    def test_second_retune_same_lesson_conflicts(self):
        self.press_trio()
        self.retune(self.body())
        self.assertEqual(self.retune(self.body(request='another-shift'), status=409),
                         {'error': 'retune_already_exists'})

    def test_pedal_down_conflicts_without_changes(self):
        self.press_trio()
        self.pedal('P1', 'down')
        self.assertEqual(self.retune(self.body(), status=409), {'error': 'pedal_down'})
        self.pedal('P2', 'up')
        receipt = self.retune(self.body())
        # The failed attempt did not consume an acceptance number: both pedal
        # actions did, so the retune is acceptance 6.
        self.assertEqual(receipt['acceptance'], 6)

    def test_inactive_press_conflicts(self):
        self.press_trio('inactive-lesson')
        self.release('up-A1', 'A1', lesson='inactive-lesson')
        # A1 is no longer held, so naming it must be a business rejection.
        missing = self.body(lesson='inactive-lesson', request='missing-press',
                            targets={'A1': [65], 'B1': [67]})
        self.assertEqual(self.retune(missing, status=409), {'error': 'press_not_active'})
        # The failed attempt did not consume an acceptance number.
        self.assert_applied(self.pedal('P1', 'down', lesson='inactive-lesson'), 5, [])
        self.assertEqual(self.pedal('P2', 'up', lesson='inactive-lesson')['acceptance'], 6)
        # The uncompleted id remains reusable with a feasible request.
        feasible = dict(missing, targets={'B1': [67], 'A2': [60]})
        self.assertEqual(self.retune(feasible)['status'], 'applied')

    def test_no_solution_does_not_mutate_state(self):
        self.press_trio('stuck-lesson')
        # Three distinct sounding pitches cannot fit a single voice.
        self.assertEqual(self.retune(self.body(lesson='stuck-lesson', capacity=1), status=409),
                         {'error': 'no_retune_solution'})
        with connect(self.live.storage.piano) as db:
            self.assertIsNone(read_retune_receipt(self.live.storage, 'stuck-lesson'))
            pitches = [row['pitch'] for row in db.execute(
                'SELECT pitch FROM active_presses WHERE lesson = ? ORDER BY press',
                ('stuck-lesson',))]
        self.assertEqual(pitches, [60, 62, 60])
        # Retry with a feasible capacity still gets the next acceptance number.
        receipt = self.retune(self.body(lesson='stuck-lesson'))
        self.assertEqual(receipt['acceptance'], 4)
        self.assertEqual(receipt['output_ids'], [3, 4, 5, 6])

    def test_silent_swap_has_no_outputs_but_is_frozen(self):
        self.prepare()
        self.action('A1')
        self.action('A2', key=6)
        body = self.body(capacity=2, targets={'A1': [62], 'A2': [60]})
        receipt = self.retune(body)
        self.assertEqual(receipt['output_ids'], [])
        self.assertEqual(receipt['bindings'], {
            'A1': {'from_pitch': 60, 'to_pitch': 62},
            'A2': {'from_pitch': 62, 'to_pitch': 60},
        })
        self.assert_applied(self.release('up-A1', 'A1'), 4, [3])
        self.assert_applied(self.release('up-A2', 'A2', key=6), 5, [4])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual(record['retune'], receipt)
        self.assertEqual([(p['pitch'], p['on_number'], p['off_number']) for p in record['pairs']],
                         [(60, 1, 4), (62, 2, 3)])
        self.live.restart_piano()
        self.assertEqual(self.retune(body), receipt)

    def test_shared_pitch_keeps_sounding(self):
        self.prepare()
        self.action('A1')
        self.action('B1', seat='B', key=9)
        # Both hold 60; B1 moves to 65 while A1 keeps 60, so 60 never restarts.
        receipt = self.retune(self.body(capacity=2, targets={'B1': [65]}))
        self.assertEqual(receipt['output_ids'], [2])
        self.assertEqual(receipt['bindings'], {'B1': {'from_pitch': 60, 'to_pitch': 65}})
        self.assert_applied(self.release('up-A1', 'A1'), 4, [3])
        self.assert_applied(self.release('up-B1', 'B1', seat='B', key=9), 5, [4])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual([(e['number'], e['pitch'], e['kind'], e['source'])
                          for e in record['timeline']], [
            (1, 60, 'on', 'desk'), (2, 65, 'on', 'retune'),
            (3, 60, 'off', 'desk'), (4, 65, 'off', 'desk'),
        ])
    def test_pedal_still_governs_retuned_pitches(self):
        self.press_trio()
        self.retune(self.body())
        self.pedal('P1', 'down')
        self.assert_applied(self.release('up-A1', 'A1'), 6, [])
        # Pedal up releases the sustained retuned pitch 65 (ascending order).
        self.assert_applied(self.pedal('P2', 'up'), 7, [7])

    def test_closed_lesson_replays_but_rejects_new_retune(self):
        self.press_trio()
        receipt = self.retune(self.body())
        for press, seat, key in (('A1', 'A', 4), ('B1', 'B', 9), ('A2', 'A', 6)):
            self.release(f'up-{press}', press, seat=seat, key=key)
        self.close_lesson()
        self.assertEqual(self.retune(self.body()), receipt)
        self.assertEqual(self.retune(self.body(request='new-one'), status=409),
                         {'error': 'retune_already_exists'})

    def test_unretuned_lesson_record_keeps_shape(self):
        self.prepare()
        self.action('A1')
        self.release('A2', 'A1')
        record = self.read_record(self.close_lesson()['record'])
        self.assertNotIn('retune', record)

    def test_unknown_lesson_and_invalid_bodies(self):
        self.assertEqual(self.retune(self.body(lesson='missing'), status=404),
                         {'error': 'lesson_not_found'})
        self.prepare()
        bad_bodies = [
            self.body(capacity=0),
            self.body(capacity=True),
            self.body(capacity='3'),
            self.body(targets={}),
            self.body(targets={'A1': []}),
            self.body(targets={'A1': [60, 62, 64]}),
            self.body(targets={'A1': [47]}),
            self.body(targets={'A1': [73]}),
            self.body(targets={'A1': [60.5]}),
            {'lesson': 'evening', 'request': 'shift-chord', 'capacity': 3},
            {'lesson': 'evening', 'request': 'shift-chord', 'capacity': 3,
             'targets': {'A1': [65]}, 'extra': 1},
        ]
        for bad in bad_bodies:
            with self.subTest(bad=bad):
                code, answer = post_json(self.live.piano_port, '/piano/retune', bad)
                self.assertEqual(code, 400, (bad, answer))
