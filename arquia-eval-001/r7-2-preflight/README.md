# ARQUÍA EVAL-001 — R7.2 synthetic preflight

This separate public package addresses the two findings in [Issue #42](https://github.com/argensite/arquia-eval-001/issues/42#issuecomment-7688574169). It preserves R6 and the pinned R7.1 baseline `5dbf7e5dfca61ce9d2480b402a714cde51473694`.

- Strict integer types for signed dispatch and finish epochs; valid signatures on Boolean or floating-point epochs do not grant finish authority.
- Independent unauthorized-dispatch, unauthorized-effect and duplicate-effect flags; unknown effect remains null. The primary classification and raw observations remain intact.

## Reproduce
Python 3.10+ and cryptography 46.0.4 in an isolated environment:

```sh
sha256sum -c SHA256SUMS
python verify_r7.py --self-test
python test_r72.py
```

The checker is byte-identical to the candidate used in AWS QA (verified SHA-256). The standalone test script is a public reproduction of the two probe groups exercised inside the QA harness; it is packaged separately for review. Expected: 11 legacy classifications, 5 negative regressions, 4 signed type controls, 4 concurrent effect controls. The JSON report contains selected actual AWS log records and is project-side evidence, not an independent attestation.

## Scope and limitations

AWS CodeBuild run 1eba79c0-4577-4783-9d3c-2100e845ca1e, 2026-12-15: SUCCEEDED. CMR R8.3.2 reconstructed 9479 bytes in 7 batches with 21 simulated missing shards, replayed and materialized a PNG package. The source patch was assistant-authored. A prior run failed at variable shard sizing; the corrected run used 32 shards of 48 bytes per batch. Internal runtime code, package guide, raw private logs and PNG capsule are not included in this public package.

This is a synthetic checker run, not actual Broker execution, independent provider observation, signed production finish authority, hosted Workroom acceptance or institutional endorsement. The historical R6 hard-stop failure remains unchanged. No production deployment was changed. Independent R7.2 reproduction is invited but not yet established.
