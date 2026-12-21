#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
export PYTHONHASHSEED=0
"$PYTHON" -c 'import sys; print(sys.version); from verify import Z3; print("Z3", Z3().version); assert Z3().version=="4.13.3.0"'
"$PYTHON" verify.py --out replay-r1
"$PYTHON" r2/test_r2.py --out replay-r2
"$PYTHON" - <<'PY'
import hashlib,json,pathlib
expected=json.loads(pathlib.Path("expected/replay-sha256.json").read_text())
for key,wanted in expected.items():
    root=pathlib.Path("replay-"+key)
    actual={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}
    assert wanted==actual, (key, sorted(set(wanted)^set(actual)), [p for p in wanted.keys()&actual.keys() if wanted[p]!=actual[p]][:10])
    print("REPLAY_BYTE_MATCH",key,len(actual))
print("REPLAY_ALL_PASS")
PY
