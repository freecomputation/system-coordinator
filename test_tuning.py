import unittest

from decision_engine import DecisionEngine, decide
from tuning import select, unique, validate


PREVIOUS = {'interval': 30, 'confirmations': 2, 'max_age': 240}
NEXT = {'interval': 15, 'confirmations': 3, 'max_age': 60}
READY = {'system': 'running', 'kernel': 'expected', 'power': 'external',
         'memory': 'available', 'storage': 'available', 'security-guardian': 'monitoring'}


class TuningTests(unittest.TestCase):
    def test_apply_and_revert_as_one_profile(self):
        new, result = select(PREVIOUS, NEXT, decide(READY))
        self.assertEqual(result, 'applied')
        self.assertEqual(new, NEXT)
        self.assertEqual(select(new, NEXT, decide(READY))[1], 'unchanged')
        self.assertEqual(select(new, PREVIOUS, decide(READY)), (PREVIOUS, 'applied'))

    def test_defer_for_every_non_monitoring_state(self):
        for status in ('high', 'review', 'degraded', 'unknown', 'inactive', 'failed', 'transition'):
            decision = decide(dict(READY, **{'security-guardian': status}))
            self.assertEqual(select(PREVIOUS, NEXT, decision), (PREVIOUS, 'deferred'))
        for reason in ({'kernel': 'fallback'}, {'power': 'battery'}, {'storage': 'low'}):
            self.assertEqual(select(PREVIOUS, NEXT, decide(dict(READY, **reason))),
                             (PREVIOUS, 'deferred'))

    def test_reject_arbitrary_or_partial_controls(self):
        for value in (None, {}, {'interval': 5}, dict(NEXT, program='unavailable'),
                      dict(NEXT, interval=1), dict(NEXT, interval=True),
                      dict(NEXT, confirmations=1), dict(NEXT, max_age=29),
                      dict(NEXT, max_age=7201), dict(NEXT, interval=3601)):
            self.assertRaises(ValueError, validate, value)
        self.assertRaises(ValueError, unique, [('x', 1), ('x', 2)])

    def test_live_change_keeps_a_hold_immediate(self):
        engine = DecisionEngine()
        engine.step(READY)
        engine.confirmations = NEXT['confirmations']
        self.assertEqual(engine.step(dict(READY, storage='low'))[1], 'defer')
        for expected in (2, 1, 0):
            decision, event = engine.step(READY)
            self.assertEqual(decision['remaining'], expected)
        self.assertEqual(event, 'resume')


if __name__ == '__main__':
    unittest.main()
