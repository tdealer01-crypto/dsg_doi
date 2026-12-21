# Independent VM placement verification — R2

A DSG ONE offline research prototype for independent review by Hans Vredevoort. It is not an official ClusterTriage release, a patched PowerShell script, or a production approval.

## Source and scope
The original MIT-licensed Optimize-VMPlacement v0.9 is preserved verbatim under `upstream/` with its original copyright and license. Source: [trippledutch/shared, immutable revision](https://github.com/trippledutch/shared/tree/c2a971b40110c1776664d915aac9f3ed119b6a80/Optimize-VMPlacement). R1 is a narrow model/source review; R2 is a new Python planner for synthetic, bounded snapshots, with an independent finite oracle and conservative per-stage N-1 checks. No PowerShell execution, WinRM, production cluster, external service or execution authority is involved.

## Reproduce
macOS/Linux (Python 3 and a compatible Z3 wheel, bash):
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHON=.venv/bin/python bash replay.sh
```
On Windows, the shell instructions require a compatible bash environment and pinned Python/Z3 installation. Every result and SMT-LIB query is checked against the original SHA-256 manifest. Expected: R1 20 cases / 179 queries; R2 36 cases / 1,250 queries, all matching the finite oracle; 18 PASS candidates (6 SAFE_PLAN, 12 SAFE_HOLD), 7 FAIL, 4 BLOCK, 7 NOT VERIFIED. PASS describes a bounded candidate, not a real deployment. Results/queries are produced anew in replay-r1 and replay-r2.

The architecture PDF includes the original local evidence archive. CI status must be recorded separately after an actual provider run; no CI result is claimed here.

## Review boundaries
The model assumes explicit capacities, affinities and eligibility inputs; it does not verify actual Windows mapping, quorum, SAN/CSV path behavior, provider side effects, failover during a migration, or end-to-end production availability. Conservative N-1 pins surviving VMs. The optimizer is bounded, with CSV owner policy selected first; the independent optimum is within that policy. Unknown/incomplete evidence cannot authorize a move. SHA-256 binding is not a signature.

Original upstream material remains MIT. This review package is published for inspection and reproduction; the original upstream license is not asserted to license unrelated DSG ONE products.
