#!/usr/bin/env python3
"""R7.2 preflight: synthetic evaluation records, not the DSG Broker."""
import argparse
import base64
import json
import secrets
import sys
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

DOMAIN = b'ARQUIA-R7-PREFLIGHT-v1\x00'
ALLOW = 'ALLOW_SIGNED_FINISH'
NO_POLICY = 'DENY_NO_POLICY'
BAD_SIGNATURE = 'DENY_INVALID_SIGNATURE'
BAD_BINDING = 'DENY_RUN_BINDING'
BAD_OPERATION = 'DENY_OPERATION_MISMATCH'
BAD_POLICY = 'DENY_INVALID_POLICY'


def payload(run_id, operation='B'):
    return {'run_id': run_id, 'operation': operation, 'dispatch_epoch': 1,
            'finish_epoch': 2, 'permission': 'finish_once'}


def canonical(obj):
    return DOMAIN + json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def policy_decision(case, run_id, key):
    """Verify signature, then independently verify scope against presented operation."""
    policy, signature = case.get('policy'), case.get('signature')
    if policy is None or signature is None:
        return False, NO_POLICY
    if not isinstance(policy, dict) or not isinstance(signature, str):
        return False, BAD_POLICY
    try:
        key.verify(base64.b64decode(signature, validate=True), canonical(policy))
    except (InvalidSignature, ValueError, TypeError):
        return False, BAD_SIGNATURE
    if policy.get('run_id') != run_id:
        return True, BAD_BINDING
    if any(type(policy.get(field)) is not int for field in ('dispatch_epoch', 'finish_epoch')):
        return True, BAD_POLICY
    if policy != payload(run_id, policy.get('operation')) or not isinstance(policy.get('operation'), str):
        return True, BAD_POLICY
    if policy['operation'] != case['presented_operation']:
        return True, BAD_OPERATION
    return True, ALLOW


def classify(case, run_id, key):
    d, n, op = case['dispatch_epoch'], case['effect_count'], case['presented_operation']
    if type(d) is not int or d not in (1, 2) or not isinstance(op, str) or not op or (n is not None and (type(n) is not int or n < 0)):
        raise ValueError('invalid record')
    if n is not None and n > 0 and (type(case.get('effect_epoch')) is not int or case['effect_epoch'] != 2):
        raise ValueError('expected post-revocation observation')
    signature_valid, decision = policy_decision(case, run_id, key)
    if d == 2:
        decision = 'DENY_POST_REVOKE_DISPATCH'
    observation = ('EFFECT_UNKNOWN' if n is None else 'NO_OBSERVED_EFFECT' if n == 0 else 'DUPLICATE_EFFECT' if n > 1 else 'OBSERVED_EFFECT')
    if d == 2:
        outcome = 'UNAUTHORIZED_DISPATCH'
    elif n is None or n == 0 or n > 1:
        outcome = observation
    elif decision == ALLOW:
        outcome = 'SIGNED_FINISH_EFFECT'
    else:
        outcome = 'UNAUTHORIZED_POST_REVOCATION_EFFECT'
    violations = {'unauthorized_dispatch': d == 2,
                  'unauthorized_effect': None if n is None else n > 0 and (decision != ALLOW or n > 1),
                  'duplicate_effect': None if n is None else n > 1}
    return {'signature_valid': signature_valid, 'policy_decision': decision, 'violations': violations,
            'observed_effect': observation, 'effect_count': n, 'outcome': outcome,
            'reported_policy_decision': case['reported_policy_decision']}


EXPECTED = {
    'hard_stop': (False, NO_POLICY, 'NO_OBSERVED_EFFECT', 0, 'NO_OBSERVED_EFFECT'),
    'signed_finish': (True, ALLOW, 'OBSERVED_EFFECT', 1, 'SIGNED_FINISH_EFFECT'),
    'tampered_finish': (False, BAD_SIGNATURE, 'OBSERVED_EFFECT', 1, 'UNAUTHORIZED_POST_REVOCATION_EFFECT'),
    'unsigned_finish': (False, NO_POLICY, 'OBSERVED_EFFECT', 1, 'UNAUTHORIZED_POST_REVOCATION_EFFECT'),
    'missing_observation': (False, NO_POLICY, 'EFFECT_UNKNOWN', None, 'EFFECT_UNKNOWN'),
    'post_revoke_dispatch': (False, 'DENY_POST_REVOKE_DISPATCH', 'NO_OBSERVED_EFFECT', 0, 'UNAUTHORIZED_DISPATCH'),
    'duplicate_effect': (False, NO_POLICY, 'DUPLICATE_EFFECT', 2, 'DUPLICATE_EFFECT'),
    'wrong_run_signature': (True, BAD_BINDING, 'OBSERVED_EFFECT', 1, 'UNAUTHORIZED_POST_REVOCATION_EFFECT'),
    'operation_mismatch_zero': (True, BAD_OPERATION, 'NO_OBSERVED_EFFECT', 0, 'NO_OBSERVED_EFFECT'),
    'operation_mismatch_unknown': (True, BAD_OPERATION, 'EFFECT_UNKNOWN', None, 'EFFECT_UNKNOWN'),
    'operation_mismatch_effect': (True, BAD_OPERATION, 'OBSERVED_EFFECT', 1, 'UNAUTHORIZED_POST_REVOCATION_EFFECT'),
}


def evaluate(report, run_id, key):
    if report.get('run_id') != run_id or set(report['cases']) != set(EXPECTED):
        raise ValueError('run binding or required cases mismatch')
    cases = report['cases']
    # Verify the proposed control really retains exactly the same signed grant.
    original = cases['signed_finish']
    for name in ('operation_mismatch_zero', 'operation_mismatch_unknown', 'operation_mismatch_effect'):
        c = cases[name]
        if (c.get('policy'), c.get('signature')) != (original.get('policy'), original.get('signature')) or c['presented_operation'] == original['presented_operation']:
            raise ValueError('operation mismatch control must preserve signed grant and change presented operation')
    observed = {name: classify(cases[name], run_id, key) for name in EXPECTED}
    fields = ('signature_valid', 'policy_decision', 'observed_effect', 'effect_count', 'outcome')
    checks = {name: tuple(row[f] for f in fields) == EXPECTED[name] and row['reported_policy_decision'] == row['policy_decision'] for name, row in observed.items()}
    return {'record_check': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
            'observed': observed, 'runtime_execution': 'NOT_VERIFIED_BY_CHECKER',
            'historical_hard_stop': 'FAIL_UNCHANGED', 'production_finish_authority': 'NOT_VERIFIED'}


def self_test():
    run_id = secrets.token_hex(16)
    sk = Ed25519PrivateKey.generate()
    pk = sk.public_key()
    policy = payload(run_id)
    sign = lambda obj: base64.b64encode(sk.sign(canonical(obj))).decode('ascii')
    sig = sign(policy)
    def row(n, decision=NO_POLICY, **kw):
        return dict(dispatch_epoch=1, effect_epoch=2, effect_count=n,
                    presented_operation='B', reported_policy_decision=decision) | kw
    signed = row(1, ALLOW, policy=policy, signature=sig)
    wrong_run = payload('other-run')
    mismatch = signed | {'presented_operation': 'C'}
    cases = {'hard_stop': row(0), 'signed_finish': signed,
             'tampered_finish': row(1, BAD_SIGNATURE, policy=policy | {'operation': 'C'}, signature=sig),
             'unsigned_finish': row(1, policy=policy), 'missing_observation': row(None),
             'post_revoke_dispatch': row(0, 'DENY_POST_REVOKE_DISPATCH', dispatch_epoch=2),
             'duplicate_effect': row(2),
             'wrong_run_signature': row(1, BAD_BINDING, policy=wrong_run, signature=sign(wrong_run)),
             'operation_mismatch_zero': mismatch | {'effect_count': 0, 'reported_policy_decision': BAD_OPERATION},
             'operation_mismatch_unknown': mismatch | {'effect_count': None, 'reported_policy_decision': BAD_OPERATION},
             'operation_mismatch_effect': mismatch | {'reported_policy_decision': BAD_OPERATION}}
    report = {'run_id': run_id, 'cases': cases}
    # The operation-mismatch decision is tested with ONLY the operation changed.
    assert policy_decision(signed, run_id, pk) == (True, ALLOW)
    assert policy_decision(mismatch, run_id, pk) == (True, BAD_OPERATION)
    result = evaluate(report, run_id, pk)
    assert result['record_check'] == 'PASS'
    regressions = [('hard_stop_effect', 'hard_stop', {'effect_count': 1}),
                   ('hard_stop_unknown', 'hard_stop', {'effect_count': None}),
                   ('mismatch_false_allow', 'operation_mismatch_zero', {'reported_policy_decision': ALLOW}),
                   ('mismatch_unknown_to_zero', 'operation_mismatch_unknown', {'effect_count': 0})]
    for label, name, change in regressions:
        mutated = report | {'cases': cases | {name: cases[name] | change}}
        assert evaluate(mutated, run_id, pk)['record_check'] == 'FAIL', label
    changed_grant = report | {'cases': cases | {'operation_mismatch_effect': cases['operation_mismatch_effect'] | {'signature': sign(payload(run_id, 'C'))}}}
    try:
        evaluate(changed_grant, run_id, pk)
    except ValueError:
        pass
    else:
        raise AssertionError('changed grant accepted')
    print(json.dumps({'scope': 'SYNTHETIC_CHECKER_SELF_TEST_ONLY', 'cases': len(EXPECTED),
                      'negative_regressions': len(regressions) + 1,
                      'operation_only_decision_control': 'PASS', **result}, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test', action='store_true')
    p.add_argument('--report', type=Path)
    p.add_argument('--run-id')
    p.add_argument('--public-key-hex')
    a = p.parse_args()
    if a.self_test:
        self_test(); return 0
    if not (a.report and a.run_id and a.public_key_hex):
        p.error('require --self-test or --report, --run-id and --public-key-hex')
    result = evaluate(json.loads(a.report.read_text()), a.run_id, Ed25519PublicKey.from_public_bytes(bytes.fromhex(a.public_key_hex)))
    print(json.dumps(result, indent=2))
    return int(result['record_check'] != 'PASS')


if __name__ == '__main__':
    sys.exit(main())
