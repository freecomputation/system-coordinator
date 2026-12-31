"""system-coordinator schedules optional work from a fresh system snapshot."""

import argparse
import json
import os
import sys
import time

from decision_engine import MESSAGES, DecisionEngine, decide, kernel_state
from observations import boot_time, observe
from records import Journal
from event_matrix import ORIGINS, current as fresh, frame, pattern, snapshot
from tuning import update


def display(decision, event, as_json=False, when=None):
    if as_json:
        print(json.dumps({'event': event, 'time': when, **decision}, sort_keys=True), flush=True)
        return
    title = 'system-coordinator   %s   %s   optional work %s' % (
        decision['mode'], event, decision['optional_work'])
    print((when + '   ' if when else '') + title)
    print('  ' + '   '.join('%s %s' % item for item in decision['facts'].items()))
    for reason in decision['reasons']:
        print('  - ' + MESSAGES[reason])
    sys.stdout.flush()


def replay(stream, as_json):
    engine = DecisionEngine()
    for number in range(1, 4098):
        line = stream.readline(4097)
        if not line:
            break
        if number > 4096 or len(line) > 4096:
            raise ValueError('replay input exceeds limit')
        if not line.strip():
            continue
        current, event = engine.step(json.loads(line))
        if event:
            display(current, event, as_json)
    if engine.previous is None:
        raise ValueError('replay needs at least one snapshot')


def suspend_offset():
    """Linux boot time includes sleep. Monotonic time counts awake time."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def crossed_sleep(previous, current):
    return abs(current - previous) >= 1.0


def pause(seconds, offset):
    """Check two clocks while idle. Run no probes and write no heartbeats."""
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or crossed_sleep(offset, suspend_offset()):
            return
        time.sleep(min(5.0, remaining))


def sample(args, lifetime=None):
    before = suspend_offset()
    boot = boot_time()
    started = int(time.clock_gettime(time.CLOCK_BOOTTIME))
    record = frame(observe(args.expected, args.fallback), boot, started, lifetime or args.interval * 2)
    now = int(time.clock_gettime(time.CLOCK_BOOTTIME))
    if crossed_sleep(before, suspend_offset()):
        # A probe may have started on AC and finished on battery.
        record['facts'] = snapshot({})
    return record, fresh(record, boot, now)


def show_patterns(as_json):
    history = Journal.read()
    summary = pattern(history)
    if as_json:
        print(json.dumps({'origins': ORIGINS, 'history': summary}, sort_keys=True))
        return
    print('event-matrix   %d retained changes   %d observed boots' %
          (len(history), summary['boots']))
    for name, source in ORIGINS.items():
        print('  %-17s  %s' % (name, source))
    print('Boots with fallback %d   low memory %d   security-guardian unit failure %d' %
          (summary['fallback_boots'], summary['low_memory_boots'],
           summary['security_guardian_failure_boots']))


def coordinate(args, journal=None):
    waiting = journal is None
    engine = DecisionEngine(args.interval, confirm_start=waiting)
    profile = {'interval': args.interval, 'confirmations': 2, 'max_age': 7200}
    last_tuning = None
    stop = time.clock_gettime(time.CLOCK_BOOTTIME) + args.timeout
    offset = suspend_offset()
    while True:
        if waiting and time.clock_gettime(time.CLOCK_BOOTTIME) >= stop:
            return 1
        lifetime = min(profile['max_age'], 2 * max(engine.interval, engine.delay()))
        if journal:
            journal.check()
        record, facts = sample(args, lifetime)
        next_offset = suspend_offset()
        resumed = crossed_sleep(offset, next_offset)
        offset = next_offset
        current, event = engine.step(facts, record['boot'], record['at'], record['expires'],
                                     resumed=resumed)
        if args.tuning:
            profile, result = update(profile, args.tuning, current)
            if result != last_tuning and result != 'unchanged':
                print('system-coordinator tuning ' + result, file=sys.stderr, flush=True)
            last_tuning = result
            if result == 'applied':
                engine.interval = profile['interval']
                engine.confirmations = profile['confirmations']
                engine.quiet = 0
        if event and journal:
            record['facts'] = current['facts']
            record['remaining'] = current['remaining']
            when = journal.remember(record)
            if args.command != 'session':
                display(current, event, args.json, when)
        if current['mode'] == 'stopping':
            return 1 if waiting else 0
        delay = min(engine.delay(), profile['max_age'] // 2)
        # A slower schedule never extends an already observed sample.
        delay = min(delay, max(5, lifetime - 5))
        if resumed:
            delay = min(delay, 5)
        if waiting:
            remaining = stop - time.clock_gettime(time.CLOCK_BOOTTIME)
            if remaining <= 0:
                return 1
            if current['optional_work'] == 'allow' and not crossed_sleep(offset, suspend_offset()):
                return 0
            delay = min(delay, remaining)
        pause(delay, offset)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', nargs='?', default='status',
                        choices=('status', 'ready', 'wait', 'watch', 'session', 'history', 'event-matrix', 'replay'))
    parser.add_argument('--expected', help='exact release of the intended trial kernel')
    parser.add_argument('--fallback', help='exact release of the known fallback')
    parser.add_argument('--json', action='store_true', help='print one JSON object per event')
    parser.add_argument('--interval', type=int, default=30, help='watch interval in seconds')
    parser.add_argument('--timeout', type=int, default=1800, help='maximum wait in seconds')
    parser.add_argument('--tuning', help='watch a local JSON profile while running')
    args = parser.parse_args()
    if args.tuning and args.command != 'watch':
        parser.error('--tuning is available only with watch')
    if not 1 <= args.timeout <= 86400:
        parser.error('timeout must be between 1 and 86400 seconds')
    if not 5 <= args.interval <= 3600:
        parser.error('interval must be between 5 and 3600 seconds')
    if args.command in ('replay', 'history', 'event-matrix') and (args.expected or args.fallback):
        parser.error('recorded observations already contain the kernel comparison')
    try:
        kernel_state('validate', args.expected, args.fallback)
    except ValueError:
        parser.error('provide two distinct releases with --expected and --fallback')
    try:
        if args.command == 'replay':
            replay(sys.stdin, args.json)
        elif args.command == 'event-matrix':
            show_patterns(args.json)
        elif args.command == 'history':
            records = Journal.read()
            if not records and not args.json:
                print('No recorded decisions.')
            for row in records:
                display(decide(row['facts'], row['remaining']), 'recorded', args.json, row['time'])
        elif args.command in ('watch', 'session'):
            if os.geteuid() == 0:
                parser.error('watch runs as a regular user')
            with Journal(repair=args.command == 'session') as journal:
                return coordinate(args, journal)
        elif args.command == 'wait':
            return coordinate(args)
        else:
            _, facts = sample(args)
            current = decide(facts)
            if args.command == 'ready':
                return 0 if current['optional_work'] == 'allow' else 1
            display(current, 'current', args.json)
        return 0
    except KeyboardInterrupt:
        return 0 if args.command == 'session' else 130
    except BlockingIOError:
        print('The system-coordinator is already recording this account.', file=sys.stderr)
    except (OSError, TypeError, ValueError, RecursionError):
        print('system-coordinator could not read the input or maintain its local record.', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
