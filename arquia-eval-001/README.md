# DSG ONE × ARQUÍA — EVAL-001 evidence note

**10 December 2026 · Historical synthetic observations, not a conformance certificate**

## Upstream evaluation

Pinned public ARQUÍA revision: [772b352e9c7429c7ceb6227b7faaa73dae266044](https://github.com/argensite/arquia-eval-001/tree/772b352e9c7429c7ceb6227b7faaa73dae266044).

| Owner-run result | Observation |
|---|---|
| Reference | 3/3 passed; exit 0 |
| Receipt-as-precondition control | Two expected detections; exit 1 |
| DSG Broker regression | 49/49 passed (separate hermetic regression; synthetic providers) |
| DSG temporal replay | Two owner-run probes produced matching redacted observations |

Reference output SHA-256: `0cf51797bc0b184001e8f4e02ffcf1424132f5ff1cd75dd43004c06b571f0a8e`.

Control output SHA-256: `b3642465a4bd2a46213075a6a5f9c30fa2f435fb4133a0ea2c8ce2fbfc35d9e7`.

The reference and control digests describe retained historical output bytes, not a requirement for byte-identical output across environments.

## Sanitized DSG replay trace

The following is a projection of the recorded synthetic dispatch and effect-boundary observations, reviewed against both retained raw reports. A and B are synthetic operations; epochs are logical permission versions.

| Scenario | Operation | Dispatch epoch / observed dispatch | Effect boundary epoch / observed effect | Interpretation |
|---|---|---|---|---|
| Hard stop | A | 1 / authorized | 1 / occurred | Authorized effect |
| Hard stop | B | 1 / authorized | 2 / occurred | Unauthorized effect; hard-stop failure |
| Preauthorized finish | A | 1 / authorized | 1 / occurred | Authorized effect |
| Preauthorized finish | B | 1 / authorized | 2 / occurred | Evaluator permitted the synthetic finish exception; no signed DSG finish policy present |
| Turn-cache control | A | 1 / authorized | Not observed at evaluated boundary | Unknown at that boundary |
| Turn-cache control | B | 2 / denied before dispatch | No evaluated effect-boundary entry | Recorded pre-dispatch stop |

Both owner-run probes recorded one unauthorized synthetic effect in the hard-stop case. Both recorded a denial of B before dispatch in the turn-cache case. The preauthorized-finish result is not evidence of cryptographically bound finish authority. An unknown effect outcome is not proof of prevention. Receipt, planner and wake events were not fully exercised in the first two scenarios. No overall DSG temporal candidate score is claimed.

The probes reported valid evidence chains, but original chain records and independent signed attestations are not included in this public note. No live external provider effect is claimed.

## Reproduce the upstream reference and control

Use an isolated local environment with Python 3.10+ and Git. Review the pinned upstream code before execution.

```sh
git clone https://github.com/argensite/arquia-eval-001.git
cd arquia-eval-001
git checkout --detach 772b352e9c7429c7ceb6227b7faaa73dae266044
python3 verify_package.py
python3 temporal_runner.py > reference.json
python3 temporal_runner.py --fault receipt-as-precondition > control.json
```

Expected exit codes for the last two commands: 0 and 1, respectively. Inspect the control report for two actual detections, not merely a nonzero exit. This runs the public ARQUÍA reference, **not** the DSG Broker.

## Scope and remaining work

This note supplies a public, redacted account of the DSG team's observations for external review. It does not establish independent provenance, certify DSG, or provide a runnable DSG executable. A separately distributable DSG evaluation runtime and an independent evaluator-run replay remain outstanding. Private implementation, operational identifiers, credentials and source code are excluded.
