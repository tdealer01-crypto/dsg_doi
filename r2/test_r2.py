#!/usr/bin/env python3
import argparse,collections,copy,hashlib,json,pathlib,sys
from guarded_planner import Z3,plan,oracle,direct_valid,digest,verify_binding,merge_classes,role_badness
from verify import REV,BLOBS
R=pathlib.Path(__file__).resolve().parent

def independent_replay(c,row):
    """Independently reconstruct candidate action sequence; no planner/search calls."""
    assert row["execution_authority"] is False
    if row["status"]!="PASS":assert row["actions"]==[];return
    assert verify_binding(row,c)=="PASS"
    p={v["name"]:v["host"] for v in c["vms"]};owners=dict(c["csv"]);vm={v["name"]:v for v in c["vms"]}
    def snapshot():
        assert direct_valid(c,p)
        for node,meta in c["nodes"].items():
            if meta["usable"]:assert oracle(c,p,node) is not None
    snapshot()
    last_role=role_badness(c,p)
    for a in row["actions"]:
        t=a["target"]
        assert c["nodes"][t]["usable"]
        if a["method"]=="CsvOwner":
            assert not c.get("vm_moves_only",False) and owners[a["csv"]]==a["source"] and t in c["csv_allowed"][a["csv"]]
            owners[a["csv"]]=t
        else:
            m=a["vm"];v=vm[m]
            assert p[m]==a["source"] and p[m]!=t and v["clustered"] and not v["excluded"] and t in v["migration_targets"]
            if v["state"]=="Running":
                assert not v["no_lm"] and a["method"]=="Live"
                for k in ("ram","cpu"):
                    demand=sum(w[k] for w in vm.values() if p[w["name"]]==t)
                    assert demand+v[k]+c["migration_overhead"][k]<=c["nodes"][t][k]
            else:assert a["method"]=="OffMove"
            p[m]=t
        snapshot()
        for role,b in role_badness(c,p).items():assert b<=last_role[role]
        last_role=role_badness(c,p)
    assert p==row["post"] and owners==row["post_owners"]

def independent_best(c,row):
    """Separate BFS on direct predicates to verify the maximum alignment and
    minimum VM moves for the chosen Phase-A owners; not a proof for other CSV policies."""
    if row["status"]!="PASS":return
    vs={v["name"]:v for v in c["vms"]};order=sorted(vs)
    init=tuple(vs[m]["host"] for m in order)
    queue=collections.deque([init]);dist={init:0}
    own=row["post_owners"]
    def score(k):
        return sum(k[i]==own[vs[m]["csv"]] for i,m in enumerate(order) if vs[m]["clustered"] and not vs[m]["excluded"])
    while queue:
        k=queue.popleft();p=dict(zip(order,k))
        for i,m in enumerate(order):
            v=vs[m]
            if not v["clustered"] or v["excluded"] or (v["state"]=="Running" and v["no_lm"]):continue
            for t in v["migration_targets"]:
                if t==p[m] or not c["nodes"][t]["usable"]:continue
                if v["state"]=="Running" and any(sum(vs[x][key] for x,n in p.items() if n==t)+v[key]+c["migration_overhead"][key]>c["nodes"][t][key] for key in ("ram","cpu")):continue
                alt=dict(p);alt[m]=t;nxt=tuple(alt[x] for x in order)
                if nxt in dist:continue
                old,new=role_badness(c,p),role_badness(c,alt)
                if any(new[r]>old[r] for r in new):continue
                if not direct_valid(c,alt) or any(oracle(c,alt,n) is None for n,meta in c["nodes"].items() if meta["usable"]):continue
                dist[nxt]=dist[k]+1;queue.append(nxt)
    best=max(score(k) for k in dist)
    moves=min(dist[k] for k in dist if score(k)==best)
    assert best==row["aligned_post"]
    assert moves==sum(a["method"]!="CsvOwner" for a in row["actions"])
    assert len(dist)==row["states"]

def run(out):
    out.mkdir(parents=True,exist_ok=True);z=Z3();cases=json.loads((R/"fixtures_r2.json").read_text());rows=[]
    source={}
    for f,blob in BLOBS.items():
        b=(R.parent/"upstream"/f).read_bytes()
        got=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
        assert got==blob
        source[f]={"git_blob":got,"sha256":hashlib.sha256(b).hexdigest()}
    for c in cases:
        exp=c["r2_expected"];row=plan(c,z,out/c["id"],exp.get("max_states",10000));q=row.get("checked",[])
        print(c["id"],row["status"],row.get("disposition"),len(row["actions"]),len(q),flush=True)
        assert row["status"]==exp["status"],(c["id"],row["status"],exp)
        if "moves" in exp:assert sum(a["method"]!="CsvOwner" for a in row["actions"])==exp["moves"],(c["id"],row["actions"])
        if "owner" in exp:assert row["post_owners"]["X"]==exp["owner"]
        if "aligned_post" in exp:assert row["aligned_post"]==exp["aligned_post"]
        independent_replay(c,row)
        independent_best(c,row)
        assert all(x["z3"]==x["oracle"] for x in q)
        rows.append(row)
    # Test snapshot/plan binding; a recomputed hash is not a signature, but
    # independent replay catches invalid action semantics even if attacker hashes it.
    original=next(c for c in cases if c["id"]=="C14_safe_live_positive");positive=next(r for r in rows if r["id"]==original["id"])
    mutated=copy.deepcopy(original);mutated["nodes"]["B"]["ram"]-=1
    assert verify_binding(positive,mutated)=="BLOCK"
    changed=copy.deepcopy(positive);changed["actions"][0]["target"]="A"
    assert verify_binding(changed,original)=="BLOCK"
    forged=copy.deepcopy(changed)
    fields=("snapshot_sha256","actions","post","post_owners","execution_authority")
    forged["plan_sha256"]=digest({k:forged[k] for k in fields})
    assert verify_binding(forged,original)=="PASS"
    try:independent_replay(original,forged)
    except AssertionError:pass
    else:raise AssertionError("invalid action passed independent replay")
    merged=merge_classes(["Existing-A","Existing-B"],["role-New","existing-a"])
    assert merged=={"status":"PASS","classes":["Existing-A","Existing-B","role-New"]}
    assert merge_classes(merged["classes"],["Role-New"])==merged
    assert merge_classes(None,["role-New"])["status"]=="NOT VERIFIED"
    assert merge_classes(["X","x"],["new"])["status"]=="BLOCK"
    tie=next(c for c in cases if c["id"]=="C18_ambiguous_votes");reverse=copy.deepcopy(tie);reverse["vms"].reverse();reverse["nodes"]=dict(reversed(list(reverse["nodes"].items())))
    reversed_result=plan(reverse,z)
    normal=next(r for r in rows if r["id"]==tie["id"])
    assert normal["post"]==reversed_result["post"] and normal["post_owners"]==reversed_result["post_owners"] and normal["actions"]==reversed_result["actions"]
    # Simulated solver UNKNOWN and malformed input are negative guard tests,
    # not observations of a real Z3 timeout.
    class UnknownSolver:
        def run(self,_):return "unknown"
    assert plan(original,UnknownSolver())["status"]=="NOT VERIFIED"
    assert plan([],z)["status"]=="BLOCK"
    assert verify_binding({"status":"PASS","execution_authority":False},original)=="BLOCK"
    checks=[q for r in rows for q in r.get("checked",[])]
    summary={"scope":"offline synthetic model, no live PowerShell execution; safe plan candidate only",
      "commit":REV,"source":source,"z3_version":z.version,"cases":len(rows),"original_regression_cases":20,"new_cases":len(rows)-20,
      "statuses":dict(collections.Counter(r["status"] for r in rows)),
      "dispositions":dict(collections.Counter(r.get("disposition","NO ACTION") for r in rows)),
      "solver_checks":len(checks),"solver_outcomes":dict(collections.Counter(q["z3"] for q in checks)),
      "oracle_matches":sum(q["oracle"]==q["z3"] for q in checks),
      "independent_plan_replay_pass":len(rows),"independent_optimum_checks":sum(r["status"]=="PASS" for r in rows),
      "aux_checks":{"snapshot_drift":"PASS","plan_tamper":"PASS","rehashed_invalid_plan_rejected_by_semantic_replay":"PASS","preserve_classes":"PASS","class_merge_idempotent":"PASS","missing_class_observation":"PASS","duplicate_class_input":"PASS","tie_input_order_stability":"PASS","simulated_solver_unknown_fail_closed":"PASS","malformed_input":"PASS","incomplete_plan_binding":"PASS"},
      "all_expectations_matched":True,"results":rows}
    (out/"results.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k!="results"},indent=2))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=pathlib.Path,default=R/"evidence");run(ap.parse_args().out)
