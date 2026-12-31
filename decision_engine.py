"""Decision rules for system-coordinator. No I/O, privileged operations or stored authority."""

from event_matrix import snapshot

MESSAGES = {
    'settling': 'Waiting for consecutive good observations before resuming.',
    'shutdown': 'The system is stopping. Finish work already in progress.',
    'startup': 'Wait for the system to finish starting.',
    'maintenance': 'The system is in rescue or emergency mode.',
    'degraded': 'The system manager reports failed units.',
    'system-unknown': 'System readiness is unavailable.',
    'fallback': 'The fallback kernel booted. Review the trial in the recovery-manager block.',
    'different': 'The running release matches neither trial entry.',
    'kernel-unknown': 'The kernel release could not be checked.',
    'battery': 'Defer optional work until external power returns.',
    'power-unknown': 'External power could not be confirmed.',
    'memory-low': 'Available memory is below the observation threshold.',
    'memory-unknown': 'Available memory could not be measured.',
    'storage-low': 'Free space on the root filesystem is low.',
    'storage-unknown': 'Free space on the root filesystem is unknown.',
    'security-guardian-high': 'security-guardian reports a high finding. Check its report.',
    'security-guardian-review': 'security-guardian has findings to review.',
    'security-guardian-degraded': 'security-guardian reports incomplete monitoring or unknown findings.',
    'security-guardian-inactive': 'The security-guardian service is inactive.',
    'security-guardian-failed': 'The security-guardian service failed. Review its own report.',
    'security-guardian-transition': 'Wait for the security-guardian service to settle.',
    'security-guardian-unknown': 'The security-guardian service state is unavailable.',
}


def decide(values, remaining=0):
    facts = snapshot(values)
    state = facts['system']
    reasons = []
    if state == 'stopping':
        reasons.append('shutdown')
    elif state in ('initializing', 'starting'):
        reasons.append('startup')
    elif state in ('degraded', 'maintenance'):
        reasons.append(state)
    elif state != 'running':
        reasons.append('system-unknown')

    if facts['kernel'] in ('fallback', 'different'):
        reasons.append(facts['kernel'])
    elif facts['kernel'] == 'unknown':
        reasons.append('kernel-unknown')
    if facts['power'] != 'external':
        reasons.append('battery' if facts['power'] == 'battery' else 'power-unknown')
    for resource in ('memory', 'storage'):
        if facts[resource] != 'available':
            reasons.append(resource + '-' + facts[resource])
    if facts['security-guardian'] != 'monitoring':
        reasons.append('security-guardian-' + facts['security-guardian'])

    if type(remaining) is not int or remaining < 0 or remaining > 2:
        raise ValueError('invalid stability window')
    if remaining and not reasons:
        reasons.append('settling')

    if state == 'stopping':
        mode = 'stopping'
    elif state in ('initializing', 'starting'):
        mode = 'starting'
    elif state == 'maintenance' or facts['kernel'] in ('fallback', 'different'):
        mode = 'recovery'
    elif state == 'degraded' or facts['security-guardian'] in ('high', 'review', 'degraded', 'inactive', 'failed'):
        mode = 'review'
    elif any(item.endswith('-unknown') for item in reasons):
        mode = 'observing'
    elif reasons:
        mode = 'waiting'
    else:
        mode = 'ready'
    return {'mode': mode, 'optional_work': 'hold' if reasons else 'allow',
            'reasons': reasons, 'remaining': remaining, 'facts': facts}


def transition(previous, current):
    """Select an event only when the observed decision or its basis changed."""
    if previous == current:
        return None
    if previous is None:
        return 'observed'
    if previous['optional_work'] != current['optional_work']:
        return 'resume' if current['optional_work'] == 'allow' else 'defer'
    return 'update'


def kernel_state(release, expected=None, fallback=None):
    if not release:
        return 'unknown'
    if expected is None and fallback is None:
        return 'untracked'
    if not expected or not fallback or expected == fallback:
        raise ValueError('a trial requires two distinct kernel releases')
    if release == expected:
        return 'expected'
    if release == fallback:
        return 'fallback'
    return 'different'


def power_state(supplies):
    """An online input or a charging battery confirms external power."""
    discharging = False
    charging = False
    online = False
    for kind, state in supplies:
        if kind == 'Battery':
            if state == 'Charging':
                charging = True
            if state == 'Discharging':
                discharging = True
        elif kind in ('Mains', 'USB', 'USB_C', 'USB_PD', 'Wireless') and state == '1':
            online = True
    if discharging:
        return 'unknown' if charging or online else 'battery'
    return 'external' if charging or online else 'unknown'


def headroom(value, minimum):
    if value is None or value < 0:
        return 'unknown'
    return 'available' if value >= minimum else 'low'


class DecisionEngine:
    """React immediately to a hold. Require stability before a restart."""

    def __init__(self, interval=30, confirm_start=False):
        self.interval = interval
        self.confirm_start = confirm_start
        self.confirmations = 2
        self.reset()

    def reset(self):
        self.previous = None
        self.clear = 0
        self.recent = []
        self.quiet = 0
        self.needs_confirmation = self.confirm_start
        self.boot = None
        self.expires = None

    def step(self, values, boot=0, at=None, expires=None, *, resumed=False):
        expired = at is not None and self.expires is not None and at >= self.expires
        if self.boot != boot or expired or resumed:
            self.reset()
            self.boot = boot
            if expired or resumed:
                self.needs_confirmation = True
        self.expires = expires
        raw = decide(values)
        good = raw['optional_work'] == 'allow'
        self.recent = (self.recent + [good])[-8:]
        if not good:
            self.clear = 0
            self.needs_confirmation = True
        elif self.needs_confirmation:
            self.clear += 1
            changes = sum(a != b for a, b in zip(self.recent, self.recent[1:]))
            required = 3 if changes >= 3 else self.confirmations
            if self.clear < required:
                raw = decide(values, required - self.clear)
            else:
                self.needs_confirmation = False
        event = transition(self.previous, raw)
        self.quiet = self.quiet + 1 if event is None else 0
        self.previous = raw
        return raw, event

    def delay(self):
        """Poll less often when quiet. Confirm recovery promptly."""
        if self.previous and self.previous['remaining']:
            return min(self.interval, 5)
        multiple = 4 if self.quiet >= 12 else 2 if self.quiet >= 4 else 1
        return min(self.interval * multiple, max(120, self.interval))
