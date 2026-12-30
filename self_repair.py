"""self-repair restores only the coordinator's own bounded, private observation history."""

import os
import stat


def eligible(info, owner, maximum):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == owner and info.st_nlink == 1
            and info.st_mode & 0o077 == 0 and 0 <= info.st_size <= maximum)


def recover(path, read, replace, maximum):
    """Keep the original for diagnosis. Never retry twice or repair other files."""
    if path.name != 'history.json':
        raise ValueError('unexpected recovery target')
    backup = path.with_name('history.previous.json')
    saved = path.with_name('history.damaged.json')
    for candidate in (path, backup):
        if not eligible(candidate.lstat(), os.geteuid(), maximum):
            raise ValueError('unexpected recovery input')
    previous = read(backup)
    if not previous:
        raise ValueError('no previous observation')
    # An existing quarantine blocks a second repair. The caller holds the writer lock.
    os.link(path, saved, follow_symlinks=False)
    replace(previous)
    if read(path) != previous:
        raise ValueError('observation recovery check failed')
    return previous
