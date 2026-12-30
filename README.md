<div align="center">

# Queen

**System coordination for [Trinity GNU/Linux](https://github.com/freecomputation/trinity)**

[Try a replay](#try-a-replay) · [Matrix](trinity_matrix.py) · [Mind](mind.py) · [Live tuning](docs/operation.md#live-tuning) · [Reliability](docs/reliability.md)

</div>

Queen decides when optional work can proceed. She observes the running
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
| **Matrix** | Track where observations came from, age them out and count patterns across boots. |
| **Mind** | Weigh the current facts, explain every hold and require stable readings after an interruption. |
| **Queen** | Coordinate the wait, publish changes and keep a bounded local history. |
| [Noqed](https://github.com/freecomputation/noqed) | Supply the independent security assessment. Queen cannot clear its findings. |
| [King](https://github.com/freecomputation/king) | Own the kernel study. A trial compares two explicit release names. |

## On the workstation

```sh
./queen status
./queen watch
```

Use Ctrl+C to leave the foreground watch. Run `./queen history` to review
the last 32 changes or `./queen matrix` to see patterns by boot.
`./queen watch --json` emits one line when a decision or its evidence changes.

`./queen ready` gives a one-time answer. `./queen wait` waits through
interruptions and requires consecutive good readings. For example, in this
checkout, `./queen wait && make benchmark` defers the local benchmark until
conditions settle. The caller owns its workload. A readiness decision
confers no authority to install software or change protection.

See [operation](docs/operation.md) for limits, the Noqed interface and
live settings. See [reliability](docs/reliability.md) for the decision
table, fault cases and how to measure overhead on an X200.

This is a development preview. It installs no service and never changes the
bootloader, kernel, system units or Noqed state. [GNU AGPL v3](LICENSE).
