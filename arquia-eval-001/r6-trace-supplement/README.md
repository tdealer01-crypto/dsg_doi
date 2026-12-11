# DSG / ARQUÍA EVAL-001 — R6 trace supplement

This is an independently runnable **historical trace consistency checker**, not a DSG executable, a fresh candidate run, a cryptographic provenance attestation or a conformance certificate. It supplements the original evidence note; it does not satisfy the outstanding independently runnable DSG runtime request.

## Run

With Python 3 (standard library only), download the three files in this directory together, then run:

```sh
python3 verify_trace.py
```

Exit 0 checks the packaged trace digest and three reported classifications, not candidate conformance. The hard-stop observation is a failure, the finish authority is unproven, and the turn-cache denial does not prove prevention of an unobserved effect.

## Evidence scope

The machine-readable projection was checked against a retained synthetic report and a separately retrieved AWS CI log report from 10 December 2026. Their reported dispatch/effect boundaries matched. The original AWS probe invoked the actual private DSG Broker with synthetic providers, but the prior CI job retained no distributable executable artifact. No live provider effect is claimed. Receipt, planner and wake events were not fully exercised.

The observed signed finish policy field was false; there is no signed finish policy supplied. A policy issued now cannot retroactively establish authority at the historical event. The trace digest checks packaged bytes only, not independently authenticated provenance. No private implementation, test source, operational log, credentials or keys are included.

The original upstream suite remains pinned at 772b352e9c7429c7ceb6227b7faaa73dae266044. See the parent README for the upstream reproduction commands.

**Outstanding:** a disclosure-reviewed distributable DSG evaluation runtime, independently executed by the evaluator, and signed finish authority if such authority is claimed.
