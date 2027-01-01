"""Run the positive native probes of CBMC suites with GCC function counters."""

import concurrent.futures
import gzip
import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

from replay import FORMAL, HERE, ROOTS, witness_root

TMP = HERE / "runs" / "scratch"


def portable_arg(arg, work):
    arg = arg.replace(str(work), "$TMPDIR")
    for key, root in ROOTS.items():
        arg = arg.replace(str(root), f"${key.upper()}_ROOT")
    return arg.replace(str(FORMAL), "$FORMAL_ROOT")


def commands(p, row):
    if p.name in ("cbmc__binary_parsers", "cbmc__cjcj_runtime_c_abi"):
        return
    if p.name in (
        "cbmc__stdx_tls_impl_c",
        "cbmc__stdx_tls_ciphers_bio_c",
        "cbmc__stdx_crypto_compress_c",
    ):
        # These drivers require a separate cbmc executable even to start.
        # Use their exact positive harness and include flags for the live probe.
        ns = runpy.run_path(row["script"])
        for spec in ns["SPECS"]:
            extra = []
            if hasattr(spec, "stubs"):
                extra = [ns["HERE"] / spec.stubs if spec.stubs else None]
            yield (
                str(TMP),
                [
                    "-std=gnu11",
                    "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all",
                    *ns["flags_for"](spec, ROOTS["stdx"], *extra),
                    str(ns["HERE"] / spec.harness),
                ],
            )
    else:
        for cwd, args in row["commands"]:
            if "stdlib_root" in row:
                args = [a.replace(row["stdlib_root"], str(ROOTS["stdlib"])) for a in args]
            if any(a.startswith(("-DNEG", "-DFIND", "-DBUG", "-DMUTANT", "-DREACH")) for a in args):
                continue
            if "-o" not in args:
                continue
            k = args.index("-o")
            del args[k : k + 2]
            args = [a for a in args if a not in ("-O1", "-c")]
            yield cwd, args


def profile(job):
    label, script, cwd, args = job
    with tempfile.TemporaryDirectory(dir=TMP) as tmp:
        work = Path(tmp)
        if any(a.startswith("-DSC_VECTORS=") for a in args):
            runpy.run_path(script)["write_vectors"](work / "vectors.inc")
            args = [
                a if not a.startswith("-DSC_VECTORS=") else f'-DSC_VECTORS="{work}/vectors.inc"'
                for a in args
            ]
        args = [str((Path(cwd) / a).resolve()) if a.endswith(".c") else a for a in args]
        harness = next(a for a in args if a.endswith(".c") and "harness_" in a)
        cmd = ["/usr/bin/gcc", "-O0", "--coverage", "-fprofile-abs-path", *args, "-o", "probe", "-lm"]
        rows = []
        for call in [cmd, ["./probe"]]:
            r = subprocess.run(
                call, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=80
            )
            if r.returncode:
                print(
                    "failed", label, harness, r.stdout.decode(errors="replace")[-265:], file=sys.stderr
                )
                return
        for data in work.glob("*.gcda"):
            subprocess.run(
                ["gcov", "--json-format", str(data)], cwd=work, check=True, stdout=subprocess.DEVNULL
            )
        for report in work.glob("*.gcov.json.gz"):
            for file in json.load(gzip.open(report))["files"]:
                path = Path(file["file"]).resolve()
                for key, root in ROOTS.items():
                    if path.is_relative_to(root):
                        for f in file["functions"]:
                            if f["execution_count"] > 0:
                                rows.append(
                                    [
                                        key,
                                        str(path.relative_to(root)),
                                        f["name"],
                                        f["start_line"],
                                        f["execution_count"],
                                    ]
                                )
        return dict(
            suite=label,
            harness=str(Path(harness).relative_to(FORMAL)),
            hits=sorted(rows),
            exit_code=0,
            command=[portable_arg(a, work) for a in cmd],
        )


def main():
    jobs = []
    for path in sorted((HERE / "runs").glob("cbmc*")):
        row = json.loads(path.read_text())
        jobs.extend(
            (path.name.replace("__", "/"), row["script"], cwd, args) for cwd, args in commands(path, row)
        )
    os.environ["ASAN_OPTIONS"] = "detect_leaks=0:halt_on_error=1"
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        rows = [x for x in pool.map(profile, jobs) if x and x["hits"]]
    print(json.dumps(sorted(rows, key=lambda x: (x["suite"], x["harness"], x["command"]))))


if __name__ == "__main__":
    if "--inside" in sys.argv:
        with witness_root(ROOTS["stdlib"]) as stdlib:
            ROOTS["stdlib"] = stdlib
            main()
    else:
        TMP.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=HERE) as work:
            out = subprocess.check_output(
                [
                    "bwrap",
                    "--unshare-net",
                    "--ro-bind",
                    "/",
                    "/",
                    "--dev",
                    "/dev",
                    "--proc",
                    "/proc",
                    "--bind",
                    work,
                    str(TMP),
                    "--setenv",
                    "TMPDIR",
                    str(TMP),
                    "--chdir",
                    str(TMP),
                    sys.executable,
                    "-B",
                    __file__,
                    "--inside",
                ]
            )
        profiles = json.loads(out)
        if not profiles:
            sys.exit("No native profiles collected")
        (HERE / "profiles.json").write_bytes(out)
        print(len(profiles), "profiles", sum(len(x["hits"]) for x in profiles), "function hits")
