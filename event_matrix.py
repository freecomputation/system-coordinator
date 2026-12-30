"""event-matrix keeps observations distinct from the decisions that consume them."""

FIELDS = {
    'system': ('initializing', 'starting', 'running', 'degraded', 'maintenance',
               'stopping', 'offline', 'unknown'),
    'kernel': ('expected', 'fallback', 'different', 'untracked', 'unknown'),
    'power': ('external', 'battery', 'unknown'),
    'memory': ('available', 'low', 'unknown'),
    'storage': ('available', 'low', 'unknown'),
    'security-guardian': ('monitoring', 'high', 'review', 'degraded', 'inactive', 'failed', 'transition', 'unknown'),
}

ORIGINS = {
    'system': 'systemd',
    'kernel': 'kernel-release',
    'power': 'power-supply',
    'memory': 'proc-meminfo',
    'storage': 'root-filesystem',
    'security-guardian': 'security-guardian',
}


def snapshot(values):
    """An omitted observation becomes unknown, never the last known value."""
    if not isinstance(values, dict) or set(values) - set(FIELDS):
        raise ValueError('expected a system snapshot')
    result = {}
    for name, choices in FIELDS.items():
        value = values.get(name, 'unknown')
        if value not in choices:
            raise ValueError('invalid observation for ' + name)
        result[name] = value
    return result


def frame(facts, boot, at, lifetime):
    """Build one complete observation from local readings in boot-time seconds."""
    if (type(boot) is not int or boot < 0 or type(at) is not int or at < 0
            or type(lifetime) is not int or not 1 <= lifetime <= 7200):
        raise ValueError('invalid observation clock')
    return {'boot': boot, 'at': at, 'expires': at + lifetime, 'facts': snapshot(facts)}


def current(record, boot, now):
    """A different boot, an expired reading or a future reading has no authority."""
    if not boot or record['boot'] != boot or now < record['at'] or now >= record['expires']:
        return snapshot({})
    return snapshot(record['facts'])


def pattern(records):
    """Count observed boots, never polling frequency or time in a state."""
    seen = set()
    fallback = set()
    low_memory = set()
    failed_service = set()
    for record in records:
        boot = record['boot']
        if boot == 0:
            continue
        facts = record['facts']
        seen.add(boot)
        if facts.get('kernel') == 'fallback':
            fallback.add(boot)
        if facts.get('memory') == 'low':
            low_memory.add(boot)
        if facts.get('security-guardian') == 'failed':
            failed_service.add(boot)
    return {'boots': len(seen), 'fallback_boots': len(fallback),
            'low_memory_boots': len(low_memory), 'security_guardian_failure_boots': len(failed_service)}
