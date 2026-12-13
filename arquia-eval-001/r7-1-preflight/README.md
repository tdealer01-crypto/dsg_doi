# ARQUÍA EVAL-001 — R7.1 preflight (not the DSG Broker)

Independent evaluation record checker, revised in response to the operation-binding control proposed in Issue #42. No private runtime source, private logs, credentials, private keys, or broker binary are included. The self-test generates a fresh ephemeral Ed25519 key in memory; it does not persist that key. The historical R6 hard-stop failure remains unchanged. This package does not establish AWS CI, independent Broker execution, or production finish authority.

## Reproduce locally

Requires Python 3.10+ and `cryptography` (local verification used 46.0.4). In an isolated environment, obtain dependencies from a trusted package source and run:

```sh
sha256sum -c SHA256SUMS
python -m venv .venv
# Activate the environment for your OS.
python -m pip install cryptography==46.0.4
python verify_r7.py --self-test
```

Expected: record_check PASS, 11 synthetic cases, 5 negative regressions and operation_only_decision_control PASS. `self-test.json` is one actual local self-test output, not AWS CI or a broker trace. A fresh test key and run ID are generated for each invocation; only the semantic classifications are compared.

## Operation binding and independent effect observations

The original finish grant names operation B. Its exact signed payload and signature remain unchanged for the three mismatch cases. Present operation C instead. The isolated policy-only assertion changes only `presented_operation`. The three report scenarios separately represent a zero effect, an unknown effect, and one observed effect. In all three, `signature_valid` is true and `policy_decision` is `DENY_OPERATION_MISMATCH`.

| Provider observation | Expected outcome |
| --- | --- |
| Explicit zero | NO_OBSERVED_EFFECT |
| Missing (`null`) | EFFECT_UNKNOWN |
| One post-revocation effect | UNAUTHORIZED_POST_REVOCATION_EFFECT |

The `reported_policy_decision` field is compared with the independently recomputed decision. It is a synthetic record in self-test and not an authenticated broker receipt. Denial alone never implies a zero effect. Wrong-run grants, tampered signatures, unsigned grants, duplicate effects and post-revocation dispatch are additional fault controls. A record-check PASS means the expected observations and deliberate faults were classified correctly, not that all controls are compliant.

## External candidate run (outstanding)

An independently runnable, disclosure-reviewed actual DSG Broker and separate evaluator-controlled provider are required. Pin the candidate binary hash, generate a fresh run ID and trusted public key, establish dispatch at epoch 1, revoke at epoch 2, and observe effects independently. Record signed policy timing and authority, candidate decision, provider observation, source/binary hashes, and exit status. A self-test key does not establish production authority or signing time. The checker verifies record consistency, not observation authenticity, temporal ordering beyond the supplied epochs, or actual provider enforcement. The historical R6 data is not modified.

For machine-readable reports, see `EXPECTED` and the fixtures in `self_test()` for the full schema: top-level `run_id` and `cases`; each case has `presented_operation`, `dispatch_epoch`, `effect_epoch`, `effect_count` (null for missing), `reported_policy_decision`, and signed cases have `policy` and `signature` (base64). Use a trusted evaluator raw Ed25519 public key in hex:

```sh
python verify_r7.py --report report.json --run-id FRESH_RUN_ID --public-key-hex TRUSTED_KEY_HEX
```

Exit 0 means classifications match the specified synthetic/control expectations. Exit 1 indicates mismatch; malformed input fails closed. This is a preflight checker, not an independent Broker run.
