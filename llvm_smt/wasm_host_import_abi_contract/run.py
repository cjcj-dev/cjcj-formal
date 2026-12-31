#!/usr/bin/env python3
"""Wave 32 — check import coverage, signature evidence and the negative controls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
import z3
from guests import ABI, ADAPTER, PLUGIN, SDK, SPAWN, THREAD, W, check, extract, sig

HERE = Path(__file__).resolve().parent
POLL = W+"poll_oneoff"
# Limit the expected failure to the audited SDK. Any edited SDK must supply it.
AUDITED_SDK = "6cf04e9a79b10eca7f02344837d89309fbc9ea9eee853c24215d1119e57b1e37"
# Independent slot order, allowing local spellings. JS has no static i64 type.
ROLES = {
    POLL: ("in input inp", "out output", "n nsubscriptions", "nout count nevents"),
    W+"fd_write": ("fd", "iov vec iovs", "n count iovs_len", "out nwritten"),
    W+"fd_read": ("fd", "iov vec iovs", "n count iovs_len", "out nread"),
    W+"clock_time_get": ("id clock", "precision _prec prec", "out time"),
    W+"random_get": ("p ptr buf", "n len"), W+"proc_exit": ("code status",),
    "cj.print": ("ptr", "len", "fd"), "cj.panic": ("ptr", "len"),
}
# Additional adapter facilities without a fixed guest use site in this checkout.
EXTRAS = {
    "env.cjw_future_complete":3, "env.cjw_sched_wake":0, "env.cjw_js_array_get":2,
    "env.cjw_js_array_set":3, "env.cjw_promise_observe":3, "env.cjw_subscription_cancel":1,
    "env.cjw_thread_join":1, "cangjie_threads.spawn":1, "cangjie_threads.join":1,
    "cangjie_threads.is_main_thread":0,
}


def type_id(shape):
    # Unique on sequences of core value types, including the result separator.
    args,result = shape
    tokens = (*args, "->", *filter(None,result.split(",")))
    value = 0
    for token in tokens:
        value = 8*value + ("i32","i64","f32","f64","v128","->").index(token)+1
    return value


def violations(guest, host):
    """Find every witness to the negated, mode-projected subset and ABI laws."""
    keys = sorted(guest.keys() | host.keys())
    check(guest and host, "empty guest or host projection")
    width = len(keys)
    def bits(names):
        return z3.BitVecVal(sum(1<<i for i,k in enumerate(keys) if k in names),width)

    solver = z3.Solver()
    solver.set(timeout=5000)
    G, H, pick = z3.BitVecs("GuestImports HostExports selected",width)
    solver.add(G == bits(guest), H == bits(host))
    # A nonzero one-hot bit selects exactly one (module, field) in the union.
    solver.add(pick != 0, pick & (pick-1) == 0, pick & G != 0)
    reason = z3.Int("reason")
    labels = ["missing","arity","signature","order","result"]
    alternatives = [z3.And(reason==0, pick & (G & ~H) != 0)]
    for i,key in enumerate(keys):
        if key not in guest:
            continue
        shape = guest[key]
        check(key in ABI, f"new guest import {key} needs an ABI signature")
        expected = ABI[key]
        alternatives.append(z3.And(pick==1<<i, reason==2, z3.IntVal(type_id(shape)) != type_id(expected)))
        if key not in host:
            continue
        export = host[key]
        params = export.get("params")
        arity = len(shape[0])
        declared = export.get("native",len(params or []))
        if export.get("stub"):
            declared = len(expected[0])
        bad_arity = z3.IntVal(declared) != arity
        if params is not None and "native" in export:
            # Check both the actual Node callable and the optional JS wrapper.
            wrap = (z3.IntVal(arity)<len(params)-1 if params[-1:]==["..."]
                    else z3.IntVal(arity)!=len(params))
            bad_arity = z3.Or(bad_arity,wrap)
        bad_order = False
        if params is not None and key in ROLES and len(params)==len(ROLES[key]):
            bad_order = any(p not in names.split() for p,names in zip(params,ROLES[key]))
        bad_result = "returns" in export and export["returns"] != bool(expected[1])
        alternatives.append(z3.And(pick==1<<i, pick & H != 0, z3.Or(
            z3.And(reason==1,bad_arity), z3.And(reason==3,bad_order), z3.And(reason==4,bad_result))))
    solver.add(z3.Or(alternatives))
    seen = set()
    while True:
        status = solver.check()
        if status==z3.unsat:
            return seen
        check(status==z3.sat, "Z3 inconclusive: "+solver.reason_unknown())
        model = solver.model()
        bit, why = model[pick].as_long(), model[reason].as_long()
        seen.add((keys[bit.bit_length()-1],labels[why]))
        solver.add(z3.Or(pick!=bit,reason!=why))


def audit(inv, data, strict, audited):
    modes = data["modes"]
    preview = {k:v for k,v in inv.guest.items() if k.startswith(W)}
    cj = {k:v for k,v in inv.guest.items() if k.startswith("cj.")}
    env = {k:v for k,v in inv.guest.items() if k.startswith("env.")}
    check(inv.guest.keys()==preview.keys()|cj.keys()|env.keys()|{THREAD},"unassigned guest namespace")
    # Pin the shared command surface independently of the observed host names.
    for key in ABI:
        if key.startswith(W) and key not in preview:
            check(key[len(W):] in ("fd_tell","fd_sync","fd_prestat_get","clock_res_get"),
                  "lost guest dependency "+key)
    profiles = {"standaloneWasi":preview, "glueWasi":preview|env, "pluginHost":preview, "cjHost":cj}
    # Evaluate the generated module in isolation as well as the merged SDK path.
    checks = profiles | {"adapterOnly":preview, "stdio":{k:preview[k] for k in (W+"fd_write",W+"fd_read")}}
    hosts = modes | {k:data[k] for k in ("adapterOnly","stdio")}
    failures = []
    for name,guest in checks.items():
        found = violations(guest,hosts[name])
        print(f"{name}: {len(guest)} obligations, negation {'SAT' if found else 'UNSAT'}")
        for key,why in sorted(found):
            known = audited and (name,key,why)==("standaloneWasi",POLL,"missing")
            print(f"  {'KNOWN' if known else 'FAIL'} {why} {key} ({', '.join(inv.origins[key])})")
            if strict or not known:
                failures.append(f"{name} {why} {key}")

    for key,n in EXTRAS.items():
        check(len(modes["glueWasi"].get(key,{}).get("params",[]))==n and key in modes["glueWasi"],
              "adapter extension drift: "+key)
    check(modes["glueWasi"].get("env.cjw_host_exception_tag",{}).get("tag"),"lost host exception tag")
    plugin_extra = {W+n:ABI[W+n] for n in ("clock_res_get","fd_prestat_get","fd_sync","fd_tell")}
    check(not violations(plugin_extra,modes["pluginHost"]),"plugin extension drift")
    # Full unprojected unions expose optional/unsupported combinations as well.
    # CJ is injected by the SDK in both browser modes. The plugin rejects it.
    glue_only = {SPAWN,"env.cjw_host_retain","env.cjw_host_release","env.cjw_import_release"}
    unsupported = {"standaloneWasi":glue_only|{THREAD}, "glueWasi":{THREAD},
                   "pluginHost":glue_only|{THREAD,"cj.print","cj.panic"}}
    for mode,optional in unsupported.items():
        host = modes[mode] | (modes["cjHost"] if mode!="pluginHost" else {})
        gaps = violations(inv.guest,host)
        print(f"{mode} full union including optional targets: "+", ".join(
            f"{key} ({reason})" for key,reason in sorted(gaps)))
        for key,why in gaps:
            if key in profiles[mode] or (key in cj and mode!="pluginHost"):
                continue  # Checked above, including the audited poll_oneoff exception.
            if why!="missing" or key not in optional:
                failures.append(f"{mode} {why} {key}")
    check(not failures,"; ".join(failures))
    return profiles


def controls(data,profiles,verbose):
    # Start every negative control from a proven clean baseline, even when
    # the real checkout contains the standalone defect. No writes to sources.
    fallback = data["adapterOnly"][POLL]
    def complete(mode,host):
        return {POLL:fallback,**host} if mode=="standaloneWasi" else host
    count = 0
    def expect(mode,guest,host,key,why):
        nonlocal count
        actual = violations(guest,host)
        check(actual=={(key,why)},f"control {mode} {key} expected only {why}, got {actual}")
        count += 1
        if verbose:
            print(f"  KILLED {mode} {key} {why}")
    for mode,guest in profiles.items():
        host = complete(mode,data["modes"][mode])
        check(not violations(guest,host),f"non-clean control baseline {mode}")
        # Exhaust the projection, including any newly supported keys.
        for key in sorted(guest):
            mutant = host.copy()
            del mutant[key]
            expect(mode,guest,mutant,key,"missing")
    removed = count
    for mode,key,why,host in data["mutants"]:
        expect(mode,profiles[mode],complete(mode,host),key,why)
    source_count = count-removed
    check(source_count>=15,"lost source controls")
    for mode,key,shape in [
        ("cjHost","cj.print",(("i32","i64","i32"),"")),
        ("cjHost","cj.panic",sig(2)), ("glueWasi",W+"clock_time_get",sig(3))]:
        expect(mode,profiles[mode]|{key:shape},data["modes"][mode],key,"signature")
    glue = data["modes"]["glueWasi"]
    expect("glueWasi",profiles["glueWasi"],glue|{POLL:dict(glue[POLL],params=["output","input","n","count"])},
           POLL,"order")
    print(f"PASS {count} negative controls ({source_count} reparsed source edits, {removed} exhaustive removals, 4 ABI edits)")


def anchors(roots):
    entries = json.loads((HERE/"anchors.json").read_text())["anchors"]
    for item in entries:
        source = (roots[item["repo"]]/item["file"]).read_text()
        for symbol in item["symbols"]:
            check(symbol in source, f"{item['file']}: missing anchor {symbol}")
    print(f"PASS {len(entries)} source anchors")


def main():
    started = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict",action="store_true",help="fail even on the documented standalone poll_oneoff gap")
    parser.add_argument("-v","--verbose",action="store_true",help="print link inventory and individual controls")
    args = parser.parse_args()
    root = Path(os.environ.get("CJCJ_ROOT") or Path(__file__).resolve().parents[3] / "cjcj").resolve()
    rt = Path(os.environ.get("RT_ROOT") or Path(__file__).resolve().parents[3] / "cjcj-runtime").resolve()
    inv = extract(root,rt)
    print(f"Wave 32: {inv.files} package sources, {len(inv.foreign)} foreign declarations, "
          f"{len(inv.link)} runtime targets, {len(inv.routes)} dynamic routes, {len(inv.guest)} guest keys")
    result = subprocess.run(["node","--no-warnings","--expose-internals",HERE/"hosts.cjs",
                             root/SDK,root/ADAPTER,root/PLUGIN],check=True,stdout=subprocess.PIPE,timeout=4)
    data = json.loads(result.stdout)
    if args.verbose:
        for title,items in (("foreign",inv.foreign),("linked",inv.link),("guest",inv.guest),
                            ("origins",inv.origins),("hosts",data["modes"])):
            print(title,json.dumps(items,indent=2,sort_keys=True))
    audited = hashlib.sha256((root/SDK).read_bytes()).hexdigest()==AUDITED_SDK
    profiles = audit(inv,data,args.strict,audited)
    anchors({"cjcj":root,"cjcj-runtime":rt})
    controls(data,profiles,args.verbose)
    print(f"PASS no unrecognized violations ({time.monotonic()-started:.3f}s)")


if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,OSError,subprocess.SubprocessError,z3.Z3Exception) as error:
        sys.exit(f"FAIL: {error}")
