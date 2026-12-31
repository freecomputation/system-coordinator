# Operating system-coordinator

## Scope

The foreground process observes systemd, the running kernel release, power,
available memory, root filesystem space and the existing security-guardian service.
It sends no network requests and launches no workload. It exposes a decision
to cooperative callers through exit status and a JSON stream. A running
job needs its own checkpoint and resume support before it can follow that
stream. The coordinator never suspends another process by force.

| Command | Effect |
| --- | --- |
| `status` | Read a fresh snapshot and show every reason. |
| `ready` | Return 0 when conditions allow optional work, 1 on hold. |
| `wait` | Require a stable start. Return 1 on shutdown or timeout. |
| `watch` | Record changes in the foreground and stop on shutdown or Ctrl+C. |
| `session` | Quiet login mode with bounded repair of the coordinator's own history. |
| `history` | Show recorded observations under the current rules. |
| `event-matrix` | Count distinct observed boots with fallback, low memory or a failed security-guardian unit. |
| `replay` | Read synthetic snapshots from standard input without touching the machine. |

The replay format uses `security-guardian` for the service observation.
See [the sample stream](../examples/trial.jsonl) for all six fields.

Use `--json` for machine-readable status, watch, history, event-matrix or replay.
A command error returns 2. An interrupted watch returns 130. The default
interval is 30 seconds and the default wait timeout is 1800 seconds. A
probe in progress can take a few seconds to return. Set `--interval` or
`--timeout` in seconds when needed.

## Where a decision comes from

The `event-matrix` block starts each observation with fresh values. It identifies a boot by
the local [kernel boot time](https://docs.kernel.org/filesystems/proc.html)
and ages readings using the Linux boot clock, which includes suspend.
A missing boot time, an expired sample or an observation from another boot
yields unknowns. A clock correction may affect counts by boot. Historical
snapshots never supply a current permission.

By default no kernel trial is in progress. To track one, pass both
`--expected RELEASE` and `--fallback RELEASE`, using the exact release
strings of the two installed kernels. A string match tells you which
release name is running. It cannot authenticate a binary or promote a
trial. A fallback or unexpected release holds work for recovery review.

The `decision-engine` block waits through startup, shutdown, degraded operation, missing evidence
and resource pressure. The preview holds optional work on battery, below
256 MiB available memory or below 2 GiB free on the root filesystem.
External power needs affirmative evidence from the
[power supply class](https://docs.kernel.org/power/power_supply_class.html).
Machines without a power sensor may remain on hold. These are conservative
starting values for optional jobs. Check each job's own requirements.

security-guardian supplies its [aggregate report](https://github.com/freecomputation/security-guardian/blob/1d89f43e64b914f1805a9613a5c23706151638ac02d12b185d1bc5ee3eade6c3/security_guardian/daemon.py)
through `security-guardian.service`. The coordinator reads the loaded unit's active state, status text
and [watchdog timestamp](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.systemd1.html).
High, review, unknown or degraded results hold work. So do a missing,
malformed, future or stale heartbeat and an unrecognized status. The 120
second limit matches the [referenced security-guardian unit](https://github.com/freecomputation/security-guardian/blob/1d89f43e64b914f1805a9613a5c23706151638ac02d12b185d1bc5ee3eade6c3/security_guardian/units.py).
A heartbeat indicates liveness. It cannot date individual findings, prove
integrity or replace a security-guardian review. The coordinator does not rescan, enroll, repair
or restart security-guardian.

## Live tuning

The `decision-engine` block stops allowing optional work on the first adverse observation. It
requires two consecutive good samples before resuming, or three after
repeated changes within the last eight samples. During stable conditions
it reduces polling. It checks recovery more promptly.

On Linux the coordinator compares boot time with awake time. A difference
of at least one second across samples restarts confirmation, even if the
previous sample has yet to expire. A probe interrupted by sleep contributes
six unknowns. During long idle intervals only the two clocks are checked
every five seconds. No extra service requests or journal entries are needed.
An active probe may take additional time. See the [Python clock definitions](https://docs.python.org/3/library/time.html#time.CLOCK_BOOTTIME).

For an optional live experiment, start a foreground watch with
`./system-coordinator watch --tuning examples/tuning.json`. Use a private, user-owned
regular file for your own settings. A complete [profile](../examples/tuning.json)
can be replaced while the process runs.

| Key | Limits |
| --- | --- |
| `interval` | Base interval, 5 to 3600 seconds |
| `confirmations` | Two or three good samples |
| `max_age` | Maximum observation lifetime, at least twice the interval and at most 7200 seconds |

The coordinator reads the whole profile at an observation boundary. Missing, duplicate
or unexpected fields reject it. A pending hold defers a valid change. A
rejected or deferred change leaves all prior settings in place. Restore the
previous valid file to revert at the next ready observation or stop the watch
and restart with defaults. A profile contains data only. It cannot name a
command, weaken security-guardian or select a kernel.

A live profile can change the coordinator's schedule, the number of
confirmations and the maximum age of an observation. Other components need their own tested support.
A full kernel replacement still requires a controlled boot. Selected changes
may be possible with a compatible [kernel livepatch](https://docs.kernel.org/livepatch/livepatch.html).
No such patch is included or applied here.

## Local records

Watch and session mode write a journal. It keeps at most 32 changed observations under
`$XDG_STATE_HOME/system-coordinator` or `~/.local/state/system-coordinator` using a private directory,
one writer and atomic replacement. The journal contains times, boot times,
coarse states and remaining confirmation counts. It omits raw service text,
kernel release strings and device names. Keep it private. A manual watch stops at invalid history and preserves the original.
Status and wait use independent live readings.

## Automatic recovery

In session mode the coordinator keeps the previous validated record in
`history.previous.json`. The `self-repair` block checks the file
only after damage is detected. It accepts private, single-link regular files
owned by the same user. It preserves a damaged original as
`history.damaged.json`, restores the previous record atomically and reads it
back. No stored record is accepted as a live observation.

An absent or invalid checkpoint, an existing quarantine, a repeated failure
or a different valid history appearing during the session stops recovery.
There is no retry loop. security-guardian references, kernel files, packages, user
documents and system settings are outside this repair. A journal is a
convenience for diagnosis and cannot prove integrity against another writer
with the same account.
