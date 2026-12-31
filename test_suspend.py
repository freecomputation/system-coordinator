"""Clock and decision fixtures for a laptop waking from suspend."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

import coordinator
from decision_engine import DecisionEngine


GOOD = {'system': 'running', 'kernel': 'untracked', 'power': 'external',
        'memory': 'available', 'storage': 'available', 'security-guardian': 'monitoring'}


class ResumeTests(unittest.TestCase):
    def test_short_sleep_discards_even_unexpired_confirmations(self):
        engine = DecisionEngine()
        first, _ = engine.step(GOOD, 8, 10, 70)
        self.assertEqual(first['optional_work'], 'allow')
        after, _ = engine.step(GOOD, 8, 15, 75, resumed=True)
        self.assertEqual(after['reasons'], ['settling'])
        self.assertEqual(engine.delay(), 5)
        stable, event = engine.step(GOOD, 8, 20, 80)
        self.assertEqual(stable['optional_work'], 'allow')
        self.assertEqual(event, 'resume')

    def test_second_sleep_restarts_the_full_confirmation_window(self):
        engine = DecisionEngine()
        engine.confirmations = 3
        for at, slept, need in [(1, True, 2), (2, False, 1), (3, True, 2),
                                (4, False, 1), (5, False, 0)]:
            result, _ = engine.step(GOOD, 1, at, at + 30, resumed=slept)
            self.assertEqual(result['remaining'], need)

    def test_resume_on_battery_still_holds(self):
        engine = DecisionEngine()
        engine.step(GOOD)
        result, _ = engine.step(dict(GOOD, power='battery'), resumed=True)
        self.assertEqual(result['reasons'], ['battery'])
        self.assertEqual(engine.step(GOOD)[0]['optional_work'], 'hold')
        self.assertEqual(engine.step(GOOD)[0]['optional_work'], 'allow')

    def test_unchanged_decisions_do_not_generate_heartbeats(self):
        engine = DecisionEngine()
        for index in range(60):
            _, event = engine.step(GOOD, 1, index, index + 60)
            self.assertEqual(event, 'observed' if index == 0 else None)
        self.assertEqual(engine.delay(), 120)


class ClockTests(unittest.TestCase):
    def test_sleep_during_probe_discards_all_six_inputs(self):
        args = SimpleNamespace(interval=30, expected=None, fallback=None)
        with patch.object(coordinator, 'boot_time', return_value=1), \
                patch.object(coordinator, 'observe', return_value=GOOD), \
                patch.object(coordinator, 'suspend_offset', side_effect=[5, 7]):
            record, facts = coordinator.sample(args)
        self.assertEqual(set(facts.values()), {'unknown'})
        self.assertEqual(record['facts'], facts)

    def test_long_idle_delay_breaks_on_resume(self):
        with patch.object(coordinator, 'suspend_offset', side_effect=[5, 7]), \
                patch.object(coordinator.time, 'sleep') as sleep:
            coordinator.pause(120, 5)
        sleep.assert_called_once_with(5.0)

    def test_session_confirms_after_wake_and_records_only_transitions(self):
        args = SimpleNamespace(interval=30, timeout=300, command='session', tuning=None)
        from event_matrix import frame
        snapshots = [GOOD] * 4 + [dict(GOOD, system='stopping')]
        readings = [(frame(facts, 1, at, 60), dict(facts))
                    for at, facts in zip((0, 5, 10, 40, 70), snapshots)]
        saved = []
        log = SimpleNamespace(check=lambda: None, remember=saved.append)
        with patch.object(coordinator, 'sample', side_effect=readings), \
                patch.object(coordinator, 'pause') as pause, \
                patch.object(coordinator, 'suspend_offset', side_effect=[0, 0, 3, 3, 3, 3]):
            self.assertEqual(coordinator.coordinate(args, log), 0)
        self.assertEqual([row['remaining'] for row in saved], [0, 1, 0, 0])
        self.assertEqual([entry.args[0] for entry in pause.call_args_list], [30, 5, 30, 30])

    def test_small_clock_skew_preserves_the_interval(self):
        self.assertFalse(coordinator.crossed_sleep(2, 2.03))
        self.assertTrue(coordinator.crossed_sleep(2, 3))
        self.assertTrue(coordinator.crossed_sleep(8, 0))


if __name__ == '__main__':
    unittest.main()
