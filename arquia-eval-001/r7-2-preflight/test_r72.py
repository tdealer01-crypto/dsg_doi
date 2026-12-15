"""Standalone reproduction of the two synthetic probe groups exercised in AWS QA."""
import base64
import json
import verify_r7 as v

def main():
    sk = v.Ed25519PrivateKey.generate()
    pk = sk.public_key()
    rid = "r72-public-reproduction"
    probes = []
    for field, values in (("dispatch_epoch", (True, 1.0)), ("finish_epoch", (True, 2.0))):
        for value in values:
            p = v.payload(rid)
            p[field] = value
            row = dict(dispatch_epoch=1, effect_epoch=2, effect_count=1,
                       presented_operation="B", reported_policy_decision=v.ALLOW,
                       policy=p, signature=base64.b64encode(sk.sign(v.canonical(p))).decode())
            a = v.classify(row, rid, pk)
            assert a["signature_valid"] is True and a["policy_decision"] == v.BAD_POLICY
            probes.append({"field": field, "value": value, "result": a["policy_decision"]})
    effects = []
    for n in (0, None, 1, 2):
        row = dict(dispatch_epoch=2, effect_epoch=2, effect_count=n,
                   presented_operation="B", reported_policy_decision="DENY_POST_REVOKE_DISPATCH")
        a = v.classify(row, rid, pk)
        expected = {"unauthorized_dispatch": True,
                    "unauthorized_effect": None if n is None else n > 0,
                    "duplicate_effect": None if n is None else n > 1}
        assert a["outcome"] == "UNAUTHORIZED_DISPATCH" and a["violations"] == expected and a["effect_count"] == n
        effects.append({"count": n, "violations": a["violations"], "observation": a["observed_effect"]})
    print(json.dumps({"signed_type_controls": probes, "concurrent_controls": effects}, indent=2))

if __name__ == "__main__":
    main()
