"""Data-only changes at the next observation boundary in a foreground watch."""

import json
import os
import stat


def validate(profile):
    if not isinstance(profile, dict) or set(profile) != {'interval', 'confirmations', 'max_age'}:
        raise ValueError('expected a complete profile')
    if not all(type(value) is int for value in profile.values()):
        raise ValueError('expected integer settings')
    interval = profile['interval']
    if (not 5 <= interval <= 3600 or profile['confirmations'] not in (2, 3)
            or not interval * 2 <= profile['max_age'] <= 7200):
        raise ValueError('profile out of range')
    return dict(profile)


def unique(pairs):
    output = {}
    for name, value in pairs:
        if name in output:
            raise ValueError('duplicate setting')
        output[name] = value
    return output


def read_profile(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o022 or info.st_size > 1024):
            raise ValueError('unexpected settings file')
        raw = stream.read(1025)
    if not raw or len(raw) > 1024:
        raise ValueError('unexpected settings length')
    return validate(json.loads(raw, object_pairs_hook=unique))


def select(previous, proposed, decision):
    """Hold a valid proposal until the entire preceding observation is ready."""
    candidate = validate(proposed)
    if candidate == previous:
        return previous, 'unchanged'
    if decision['optional_work'] != 'allow' or decision['facts']['security-guardian'] != 'monitoring':
        return previous, 'deferred'
    return candidate, 'applied'


def update(previous, path, decision):
    try:
        return select(previous, read_profile(path), decision)
    except (OSError, TypeError, ValueError, RecursionError):
        return previous, 'rejected'
