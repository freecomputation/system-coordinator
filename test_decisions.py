import unittest

from decision_engine import MESSAGES, DecisionEngine, decide, headroom, kernel_state, power_state, transition
from event_matrix import FIELDS, current, frame, pattern, snapshot
from observations import available_memory, guardian_state, service_state


def healthy(**overrides):
    return dict({'system': 'running', 'kernel': 'expected', 'power': 'external',
                 'memory': 'available', 'storage': 'available', 'security-guardian': 'monitoring'}, **overrides)


class DecisionTests(unittest.TestCase):
    def test_ready_has_no_reasons(self):
        current = decide(healthy())
        self.assertEqual(current['reasons'], [])
        self.assertEqual(current['mode'], 'ready')
        self.assertEqual(current['optional_work'], 'allow')

    def test_missing_readings_never_reuse_a_previous_success(self):
        for key in healthy():
            partial = healthy()
            del partial[key]
            self.assertEqual(snapshot(partial)[key], 'unknown')
            self.assertEqual(decide(partial)['optional_work'], 'hold')

    def test_disallowed_input(self):
        for value in ([], None, {'system': 'ok'}, {'command': 'yes'}, {'kernel': 1}):
            self.assertRaises(ValueError, decide, value)

    def test_fallback_survives_ac_recovery(self):
        low = decide(healthy(power='battery', kernel='fallback'))
        ac = decide(healthy(kernel='fallback'))
        self.assertEqual(low['mode'], 'recovery')
        self.assertEqual(low['reasons'], ['fallback', 'battery'])
        self.assertEqual(transition(low, ac), 'update')
        self.assertEqual(ac['reasons'], ['fallback'])
        self.assertEqual(ac['optional_work'], 'hold')

    def test_startup_and_shutdown_priorities(self):
        for state in ('starting', 'initializing'):
            self.assertEqual(decide(healthy(system=state))['mode'], 'starting')
        last = decide(healthy(system='stopping', kernel='fallback', storage='low'))
        self.assertEqual(last['mode'], 'stopping')
        self.assertEqual(last['reasons'], ['shutdown', 'fallback', 'storage-low'])

    def test_guardian_and_system_failures_are_not_lost(self):
        current = decide(healthy(system='degraded', **{'security-guardian': 'failed'}))
        self.assertEqual(current['mode'], 'review')
        self.assertEqual(current['reasons'], ['degraded', 'security-guardian-failed'])
        self.assertEqual(service_state('activating'), 'transition')
        self.assertEqual(service_state('unrecognized'), 'unknown')

    def test_defer_then_resume_once(self):
        ready = decide(healthy())
        low = decide(healthy(memory='low'))
        self.assertEqual(transition(None, ready), 'observed')
        self.assertEqual(transition(ready, low), 'defer')
        self.assertTrue(transition(low, decide(healthy(memory='low'))) is None)
        self.assertEqual(transition(low, ready), 'resume')

    def test_release_comparison_is_exact(self):
        self.assertEqual(kernel_state('a'), 'untracked')
        self.assertEqual(kernel_state('a', 'a', 'b'), 'expected')
        self.assertEqual(kernel_state('b', 'a', 'b'), 'fallback')
        self.assertEqual(kernel_state('a-extra', 'a', 'b'), 'different')
        self.assertEqual(kernel_state('', 'a', 'b'), 'unknown')
        self.assertRaises(ValueError, kernel_state, 'a', 'a', 'a')
        self.assertRaises(ValueError, kernel_state, 'a', 'a', None)

    def test_service_is_distinct_from_guardian_report(self):
        unit = 'LoadState=loaded\nActiveState=active\n'
        tick = 'WatchdogTimestampMonotonic=10000\n'
        base = unit + tick + 'StatusText='
        quiet = 'Monitoring | 0 high, 0 review, 0 unknown'
        self.assertEqual(guardian_state(unit, 12000), 'unknown')
        self.assertEqual(guardian_state(base + quiet, 12000), 'monitoring')
        self.assertEqual(guardian_state(base + quiet, 120010000), 'unknown')
        self.assertEqual(guardian_state(base + quiet, 9900), 'unknown')
        self.assertEqual(guardian_state(base + quiet + '\n' + tick, 12000), 'unknown')
        self.assertEqual(guardian_state(base + quiet.replace('0 review', '1 review'), 12000),
                         'review')
        self.assertEqual(guardian_state(base + 'Degraded | 1 high, 0 review, 0 unknown', 12000),
                         'high')
        self.assertEqual(guardian_state(base + quiet + ' | Journal output failed', 12000),
                         'degraded')
        self.assertEqual(guardian_state(unit + 'StatusText=' + quiet, 12000), 'unknown')
        self.assertEqual(guardian_state(unit + 'StatusText=Unknown format', 12000), 'unknown')

    def test_supply_evidence(self):
        self.assertEqual(power_state([]), 'unknown')
        self.assertEqual(power_state([('Battery', 'Discharging')]), 'battery')
        self.assertEqual(power_state([('Battery', 'Full')]), 'unknown')
        self.assertEqual(power_state([('Mains', '1')]), 'external')
        self.assertEqual(power_state([('USB_PD', '1'), ('Battery', 'Discharging')]), 'unknown')

    def test_memory_and_limits(self):
        self.assertEqual(available_memory('MemFree: 2 kB\nMemAvailable: 8 kB\n'), 8192)
        for text in ('', 'MemFree: 2 kB', 'MemAvailable: -1 kB', 'MemAvailable: 2 GB'):
            self.assertTrue(available_memory(text) is None)
        self.assertEqual(headroom(100, 100), 'available')
        self.assertEqual(headroom(99, 100), 'low')
        self.assertEqual(headroom(None, 100), 'unknown')

    def test_old_success_cannot_authorize_a_new_boot(self):
        then = frame(healthy(), 100, 10, 20)
        self.assertEqual(decide(current(then, 100, 29))['mode'], 'ready')
        for boot, now in ((200, 15), (100, 9), (100, 30)):
            self.assertEqual(decide(current(then, boot, now))['optional_work'], 'hold')
        actual = frame(healthy(kernel='fallback'), 200, 1, 30)
        self.assertEqual(decide(current(actual, 200, 2))['mode'], 'recovery')

    def test_repetition_counts_boots_once(self):
        fallback = frame(healthy(kernel='fallback'), 100, 10, 10)
        first = frame(healthy(**{'security-guardian': 'failed'}), 100, 20, 10)
        second = frame(healthy(kernel='fallback', memory='low'), 200, 1, 10)
        unknown = frame(healthy(kernel='fallback'), 0, 3, 10)
        self.assertEqual(pattern([first, fallback, fallback, second, unknown]),
                         {'boots': 2, 'fallback_boots': 2, 'low_memory_boots': 1,
                          'security_guardian_failure_boots': 1})

    def test_expired_confirmation_restarts_after_a_long_gap(self):
        engine = DecisionEngine(confirm_start=True)
        self.assertEqual(engine.step(healthy(), 10, 1, 11)[0]['remaining'], 1)
        self.assertEqual(engine.step(healthy(), 10, 12, 22)[0]['remaining'], 1)
        self.assertEqual(engine.step(healthy(), 10, 17, 27)[0]['mode'], 'ready')
        self.assertEqual(current(frame(healthy(), 0, 1, 10), 0, 2), snapshot({}))

    def test_bad_observation_clock(self):
        for clock in ((0, 0, 0), (0, -1, 2), (0, 10, 7201), (-1, 0, 1)):
            self.assertRaises(ValueError, frame, healthy(), *clock)

    def test_hold_is_immediate_resume_is_stable(self):
        engine = DecisionEngine()
        self.assertEqual(engine.step(healthy())[0]['mode'], 'ready')
        self.assertEqual(engine.step(healthy(power='battery'))[1], 'defer')
        self.assertEqual(engine.step(healthy())[0]['remaining'], 1)
        self.assertEqual(engine.delay(), 5)
        self.assertEqual(engine.step(healthy())[1], 'resume')

    def test_flapping_requires_an_extra_good_sample(self):
        engine = DecisionEngine()
        for value in ('available', 'low', 'available', 'low'):
            engine.step(healthy(memory=value))
        self.assertEqual(engine.step(healthy())[0]['remaining'], 2)
        self.assertEqual(engine.step(healthy())[0]['remaining'], 1)
        self.assertEqual(engine.step(healthy())[1], 'resume')

    def test_quiet_time_and_reset(self):
        engine = DecisionEngine(30)
        for _ in range(16):
            engine.step(healthy(), 1)
        self.assertEqual(engine.delay(), 120)
        self.assertEqual(len(engine.recent), 8)
        self.assertEqual(engine.step(healthy(kernel='fallback'), 2)[1], 'observed')
        self.assertEqual(engine.delay(), 30)

    def test_wait_never_uses_one_reading(self):
        engine = DecisionEngine(confirm_start=True)
        self.assertEqual(engine.step(healthy(), 1)[0]['optional_work'], 'hold')
        self.assertEqual(engine.step(healthy(), 2)[0]['optional_work'], 'hold')
        self.assertEqual(engine.step(healthy(), 2)[0]['optional_work'], 'allow')

    def test_each_reason_has_a_message(self):
        for field, choices in FIELDS.items():
            for value in choices:
                observed = healthy()
                observed[field] = value
                for reason in decide(observed)['reasons']:
                    self.assertTrue(reason in MESSAGES)


if __name__ == '__main__':
    unittest.main()
