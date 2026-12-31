#!/usr/bin/env python3
"""Check import coverage, signature evidence and the negative controls."""
import argparse
import json
import os
from paired_smt import check_z3
import re
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
import z3
from guests import ABI, ADAPTER, PLUGIN, SDK, THREAD, W, check, extract, sig

HERE = Path(__file__).resolve().parent
POLL = W+"poll_oneoff"
# Independent slot order, allowing local spellings. JS has no static i64 type.
ROLES = {
    POLL: ("in input inp", "out output", "n nsubscriptions", "nout count nevents"),
    W+"fd_write": ("fd", "iov vec iovs", "n count iovs_len", "out nwritten"),
    W+"fd_read": ("fd", "iov vec iovs", "n count iovs_len", "out nread"),
    W+"clock_time_get": ("id clock", "precision _prec prec", "out time"),
    W+"random_get": ("p ptr buf", "n len"), W+"proc_exit": ("code status",),
    "cj.write": ("fd", "ptr", "len"), "cj.print": ("ptr", "len", "fd"), "cj.read": ("fd", "ptr", "cap"),
    "cj.random_fill": ("ptr", "len"), "cj.sleep_ms": ("ms",), "cj.exit": ("code",), "cj.panic": ("ptr", "len"),
    "cj.args_len": ("idx",), "cj.args_read": ("idx", "ptr"), "cj.env_len": ("idx",), "cj.env_read": ("idx", "ptr"),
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
        status = check_z3(solver)
        if status==z3.unsat:
            return seen
        check(status==z3.sat, "Z3 inconclusive: "+solver.reason_unknown())
        model = solver.model()
        bit, why = model[pick].as_long(), model[reason].as_long()
        seen.add((keys[bit.bit_length()-1],labels[why]))
        solver.add(z3.Or(pick!=bit,reason!=why))


CJ = {k:v for k,v in ABI.items() if k.startswith("cj.")}
JS_ASM = "packages/rt_wasm/asm/wasm_js_host.cj"


def js_modules(rt, js):
    """Import modules of every runtime assembly unit archived for wasm32-js."""
    cmake = (rt/"CMakeLists.txt").read_text()
    start = cmake.index('set(_wasm_eh_jspi "${_out}/wasm_eh_jspi.o")')
    guard = cmake.find('if (_platform STREQUAL "wasm32-js")', start)
    check(guard > 0 and cmake.count("asm/wasm_js_host.cj") == 1 and guard < cmake.index("asm/wasm_js_host.cj"),
          "wasm_js_host.cj must be archived for wasm32-js only")
    check('@When[asm_os == "js"]' in js, "JS host unit lost its target guard")
    return dict(re.findall(r"\.import_name\s+(\w+),\s*(\S+)", js)), re.findall(r"\.import_module\s+(\w+),\s*(\S+)", js)


def js_guest(js):
    """Core signatures of the imports in the wasm32-js host unit, by (module, field)."""
    types = {m[0]:(tuple(t.strip() for t in m[1].split(",") if t.strip()),m[2].strip())
             for m in re.findall(r"\.functype\s+(\w+)\s*\(([^)]*)\)\s*->\s*\(([^)]*)\)", js)}
    names = dict(re.findall(r"\.import_name\s+(\w+),\s*(\S+)", js))
    mods = dict(re.findall(r"\.import_module\s+(\w+),\s*(\S+)", js))
    check(names.keys() == mods.keys(), "unpaired JS import attributes")
    return {f"{mods[n]}.{names[n]}":types[n] for n in names}


def native_only(guest):
    """Z3: is there an import outside the 15 cj functions, or one with another type?"""
    keys = sorted(guest)
    pick = z3.Int("import")
    solver = z3.Solver()
    solver.set(timeout=5000)
    solver.add(z3.Or(*[z3.And(pick==i, z3.Or(z3.BoolVal(k not in CJ), z3.BoolVal(not k.startswith("cj.")),
               z3.IntVal(type_id(guest[k])) != (type_id(CJ[k]) if k in CJ else -1))) for i,k in enumerate(keys)]))
    result = check_z3(solver)
    check(result != z3.unknown, "Z3 inconclusive")
    return None if result == z3.unsat else keys[solver.model()[pick].as_long()]


def audit(inv, data, root, rt):
    modes = data["modes"]
    preview = {k:v for k,v in inv.guest.items() if k.startswith(W)}
    cj = {k:v for k,v in inv.guest.items() if k.startswith("cj.")}
    env = {k:v for k,v in inv.guest.items() if k.startswith("env.")}
    check(inv.guest.keys()==preview.keys()|cj.keys()|env.keys()|{THREAD},"unassigned guest namespace")
    check(len(CJ)==15 and cj==CJ, f"cj guest imports differ from the 15 host functions: {sorted(cj.keys()^CJ.keys())}")
    js = (rt/JS_ASM).read_text()
    js_modules(rt, js)
    guest = js_guest(js)
    bad = native_only(guest)
    check(bad is None, f"wasm32-js imports {bad}")
    print(f"wasm32-js: {len(guest)} runtime imports, {len(cj)} cj functions with compiler imports, "
          "0 wasi_snapshot_preview1, negation UNSAT")
    verify = (root/"packages/driver/src/WasmExportVerify.cj").read_text()
    check(re.search(r'func VerifyWasmJsHostImports.*?moduleName == "wasi_snapshot_preview1"\) \{\s*throw', verify, re.S),
          "driver no longer rejects preview1 imports in wasm32-js modules")
    for key in modes["sdkCj"].keys() | modes["adapterCj"].keys():
        check(key in CJ, "undeclared host function "+key)
    # WASI targets keep standard names and types. wasip2 and wasip3 adapt the same preview1 core module.
    check(not any(k in preview for k in CJ), "cj leaked into WASI")
    for key,shape in preview.items():
        check(ABI.get(key)==shape, "nonstandard WASI signature "+key)
    driver = (root/"packages/driver/src/Wasm_CJNATIVE.cj").read_text()
    check(driver.count('"--adapt", "wasi_snapshot_preview1=" + adapter')==2, "component adapter wiring drift")
    profiles = {"sdkCj":cj, "adapterCj":cj, "adapterEnv":env, "pluginHost":preview}
    failures = []
    for name,need in profiles.items():
        found = violations(need,modes[name])
        print(f"{name}: {len(need)} obligations, negation {'SAT' if found else 'UNSAT'}")
        failures += [f"{name} {why} {key} ({', '.join(inv.origins[key])})" for key,why in sorted(found)]
    for key,n in EXTRAS.items():
        check(key in modes["adapterEnv"] and len(modes["adapterEnv"][key].get("params",[]))==n, "adapter extension drift: "+key)
    check(modes["adapterEnv"].get("env.cjw_host_exception_tag",{}).get("tag"),"lost host exception tag")
    check(not failures,"; ".join(failures))
    return profiles, js


def controls(data,profiles,js,verbose):
    count = 0
    def expect(mode,guest,host,key,why):
        nonlocal count
        actual = violations(guest,host)
        check(actual=={(key,why)},f"control {mode} {key} expected only {why}, got {actual}")
        count += 1
        if verbose:
            print(f"  KILLED {mode} {key} {why}")
    for mode,guest in profiles.items():
        host = data["modes"][mode]
        for key in sorted(guest):
            mutant = dict(host)
            del mutant[key]
            expect(mode,guest,mutant,key,"missing")
    removed = count
    for mode,key,why,host in data["mutants"]:
        expect(mode,profiles[mode],host,key,why)
    source_count = count-removed
    check(source_count>=50,"lost source controls")
    for mode,key,shape in [
        ("sdkCj","cj.print",(("i32","i64","i32"),"")), ("adapterCj","cj.panic",sig(2)),
        ("sdkCj","cj.sleep_ms",(("i32",),"i32")), ("adapterCj","cj.clock_mono_ns",((),"i32"))]:
        expect(mode,profiles[mode]|{key:shape},data["modes"][mode],key,"signature")
    host = data["modes"]["sdkCj"]
    expect("sdkCj",profiles["sdkCj"],host|{"cj.write":dict(host["cj.write"],params=["ptr","fd","len"])},"cj.write","order")
    # Edits of the runtime unit: a WASI import, a wrong type and an unknown function.
    for old,new in [(".import_module cjw_js_import_write, cj",".import_module cjw_js_import_write, wasi_snapshot_preview1"),
                    (".functype cjw_js_import_sleep_ms (i64)",".functype cjw_js_import_sleep_ms (i32)"),
                    (".import_name cjw_js_import_read, read",".import_name cjw_js_import_read, fd_read")]:
        check(js.count(old)==1 and native_only(js_guest(js.replace(old,new))) is not None, "runtime control survived: "+new)
        count += 1
    check(len(data["rejected"])==6,"polyfill controls survived")
    count += 6
    print(f"PASS {count} negative controls ({source_count} reparsed source edits, {removed} exhaustive removals, "
          "5 ABI edits, 3 runtime import edits, 6 reintroduced polyfills)")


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
    parser.add_argument("-v","--verbose",action="store_true",help="print link inventory and individual controls")
    args = parser.parse_args()
    root = Path(os.environ.get("CJCJ_ROOT") or Path(__file__).resolve().parents[3] / "cjcj").resolve()
    rt = Path(os.environ.get("RT_ROOT") or Path(__file__).resolve().parents[3] / "cjcj-runtime").resolve()
    inv = extract(root,rt)
    print(f"{inv.files} package sources, {len(inv.foreign)} foreign declarations, "
          f"{len(inv.link)} runtime targets, {len(inv.routes)} dynamic routes, {len(inv.guest)} guest keys")
    result = subprocess.run(["node","--no-warnings","--expose-internals",HERE/"hosts.cjs",
                             root/SDK,root/ADAPTER,root/PLUGIN],check=True,stdout=subprocess.PIPE,timeout=15)
    data = json.loads(result.stdout)
    if args.verbose:
        for title,items in (("foreign",inv.foreign),("linked",inv.link),("guest",inv.guest),
                            ("origins",inv.origins),("hosts",data["modes"])):
            print(title,json.dumps(items,indent=2,sort_keys=True))
    profiles, js = audit(inv,data,root,rt)
    anchors({"cjcj":root,"cjcj-runtime":rt})
    controls(data,profiles,js,args.verbose)
    print(f"PASS no violations ({time.monotonic()-started:.3f}s)")


if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,OSError,subprocess.SubprocessError,z3.Z3Exception) as error:
        sys.exit(f"FAIL: {error}")
