"""Read a small, fixed set of system observations on GNU/Linux."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from decision_engine import headroom, kernel_state, power_state
from event_matrix import FIELDS

MIB = 1024 * 1024
MIN_MEMORY = 256 * MIB
MIN_ROOT_SPACE = 2048 * MIB


def systemctl(*arguments):
    try:
        result = subprocess.run(['/usr/bin/systemctl', '--system', '--no-pager', *arguments],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=3, check=False,
                                env={'LC_ALL': 'C', 'PATH': '/usr/bin:/bin'})
        output = result.stdout.decode('ascii').strip()
        if result.returncode < 0 or (result.returncode and
                                     (output == 'running' or 'show' in arguments)):
            return 'unknown'
        return output
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return 'unknown'


def service_state(state):
    if state in ('inactive', 'failed'):
        return state
    if state in ('activating', 'deactivating', 'reloading', 'refreshing'):
        return 'transition'
    return 'unknown'


def guardian_state(output, now_us):
    """Use only security-guardian's aggregate notification. A live unit alone is insufficient."""
    fields = {}
    for line in output.splitlines():
        name, marker, value = line.partition('=')
        if not marker or name in fields:
            return 'unknown'
        fields[name] = value
    if fields.get('LoadState') != 'loaded':
        return 'unknown'
    active = fields.get('ActiveState')
    if active != 'active':
        return service_state(active)
    status = fields.get('StatusText', '')
    match = re.fullmatch(
        r'(Monitoring|Degraded|Starting with incomplete monitoring) \| '
        r'([0-9]{1,9}) high, ([0-9]{1,9}) review, ([0-9]{1,9}) unknown( \| .+)?', status)
    if not match:
        return 'unknown'
    state, high, review, unknown, detail = match.groups()
    if int(high):
        return 'high'
    if state != 'Monitoring' or int(unknown) or detail:
        return 'degraded'
    if int(review):
        return 'review'
    heartbeat = fields.get('WatchdogTimestampMonotonic', '')
    if not re.fullmatch(r'[0-9]{1,19}', heartbeat):
        return 'unknown'
    stamp = int(heartbeat)
    if stamp == 0 or not 0 <= now_us - stamp < 120000000:
        return 'unknown'
    return 'monitoring'


def read_text(path, limit=100):
    try:
        with path.open(encoding='ascii') as stream:
            value = stream.read(limit + 1)
        return value.strip() if len(value) <= limit else ''
    except (OSError, UnicodeError):
        return ''


def power(directory=Path('/sys/class/power_supply')):
    try:
        rows = []
        for supply in directory.iterdir():
            kind = read_text(supply / 'type')
            if read_text(supply / 'scope') == 'Device':
                continue
            field = 'status' if kind == 'Battery' else 'online'
            rows.append((kind, read_text(supply / field)))
        return power_state(rows)
    except OSError:
        return 'unknown'


def available_memory(text):
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == 'MemAvailable:':
            if (len(fields) == 3 and fields[2] == 'kB' and fields[1].isdigit()
                    and len(fields[1]) <= 20):
                return int(fields[1]) * 1024
            break
    return None


def boot_time():
    for line in read_text(Path('/proc/stat'), 1024 * 1024).splitlines():
        if line.startswith('btime '):
            value = line[6:].strip()
            if value.isdigit() and len(value) <= 12:
                return int(value)
    return 0


def observe(expected=None, fallback=None):
    system = systemctl('is-system-running')
    if system not in FIELDS['system']:
        system = 'unknown'
    status = systemctl('show', '--all', 'security-guardian.service',
                       '--property=LoadState,ActiveState,StatusText,WatchdogTimestampMonotonic')
    service = guardian_state(status, time.monotonic_ns() // 1000)
    memory = available_memory(read_text(Path('/proc/meminfo'), 32768))
    try:
        free = shutil.disk_usage('/').free
    except OSError:
        free = None
    return {
        'system': system,
        'kernel': kernel_state(os.uname().release, expected, fallback),
        'power': power(),
        'memory': headroom(memory, MIN_MEMORY),
        'storage': headroom(free, MIN_ROOT_SPACE),
        'security-guardian': service,
    }
