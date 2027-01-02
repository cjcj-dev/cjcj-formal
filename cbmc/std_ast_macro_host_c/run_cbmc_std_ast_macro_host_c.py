#!/usr/bin/env python3
"""Model-check the nine CJ_* entry points of std.ast's macro_host_bridge.c.

The production file is kept under source/ and checked against snapshot.json.
Every case runs three ways: CBMC proves it, CBMC shows that its end is
reachable, and (with a C compiler) AddressSanitizer and UBSan run it on
sampled inputs. Each mutant changes one statement in a temporary copy of the
production file and must fail the named check.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE / "harness.c"
CBMC_FLAGS = ["--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
              "--undefined-shift-check", "--unwind", "4", "--unwinding-assertions"]
CASES = ["table_validation", "null_host", "host_queries", "owner_registration", "owner_race", "host_task",
         "reset_notify"]
EXPORTS = ["CJ_MacroCall_RegisterCleanerOwnerV1", "CJ_MacroCall_RunHostTaskV1", "CJ_MacroCall_ResetNotifyV1",
           "CJ_MacroCall_RegisterHostCallbacks", "CJ_CheckParentContext", "CJ_SetItemInfo", "CJ_GetChildMessages",
           "CJ_GetMacroPosition", "CJ_AST_DiagReport"]
CAS = """atomic_compare_exchange_strong_explicit(
        &g_hostCleanerOwner, &expected, requested, memory_order_release, memory_order_acquire)"""
NULL_DEREFERENCE = r"dereference failure: pointer NULL in "

# (name, case, production text, mutated text, failed property)
MUTANTS = [
    ("table-null", "table_validation", "table == NULL || ", "", NULL_DEREFERENCE + r"table->structSize"),
    ("table-larger", "table_validation", "structSize != sizeof", "structSize < sizeof",
     "only the exact table size is accepted"),
    ("table-unchecked", "table_validation", "table->structSize != sizeof(MacroHostCallbacks)", "false",
     "only the exact table size is accepted"),
    ("table-relaxed", "table_validation", "table, memory_order_release", "table, memory_order_relaxed",
     "pointers are published with release"),
    ("host-relaxed", "null_host", "&g_hostCallbacks, memory_order_acquire", "&g_hostCallbacks, memory_order_relaxed",
     "published pointers are read with acquire"),
    ("parent-null", "null_host", "host != NULL && host->check", "host->check", NULL_DEREFERENCE + "host->check"),
    ("item-null", "null_host", "if (host != NULL) {\n        host->setItemInfo", "{\n        host->setItemInfo",
     NULL_DEREFERENCE + "host->setItemInfo"),
    ("children-null", "null_host", "host == NULL ? NULL : ", "", NULL_DEREFERENCE + "host->getChildMessages"),
    ("position-null", "null_host", "if (host != NULL) {\n        host->getMacroPosition",
     "{\n        host->getMacroPosition", NULL_DEREFERENCE + "host->getMacroPosition"),
    ("report-null", "null_host", "host == NULL ? 0 : ", "", NULL_DEREFERENCE + "host->astDiagReport"),
    ("position-unset", "null_host", "    *line = 0;\n", "", "no host means a zero position"),
    ("position-overwritten", "host_queries", "fileID, line, column);\n        return;", "fileID, line, column);",
     "the host position is kept"),
    ("position-swapped", "host_queries", "getMacroPosition(context, fileID, line, column)",
     "getMacroPosition(context, fileID, column, line)", "position arguments are forwarded"),
    ("report-swapped", "host_queries", "tokensBytes, message, hint);", "tokensBytes, hint, message);",
     "diagnostic arguments are forwarded"),
    ("owner-not-prepared", "host_queries", "{\n    PrepareHostCleanerOwner();\n    return atomic", "{\n    return atomic",
     "the owner is prepared before host code runs"),
    ("conflict-continues", "host_queries", "        abort();\n", "", "the owner is prepared before host code runs"),
    ("owner-not-idempotent", "owner_registration", " || expected == requested", "",
     "the first owner wins and may repeat"),
    ("owner-null", "owner_registration", "if (setter == NULL)", "if (false)", "the first owner wins and may repeat"),
    ("owner-overwritten", "owner_registration", CAS + " || expected == requested",
     "(atomic_store_explicit(&g_hostCleanerOwner, requested, memory_order_release), expected == NULL)",
     "a registered owner never changes"),
    ("owner-check-then-store", "owner_race", CAS,
     "((expected = atomic_load_explicit(&g_hostCleanerOwner, memory_order_acquire)) == NULL &&\n"
     "        (atomic_store_explicit(&g_hostCleanerOwner, requested, memory_order_release), true))",
     "overlapping registrations agree on one owner"),
    ("owner-relaxed", "owner_race", "requested, memory_order_release", "requested, memory_order_relaxed",
     "pointers are published with release"),
    ("task-no-owner", "host_task", " || atomic_load_explicit(&g_hostCleanerOwner, memory_order_acquire) == NULL", "",
     "an incomplete request starts nothing"),
    ("task-no-callback", "host_task", " || callback == NULL", "", "invalid|pointer NULL|function pointer|an incomplete"),
    ("task-allocation", "host_task", "if (task == NULL)", "if (false)", NULL_DEREFERENCE + "task->callback"),
    ("task-refused-kept", "host_task", "    if (handle == NULL) {\n        free(task);\n    }\n", "",
     "task storage is always released"),
    ("task-freed-on-success", "host_task", "if (handle == NULL) {\n        free", "if (handle != NULL) {\n        free",
     "task storage is released once"),
    ("task-read-after-release", "host_task",
     "    const HostTask task = *(HostTask*)argument;\n    free(argument);\n",
     "    free(argument);\n    const HostTask task = *(HostTask*)argument;\n", "dereference failure: deallocated"),
    ("task-not-prepared", "host_task", "free(argument);\n    PrepareHostCleanerOwner();", "free(argument);",
     "the owner is prepared before host code runs"),
    ("notify-null", "reset_notify", "if (context == NULL)", "if (false)", NULL_DEREFERENCE + "notify->"),
    ("notify-not-prepared", "reset_notify", "    PrepareHostCleanerOwner();\n    const HostResetNotify",
     "    const HostResetNotify", "the owner is prepared before host code runs"),
    ("notify-swapped", "reset_notify", "type, typeLength, message, messageLength);",
     "type, messageLength, message, typeLength);", "notification arguments are forwarded"),
]


def run(command, timeout=120):
    done = subprocess.run(command, text=True, capture_output=True, timeout=timeout)
    return done.returncode, done.stdout + done.stderr


def cbmc(source, case, *defines):
    return run(["cbmc", str(HARNESS), "-DMODEL", f"-DCASE={case}", f'-DSOURCE="{source}"',
                *(defines or ("-DREACH=0",)), *CBMC_FLAGS])


def failures(output):
    return re.findall(r"^\[.*\] line \d+ (.*): FAILURE$", output, re.M)


def load_source(stdlib):
    snapshot = json.loads((HERE / "snapshot.json").read_text())
    source = HERE / snapshot["source"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != snapshot["sha256"]:
        raise SystemExit("[FAIL] source/ does not match snapshot.json")
    candidates = (stdlib / snapshot["path"], stdlib / "stdlib" / snapshot["path"]) if stdlib else ()
    production = next((path for path in candidates if path.is_file()), None)
    if production:
        if production.read_bytes() != source.read_bytes():
            raise SystemExit(f"[FAIL] {snapshot['path']} changed; refresh source/ and snapshot.json")
        print("[PASS] source: identical to the given cjcj-std tree")
    else:
        print(f"[INFO] source: {snapshot['repository']} {snapshot['revision']} snapshot")
    text = source.read_text()
    exported = re.findall(r"^[\w* ]+?\**\s*(CJ_\w+)\(", text, re.M)
    if sorted(exported) != sorted(EXPORTS):
        raise SystemExit(f"[FAIL] exported entry points changed: {exported}")
    missing = [name for name in EXPORTS if name not in HARNESS.read_text()]
    if missing:
        raise SystemExit(f"[FAIL] entry points without a harness: {missing}")
    return source, text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, help="cjcj-std tree to compare with the snapshot")
    parser.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is not installed")
    args = parser.parse_args()
    source, text = load_source(args.stdlib)
    failed = 0

    def report(passed, name, detail):
        nonlocal failed
        failed += not passed
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}", flush=True)

    compiler = shutil.which("clang") or shutil.which("gcc")
    with tempfile.TemporaryDirectory() as directory:
        if compiler:
            for case in CASES:
                binary = Path(directory) / case
                code, output = run([compiler, "-g", "-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                                    f"-DCASE={case}", f'-DSOURCE="{source}"', str(HARNESS), "-o", str(binary)])
                if code == 0:
                    code, output = run([str(binary)])
                report(code == 0, f"{case}/sanitizers", "no finding" if code == 0 else output[-400:])
        else:
            print("[SKIP] sanitizers: no C compiler")
        if not shutil.which("cbmc"):
            print(f"[{'FAIL' if args.require_cbmc else 'SKIP'}] cbmc is not installed")
            return 1 if args.require_cbmc or failed else 0
        for case in CASES:
            code, output = cbmc(source, case)
            report(code == 0 and "VERIFICATION SUCCESSFUL" in output, f"{case}/proof",
                   "; ".join(failures(output)) or output.strip().splitlines()[-1])
            code, output = cbmc(source, case, "-DREACH=1")
            report(failures(output) == ["the case reaches its end"], f"{case}/reachable",
                   "; ".join(failures(output)) or "end not reached")
        for name, case, old, new, expected in MUTANTS:
            if text.count(old) != 1:
                report(False, f"{case}/{name}", f"mutated text occurs {text.count(old)} times")
                continue
            mutant = Path(directory) / f"{name}.c"
            mutant.write_text(text.replace(old, new))
            code, output = cbmc(mutant, case)
            hit = [item for item in failures(output) if re.search(expected, item)]
            report(code == 10 and bool(hit), f"{case}/{name}",
                   f"rejected: {hit[0]}" if hit else f"exit {code}: {failures(output) or output[-300:]}")
        # The bridge owns the task again when submission returns NULL. A host that
        # ran the task must therefore return a handle.
        code, output = cbmc(source, "host_task", "-DREACH=0", "-DRUN_THEN_REFUSE")
        report("task storage is released once" in failures(output), "host_task/submit-contract",
               "a host that runs the task must return a handle")
    print(f"{len(CASES)} proofs, {len(MUTANTS)} mutants, {failed} failures")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
