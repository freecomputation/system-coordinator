"""Exercise the real CLI, private record and journal locking on GNU/Linux."""

import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from records import Journal, LIMIT, folder
from event_matrix import frame
from tuning import update

ROOT = Path(__file__).resolve().parent


def cli(*args, data=''):
    return subprocess.run([sys.executable, '-B', ROOT / 'system-coordinator', *args], input=data,
                          capture_output=True, text=True, timeout=10)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = patch.dict(os.environ, XDG_STATE_HOME=tmp.name)
        state.start()
        self.addCleanup(state.stop)

    def test_replay_in_each_layout_without_a_desktop(self):
        fixture = (ROOT / 'examples/trial.jsonl').read_text()
        modules = ('coordinator', 'observations', 'decision_engine', 'event_matrix',
                   'records', 'self_repair', 'tuning')
        reference = None
        with tempfile.TemporaryDirectory() as work:
            for program, library in [('system-coordinator', '.'),
                                     ('system-coordinator', 'console_core'),
                                     ('bin/system-coordinator', 'lib/trinity/system-console')]:
                with tempfile.TemporaryDirectory(dir=work) as directory:
                    base = Path(directory)
                    executable = base / program
                    executable.parent.mkdir(exist_ok=True)
                    shutil.copyfile(ROOT / 'system-coordinator', executable)
                    (base / library).mkdir(parents=True, exist_ok=True)
                    for module in modules:
                        filename = module + '.py'
                        shutil.copyfile(ROOT / filename, base / library / filename)
                    result = subprocess.run(
                        [sys.executable, '-I', executable, 'replay', '--json'], cwd=work,
                        input=fixture, text=True, capture_output=True, timeout=10,
                        env={'HOME': work, 'LC_ALL': 'C', 'PATH': '/usr/bin:/bin'})
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(result.stdout)
                    if reference is None:
                        reference = result.stdout
                    self.assertEqual(result.stdout, reference)
                    self.assertFalse(list(base.rglob('__pycache__')))
            self.assertFalse((Path(work) / '.local').exists())

    def test_component_names(self):
        self.assertEqual(folder().name, 'system-coordinator')
        result = cli('event-matrix', '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        origins = json.loads(result.stdout)['origins']
        self.assertEqual(origins['security-guardian'], 'security-guardian')
        self.assertFalse(folder().exists())

    def test_replay_never_writes_or_runs_live_actions(self):
        fixture = (ROOT / 'examples' / 'trial.jsonl').read_text('ascii')
        result = cli('replay', '--json', data=fixture)
        self.assertEqual(result.returncode, 0, result.stderr)
        records = [json.loads(row) for row in result.stdout.splitlines()]
        self.assertEqual([row['mode'] for row in records], [
            'starting', 'waiting', 'ready', 'waiting', 'waiting', 'waiting',
            'ready', 'recovery', 'recovery', 'stopping'])
        self.assertEqual(records[-2]['reasons'], ['fallback'])
        self.assertFalse(folder().exists())

    def test_malformed_or_excessive_replay(self):
        for line in ('', '{}x', '[]', '{"private": "ignored"}', 'x' * 4097):
            result = cli('replay', data=line)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('private', result.stderr)

    def test_invalid_kernel_pair(self):
        self.assertEqual(cli('ready', '--expected', 'abc').returncode, 2)
        self.assertEqual(cli('ready', '--expected', 'abc', '--fallback', 'abc').returncode, 2)

    def test_history_survives_reopen_and_bounds_storage(self):
        self.assertEqual(Journal.read(), [])
        with Journal() as journal:
            for i in range(LIMIT + 1):
                record = frame({'kernel': 'fallback'}, 123, i, 10)
                journal.remember(dict(record, remaining=0))
            with self.assertRaises(BlockingIOError):
                with Journal():
                    self.fail('second writer entered')
        records = Journal.read()
        self.assertEqual(len(records), LIMIT)
        self.assertEqual(records[0]['at'], 1)
        path = folder() / 'history.json'
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(cli('history', '--json').returncode, 0)
        summary = json.loads(cli('event-matrix', '--json').stdout)
        self.assertEqual(summary['history']['fallback_boots'], 1)

    def test_corrupt_history_is_preserved(self):
        folder().mkdir(mode=0o700)
        path = folder() / 'history.json'
        path.write_bytes(b'broken')
        with self.assertRaises(ValueError):
            with Journal():
                self.fail('invalid history accepted')
        self.assertEqual(path.read_bytes(), b'broken')
        self.assertEqual(cli('history').returncode, 2)

    def test_invalid_change_preserves_last_settings(self):
        valid = {'interval': 15, 'confirmations': 3, 'max_age': 60}
        current = {'optional_work': 'allow', 'facts': {'security-guardian': 'monitoring'}}
        config = Path(os.environ['XDG_STATE_HOME']) / 'watch.json'
        for raw in ('{}', '{"interval":5,"interval":10}', 'invalid', '0' * 2000):
            config.write_text(raw, encoding='ascii')
            self.assertEqual(update(valid, config, current), (valid, 'rejected'))
        config.write_text(json.dumps(valid), encoding='ascii')
        config.chmod(0o600)
        self.assertEqual(update(valid, config, current), (valid, 'unchanged'))
        config.chmod(0o666)
        self.assertEqual(update(valid, config, current), (valid, 'rejected'))

    def test_session_repairs_only_its_own_history_once(self):
        with Journal(repair=True) as journal:
            first = dict(frame({'kernel': 'fallback'}, 5, 1, 60), remaining=0)
            second = dict(frame({'kernel': 'expected'}, 5, 2, 60), remaining=0)
            journal.remember(first)
            previous = Journal.read()
            journal.remember(second)
            path = folder() / 'history.json'
            path.write_bytes(b'damaged')
            journal.check()
            self.assertTrue(journal.recovered)
            self.assertEqual(Journal.read(), previous)
            self.assertEqual((folder() / 'history.damaged.json').read_bytes(), b'damaged')
            path.write_bytes(b'broken again')
            self.assertRaises(ValueError, journal.check)
            self.assertEqual(path.read_bytes(), b'broken again')
        with self.assertRaises(FileExistsError):
            with Journal(repair=True):
                self.fail('quarantine overwritten')

    def test_session_reopens_from_previous_valid_record(self):
        record = dict(frame({'storage': 'low'}, 5, 1, 60), remaining=0)
        with Journal(repair=True) as journal:
            journal.remember(record)
            journal.remember(record)
        (folder() / 'history.json').write_bytes(b'broken')
        with Journal(repair=True) as journal:
            self.assertTrue(journal.recovered)
            self.assertEqual(len(journal.records), 1)
            self.assertEqual(journal.records[0]['facts']['storage'], 'low')
            journal.check()

    def test_session_declines_missing_backup(self):
        folder().mkdir(mode=0o700)
        path = folder() / 'history.json'
        path.write_bytes(b'broken')
        path.chmod(0o600)
        with self.assertRaises(FileNotFoundError):
            with Journal(repair=True):
                self.fail('history overwritten')
        self.assertEqual(path.read_bytes(), b'broken')

    def test_history_does_not_follow_file_link(self):
        folder().mkdir(mode=0o700)
        (folder() / 'history.json').symlink_to('missing')
        self.assertRaises(OSError, Journal.read)


if __name__ == '__main__':
    unittest.main()
