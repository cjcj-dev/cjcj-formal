#!/usr/bin/env python3
"""Native ASan/UBSan and bounded CBMC checks for the runtime's binary parsers.

The default build of each harness is runtime HEAD plus the guards marked
"GUARD (proposed)"; a pass says the guarded parser is safe. -DNEGATIVE_CONTROL is
HEAD itself (or a mutation marked SYNTHETIC) and has to fail on the named check.
CBMC runs one parser function per process (-DONLY=n), each limited to 30 seconds;
a whole harness without -DONLY does not finish in that time.

What CBMC covers: arbitrary contents, image size up to 2^40, any loop iteration
(inductive step). Limits: ELF at most 3 sections or program headers, PE at most 7
sections and 15 symbols, Mach-O cmdsize at most 1023, looked-up names at most 3 bytes,
demangler input at most 2 bytes. Larger values, and the full recursive demangler
grammar (demangle_grammar.inc), are fuzzed natively only.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAN = ("-std=gnu11 -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined "
       "-fno-sanitize-recover=all -Wall -Wextra -Werror -Wno-unused-function").split()
CBMC_FLAGS = ("--object-bits 10 --bounds-check --pointer-check --signed-overflow-check "
              "--unsigned-overflow-check --unwinding-assertions --slice-formula").split()
HEAP, SEGV = r"AddressSanitizer: heap-buffer-overflow", r"AddressSanitizer: SEGV"

# native: argv[1] -> (expected output, what it shows)
# cbmc: function number -> name; cbmc_neg: function number -> property that has to fail
# reach: function number -> code the proof has to reach, so that it cannot pass vacuously
SUITE = {
    "harness_elf_parser.c": {
        "unwind": 4,
        "native": {
            1: (HEAP, "[FIND] elf_image.cj elfFindSection: e_shoff + e_shnum*e_shentsize wraps (e_shoff=0xFFFFFFFFFFFFFFC0, e_shnum=1, e_shentsize=64)"),
            2: (HEAP, "[FIND] elf_image.cj elfFindSection: strtab sh_offset + sh_size wraps (64 + (2^64-64)), sh_name unchecked"),
            3: (HEAP, "[FIND] elf_image.cj elfFindSymbolAddr: symtab sh_offset + sh_size wraps ((2^64-24) + 24)"),
            4: (HEAP, "[FIND] elf_image.cj elfFindSymbolAddr: omCStrEquals runs past an unterminated .strtab"),
            5: (HEAP, "[FIND] elf_image.cj elfMainLoadBias: e_phoff + (i+1)*e_phentsize wraps (e_phoff=2^64-56)"),
            6: (HEAP, "[FIND] elf_image.cj elfMainLoadBias: e_phentsize < 56 accepted (4), p_vaddr read past the image"),
        },
        "cbmc": {0: "elfFindSection", 1: "elfFindSymbolAddr sections", 2: "elfMainLoadBias", 3: "elfFindSymbolAddr symbols"},
        "cbmc_neg": {0: r"elfFindSection .* read", 1: r"elfFindSymbolAddr .* read", 2: r"elfMainLoadBias .* read", 3: r"elfFindSymbolAddr symbol name read"},
        "reach": {0: ["elf section found"], 1: ["elf symbol table accepted"], 2: ["elf PT_PHDR found"], 3: ["elf symbol compared"]},
    },
    "harness_macho_parser.c": {
        "unwind": 4,
        "native": {
            1: (r"macho strict progress", "SYNTHETIC: cmdsize < 8 guard removed, cmdsize=0 loops forever"),
            2: (SEGV, "[FIND] macho_image.cj machoFindCjMetadataHeader: section addr + slide dereferenced unchecked (addr=8)"),
        },
        "cbmc": {0: "machoFindSegment", 1: "machoFindSection", 2: "machoContainsAddr"},
        "cbmc_neg": {0: r"macho strict progress", 1: r"macho strict progress", 2: r"macho strict progress"},
        "reach": {0: ["macho segment found"], 1: ["macho section found"], 2: ["macho add"]},
    },
    "harness_pe_parser.c": {
        "unwind": 9,
        "native": {
            1: (HEAP, "[FIND] pe_image.cj peFindSection: checks SizeOfRawData (0), reports VirtualSize (336) in file-buffer mode"),
            2: (SEGV, "[FIND] pe_image.cj peGetDataDirectory: UInt32(dirIndex) checked, UInt64(dirIndex) used (0x100000000)"),
        },
        "cbmc": {0: "peFindSection", 1: "peGetDataDirectory/peRvaToAddr", 2: "peParseCoffStrOffset", 3: "peParseHeader"},
        "cbmc_neg": {0: r"peFindSection reported range", 1: r"peGetDataDirectory entry read"},
        "reach": {0: ["pe section found", "pe long section name matched"], 1: ["pe rva resolved"], 3: ["pe header valid"]},
    },
    "harness_stackmap_demangle.c": {
        "unwind": 5,
        "native": {
            1: (HEAP, "[FIND] stackmap.cj BitsCursor.getBits: always loads 5 bytes (1-byte record 0x04)"),
            2: (r"rowBits \* recordNum does not wrap", "[FIND] stackmap.cj StackMapTableView.decode: u32 rowBits*recordNum wraps (32 * 0x10000000)"),
            3: (r"getDerivedPtrRows result", "[FIND] stackmap.cj getDerivedPtrRows: total + 1 wraps (total=0xFFFFFFFF)"),
            4: (r"run-length expansion", "[FIND] stackmap.cj StackSlotStream.nextSlotAddr: 38 bits of input expand to ~1.3e11 slots"),
            5: (r"findRow midpoint", "[FIND] stackmap.cj findRow: (left + right) >> 1 wraps for recordNum > 2^31 (abstract PC table)"),
            6: (r"expansion bounded by ar", "SYNTHETIC: dmAlloc without its cap check"),
            7: (r"dcGetNumber base-62", "[FIND] demangle_decompress.cj dcGetNumber: base-62 value wraps u64 (YLygHa16AHYG_); wrong name, memory-safe"),
        },
        "cbmc": {0: "FramePrologueView.decode", 1: "StackMapTableView.decode", 2: "findRow", 3: "getDerivedPtrRows",
                 4: "nextSlotAddr", 5: "dmAlloc", 6: "dmCat", 7: "dcExpandAt", 8: "dcExpandRange", 9: "BitsCursor.getBits"},
        "cbmc_neg": {1: r"stackmap rowBits", 2: r"stackmap findRow midpoint", 3: r"getDerivedPtrRows result",
                     4: r"stackmap run-length", 5: r"dmAlloc block inside arena", 9: r"stackmap getBits read"},
        "reach": {1: ["stackmap table decoded"], 4: ["stackmap ones run"], 7: ["demangle back-reference expanded"]},
    },
}

def run(cmd, timeout):
    try:
        p = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return None, "timed out after %ss" % timeout


def check_anchors(rt):
    bad = []
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        src = rt / a["file"]
        text = src.read_text(errors="replace") if src.is_file() else ""
        bad += ["%s: %s not found" % (a["file"], s) for s in a["symbols"] if not re.search(r"\b%s\b" % re.escape(s), text)]
        if not (HERE / a["harness"]).is_file():
            bad.append("missing harness " + a["harness"])
    return bad


def native(cc, name, spec, tmp):
    out = []
    for neg in (False, True):
        exe = Path(tmp) / (name + (".neg" if neg else ".ok"))
        rc, log = run([cc, *SAN, *(["-DNEGATIVE_CONTROL"] if neg else []), HERE / name, "-o", exe], 120)
        if rc != 0:
            return out + [(False, "%s %s build\n%s" % (cc, name, log[-1500:]))]
        if not neg:
            rc, log = run([exe], 120)
            out.append((rc == 0, "%s %s: %s" % (cc, name, (log.strip().splitlines() or ["no output"])[-1])))
            continue
        for case, (want, what) in spec["native"].items():
            rc, log = run([exe, str(case)], 60)
            ok = rc not in (0, None) and re.search(want, log) is not None
            out.append((ok, "%s %s negative %d: %s" % (cc, name, case, what)))
    return out


def prove(cbmc, name, unwind, fn, label, want):
    cmd = [cbmc, *CBMC_FLAGS, "--unwind", unwind, "-DONLY=%d" % fn]
    rc, log = run(cmd + (["-DNEGATIVE_CONTROL"] if want else []) + [HERE / name], 120)
    if want is None:
        return rc == 0 and "VERIFICATION SUCCESSFUL" in log, "cbmc %s %s: %s" % (name, label, "proved within bounds" if rc == 0 else log.strip()[-300:])
    hit = [l for l in log.splitlines() if l.endswith(": FAILURE") and re.search(r"\] line \d+ " + want, l)]
    return rc == 10 and bool(hit), "cbmc %s %s negative: %s" % (name, label, hit[0].strip() if hit else log.strip()[-300:])


def reaches(cbmc, name, unwind, fn, label, tags):
    log = run([cbmc, *CBMC_FLAGS, "--unwind", unwind, "-DONLY=%d" % fn, "-DVACUITY", HERE / name], 120)[1]
    missing = [t for t in tags if not re.search(r"REACH %s.*: FAILURE" % re.escape(t), log)]
    return not missing, "cbmc %s %s reaches: %s" % (name, label, ", ".join(missing or tags) + (" MISSING" if missing else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rt", type=Path, required=True, help="cjcj-runtime checkout, used for the anchor check")
    ap.add_argument("--cc", default="gcc")
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is not installed")
    ap.add_argument("--cbmc", default=os.environ.get("CBMC") or shutil.which("cbmc"), help="default: $CBMC, then PATH")
    args = ap.parse_args()

    results = [(False, "anchor " + b) for b in check_anchors(args.rt)] or [(True, "source anchors present in %s" % args.rt)]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 2) // 2))) as pool:
        jobs = [pool.submit(native, args.cc, n, s, tmp) for n, s in SUITE.items()]
        for j in jobs:
            results += j.result()
        if args.cbmc:
            jobs = []
            for n, s in SUITE.items():
                for fn, label in s["cbmc"].items():
                    jobs.append(pool.submit(prove, args.cbmc, n, s["unwind"], fn, label, None))
                    if fn in s["cbmc_neg"]:
                        jobs.append(pool.submit(prove, args.cbmc, n, s["unwind"], fn, label, s["cbmc_neg"][fn]))
                    if fn in s["reach"]:
                        jobs.append(pool.submit(reaches, args.cbmc, n, s["unwind"], fn, label, s["reach"][fn]))
            results += [j.result() for j in jobs]
        elif args.require_cbmc:
            results.append((False, "cbmc not found"))
    for ok, text in results:
        print("%s %s" % ("PASS" if ok else "FAIL", text))
    if not args.cbmc:
        print("SKIP cbmc not found; no proof was attempted")
    failed = sum(not ok for ok, _ in results)
    print("%d checks, %d failed" % (len(results), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
