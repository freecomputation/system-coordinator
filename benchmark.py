#!/usr/bin/env python3
"""Local Linux costs for decision-engine and, optionally, system-coordinator's read-only system probes."""

import argparse
import json
import resource
import statistics
import time

from decision_engine import DecisionEngine
from observations import observe

READY = {'system': 'running', 'kernel': 'untracked', 'memory': 'available',
         'power': 'external', 'storage': 'available', 'security-guardian': 'monitoring'}
SCENARIO = (READY, dict(READY, memory='low'), READY, READY, READY)


def cpu():
    total = 0
    for target in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN):
        costs = resource.getrusage(target)
        total += costs.ru_utime + costs.ru_stime
    return total


def benchmark(live_seconds):
    engine = DecisionEngine()
    costs = []
    for _ in range(200):
        start = time.perf_counter_ns()
        for index in range(100):
            engine.step(SCENARIO[index % len(SCENARIO)])
        costs.append((time.perf_counter_ns() - start) / 100)
    report = {
        'synthetic_decisions': 20000,
        'median_ns_per_decision': round(statistics.median(costs)),
        'p95_ns_per_decision': round(sorted(costs)[189]),
    }
    if live_seconds:
        engine = DecisionEngine()
        samples = []
        start_cpu = cpu()
        start = time.monotonic()
        deadline = start + live_seconds
        while time.monotonic() < deadline:
            began = time.perf_counter_ns()
            engine.step(observe())
            samples.append((time.perf_counter_ns() - began) / 1000000)
            delay = max(0, min(engine.delay(), deadline - time.monotonic()))
            time.sleep(delay)
        elapsed = time.monotonic() - start
        report.update(probe_count=len(samples), elapsed_s=round(elapsed, 3),
                      median_probe_ms=round(statistics.median(samples), 3),
                      max_probe_ms=round(max(samples), 3),
                      cpu_percent_one_core=round((cpu() - start_cpu) * 100 / elapsed, 4))
    report['peak_process_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-seconds', type=int, default=0,
                        help='also sample this machine for 60 to 3600 seconds')
    args = parser.parse_args()
    if args.live_seconds and not 60 <= args.live_seconds <= 3600:
        parser.error('use 60 to 3600 seconds')
    print(json.dumps(benchmark(args.live_seconds), sort_keys=True, indent=2))
