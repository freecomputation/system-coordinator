"""A small private history. It never supplies inputs to live decisions."""

import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from trinity_matrix import frame

LIMIT = 32
MAX_BYTES = 65536


def folder():
    selected = Path(os.environ.get('XDG_STATE_HOME', ''))
    base = selected if selected.is_absolute() else Path.home() / '.local' / 'state'
    return base / 'queen'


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
    payload = json.loads(raw)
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
        valid = frame(row['facts'], row['boot'], row['at'], row['expires'] - row['at'])
        if type(row['remaining']) is not int or not 0 <= row['remaining'] <= 2:
            raise ValueError('invalid stability window')
        valid['remaining'] = row['remaining']
        valid['time'] = row['time']
        result.append(valid)
    return result


class Journal:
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
            self.records = read_records(self.path)
            return self
        except BaseException:
            os.close(self.lock)
            raise

    def remember(self, record):
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        updated = (self.records + [dict(record, time=now)])[-LIMIT:]
        with tempfile.TemporaryDirectory(dir=self.path.parent) as temporary:
            path = Path(temporary) / 'history.json'
            with path.open('x', encoding='ascii') as output:
                os.fchmod(output.fileno(), 0o600)
                json.dump({'format': 1, 'records': updated}, output, sort_keys=True)
                output.flush()
                os.fsync(output.fileno())
            os.replace(path, self.path)
            os.fsync(self.lock)
        self.records = updated
        return now

    def __exit__(self, *args):
        os.close(self.lock)
