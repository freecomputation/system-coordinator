"""A small private history. It never supplies inputs to live decisions."""

import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from event_matrix import FIELDS, frame
from self_repair import eligible, recover
from tuning import unique

LIMIT = 32
MAX_BYTES = 65536


def folder():
    selected = Path(os.environ.get('XDG_STATE_HOME', ''))
    base = selected if selected.is_absolute() else Path.home() / '.local' / 'state'
    return base / 'system-coordinator'


def read_records(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return []
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_size > MAX_BYTES):
            raise ValueError('unexpected history file')
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('oversized history')
    payload = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(payload, dict) or payload.get('format') != 1
            or not isinstance(payload.get('records'), list) or len(payload['records']) > LIMIT):
        raise ValueError('unexpected history format')
    result = []
    for row in payload['records']:
        if (not isinstance(row, dict) or set(row) != {'time', 'boot', 'at', 'expires', 'facts', 'remaining'}
                or not isinstance(row['time'], str)
                or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z',
                                    row['time'])):
            raise ValueError('unexpected history record')
        if (not isinstance(row['facts'], dict) or set(row['facts']) != set(FIELDS)
                or type(row['at']) is not int or type(row['expires']) is not int):
            raise ValueError('unexpected observation fields')
        valid = frame(row['facts'], row['boot'], row['at'], row['expires'] - row['at'])
        if type(row['remaining']) is not int or not 0 <= row['remaining'] <= 2:
            raise ValueError('invalid stability window')
        valid['remaining'] = row['remaining']
        valid['time'] = row['time']
        result.append(valid)
    return result


class Journal:
    def __init__(self, repair=False):
        self.repair = repair
        self.recovered = False

    @staticmethod
    def read():
        return read_records(folder() / 'history.json')

    def __enter__(self):
        root = folder()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = root.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077):
            raise ValueError('expected a private state directory')
        self.path = root / 'history.json'
        self.lock = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.records = self._read()
            self.signature = self._signature()
            return self
        except BaseException:
            os.close(self.lock)
            raise

    def _signature(self):
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            return None
        return info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size

    def _read(self):
        try:
            return read_records(self.path)
        except (ValueError, TypeError, RecursionError):
            if not self.repair or self.recovered:
                raise
            records = recover(self.path, read_records, self._restore, MAX_BYTES)
            self.recovered = True
            return records

    def check(self):
        if self.repair and self._signature() != self.signature:
            recovered = self.recovered
            records = self._read()
            if recovered == self.recovered and records != self.records:
                raise ValueError('history changed outside the coordinator')
            self.records = records
            self.signature = self._signature()

    def remember(self, record):
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        updated = (self.records + [dict(record, time=now)])[-LIMIT:]
        if self.repair and self.records:
            self._store(self.path.with_name('history.previous.json'), self.records)
        self._store(self.path, updated)
        self.records = updated
        self.signature = self._signature()
        return now

    def _restore(self, records):
        self._store(self.path, records)

    def _store(self, destination, records):
        if destination.is_symlink() or (
                destination.exists() and not eligible(destination.lstat(), os.geteuid(), MAX_BYTES)
                and destination != self.path):
            raise ValueError('unexpected journal destination')
        with tempfile.TemporaryDirectory(dir=self.path.parent) as temporary:
            path = Path(temporary) / 'history.json'
            with path.open('x', encoding='ascii') as output:
                os.fchmod(output.fileno(), 0o600)
                json.dump({'format': 1, 'records': records}, output, sort_keys=True)
                output.flush()
                os.fsync(output.fileno())
            os.replace(path, destination)
            os.fsync(self.lock)

    def __exit__(self, *args):
        os.close(self.lock)
