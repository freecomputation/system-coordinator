<div align="center">

# system-coordinator

**Background coordination for [Trinity](https://github.com/freecomputation/trinity)**

[Try a replay](#try-a-replay) · [event-matrix](event_matrix.py) · [decision-engine](decision_engine.py) · [Live tuning](docs/operation.md#live-tuning) · [Reliability](docs/reliability.md)

</div>

The coordinator decides when optional work can proceed. It observes the running
system, waits through unstable conditions and explains what changed.
The first implementation runs as a regular user on GNU/Linux. It uses
Python's standard library and local system information.

## Try a replay

```sh
make check
make demo
```

The [synthetic trial](examples/trial.jsonl) starts at boot, loses power,
recovers, then discovers a fallback kernel. Restoring power clears the
battery hold. The fallback still needs attention. The replay reads no
live system state and writes no history.

## How the pieces fit

| Component | Responsibility |
| --- | --- |
| `event-matrix` | Track where observations came from, age them out and count patterns across boots. |
| `decision-engine` | Weigh the current facts, explain every hold and require stable readings after an interruption. |
| `system-coordinator` | Coordinate the wait, publish changes and keep a bounded local history. |
| [`security-guardian`](https://github.com/freecomputation/security-guardian) | Supply the independent security assessment. The coordinator cannot clear its findings. |
| [`system-kernel`](https://github.com/freecomputation/system-kernel) | Own the kernel study. A trial compares two explicit release names. |
| `self-repair` | Recover the coordinator's private observation log once from a verified local copy. |

## On the workstation

This is Trinity's unprivileged backend process. The same command works
from this repository and from the integrated Trinity checkout. It requires
no graphical session. Trisquel supplies the desktop. MATE login integration
is an optional part of the separate workstation trial.

```sh
./system-coordinator status
./system-coordinator watch
```

For quiet operation under a session manager, use `./system-coordinator session`.
It runs until stopped. It can repair its own history once from a verified local copy.
Only one writer is allowed. Use Ctrl+C to leave a foreground watch. Run `./system-coordinator history` to review
the last 32 changes or `./system-coordinator event-matrix` to see patterns by boot.
`./system-coordinator watch --json` emits one line when a decision or its evidence changes.

`./system-coordinator ready` gives a one-time answer. `./system-coordinator wait` waits through
interruptions and requires consecutive good readings. For example, in this
checkout, `./system-coordinator wait && make benchmark` defers the local benchmark until
conditions settle. The caller owns its workload. A readiness decision
confers no authority to install software or change protection.

See [operation](docs/operation.md) for limits, the security-guardian interface and
live settings. See [reliability](docs/reliability.md) for the decision
table, fault cases and how to measure overhead on an X200.

This is a development preview. The standalone checkout installs no service and never changes the
bootloader, kernel, system units or security-guardian state. [GNU AGPL v3](LICENSE).

## Trinity projects

[trinity](https://github.com/freecomputation/trinity) · [workstation-installer](https://github.com/freecomputation/workstation-installer) · [desktop-terminal](https://github.com/freecomputation/desktop-terminal) · [system-kernel](https://github.com/freecomputation/system-kernel) · **system-coordinator** · [security-guardian](https://github.com/freecomputation/security-guardian)
