"""Independent exhaustive oracle for the finite single-sample decision table."""

import itertools
import unittest

from decision_engine import MESSAGES, DecisionEngine, decide
from event_matrix import FIELDS


def check_system(system):
    labels = ('kernel', 'power', 'memory', 'storage', 'security-guardian')
    count = allowed = 0
    for values in itertools.product(*(FIELDS[name] for name in labels)):
        observed = dict(zip(labels, values))
        observed['system'] = system
        actual = decide(observed)
        kernel, power, memory, storage, service = values
        # Specify permission using a positive list, independently of hold reasons.
        permitted = (system == 'running' and kernel in ('expected', 'untracked')
                     and power == 'external' and memory == storage == 'available'
                     and service == 'monitoring')
        if (actual['facts'] != observed or (actual['mode'] == 'ready') != permitted
                or actual['optional_work'] != ('allow' if permitted else 'hold')
                or bool(actual['reasons']) == permitted
                or len(actual['reasons']) != len(set(actual['reasons']))
                or any(reason not in MESSAGES for reason in actual['reasons'])):
            raise AssertionError(observed)
        if system == 'stopping' and actual['mode'] != 'stopping':
            raise AssertionError(observed)
        if kernel == 'fallback' and 'fallback' not in actual['reasons']:
            raise AssertionError(observed)
        if service == 'failed' and 'security-guardian-failed' not in actual['reasons']:
            raise AssertionError(observed)
        count += 1
        if permitted:
            allowed += 1
    return count, allowed


class CompleteTable(unittest.TestCase):
    def test_all_eight_reading_sequences(self):
        steady = {'system': 'running', 'kernel': 'expected', 'power': 'external',
                  'memory': 'available', 'storage': 'available', 'security-guardian': 'monitoring'}
        for values in itertools.product((False, True), repeat=8):
            engine = DecisionEngine(confirm_start=True)
            consecutive = 0
            for available in values:
                consecutive = consecutive + 1 if available else 0
                current, event = engine.step(dict(steady, memory='available' if available else 'low'))
                if consecutive < 2:
                    self.assertEqual(current['optional_work'], 'hold')
                if consecutive >= 3:
                    self.assertEqual(current['optional_work'], 'allow')
                if event == 'resume':
                    self.assertTrue(consecutive >= 2)

    def test_all_states(self):
        results = [check_system(system) for system in FIELDS['system']]
        self.assertEqual(sum(count for count, _ in results), 8640)
        self.assertEqual(sum(allowed for _, allowed in results), 2)


if __name__ == '__main__':
    unittest.main()
