# Reliability checks

`make check` runs the offline unit and command-line suite. It requires
Python 3 on GNU/Linux. The tests use synthetic observations, a temporary
state directory and local subprocesses. No system services are changed.

| Coverage | Question |
| --- | --- |
| [State table](../test_table.py) | Across 8,640 combinations, can anything outside the two permitted cases start optional work? |
| [Sequences](../test_table.py) | Across 256 eight-sample memory sequences, can one good reading release a held job? |
| [Observations](../test_decisions.py) | Can missing data, a stale boot, a service failure or a conflicting supply reading disappear? |
| [Tuning](../test_tuning.py) | Can an incomplete profile change part of the running policy? |
| [Suspend](../test_suspend.py) | Does a wakeup invalidate partial samples and require fresh confirmation without idle heartbeats? |
| [Runtime](../test_runtime.py) | Do replay, journal replacement, locking, input limits and error reporting work on the target? |

The single-sample table has two permitted states because trials can be
absent or match the intended release. All other conditions have to agree
in either case. A continuous wait adds stability checks. The table covers
the defined inputs. New sensors, transitions and failures need their own
tests.

## Measure the X200

Run `make benchmark` for 200 batches of 100 synthetic decisions. The
median and 95th percentile are calculated over batch averages. They do
not include system probes. For a separate quiet-system measurement use

```sh
python3 -B benchmark.py --live-seconds 600
```

Record the kernel, Python version, power state, workload and interval
privately. Repeat at least three times on AC and again on battery. Compare
the same workload with `system-coordinator` stopped. The live test reports probe latency,
sample count, CPU cost as a percentage of one core including waited-for
children and the Python process's peak resident memory. It omits journal
writes. Measure an actual foreground watch separately before shipping.
Include startup, suspend, power changes and fallback boot in the field
trial. Never describe synthetic or VM timings as X200 measurements.

## Qualification

Before any service rollout, compare each observation with its owning
component. Test an unavailable system bus, delayed watchdog, failed security-guardian
collector, missing AC sensor, suspend between confirmations, disk pressure
and a read-only state directory. Verify that a previous hold is still
explained and that unavailable observations stay unknown. Run the full
native suite and record any skipped checks. No hardware qualification is
claimed by this source preview.
