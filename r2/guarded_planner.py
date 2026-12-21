#!/usr/bin/env python3
"""R2 offline plan authoring only. Never invokes PowerShell, WinRM or cluster APIs.
Explicit modeled constraints, deterministic bounded search, no execution authority.
"""
import argparse, collections, ctypes as C, ctypes.util, hashlib, itertools, json, pathlib, re, sys
# No network or package installation. Reuse only the tested Z3 C API loader.
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from verify import Z3

def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def nonneg(x): return type(x) is int and x>=0
def nm(x): return isinstance(x,str) and bool(x.strip()) and x==x.strip()
def names(xs): return isinstance(xs,list) and all(nm(x) for x in xs) and len({x.casefold() for x in xs})==len(xs)
def gate(c):
    """Treat missing observation separately from invalid/conflicting observations."""
    if not isinstance(c,dict): return "BLOCK","object required"
    if c.get("conflict") is True: return "BLOCK","conflicting observations"
    if c.get("conflict") is not None and type(c.get("conflict")) is not bool: return "BLOCK","invalid conflict flag"
    if c.get("inventory_complete") is not True: return "NOT VERIFIED","inventory incomplete"
    for k in ("nodes","vms","csv","csv_allowed","anti","aff","migration_overhead","policy_version"):
        if k not in c or c[k] is None: return "NOT VERIFIED",f"missing {k}"
    if not nm(c["policy_version"]): return "BLOCK","invalid policy version"
    ns,vs,cs,elig=c["nodes"],c["vms"],c["csv"],c["csv_allowed"]
    if not isinstance(ns,dict) or not ns or not names(list(ns)): return "BLOCK","invalid or duplicate node identity"
    if not isinstance(vs,list) or any(not isinstance(v,dict) for v in vs): return "BLOCK","VM inventory malformed"
    if any(not nm(v.get("name")) for v in vs) or not names([v["name"] for v in vs]): return "BLOCK","invalid or duplicate VM identity"
    if not isinstance(cs,dict) or not names(list(cs)): return "BLOCK","invalid CSV identity"
    if not isinstance(elig,dict): return "BLOCK","invalid CSV eligibility"
    if set(cs)!=set(elig): return "NOT VERIFIED","CSV eligibility coverage incomplete"
    for n,m in ns.items():
        if not isinstance(m,dict): return "BLOCK","node metadata invalid"
        if any(m.get(k) is None for k in ("ram","cpu","usable","site")): return "NOT VERIFIED",f"node evidence incomplete: {n}"
        if not nonneg(m["ram"]) or not nonneg(m["cpu"]) or type(m["usable"]) is not bool or not nm(m["site"]): return "BLOCK",f"node evidence invalid: {n}"
    if not any(m["usable"] for m in ns.values()): return "BLOCK","no usable node"
    for f,n in cs.items():
        if not nm(n) or n not in ns: return "BLOCK","unknown CSV owner"
        if not names(elig[f]) or not set(elig[f])<=set(ns): return "BLOCK","invalid CSV eligible nodes"
    for v in vs:
        for k in ("host","ram","cpu","allowed","migration_targets","failover_targets","role","state","excluded","no_lm","clustered","csv"):
            if v.get(k) is None:return "NOT VERIFIED",f"missing {v['name']}.{k}"
        if not nm(v["host"]) or v["host"] not in ns or not nm(v["csv"]) or v["csv"] not in cs:return "BLOCK","invalid host or CSV"
        if not nm(v["role"]) or not nonneg(v["ram"]) or not nonneg(v["cpu"]) or any(type(v[k]) is not bool for k in ("excluded","no_lm","clustered")):return "BLOCK","invalid VM metadata"
        if v["state"] not in ("Running","Off"):return "NOT VERIFIED","VM state outside abstraction"
        if v["state"]=="Off" and (v["ram"] or v["cpu"]):return "BLOCK","Off demand must be zero"
        for k in ("allowed","migration_targets","failover_targets"):
            if not names(v[k]) or not set(v[k])<=set(ns):return "BLOCK",f"invalid {k}"
        if not set(v["migration_targets"])<=set(v["allowed"]) or not set(v["failover_targets"])<=set(v["allowed"]):return "BLOCK","migration/failover eligibility contradicts placement eligibility"
    vn={v["name"] for v in vs}
    for k in ("anti","aff"):
        pairs=c[k]
        if not isinstance(pairs,list) or any(not isinstance(p,list) or len(p)!=2 or not names(p) or not set(p)<=vn for p in pairs): return "BLOCK","invalid policy pairs"
    ov=c["migration_overhead"]
    if not isinstance(ov,dict):return "BLOCK","invalid overhead"
    if any(ov.get(k) is None for k in ("ram","cpu")):return "NOT VERIFIED","migration overhead unknown"
    if not all(nonneg(ov[k]) for k in ("ram","cpu")):return "BLOCK","invalid overhead"
    if type(c.get("vm_moves_only",False)) is not bool:return "BLOCK","invalid mode"
    return "PASS","validated bounded synthetic schema"

def current(c): return {v["name"]:v["host"] for v in c["vms"]}
def movable(v): return v["clustered"] and not v["excluded"] and not(v["state"]=="Running" and v["no_lm"])
def merge_classes(old, additions):
    """Preserve all existing class memberships; add only explicitly supplied classes."""
    if old is None or additions is None: return {"status":"NOT VERIFIED","classes":None}
    if not names(old) or not names(additions):return {"status":"BLOCK","classes":None}
    out=list(old); seen={x.casefold() for x in out}
    for x in sorted(additions,key=lambda x:(x.casefold(),x)):
        if x.casefold() not in seen:out.append(x);seen.add(x.casefold())
    return {"status":"PASS","classes":out}

# SMT-LIB model: normal placement includes explicit Off-VM location/role policy,
# N-1 covers running clustered VMs; nonclustered lost on failed node not guaranteed.
def smt(c,place,failed=None):
    ns=sorted(n for n,m in c["nodes"].items() if m["usable"] and n!=failed)
    vs=sorted((v for v in c["vms"] if failed is None or (v["state"]=="Running" and (v["clustered"] or place[v["name"]]!=failed))),key=lambda v:v["name"])
    xs={v["name"]:f"x{i}" for i,v in enumerate(vs)}
    lines=["(set-logic QF_LIA)","(set-option :produce-models true)"]
    def add(s):lines.append("(assert "+s+")")
    for v in vs:
        m=v["name"];x=xs[m];lines.append(f"(declare-const {x} Int)")
        targets=set(v["allowed"])
        if failed is not None and place[m]==failed:targets &= set(v["failover_targets"])
        allowed=[f"(= {x} {i})" for i,n in enumerate(ns) if n in targets]
        add("(or "+" ".join(allowed)+")" if allowed else "false")
        if failed is None or place[m]!=failed: add(f"(= {x} {ns.index(place[m]) if place[m] in ns else -1})")
    for i,n in enumerate(ns):
        for k in ("ram","cpu"):
            terms=[f"(ite (= {xs[v['name']]} {i}) {v[k]} 0)" for v in vs]
            s="(+ 0 "+" ".join(terms)+")" if terms else "0"
            add(f"(<= {s} {c['nodes'][n][k]})")
    for k in ("anti","aff"):
        for a,b in c[k]:
            if a in xs and b in xs:add(f"({'distinct' if k=='anti' else '='} {xs[a]} {xs[b]})")
    return "\n".join(lines)+"\n(check-sat)\n",xs,ns

# Independent reference implementation uses literal node names and arithmetic,
# not the SMT encoder, its indexing, or its domain construction.
def direct_valid(c,assignment):
    vm={v["name"]:v for v in c["vms"]}
    for m,n in assignment.items():
        if not c["nodes"][n]["usable"] or n not in vm[m]["allowed"]:return False
    for n,meta in c["nodes"].items():
        for k in ("ram","cpu"):
            if sum(vm[m][k] for m,t in assignment.items() if t==n)>meta[k]:return False
    for a,b in c["anti"]:
        if a in assignment and b in assignment and assignment[a]==assignment[b]:return False
    for a,b in c["aff"]:
        if a in assignment and b in assignment and assignment[a]!=assignment[b]:return False
    return True
def oracle(c,place,failed=None):
    if failed is None:return dict(place) if direct_valid(c,place) else None
    survivor={}; lost=[]
    for v in c["vms"]:
        m=v["name"]
        if v["state"]!="Running":continue
        if place[m]!=failed:survivor[m]=place[m]
        elif v["clustered"]:lost.append(v)
    opts=[[n for n in sorted(v["failover_targets"]) if n!=failed and c["nodes"][n]["usable"]] for v in lost]
    for ts in itertools.product(*opts):
        a={**survivor,**{v["name"]:t for v,t in zip(lost,ts)}}
        if direct_valid(c,a):return a
    return None

class Engine:
    def __init__(self,case,z,folder=None):
        self.case=case;self.z=z;self.folder=folder;self.cache={};self.checks=[];self.unknown=False
        if folder: folder.mkdir(parents=True,exist_ok=True)
    def verify(self,place,failed=None):
        key=(tuple(sorted(place.items())),failed)
        if key in self.cache:return self.cache[key]
        query,xs,ns=smt(self.case,place,failed)
        status=self.z.run(query).splitlines()[0]; witness=None
        expected=oracle(self.case,place,failed); es="sat" if expected is not None else "unsat"
        if status=="unknown": self.unknown=True
        elif status not in ("sat","unsat") or status!=es:raise RuntimeError(f"Z3/oracle mismatch: {status} vs {es}")
        if status=="sat":
            if xs:
                query+="(get-value ("+" ".join(xs.values())+"))\n"
                data=self.z.run(query);val={x:int(i) for x,i in re.findall(r"\((x\d+)\s+(\d+)\)",data)}
                if set(val)!=set(xs.values()):raise RuntimeError("incomplete Z3 witness")
                witness={m:ns[val[x]] for m,x in xs.items()}
            else:witness={}
            if not direct_valid(self.case,witness):raise RuntimeError("invalid witness")
            by={v["name"]:v for v in self.case["vms"]}
            for m,n in witness.items():
                if n==failed or ((failed is None or place[m]!=failed) and n!=place[m]) or (failed is not None and place[m]==failed and n not in by[m]["failover_targets"]):raise RuntimeError("invalid failure witness")
        qid=f"Q{len(self.checks)+1:05d}"
        if self.folder:(self.folder/(qid+".smt2")).write_text(query)
        row={"id":qid,"placement":dict(place),"failed_node":failed,"z3":status,"oracle":es,"witness":witness}
        self.checks.append(row);self.cache[key]=row
        return row
    def state(self,place):
        # Test all failures even if normal fails, making reason explicit.
        v=[self.verify(place)]+[self.verify(place,n) for n,m in sorted(self.case["nodes"].items()) if m["usable"]]
        return all(x["z3"]=="sat" for x in v),[x["id"] for x in v]
    def transition(self,place,v,target):
        m=v["name"];src=place[m]
        if target==src or not movable(v) or not self.case["nodes"][target]["usable"] or target not in v["migration_targets"]:return False,None
        if v["state"]=="Running":
            # conservative pre-copy reservation: source still occupied; target must
            # fit incoming demand plus explicit live-migration destination overhead.
            for k in ("ram","cpu"):
                load=sum(w[k] for w in self.case["vms"] if place[w["name"]]==target)
                if load+v[k]+self.case["migration_overhead"][k]>self.case["nodes"][target][k]:return False,None
        p={**place,m:target};valid,ids=self.state(p)
        return valid,{"vm":m,"source":src,"target":target,"method":"Live" if v["state"]=="Running" else "OffMove","checks":ids}
def aligned(c,place,owners):
    return sum(place[v["name"]]==owners[v["csv"]] for v in c["vms"] if v["clustered"] and not v["excluded"])
def role_badness(c,place):
    # Don't worsen inferred role spread even where hard anti-affinity is not specified.
    roles=collections.defaultdict(list)
    for v in c["vms"]:
        if v["clustered"] and not v["excluded"]:roles[v["role"]].append(v)
    out={}
    for role,vs in roles.items():
        if len(vs)<2:continue
        # Original source calculates site availability from initial role placement.
        sites={c["nodes"][v["host"]]["site"] for v in vs}
        avail=max(1,sum(m["usable"] and m["site"] in sites for m in c["nodes"].values()))
        limit=max(1,(len(vs)+avail-1)//avail)
        co=collections.Counter(place[v["name"]] for v in vs)
        out[role]=[sum(max(0,n-limit) for n in co.values()), sum(n*n for n in co.values())]
    return out

def plan(case,z,folder=None,max_states=10_000):
    # Hash the exact evidence snapshot excluding expected-output labels.
    snapshot={k:v for k,v in case.items() if k not in ("id","expected","r2_expected")} if isinstance(case,dict) else case
    row={"id":case.get("id") if isinstance(case,dict) else None,"snapshot_sha256":digest(snapshot),"execution_authority":False,"actions":[]}
    gate_status,reason=gate(case);row.update(status=gate_status,reason=reason)
    if gate_status!="PASS":return row
    if type(max_states) is not int or max_states<1:raise ValueError("max_states must be positive")
    e=Engine(case,z,folder);pre=current(case);owners=dict(case["csv"])
    row.update(pre=pre,pre_owners=owners.copy(),checked=[])
    normal_n1,ids=e.state(pre);row["baseline_checks"]=ids
    if e.unknown:row.update(status="NOT VERIFIED",reason="solver returned unknown",checked=e.checks);return row
    if not normal_n1:
        row.update(status="FAIL",reason="baseline violates modeled normal or N-1 constraints; no changes",checked=e.checks);return row
    if any(n not in case["csv_allowed"][csv] or not case["nodes"][n]["usable"] for csv,n in owners.items()):
        row.update(status="BLOCK",reason="current CSV owner is not eligible/usable in explicit evidence",checked=e.checks);return row
    csv_actions=[]
    if not case.get("vm_moves_only",False):
        for csv,n in sorted(owners.items()):
            votes=collections.Counter(v["host"] for v in case["vms"] if v["csv"]==csv and v["clustered"] and not v["excluded"])
            allowed=[m for m in case["csv_allowed"][csv] if case["nodes"][m]["usable"]]
            best=min(allowed,key=lambda m:(-votes[m],m!=n,m))
            if votes[best]>votes[n]:
                csv_actions.append({"csv":csv,"source":n,"target":best,"method":"CsvOwner","checks":ids,"eligible":True})
                owners[csv]=best
    # Owner voting alone cannot change placement, but it is still advisory.
    # Search every reachable safe placement in a bounded graph. Every edge is
    # one authorized-by-fixture move, with destination reserve and N-1.
    vms=sorted(case["vms"],key=lambda v:v["name"]);names0=[v["name"] for v in vms]
    key=lambda p:tuple(p[n] for n in names0)
    start=key(pre); todo=collections.deque([start]); paths={start:[]}
    best=start; best_score=aligned(case,pre,owners); base_role=role_badness(case,pre)
    truncated=False
    while todo:
        k=todo.popleft();p=dict(zip(names0,k))
        score=aligned(case,p,owners)
        if score>best_score or (score==best_score and (len(paths[k]),k)<(len(paths[best]),best)):
            best,best_score=k,score
        for v in vms:
            if not movable(v):continue
            for target in sorted(v["migration_targets"]):
                if target==p[v["name"]]:continue
                alt={**p,v["name"]:target};ka=key(alt)
                if ka in paths:continue
                # No role badness regression at any step relative to previous state.
                before=role_badness(case,p);after=role_badness(case,alt)
                if any(after[r]>before[r] for r in after):continue
                valid,step=e.transition(p,v,target)
                if not valid:continue
                if len(paths)>=max_states:truncated=True;break
                paths[ka]=paths[k]+[step];todo.append(ka)
            if truncated:break
        if truncated:break
    if e.unknown or truncated:
        row.update(status="NOT VERIFIED",reason="solver unknown or safe-search budget exhausted",states=len(paths),checked=e.checks);return row
    selected=dict(zip(names0,best));actions=csv_actions+paths[best]
    assert e.state(selected)[0]
    row.update(status="PASS",reason="bounded plan valid; not execution authorization",
        disposition=("SAFE_PLAN" if actions else "SAFE_HOLD"),actions=actions,
        post=selected,post_owners=owners,states=len(paths),checked=e.checks,
        aligned_pre=aligned(case,pre,case["csv"]),aligned_post=aligned(case,selected,owners),
        role_pre=base_role,role_post=role_badness(case,selected))
    row["plan_sha256"]=digest({k:row[k] for k in ("snapshot_sha256","actions","post","post_owners","execution_authority")})
    return row

def verify_binding(row,new_case):
    if not isinstance(row,dict) or not isinstance(new_case,dict):return "BLOCK"
    if row.get("status")!="PASS" or row.get("execution_authority") is not False:return "BLOCK"
    new_snapshot={k:v for k,v in new_case.items() if k not in ("id","expected","r2_expected")}
    if digest(new_snapshot)!=row.get("snapshot_sha256"):return "BLOCK"
    fields=("snapshot_sha256","actions","post","post_owners","execution_authority")
    if any(k not in row for k in fields):return "BLOCK"
    return "PASS" if digest({k:row[k] for k in fields})==row.get("plan_sha256") else "BLOCK"

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("fixture",type=pathlib.Path);ap.add_argument("--max-states",type=int,default=10000);ap.add_argument("--queries",type=pathlib.Path)
    a=ap.parse_args();c=json.loads(a.fixture.read_text());print(json.dumps(plan(c,Z3(),a.queries,a.max_states),indent=2,sort_keys=True))
