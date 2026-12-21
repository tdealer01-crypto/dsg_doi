import json,copy,pathlib
R=pathlib.Path(__file__).resolve().parent
old=json.loads((R.parent/"fixtures.json").read_text())
def enhance(c):
 c=copy.deepcopy(c);c["policy_version"]="synthetic-r2-explicit-v1"
 c["csv_allowed"]={k:list(c["nodes"]) for k in c["csv"]}
 c["migration_overhead"]={"ram":0,"cpu":0}
 for v in c["vms"]:
  v["migration_targets"]=list(v["allowed"]);v["failover_targets"]=list(v["allowed"])
 return c
expected=["FAIL","PASS","PASS","PASS","FAIL","FAIL","PASS","PASS","PASS","PASS","PASS","PASS","BLOCK","PASS","NOT VERIFIED","NOT VERIFIED","BLOCK","PASS","FAIL","FAIL"]
cases=[enhance(c) for c in old]
for c,s in zip(cases,expected):c["r2_expected"]={"status":s}
def node(ram=16,cpu=12,site="s",usable=True):return dict(ram=ram,cpu=cpu,usable=usable,site=site)
def vm(name,host,ram,csv,**extra):
 v=dict(name=name,host=host,ram=ram,cpu=1,allowed=["A","B","C"],role=name,state="Running",excluded=False,no_lm=False,clustered=True,csv=csv);v.update(extra);return v
def make(id,vs,cs,expected,nodes=None,**kw):
 c=dict(id=id,inventory_complete=True,nodes=nodes or {n:node() for n in "ABC"},vms=vs,csv=cs,anti=[],aff=[],vm_moves_only=True,r2_expected=expected)
 c.update(kw);return enhance(c)
cases+=[
 make("R21_safe_staging_sequence",[vm("a","A",8,"Y"),vm("b","B",8,"X")],{"X":"A","Y":"B"},{"status":"PASS","moves":3,"aligned_post":2},nodes={"A":node(8),"B":node(8),"C":node(16)}),
 make("R22_explicit_migration_reservation",[vm("incoming","A",4,"X"),vm("existing","B",4,"X",no_lm=True)],{"X":"B"},{"status":"PASS","moves":0,"aligned_post":1},nodes={"A":node(16),"B":node(8),"C":node(16)}),
 make("R23_migration_target_restricted",[vm("incoming","A",4,"X"),vm("existing","B",4,"X",no_lm=True)],{"X":"B"},{"status":"PASS","moves":0,"aligned_post":1}),
 make("R24_csv_owner_restricted",[vm("a","A",2,"X"),vm("b","A",2,"X")],{"X":"B"},{"status":"PASS","owner":"B"},vm_moves_only=False),
 make("R25_missing_csv_eligibility",[vm("a","A",2,"X")],{"X":"A"},{"status":"NOT VERIFIED"}),
 make("R26_case_insensitive_duplicate",[vm("VM","A",2,"X"),vm("vm","B",2,"X")],{"X":"A"},{"status":"BLOCK"}),
 make("R27_incompatible_hard_policies",[vm("a","A",2,"X"),vm("b","B",2,"X")],{"X":"A"},{"status":"FAIL"},anti=[["a","b"]],aff=[["a","b"]]),
 make("R28_invalid_node_flag",[vm("a","A",2,"X")],{"X":"A"},{"status":"BLOCK"}),
 make("R29_failover_target_missing",[vm("a","A",2,"X")],{"X":"A"},{"status":"NOT VERIFIED"}),
 make("R30_failover_target_too_narrow",[vm("a","A",2,"X")],{"X":"A"},{"status":"FAIL"}),
 make("R31_unknown_migration_overhead",[vm("a","A",2,"X")],{"X":"A"},{"status":"NOT VERIFIED"}),
 make("R32_unknown_vm_state",[vm("a","A",2,"X",state="Paused")],{"X":"A"},{"status":"NOT VERIFIED"}),
 make("R33_budget_exhaustion",[vm("a","A",2,"X"),vm("b","B",2,"X")],{"X":"B"},{"status":"NOT VERIFIED","max_states":1}),
 make("R34_zero_vm_inventory",[],{"X":"A"},{"status":"PASS","moves":0}),
 make("R35_no_LM_preservation",[vm("a","A",3,"X",no_lm=True),vm("b","B",2,"X")],{"X":"B"},{"status":"PASS","moves":0}),
 make("R36_pool_spread_improvement",[vm("a1","A",2,"X",role="pool"),vm("a2","A",2,"X",role="pool"),vm("b1","B",2,"X",role="pool"),vm("b2","B",2,"X",role="pool")],{"X":"C"},{"status":"PASS","moves":2,"aligned_post":2}),
]
by={c["id"]:c for c in cases}
by["R22_explicit_migration_reservation"]["migration_overhead"]["ram"]=1
by["R23_migration_target_restricted"]["vms"][0]["migration_targets"]=["A","C"]
by["R24_csv_owner_restricted"]["csv_allowed"]["X"]=["B"]
del by["R25_missing_csv_eligibility"]["csv_allowed"]
by["R28_invalid_node_flag"]["nodes"]["A"]["usable"]="false"
del by["R29_failover_target_missing"]["vms"][0]["failover_targets"]
by["R30_failover_target_too_narrow"]["vms"][0]["failover_targets"]=["A"]
by["R31_unknown_migration_overhead"]["migration_overhead"]["ram"]=None
# Full-repacking isn't assumed; ensure old C04 improved plan cannot sacrifice N-1.
by["C04_n_minus_one_fragmentation"]["r2_expected"]["moves"]=0
by["C14_safe_live_positive"]["r2_expected"]["moves"]=1
by["C18_ambiguous_votes"]["r2_expected"]["owner"]="A"
(R/"fixtures_r2.json").write_text(json.dumps(cases,indent=2,sort_keys=True)+"\n")
