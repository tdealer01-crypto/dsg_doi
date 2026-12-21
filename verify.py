#!/usr/bin/env python3
"""Offline source-review model, NOT a PowerShell interpreter or cluster runner."""
import argparse, collections, ctypes as C, ctypes.util, hashlib, itertools, json, pathlib, re
ROOT=pathlib.Path(__file__).resolve().parent
REV="c2a971b40110c1776664d915aac9f3ed119b6a80"
BLOBS={"Optimize-VMPlacement.ps1":"ccf339c57d057adbc745c792af5f12d45808062d","README.md":"058566d47ad495af29c0491b390c994564eb8593","LICENSE":"9f743419a2c84b719b2616c5e3753b76f3602b84"}

class Z3:
    def __init__(self):
        # No downloads: load installed libz3, or use installed z3-solver's bundled library.
        lib=ctypes.util.find_library("z3")
        if not lib:
            try:
                import z3
                paths=list(pathlib.Path(z3.__file__).parent.glob("lib/*z3*"))
                lib=str(next(p for p in paths if p.suffix in (".so",".dll",".dylib")))
            except (ImportError, StopIteration): raise RuntimeError("Installed libz3 or z3-solver required")
        self.lib=C.CDLL(lib)
        def fn(n,r,a):
            f=getattr(self.lib,n); f.restype=r; f.argtypes=a; return f
        p=C.c_void_p
        self.cfg=fn("Z3_mk_config",p,[])
        self.ctx=fn("Z3_mk_context",p,[p])
        self.delcfg=fn("Z3_del_config",None,[p])
        self.delctx=fn("Z3_del_context",None,[p])
        self.eval=fn("Z3_eval_smtlib2_string",C.c_char_p,[p,C.c_char_p])
        self.version=fn("Z3_get_full_version",C.c_char_p,[])().decode()
    def run(self, script):
        cfg=self.cfg(); ctx=self.ctx(cfg); self.delcfg(cfg)
        try: return self.eval(ctx, script.encode()).decode().strip()
        finally: self.delctx(ctx)

def validate(case):
    """Missing facts are unknown, contradictions or invalid facts block."""
    if case.get("conflict"): return "BLOCK","conflicting observation explicitly supplied"
    if case.get("inventory_complete") is not True: return "NOT VERIFIED","inventory completeness not proven"
    nodes=case.get("nodes"); vms=case.get("vms"); csv=case.get("csv")
    if not nodes or not isinstance(vms,list) or not isinstance(csv,dict): return "NOT VERIFIED","missing nodes, VMs or CSV owners"
    names=[v.get("name") for v in vms]
    if None in names or len(names)!=len(set(names)): return "BLOCK","missing/duplicate VM identity"
    for n,meta in nodes.items():
        for k in ("ram","cpu","usable","site"):
            if meta.get(k) is None: return "NOT VERIFIED",f"{n}.{k} unknown"
        if any(type(meta[k]) is not int or meta[k]<0 for k in ("ram","cpu")): return "BLOCK","invalid capacity"
    if not any(n["usable"] for n in nodes.values()): return "BLOCK","no usable node"
    for v in vms:
        for k in ("host","ram","cpu","allowed","role","state","excluded","no_lm","clustered","csv"):
            if k not in v or v[k] is None: return "NOT VERIFIED",f"{v['name']}.{k} unknown"
        if v["host"] not in nodes or v["csv"] not in csv or not set(v["allowed"])<=set(nodes): return "BLOCK","invalid node or CSV reference"
        if any(type(v[k]) is not int or v[k]<0 for k in ("ram","cpu")): return "BLOCK","invalid demand"
        if v["state"] not in ("Running","Off"): return "NOT VERIFIED","state outside verified abstraction"
        if v["state"]=="Off" and (v["ram"] or v["cpu"]): return "BLOCK","Off demand must be zero in this model"
    if not set(csv.values())<=set(nodes): return "BLOCK","unknown CSV owner"
    for pairs in (case.get("anti",[]),case.get("aff",[])):
        if any(len(p)!=2 or p[0]==p[1] or not set(p)<=set(names) for p in pairs): return "BLOCK","invalid affinity pair"
    return "PASS","complete fixture for bounded model"

def badness(counts,members,avail):
    limit=1 if members<=max(1,avail) else (members+max(1,avail)-1)//max(1,avail)
    return sum(max(0,c-limit) for c in counts.values())

def planner(case):
    """Narrow, transparent transcription of lines 353-382, 408-457, 552-590.
    Inputs are already-derived VM primary CSV and names. Equal non-owner winning
    votes are rejected as ambiguous rather than inventing upstream hash order.
    """
    nodes=case["nodes"]; scoped=[v for v in case["vms"] if v["clustered"] and not v["excluded"]]
    pre={v["name"]:v["host"] for v in case["vms"]}
    owners=dict(case["csv"])
    if not case.get("vm_moves_only"):
        for csv,cur in owners.items():
            votes=collections.Counter(v["host"] for v in scoped if v["csv"]==csv)
            eligible=[n for n in votes if nodes[n]["usable"] and votes[n]>votes[cur]]
            if eligible:
                winners=[n for n in eligible if votes[n]==max(votes[t] for t in eligible)]
                if len(winners)!=1: raise ValueError("ambiguous Phase A winning votes")
                owners[csv]=winners[0]
    plan=[]
    for v in sorted(scoped,key=lambda v:v["name"]):
        t=owners[v["csv"]]
        if t==v["host"]: continue
        method="Skip" if not nodes[t]["usable"] else ("OffCandidate" if v["state"]!="Running" else ("ManualShutdown" if v["no_lm"] else "Live"))
        plan.append(dict(vm=v["name"],source=v["host"],target=t,method=method))
    roles=collections.defaultdict(list)
    for v in scoped: roles[v["role"]].append(v["name"])
    def avail(members):
        sites={nodes[pre[m]]["site"] for m in members}
        return sum(n["usable"] and n["site"] in sites for n in nodes.values()) or sum(n["usable"] for n in nodes.values())
    proj=dict(pre)
    for p in plan:
        if p["method"]=="Live": proj[p["vm"]]=p["target"]
    for p in plan:
        if p["method"]!="OffCandidate": continue
        members=next(ms for ms in roles.values() if p["vm"] in ms)
        after=dict(proj); after[p["vm"]]=p["target"]
        before_score=badness(collections.Counter(proj[m] for m in members),len(members),avail(members))
        after_score=badness(collections.Counter(after[m] for m in members),len(members),avail(members))
        p["method"]="OffMigrate" if after_score<=before_score else "OffHold"
        if p["method"]=="OffMigrate": proj=after
    steps=[]; current=dict(pre)
    for p in plan:
        if p["method"] in ("Live","OffMigrate"):
            current[p["vm"]]=p["target"]; steps.append((p["vm"],dict(current)))
    assert proj==current
    return dict(pre=pre,post=proj,owners=owners,plan=plan,steps=steps)

def constraints(case,placement=None,failed=None):
    # N-1 is conservative: surviving VMs pinned; failed-node clustered active
    # VMs can be assigned to an eligible survivor. Nonclustered active VMs
    # on the failed node are not in the failover promise, so drop them only then.
    ns=[n for n,m in sorted(case["nodes"].items()) if m["usable"] and n!=failed]
    active=[v for v in case["vms"] if v["state"]=="Running" and not(failed and v["host"]==failed and not v["clustered"])]
    variables={v["name"]:f"x{i}" for i,v in enumerate(active)}
    domain={v["name"]:[ns.index(n) for n in ns if n in v["allowed"]] for v in active}
    fixed={}
    if placement is not None:
        for v in active:
            name=v["name"]; target=placement[name]
            if not failed or target!=failed: fixed[name]=ns.index(target) if target in ns else -1
    # restrict nonclustered VMs to measured host in all scenarios (if alive)
    for v in active:
        if not v["clustered"]: fixed[v["name"]]=ns.index(v["host"]) if v["host"] in ns else -1
    lines=["(set-logic QF_LIA)","(set-option :produce-models true)"]
    def assertion(s): lines.append("(assert "+s+")")
    def or_expr(xs): return "(or "+" ".join(xs)+")" if xs else "false"
    for m,x in variables.items():
        lines.append(f"(declare-const {x} Int)")
        assertion(or_expr([f"(= {x} {i})" for i in domain[m]]))
        if m in fixed: assertion(f"(= {x} {fixed[m]})")
    for i,n in enumerate(ns):
        for key in ("ram","cpu"):
            terms=[f"(ite (= {variables[v['name']]} {i}) {v[key]} 0)" for v in active]
            total="(+ 0 "+" ".join(terms)+")" if terms else "0"
            assertion(f"(<= {total} {case['nodes'][n][key]})")
    for tag in ("anti","aff"):
        for a,b in case.get(tag,[]):
            if a in variables and b in variables: assertion(f"({'distinct' if tag=='anti' else '='} {variables[a]} {variables[b]})")
    return "\n".join(lines)+"\n(check-sat)\n",ns,active,variables,domain,fixed

def oracle(case,ns,active,domain,fixed):
    """Independent finite enumeration of assignments, not using SMT text."""
    names=[v["name"] for v in active]; by_name={v["name"]:v for v in active}
    opts=[([fixed[m]] if m in fixed else domain[m]) for m in names]
    for tup in itertools.product(*opts):
        a=dict(zip(names,tup))
        if any(i not in domain[m] for m,i in a.items()): continue
        if any(sum(by_name[m][k] for m,i in a.items() if i==j)>case["nodes"][n][k] for j,n in enumerate(ns) for k in ("ram","cpu")): continue
        if any(a[x]==a[y] for x,y in case.get("anti",[]) if x in a and y in a): continue
        if any(a[x]!=a[y] for x,y in case.get("aff",[]) if x in a and y in a): continue
        return "sat",{m:ns[i] for m,i in a.items()}
    return "unsat",None

def check(case,z,folder,label,placement=None,failed=None):
    smt,ns,active,vs,dom,fix=constraints(case,placement,failed)
    status=z.run(smt).splitlines()[0]
    model=None
    if status=="sat" and vs:
        smt += "(get-value ("+" ".join(vs.values())+"))\n"
        output=z.run(smt)
        val={x:int(i) for x,i in re.findall(r"\((x\d+)\s+(\d+)\)",output)}
        assert set(val)==set(vs.values()),output
        model={m:ns[val[x]] for m,x in vs.items()}
        # Independently validate the actual solver witness by fixing it in the enumerator.
        assert all(ns.index(model[m])==i for m,i in fix.items())
        assert oracle(case,ns,active,dom,{m:ns.index(n) for m,n in model.items()})[0]=="sat"
    elif status=="sat": model={}
    expected,witness=oracle(case,ns,active,dom,fix)
    assert status==expected,(label,status,expected)
    (folder/(label+".smt2")).write_text(smt)
    return {"solver":status,"oracle":expected,"witness":model,"failed_node":failed}
def run(out):
    out.mkdir(parents=True,exist_ok=True); z=Z3()
    source={}
    for f,sha in BLOBS.items():
        b=(ROOT/"upstream"/f).read_bytes(); gitsha=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
        assert gitsha==sha,(f,gitsha,sha)
        source[f]={"git_blob":gitsha,"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b)}
    fixtures=json.loads((ROOT/"fixtures.json").read_text())
    results=[]; calls=0
    for case in fixtures:
        cid=case["id"]; folder=out/cid; folder.mkdir(exist_ok=True)
        gate,reason=validate(case)
        row={"id":cid,"gate":gate,"reason":reason}
        exp=case["expected"]
        assert gate==exp.get("gate","PASS")
        if gate!="PASS": results.append(row); continue
        try: p=planner(case)
        except ValueError as e:
            assert exp.get("ambiguous")
            row.update({"gate":"NOT VERIFIED","reason":str(e)})
            results.append(row); continue
        row["plan"]=p
        checks={}
        for label,placement in [("pre",p["pre"]),("post",p["post"]),("any_placement",None)]+[(f"step_{i+1:02d}",placement) for i,(_,placement) in enumerate(p["steps"])]:
            checks[label]=check(case,z,folder,label,placement); calls+=1
        for label,placement in [("pre",p["pre"]),("post",p["post"])]+[(f"step_{i+1:02d}",placement) for i,(_,placement) in enumerate(p["steps"])]:
            for i,(n,meta) in enumerate(sorted(case["nodes"].items())):
                if not meta["usable"]: continue
                key=f"{label}_fail_{n}"
                checks[key]=check(case,z,folder,key,placement,n); calls+=1
        # Full-repacking comparison: unlike the conservative pinned-survivor
        # failure model, all running clustered VMs may be moved.
        if cid=="C04_n_minus_one_fragmentation":
            checks["post_fail_C_full_repack"]=check(case,z,folder,"post_fail_C_full_repack",None,"C"); calls+=1
            assert checks["post_fail_C_full_repack"]["solver"]=="sat"
        for label,value in exp.get("checks",{}).items(): assert checks[label]["solver"]==value,(cid,label,value,checks[label])
        for vm,method in exp.get("methods",{}).items():
            assert next(p0["method"] for p0 in p["plan"] if p0["vm"]==vm)==method,(cid,vm,method)
        for csv,owner in exp.get("owners",{}).items(): assert p["owners"][csv]==owner
        row["checks"]=checks
        row["bounded_candidate"] = "FAIL" if any(v["solver"]=="unsat" for k,v in checks.items() if k=="post" or k.startswith("step_") or (k.startswith("post_fail_") and not k.endswith("full_repack"))) else "PASS"
        row["bounded_pre_n1"] = "FAIL" if any(v["solver"]=="unsat" for k,v in checks.items() if k.startswith("pre_fail_")) else "PASS"
        row["bounded_post_n1"] = "FAIL" if any(v["solver"]=="unsat" for k,v in checks.items() if k.startswith("post_fail_") and not k.endswith("full_repack")) else "PASS"
        results.append(row)
    result={"scope":"offline synthetic fixtures; source-reviewed transcription, not execution of PowerShell/Hyper-V",
            "commit":REV,"source":source,"z3_version":z.version,"fixture_count":len(results),"solver_checks":calls,
            "all_expectations_matched":True,"results":results}
    (out/"results.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("source","results")},indent=2))
if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--out",type=pathlib.Path,default=ROOT/"evidence"); run(ap.parse_args().out)
