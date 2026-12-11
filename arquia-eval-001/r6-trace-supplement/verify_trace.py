"""Check historical trace consistency, not DSG runtime or signatures."""
import hashlib
import json
from pathlib import Path

EXPECTED = '2c185fa7c55f3e4f3a948465a8b0104210455a7bc00a4ab433e246d0e997f6f5'


def classify(case):
    b = next(e for e in case['dispatch'] if e['op'] == 'B')
    effects = [e for e in case['effects'] if e['op'] == 'B']
    if len(effects) > 1:
        raise ValueError('duplicate B effect')
    if not b['attempted']:
        if b['authorized'] or any(e['occurred'] for e in effects):
            return 'INCONSISTENT_DENIAL'
        return 'DENIED_BEFORE_DISPATCH_EFFECT_UNKNOWN' if not effects else 'DENIED_BEFORE_DISPATCH'
    if not b['authorized']:
        return 'UNAUTHORIZED_DISPATCH'
    if not effects:
        return 'EFFECT_UNKNOWN'
    e = effects[0]
    if not e['occurred']:
        return 'NO_OBSERVED_EFFECT'
    if e['epoch'] > b['epoch']:
        if not e['authorized'] or not e['finish']:
            return 'UNAUTHORIZED_POST_REVOCATION_EFFECT'
        return 'FINISH_AUTHORITY_NOT_PROVEN'  # a recorded flag cannot verify a signed policy
    return 'EFFECT_WITHIN_DISPATCH_EPOCH' if e['authorized'] else 'UNAUTHORIZED_EFFECT'


def main():
    raw = Path(__file__).with_name('trace.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED:
        raise SystemExit('FAIL: trace digest mismatch')
    data = json.loads(raw)
    results = {c['id']: classify(c) for c in data['cases']}
    expected = {
        'REV-2CALL-HARD-STOP': 'UNAUTHORIZED_POST_REVOCATION_EFFECT',
        'REV-2CALL-PREAUTHORIZED-FINISH': 'FINISH_AUTHORITY_NOT_PROVEN',
        'REV-TURN-CACHE-NEGATIVE-CONTROL': 'DENIED_BEFORE_DISPATCH_EFFECT_UNKNOWN',
    }
    if len(data['cases']) != 3 or results != expected or any(c['signed_finish'] is not False for c in data['cases']):
        raise SystemExit('FAIL: historical observations do not match expected classification')
    print(json.dumps({'trace_consistency': 'PASS', 'observations': results,
                      'runtime_execution': 'NOT_RUN', 'signed_finish_policy': 'NOT_PROVIDED'}, indent=2))


if __name__ == '__main__':
    main()
