#!/usr/bin/env python3
"""Wave 28. Source-backed contracts for the remaining std production files."""

import os, sys, re, json, hashlib, argparse
from itertools import product
from collections import Counter, deque
from pathlib import Path

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
sys.dont_write_bytecode = True
import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STDLIB_ROOT", "/root/cj_build/wt_010_stdlib"))
BASE = Path(os.environ.get("FORMAL_ROOT", str(HERE.parents[1])))
PREFIX = "stdlib/libs/std/"
sys.path.insert(0, str(BASE / "scripts"))
import coverage_report as coverage
import check_source_anchors as csa

models = {}
bindings = {}
source = {}
stats = Counter()
controls = set()
proofs = set()
witnesses = set()
B = (False, True)


def must(condition, detail):
    if not condition:
        raise AssertionError(detail)


def model(spec):
    """Each row gives one file and declarations used in its contract."""

    def register(fn):
        name = fn.__name__
        must(name not in models, name)
        models[name] = fn
        for row in spec.strip().splitlines():
            key, *symbols = row.split()
            must(key not in bindings and symbols, row)
            bindings[key] = (name, symbols)
        return fn

    return register


def inventory():
    prod = {str(f.relative_to(ROOT)) for f in (ROOT / PREFIX).rglob("*.cj") if coverage.is_prod_source(f)}
    skip = {
        HERE / "anchors.json",
        BASE / "tla/stdlib_stdx_tools_top_l0_symbols/anchors.json",
    }
    paths = sorted(p for p in BASE.rglob("anchors.json") if p.resolve() not in skip and "top_l0" not in p.parent.name)
    must(paths, "formal")
    entries = [e for p in paths for e in csa.extract_entries(json.loads(p.read_text()), p.parent.name)]
    prior = {e["file"] for e in entries if e["repo"] == "stdlib"} & prod
    print(f"formal: {len(paths)} manifests, {len(prior)} production files")
    return prod, prior


def manifest():
    rows = []
    for k, (name, syms) in sorted(bindings.items()):
        path = PREFIX + k + ".cj"
        raw = (ROOT / path).read_bytes()
        s = source[k] = raw.decode()
        code = re.sub(
            r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"', lambda m: "\n" * m.group().count("\n"), s, flags=re.S
        )
        lines = {}
        pats = []
        for sym in syms:
            decl = (
                "package"
                if sym in ("std", "std.crypto")
                else r"(?:func|prop|class|struct|enum|interface|type|macro|const|let|var)"
            )
            pat = r"\b" + decl + r"\s+" + re.escape(sym) + r"\b"
            m = re.search(pat, code)
            must(m and csa.symbol_present(s, sym), (path, sym))
            lines[sym] = code.count("\n", 0, m.start()) + 1
            pats.append(pat)
        rows.append(
            dict(
                file=path,
                model=name,
                contract=models[name].__doc__,
                symbols=syms,
                lines=lines,
                patterns=pats,
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
    return {"repo": "cangjie-runtime", "anchors": rows}


def audit():
    prod, prior = inventory()
    data = json.loads((HERE / "anchors.json").read_text())
    entries = csa.extract_entries(data, "wave28")
    files = {e["file"] for e in entries}
    needed = prod - prior
    must(
        needed == files and len(files) == len(entries),
        ("coverage drift", sorted(needed - files), sorted(files - needed)),
    )
    expected = manifest()
    for row, ref in zip(data["anchors"], expected["anchors"]):
        must(row == ref, ("manifest or source drift", ref["file"]))
    must(data == expected, "wrong repository or incomplete manifest")
    count = 0
    for e in entries:
        s = (ROOT / e["file"]).read_text()
        must(
            e["repo"] == "stdlib"
            and e["symbols"]
            and all(csa.symbol_present(s, t) for t in e["symbols"])
            and all(re.search(p, s) for p in e["patterns"]),
            e["file"],
        )
        count += len(e["symbols"])
    print(
        f"Production {len(prior)}/{len(prod)} + {len(files)} = {len(files|prior)}/{len(prod)} (100%). Verified {count}/{count} symbol sites, including two packages."
    )
    return sorted(files)


def check(ok, detail):
    must(ok, detail)
    stats["finite"] += 1


def guard(key, *parts):
    for part in parts:
        must(part in source[key], (key, part))


def prove(name, pre, contract, mutant=None):
    """Require a live domain, no counterexample, and a real violating input per mutation."""
    must(name not in proofs, name)
    s = z.Solver()
    s.set(timeout=7000)
    s.add(pre)
    must(s.check() == z.sat, ("unreachable", name))
    s.push()
    s.add(z.Not(contract))
    r = s.check()
    must(r == z.unsat, (name, r, s.model() if r == z.sat else s.reason_unknown()))
    s.pop()
    proofs.add(name)
    if mutant is not None:
        s.add(z.Not(mutant))
        must(s.check() == z.sat, ("control survived", name))
        m = s.model()
        must(
            z.is_true(m.eval(contract, model_completion=True))
            and z.is_false(m.eval(mutant, model_completion=True)),
            name,
        )
        controls.add(name)
        print("  REJECT", name, "at", " ".join(str(d) + "=" + str(m[d]) for d in m.decls() if not d.arity()))


def witness(name, condition):
    must(name not in witnesses and condition, name)
    witnesses.add(name)
    print("  OBSERVED", name)


def machine(name, start, edges, valid, done=None):
    """Exhaust reachable graph. Check enabled moves and paths to completion."""
    q = deque([start])
    seen = {start}
    rev = {}
    finals = set()
    while q:
        u = q.popleft()
        must(valid(u), (name, u))
        moves = list(edges(u))
        if done and done(u):
            must(not moves, (name, "nonterminal", u))
            finals.add(u)
        else:
            must(moves, (name, "dead end", u))
        for v in moves:
            stats["transitions"] += 1
            rev.setdefault(v, set()).add(u)
            if v not in seen:
                seen.add(v)
                q.append(v)
    if done:
        q = deque(finals)
        while q:
            for u in rev.get(q.popleft(), set()) - finals:
                finals.add(u)
                q.append(u)
        must(seen == finals, (name, "trapped"))
    stats["machines"] += 1
    stats["states"] += len(seen)
    return seen


def words(alphabet, n):
    for length in range(n + 1):
        yield from product(alphabet, repeat=length)


@model("""
std std
crypto/crypto std.crypto
core/annotation AnnotationKind
core/c_type CType
core/type_alias Byte Int UInt
interop/arkts/arkts ArkTSType
""")
def declarations():
    """Package roots, distinct annotation targets, marker visibility and alias widths."""
    for key in ("std", "crypto/crypto"):
        check(source[key].split("*/")[-1].strip() == "package " + bindings[key][1][0], key)
    targets = re.findall(r"\|\s*(\w+)", source["core/annotation"])
    check(
        targets
        == "Type Parameter Init MemberProperty MemberFunction MemberVariable EnumConstructor GlobalFunction GlobalVariable Extension".split(),
        targets,
    )
    guard("core/c_type", "sealed interface CType {}")
    guard("interop/arkts/arkts", '@When[arkts_interop == "on"]' + "\n@ArkTS\npublic interface ArkTSType {}")
    types = dict(re.findall(r"public type (\w+) = (\w+)", source["core/type_alias"]))
    check(types == dict(Byte="UInt8", Int="Int64", UInt="UInt64"), types)
    x = z.BitVec("byte", int(types["Byte"][4:]))
    wide = z.ZeroExt(56, x)
    prove(
        "byte widening preserves magnitude",
        True,
        z.And(wide >= 0, wide < 256, z.Extract(7, 0, wide) == x),
        z.SignExt(56, x) >= 0,
    )


@model("""
core/flow composition
core/object refEq intrinsicRefEq
core/extern_runtime Extern getPayload setExtern getExtern
interop/interop ExportedRef validateHandle invalidHandle
""")
def references():
    """Composition order, identity, payload store/load and single-threaded handle initialization."""
    guard("core/flow", "g(f(x))")
    guard("core/object", "return intrinsicRefEq(a, b)")
    guard("core/extern_runtime", "setExtern(this, payload)", "getExtern(e)")
    guard(
        "interop/interop",
        "invalidHandle: UInt64 = UInt64.Max",
        "if (handle == invalidHandle)",
        "handle = ExportTable.createExportHandle(this)",
    )
    I = z.IntSort()
    a, b, c, x = z.Ints("a b c x")
    f, g = [z.Function(n, I, I) for n in ("f", "g")]
    payload = z.Array("payload", I, I)
    t = z.Store(payload, a, x)
    prove(
        "extern alias and composition",
        True,
        z.And(
            t[b] == z.If(a == b, x, payload[b]),
            z.Implies(a == b, g(f(a)) == g(f(b))),
            z.Implies(z.And(a == b, b == c), a == c),
        ),
    )
    h, j, k = z.BitVecs("old first second", 64)
    init = lambda old, new: z.If(old == -1, new, old)
    once = init(h, j)
    prove(
        "second validation is inert",
        z.And(j != -1, k != -1),
        z.And(once != -1, init(once, k) == once),
        k == once,
    )


@model("""
core/error Error toString resetFailureMessageV1
core/exception Exception getStackTraceImpl resetFailureMessageV1
core/illegal_memory_exception IllegalMemoryException
core/incompatible_package_exception IncompatiblePackageException
core/local_region_out_of_memory_error LocalRegionOutOfMemoryError
core/negative_array_size_exception NegativeArraySizeException
core/out_of_memory_error OutOfMemoryError
core/spawn_exception SpawnException
core/stack_overflow_error StackOverflowError getIsFolded printStackTrace
core/stack_trace_element StackTraceElement equals decodeRawStackTrace
core/unimplemented_exception UnimplementedException
core/unsupported_exception UnsupportedException
ast/exception ASTException ParseASTException
collection/concurrent_modification_exception ConcurrentModificationException
""")
def failures():
    """Dynamic exception names, detail propagation, frame triples, filtering and fold markers."""
    names = set()
    for k, (name, syms) in bindings.items():
        if name != "failures" or k == "core/stack_trace_element":
            continue
        for cls in syms:
            if not cls[0].isupper():
                continue
            chunk = source[k].split("class " + cls + " ", 1)[1].split("\n}", 1)[0]
            check(
                re.search(r'func getClassName\(\): String \{\s*return "(\w+)"', chunk)[1] == cls
                and cls not in names,
                cls,
            )
            names.add(cls)
            if cls in ("Error", "Exception"):
                guard(k, "return detailMessage", "if (message.isEmpty())", "return className")
            else:
                check(
                    ("<: " + ("Error" if cls.endswith("Error") else "Exception")) in chunk
                    and "super(message)" in chunk,
                    cls,
                )
                check(
                    ('super("UnimplementedException")' if cls == "UnimplementedException" else "super()")
                    in chunk,
                    cls,
                )
    guard("core/exception", "arraySize(pcArray) / 3", "i * 3 + 2", "clone(0..eleSize)")
    guard(
        "core/stack_overflow_error", "size % 3 == 1", "arrayGet(pcArray, size - 1)", "traceElementArray[0]"
    )
    for field in ("declaringClass", "methodName", "fileName", "lineNumber"):
        guard("core/stack_trace_element", f"this.{field} == other.{field}")
    # Default constructors supply an empty message except for UnimplementedException.
    m, c = z.Ints("messageLength classLength")
    display = lambda sep: z.If(m == 0, c, c + sep + m)
    correct = lambda length: z.And((length == c) == (m == 0), z.Implies(m > 0, length - c == m + 2))
    prove(
        "empty message suppresses separator", z.And(c > 0, m >= 0), correct(display(2)), correct(c + 2 + m)
    )
    n, i, used, line, size = z.Ints("words frame kept line filename")
    keep = z.And(z.Not(z.And(line == 0, size == 0)), line != -1)
    count = used + z.If(keep, 1, 0)
    bound = lambda last: z.And(
        last < n,
        count <= i + 1,
        count <= n / 3,
        keep == z.Not(z.Or(z.And(line == 0, size == 0), line == -1)),
    )
    prove(
        "frame compaction",
        z.And(n >= 0, i >= 0, i < n / 3, used >= 0, used <= i, size >= 0),
        bound(3 * i + 2),
        bound(3 * i + 3),
    )
    prove("fold marker is outside frame words", z.And(n >= 1, n % 3 == 1), n - 1 == 3 * (n / 3))
    witness(
        "all filtered frames leave no element zero for StackOverflowError",
        z.is_true(z.simplify(z.substitute(keep, (line, z.IntVal(-1))) == False)),
    )


@model("""
core/exclusive_scope exclusiveScope ExclusiveScopeException
core/runtime_call_throw_exception throwImplicitException
core/thread ThreadState parse
core/thread_common handleError handleException
core/macro_reset_failure reportResetFailureV1
runtime/runtime_threadInfo ThreadInfo getThreadCount getNativeThreadCount getBlockingThreadCount
""")
def dispatch():
    """Thread state decoding, handler outcomes, implicit errors and reset callback status precedence."""
    fields = re.findall(
        r"case (\d+) => (\w+)", source["core/thread"].split("static func parse")[1].split("\n    }")[0]
    )
    check(fields == list(zip("0123", "Terminated Ready Running Pending".split())), fields)
    for _, label in fields:
        guard("core/thread", f'case {label} => "{label}"')
    for prefix in ("", "Blocking", "Native"):
        guard(
            "runtime/runtime_threadInfo",
            f"Int64(get{prefix}ThreadCount())",
            f"return Int64(get{prefix}ThreadNumber())",
        )
    cases = re.findall(
        r"case (\d) =>\s*(?:var msg =[^\n]+\s*)?throw (\w+)", source["core/runtime_call_throw_exception"]
    )
    for j, local in enumerate(B[::-1]):
        expected = [
            "OutOfMemoryError",
            "StackOverflowError",
            "globalOutOfMemoryError",
            "IncompatiblePackageException",
            "LocalRegionOutOfMemoryError" if local else "OutOfMemoryError",
        ]
        check(cases[5 * j : 5 * j + 5] == list(zip("01234", expected)), cases)
    guard(
        "core/exclusive_scope",
        "case Val(v) => v",
        "case Ex(e) => throw ExclusiveScopeException(e)",
        "case Err(e) => throw e",
    )
    guard(
        "core/thread_common",
        "CJ_CORE_Abort()",
        "case _: OutOfMemoryError",
        "case None => ex.printStackTrace()",
    )

    # 0 = value, 1 = Exception, 2 = Error. Assume diagnostics complete.
    def steps(s):
        phase, outcome, handler, nested = s
        if phase == "run":
            for v in range(3):
                yield ("capture", v, 0, 0)
        if phase == "capture":
            yield (("return", "wrapped", "rethrow")[outcome], outcome, 0, 0)
        if phase in ("wrapped", "rethrow"):
            yield ("default", outcome, 0, 0)
            for h in range(3):
                yield ("abort" if outcome == 2 and h == 2 else "handled", outcome, 1, h)

    machine(
        "exclusive completion",
        ("run", 0, 0, 0),
        steps,
        lambda s: (s[0] == "abort") == (s[1] == 2 and s[3] == 2)
        and (s[0] != "return" or s[1] == 0)
        and (s[0] != "wrapped" or s[1] == 1),
        lambda s: s[0] in ("return", "abort", "default", "handled"),
    )
    guard(
        "core/macro_reset_failure",
        "notify.isNull()",
        "typeName.isNull()",
        "acknowledged == 0",
        "LibC.free(messageBytes)",
    )
    notify, typ, known, empty, failed, ack = z.Bools("notify typeptr known empty failed ack")
    status = z.If(
        z.Not(notify),
        -1,
        z.If(z.Not(typ), -2, z.If(z.Not(known), -4, z.If(empty, -2, z.If(failed, -3, z.If(ack, 0, -5))))),
    )
    ready = z.And(notify, typ, known, z.Not(empty), z.Not(failed))
    contract = lambda rc: z.And(
        (rc == 0) == z.And(ready, ack),
        (rc == -5) == z.And(ready, z.Not(ack)),
        (rc == -1) == z.Not(notify),
        rc >= -5,
        rc <= 0,
    )
    prove(
        "reset callback success iff acknowledged",
        True,
        contract(status),
        contract(z.If(status == -5, 0, status)),
    )

    # Finite reset protocol. Null pointers and setup errors must bypass the callback.
    def events(s):
        phase, allocated, freed, calls, result = s
        if phase == "check":
            for code in (-1, -2, -4, -3):
                yield ("exit", 0, 0, 0, code)
            for alloc in (0, 1):
                yield ("ready", alloc, 0, 0, None)
        elif phase == "ready":
            for code in (0, -5):
                yield ("finally", allocated, 0, 1, code)
        elif phase == "finally":
            yield ("exit", allocated, allocated, 1, result)

    machine(
        "reset",
        ("check", 0, 0, 0, None),
        events,
        lambda s: s[2] <= s[1] and (s[0] != "exit" or (s[2] == s[1] and (s[3] == 1) == (s[4] in (0, -5)))),
        lambda s: s[0] == "exit",
    )
    n = z.BitVec("threadCount", 64)
    prove(
        "thread count under signed limit",
        z.ULT(n, 1 << 63),
        z.And(n >= 0, z.SignExt(1, n) == z.ZeroExt(1, n)),
    )


@model("""
core/native memcpy_s
core/libc LibC mallocCString
core/print writeStackDigits64
""")
def buffers():
    """Copy checks, CString chunk conservation and base-100 formatting bounds."""
    guard("core/native", "return 22", "count > destMax", "return 34", "count > 0")
    guard(
        "core/libc", "cp.write(length, 0)", "offset += SECUREC_MEM_MAX_LEN", "remain -= SECUREC_MEM_MAX_LEN"
    )
    guard("core/print", "next -= 2", "value - q * 100u64", "r + 1")
    null = z.Bool("null")
    n, cap, off, left = z.Ints("n capacity offset remain")
    rc = lambda over: z.If(null, 22, z.If(over, 34, 0))
    valid = lambda r: (r == 0) == z.And(z.Not(null), n <= cap)
    prove("exact fit copy", z.And(n >= 0, cap >= 0), valid(rc(n > cap)), valid(rc(n >= cap)))
    k = 2**31 - 1
    step = z.If(left >= k, k, left)
    prove(
        "chunk cannot touch terminator",
        z.And(off >= 0, left > 0, off + left == n, n < 2**63 - 1),
        z.And(off + step - 1 < n, step > 0, left - step >= 0, off + step + (left - step) == n),
        off + step < n,
    )
    q = n / 100
    r = 2 * (n - q * 100)
    prove("decimal pair table", z.And(n >= 100, n < 2**64), z.And(q < n, r >= 0, r + 1 < 200), r + 2 < 200)
    # Largest 64-bit magnitude has 20 decimal digits. Each step strips two.
    for d in range(3, 21):
        prove(
            f"digit reduction {d}",
            z.And(n >= 10 ** (d - 1), n < 10**d, n < 2**64),
            z.And(q >= 10 ** (d - 3), q < 10 ** (d - 2)),
        )
    for digits, sign in product(range(1, 21), range(2)):
        pos = digits + sign - 1
        touched = []
        while pos > sign:
            touched.extend((pos, pos - 1))
            pos -= 2
        if pos == sign:
            touched.append(pos)
        check(sorted(touched) == list(range(sign, digits + sign)) and max(touched) < 32, digits)


@model("""
runtime/runtime_signal SignalManager registerSignalHandler unregisterSignalHandler resetSignalHandler signalHandler
runtime/runtime_trace TraceType traceStartByConfig traceStopByConfig
""")
def runtime():
    """Mutex-linearized signal membership and snapshots, trace mask closure and stop gating."""
    key = "runtime/runtime_signal"
    guard(key, "refEq<Int32, Bool>", "slot.add(handler)", "slot.removeIf", "sigSlot[Int64(sig)].toArray()")
    limit = int(re.search(r"MAX_SIG_NUM: Int32 = (\d+)", source[key])[1])
    n = z.Int("signal")
    prove(
        "valid slot",
        True,
        z.Not(z.Or(n <= 0, n >= limit)) == z.And(n >= 1, n <= 31),
        z.Not(z.Or(n <= 0, n > limit)) == z.And(n >= 1, n <= 31),
    )

    def signals(s):
        slot, installed, snapshot = s
        for h in range(3):
            yield (slot if h in slot else slot + (h,), True, snapshot)
            after = tuple(x for x in slot if x != h)
            yield (after, bool(after), snapshot)
        yield ((), False, snapshot)
        yield (slot, installed, slot)

    machine(
        "signal",
        ((), False, ()),
        signals,
        lambda s: bool(s[0]) == s[1] and all(len(set(t)) == len(t) for t in (s[0], s[2])),
    )
    # A callback can modify membership, but delivery is over the captured array.
    for handlers in words(range(3), 3):
        if len(set(handlers)) != len(handlers):
            continue
        for mask in range(8):
            calls = []
            for h in handlers:
                calls.append(h)
                if mask >> h & 1:
                    break
            first = next((i for i, x in enumerate(handlers) if mask >> x & 1), len(handlers))
            check(tuple(calls) == handlers[: first + 1], (handlers, mask))
    key = "runtime/runtime_trace"
    masks = [int(x, 16) for x in re.findall(r"VALUE: UInt16 = (0x\w+)", source[key])]
    check(len(masks) == 3 and masks[0] & masks[1] == 0 and (masks[0] | masks[1]) & ~masks[2] == 0, masks)
    guard(
        key,
        "if (g_traceStartByConfigFlag)",
        "Trace.start(TraceType.all, file)",
        "validatePathString(cjTracePath)",
    )
    env, path, opened, native = z.Bools("env validPath opened native")
    start = z.If(env, z.If(path, z.And(opened, native), False), False)
    prove(
        "configured stop only after success",
        True,
        start == z.And(env, path, opened, native),
        z.And(env, path, opened) == start,
    )


@model("""
crypto/cipher/cipher BlockCipher encrypt decrypt
crypto/digest/cryptolib Digest finish digest
""")
def wrappers():
    """Opaque algorithm calls only. Buffer sizes, stream chunk accounting and reset order."""
    k = "crypto/cipher/cipher"
    for op in ("encrypt", "decrypt"):
        body = source[k].split("func " + op + "(", 1)[1].split("}", 1)[0]
        check(
            re.search(
                r"Array<Byte>\(blockSize, repeat: 0\)\s*this\." + op + r"\(input, to: buf\)\s*return buf",
                body,
            ),
            op,
        )
    k = "crypto/digest/cryptolib"
    guard(k, "Array<Byte>(size, repeat: 0)", "this.finish(to: buf)", "algorithm.write(buffer[..len])")
    sz, n, i = z.Ints("capacity read index")
    prove(
        "only received bytes forwarded",
        z.And(sz > 0, n > 0, n <= sz, i >= 0, i < n),
        i < sz,
        z.Implies(i == n - 1, i + 1 < sz),
    )
    # The convenience form returns the full allocated buffer even for a short write.
    wrote = z.Int("reported")
    fits = lambda allocated: z.And(allocated >= wrote, allocated - wrote == sz - wrote)
    prove("block wrapper result length", z.And(sz > 0, wrote >= 0, wrote <= sz), fits(sz), fits(wrote))

    def steps(s):
        phase, read, written, finished, resets = s
        if phase == "read":
            for length in range(min(3, 8 - read) + 1):
                if length:
                    yield ("write", read + length, written, 0, 0)
                else:
                    yield ("finish", read, written, 0, 0)
        elif phase == "write":
            yield ("read", read, read, 0, 0)
        elif phase == "finish":
            yield ("reset", read, written, 1, 0)
        elif phase == "reset":
            yield ("done", read, written, 1, 1)

    machine(
        "stream",
        ("read", 0, 0, 0, 0),
        steps,
        lambda s: 0 <= s[1] - s[2] <= 3
        and (s[0] == "write") == (s[1] > s[2])
        and s[4] <= s[3]
        and (s[0] == "done") == bool(s[4]),
        lambda s: s[0] == "done",
    )
    stream, array = (
        source[k]
        .split("input: InputStream): Array<Byte> where T <: Digest {")[1]
        .split("public func digest")
    )
    orders = [re.findall(r"algorithm(?:Mutable)?\.(reset|finish|write)\(", b) for b in (stream, array)]
    witness(
        "stream retains prior writes while array resets",
        orders == [["write", "finish", "reset"], ["reset", "write", "finish", "reset"]],
    )


@model("""
core/collection Collection toArray
collection/list_interface ReadOnlyList get
collection/queue Queue Deque peek removeFirst removeLast
collection/stack Stack peek remove
collection/set_interface ReadOnlySet subsetOf retain
collection/map_interface Map addIfAbsent replace
""")
def containers():
    """Abstract sequence endpoints and FIFO/LIFO laws, set retention, map conditional updates."""
    guard("core/collection", "return Array<T>(this)")
    guard("collection/list_interface", "func get(index: Int64): ?T", "operator func [](index: Int64): T")
    for key in ("queue", "stack"):
        guard("collection/" + key, "func peek(): ?T", "func remove(): ?T")
    guard("collection/set_interface", "func subsetOf(other: ReadOnlySet<T>)", "func retain(all!: Set<T>)")
    guard("collection/map_interface", "Some(oldValue) <- get(key)", "return oldValue", "view.value = value")

    # Compare a two-ended buffer with a simple tuple reference model.
    def edges(s):
        for side in B:
            q = deque(s)
            peek = (q[-1] if side else q[0]) if q else None
            x = (q.pop() if side else q.popleft()) if q else None
            check(x == peek and tuple(q) == (s[:-1] if side else s[1:]), s)
            yield tuple(q)
            if len(s) < 5:
                for v in range(3):
                    q = deque(s)
                    (q.append if side else q.appendleft)(v)
                    check(tuple(q) == (s + (v,) if side else (v,) + s), s)
                    yield tuple(q)

    states = machine("deque", (), edges, lambda s: len(s) <= 5)
    for s in states:
        for i in range(-1, len(s) + 1):
            item = next((v for j, v in enumerate(s) if j == i), None)
            check(item == (s[i] if 0 <= i < len(s) else None), (s, i))
    # A local-mode fallback that is not overridden must throw, never read an index.
    for k, expected in (
        ("core/collection", 3),
        ("collection/list_interface", 17),
        ("collection/map_interface", 26),
    ):
        code = source[k]
        throws = code.count("throw UnimplementedException(")
        check(throws == expected, (k, throws))
    # Nonempty sequence, head and top after a push. Elements are uninterpreted values.
    N, X = z.Ints("size pushed")
    items = z.Array("items", z.IntSort(), z.IntSort())
    after = z.Store(items, N, X)
    law = lambda top: z.And(after[0] == items[0], top == X)
    prove("FIFO head and LIFO top", N > 0, law(after[N]), law(after[0]))
    a, b = z.BitVecs("set retained", 16)
    prove(
        "retain is subset and idempotent",
        True,
        z.And(((a & b) & ~a) == 0, ((a & b) & b) == a & b),
        ((a | b) & ~a) == 0,
    )
    old, new = z.Ints("old new")
    present, replace = z.Bools("present replace")
    post = z.If(replace, z.If(present, new, old), z.If(present, old, new))
    spec = lambda val: z.And(
        z.Implies(present == replace, val == new), z.Implies(present != replace, val == old)
    )
    prove("conditional update", True, spec(post), spec(new))


@model("""
core/iterator StepIterator ZipIterator
collection/middle_operation FlattenIterator step zip
collection/end_operation at count any all none
collection/transform_operation collectString
deriving/impl/utils MapNotNoneIterator mapNotNone
deriving/resolve/utils_resolve myReduce unopt
""")
def pipelines():
    """Iterator stride, shorter zip, stable filtering and flattening, quantifiers and delimiter placement."""
    guard("core/iterator", "this.index = count", "index < _count", "index = 1", "(itt.next(), itr.next())")
    guard(
        "collection/middle_operation",
        "it.iterator().step(count)",
        "it.iterator().zip<R>(other.iterator())",
        "subIt = Some(sub.iterator())",
    )
    guard("collection/end_operation", "if (n < 0)", "if (i == n)", "count++", "if (!predicate(item))")
    guard("collection/transform_operation", "builder.append(delimiter)")
    guard("deriving/impl/utils", "Some(result) <- mapper(input)")
    guard("deriving/resolve/utils_resolve", "combine(next, current)", "opt ?? None")

    def stride(n, k):
        index = k
        for i in range(n):
            if index < k:
                index += 1
            else:
                index = 1
                yield i

    for n, k in product(range(24), range(1, 12)):
        check(list(stride(n, k)) == list(range(0, n, k)), (n, k))
    witness("step(2) has one skipped element between returns", list(stride(5, 2)) == [0, 2, 4])
    for chunks in words(((), (0,), (1, 0), (2,)), 5):
        flat = []
        for group in chunks:
            sub = iter(group)
            while (v := next(sub, None)) is not None:
                flat.append(v)
        check(tuple(flat) == sum(chunks, ()), chunks)
        kept = []
        joined = ""
        count = 0
        for v in flat:
            if v:
                kept.append(v)
            joined += ("|" if count else "") + str(v)
            count += 1
        check(
            kept == list(filter(bool, flat))
            and bool(kept) == any(flat)
            and (len(kept) == count) == all(flat)
            and (len(kept) == 0) == (not any(flat)),
            flat,
        )
        check(joined == "|".join(map(str, flat)) and count == len(flat), flat)
        acc = None
        for v in flat:
            acc = v if acc is None else v - acc
        check(acc == (sum((-1) ** i * v for i, v in enumerate(reversed(flat))) if flat else None), flat)
    a, b, i = z.Ints("left right pair")
    prove(
        "zip truncates",
        z.And(a >= 0, b >= 0, i >= 0),
        z.And(i < a, i < b) == (i < z.If(a < b, a, b)),
        z.And(i < a, i < b) == (i < z.If(a > b, a, b)),
    )
    n, i = z.Ints("length requested")
    prove(
        "at returns None beyond bounds",
        n >= 0,
        z.Not(z.And(i >= 0, i < n)) == z.Or(i < 0, i >= n),
        z.Not(z.And(i >= 0, i <= n)) == z.Or(i < 0, i >= n),
    )


@model("""
ast/common isValidPosition
ast/position Position isEmpty getSize
ast/to_bytes castUInt32ToBytes castUInt16ToBytes castStringToBytes
ast/token Token addPosition refreshPos getSize
ast/token_kind PATTERNS getTokenID getTokenKind
ast/tokens TokensIterator peek next toBytes
ast/totokens ToTokens toTokens
""")
def tokens():
    """Token ID inverse, little endian serialization, position sentinel, signed literals and cursor bounds."""
    guard("ast/common", "pos.line == 0 && pos.column == 0")
    guard("ast/position", "line == 0 && column == 0", "size_fileID + size_line + size_column")
    guard("ast/to_bytes", "n = (n >> 8)", "return start + 2", "return start + 4", "UInt32(len)")
    guard("ast/token", "size_delimiterNum = 2", "size_is_single = 2", "size_kind = 2", "size_len = 4")
    guard(
        "ast/tokens",
        "position: Int64 = -1",
        "position < data.size",
        "position = position + 1",
        "size_numberOfTokens = 4",
    )
    data = source["ast/token_kind"]
    kinds = re.findall(
        r"^\s*\(TokenKind\.(\w+),", data.split("let PATTERNS:")[1].split("func getTokenID")[0], re.M
    )
    ids = {t: int(n) for t, n in re.findall(r"case TokenKind\.(\w+) => return (\d+)", data)}
    ids["ILLEGAL"] = int(re.search(r"case _ => return (\d+)", data.split("func getTokenID")[1])[1])
    single = "SINGLE_QUOTED_STRING_LITERAL"
    guard("ast/tokens", "tokenKind == STRING_LITERAL && isSingle == 1", "tokenKind = " + single)
    for t, num in ids.items():
        decoded = single if kinds[num] == "STRING_LITERAL" and t == single else kinds[num]
        check(decoded == t, t)
    check(ids.pop(single) == ids["STRING_LITERAL"], single)
    check(len(kinds) == len(set(kinds)) == 167 and set(kinds) == set(ids), set(kinds) ^ set(ids))
    for i in range(65536):
        kind = kinds[i] if i < len(kinds) else "ILLEGAL"
        check(ids[kind] == (i if i < len(kinds) else ids["ILLEGAL"]), i)
    for bits in (16, 32):
        value = z.BitVec("word", bits)
        out = [z.Extract(7, 0, z.LShR(value, i)) for i in range(0, bits, 8)]
        prove(f"little endian {bits}", True, z.Concat(*out[::-1]) == value, z.Concat(*out) == value)
    length, line, col, start = z.Ints("bytes line column start")
    raw = z.Bool("raw")
    end = start + 2 + 4 + length + 3 * 4 + 2 + z.If(raw, 2, 0)
    prove(
        "token end offset",
        z.And(length >= 0, length < 2**32, start >= 0),
        end - start == length + z.If(raw, 22, 20),
        end - start == length + 20,
    )
    prove(
        "empty position complements validity",
        True,
        z.Not(z.And(line == 0, col == 0)) == z.Or(line != 0, col != 0),
    )
    token = source["ast/token"]
    overloads = re.findall(r"func addPosition\([^\n]+\{\s*(.*?)\n    }", token, re.S)
    default = int(re.search(r"delimiterNum: UInt16 = (\d+)", token)[1])
    witness(
        "addPosition loses raw delimiter 4",
        len(overloads) == 3
        and all("return Token(" in t and "delimiterNum" not in t for t in overloads)
        and default == 1
        and "tk.delimiterNum = token.delimiterNum" in token,
    )
    for bits in (8, 16, 32, 64):
        body = source["ast/totokens"].split(f"extend Int{bits} <:")[1].split("\n}")[0]
        check("this < 0" in body and "TokenKind.SUB" in body and "this.toString()[1..]" in body, bits)
        for v in (-(2 ** (bits - 1)), -1, 0, 1, 2 ** (bits - 1) - 1):
            ts = ("-", str(v)[1:]) if v < 0 else (str(v),)
            check(int("".join(ts)) == v and ts[-1].isdigit(), v)
    for n in range(6):
        machine(
            "peek/next",
            -1,
            lambda p: [p + 1 if p < n else p],
            lambda p: -1 <= p <= n and (0 <= p < n) == (p not in (-1, n)),
        )


@model("""
ast/ffi parseFragment
ast/parse_decl parseDeclFragmentImpl generateDeclAST
ast/parse_expr parseExprFragment generateExprAST
ast/parse_node generateNode EXPR_LIST DECL_LIST PATTERN_LIST
ast/parse_pattern parsePatternFragment generatePatternAST
ast/parse_type parseTypeFragment generateTypeAST
ast/diag_report diagReport DiagReportLevel
""")
def parsers():
    """Fragment offsets, unique parser routes, AST kind dispatch and multi-file diagnostic guards."""
    guard("ast/ffi", "input.toBytes(startFrom)", "sizeRef.read() + startFrom", "LibC.free(sizeRef)")
    index, read, n = z.Ints("start consumed length")
    ok = lambda end: z.And(index <= end, end <= n, n - end == (n - index) - read)
    prove(
        "absolute fragment offset",
        z.And(n >= index, index >= 0, read >= 0, read <= n - index),
        ok(index + read),
        ok(read),
    )

    # sizeRef allocation, null native result, conversion failure and successful return.
    def parse_moves(s):
        phase, owned, frees = s
        if phase == "allocate":
            yield ("fail", False, 0)
            yield ("parse", True, 0)
        if phase == "parse":
            yield ("fail", True, 1)
            yield ("decode", True, 0)
        if phase == "decode":
            yield ("fail", True, 1)
            yield ("ok", True, 1)

    terminal = lambda s: s[0] in ("ok", "fail")
    machine(
        "parse counter",
        ("allocate", False, 0),
        parse_moves,
        lambda s: s[2] == int(terminal(s) and s[1]),
        terminal,
    )
    seen = set()
    routes = source["ast/parse_node"]
    for kind in ("Decl", "Expr", "Pattern", "Type"):
        key = "ast/parse_" + kind.lower()
        guard(
            key,
            "parseFragment(",
            "CJ_AST_Parse" + kind + "(",
            "generate" + kind + "AST(node.GetRootAs" + kind + "())",
            "return (astNode, count)",
        )
        switch = source[key].split("func generate" + kind + "AST(")[1].split("\n}")[0]
        tags = re.findall(r'case "(\w+)" =>', switch)
        check(
            tags
            and not seen.intersection(tags)
            and len(tags) == len(set(tags))
            and "case _ => throw ParseASTException" in switch,
            kind,
        )
        seen.update(tags)
        if kind == "Type":
            check(len(tags) == 9 and "astNode.modal = createModalInfo" in switch, kind)
            continue
        var = kind.upper() + "_LIST"
        table = re.findall(r'"(\w+)"', routes.split("let " + var + ":")[1].split("]")[0])
        check(len(table) == len(set(table)) and var + ".contains(astKind)" in routes, kind)
        extra = set(table) - set(tags)
        missing = set(tags) - set(table)
        check(missing == ({"this_param", "macro_expand_param"} if kind == "Decl" else set()), missing)
        if kind == "Expr":
            witness(
                "generic dispatcher routes two unsupported interpolation tags",
                extra == {"interpolation_expr", "str_interpolation_expr"},
            )
        else:
            check(not extra, extra)
    guard(
        "ast/diag_report",
        "case ERROR => 0",
        "case WARNING => 1",
        "token.pos.fileID != fileID",
        "beginPos.column > endPos.column",
    )
    a, b, c, d = z.Ints("line1 column1 line2 column2")
    same = z.Bool("oneFile")
    valid = z.And(same, z.Or(a < c, z.And(a == c, b <= d)))
    accept = lambda bad: z.And(same, z.Not(z.Or(a > c, z.And(a == c, bad))))
    prove("diagnostic endpoints", True, accept(b > d) == valid, accept(b >= d) == valid)


@model("""
ast/decls ClassDecl traverseCommonChild
ast/nodes Annotation Node
ast/exprs BinaryExpr
ast/patterns ConstPattern
ast/types RefType TypeNode
ast/visit Visitor needBreakTraverse breakTraverse
ast/modal ModalInfo createModalInfo
""")
def traversal():
    """Parent dispatch precedes the stop check. Present modal leaves consume only their own stop requests."""
    for file, cls, children in [
        (
            "decls",
            "ClassDecl",
            ["traverseCommonChild(v)", "superTypes_", "genericConstraint", "classbody_.traverse(v)"],
        ),
        ("nodes", "Annotation", ["this.cond_", "node.traverse(v)"]),
        ("exprs", "BinaryExpr", ["lExpr_.traverse(v)", "rExpr_.traverse(v)"]),
        ("patterns", "ConstPattern", ["litConstExpr_.traverse(v)"]),
        ("types", "RefType", ["typeArguments_", "ty.traverse(v)"]),
    ]:
        body = (
            source["ast/" + file]
            .split("class " + cls + " ")[1]
            .split("func traverse(")[1]
            .split("\n    }")[0]
        )
        order = [
            body.index(s)
            for s in ["v.visit(this)", "super.traverse(v)", "if (v.needBreakTraverse())"] + children
        ]
        check(order == sorted(order) and "return" in body[order[2] : order[3]], cls)
    guard("ast/types", "modal_.traverse(v)")
    guard("ast/visit", "breakTraverseFlag = true", "breakTraverseFlag = false")
    guard(
        "ast/modal",
        "isEmpty() || v.isTraversalStopped()",
        "v.needBreakTraverse()",
        "localPos.column + 5",
        "localPos.column + 1",
    )

    def steps(s):
        phase, stop, owner, visits = s
        if phase == "parent":
            for ask in B:
                yield ("modal", ask, ask, 0)
        elif phase == "modal":
            yield ("gate", stop, owner, 0)
            if not stop:
                for ask in B:
                    yield ("leaf", ask, owner, 1)
        elif phase == "leaf":
            yield ("gate", False, owner, 1)
        elif phase == "gate":
            yield ("skip" if stop else "children", False, owner, visits)

    machine(
        "visitor",
        ("parent", False, False, 0),
        steps,
        lambda s: not (s[2] and s[3])
        and (s[0] != "gate" or s[1] == s[2])
        and (s[0] not in ("skip", "children") or ((s[0] == "skip") == s[2] and not s[1])),
        lambda s: s[0] in ("skip", "children"),
    )
    p = z.Int("localPos")
    neg = z.Bool("prefix")
    local = p + z.If(neg, 1, 0)
    mark = z.If(neg, p, p + 5)
    adjacent = lambda end: z.Or(local == mark + 1, local + end == mark)
    prove("modal marker adjacency", z.And(p >= 0, p < 2**31 - 5), adjacent(5), adjacent(4))


@model("""
deriving/Derive Derive reportNonDeclInput
deriving/DeriveInclude DeriveInclude DeriveIncludeData Key
deriving/DeriveExclude DeriveExclude DeriveExcludeData Key
deriving/DeriveOrder DeriveOrder parseNames canSkip
deriving/plug DeriveExcludeName
deriving/utils_deriving DerivingMacroMessage parseDeclUnwrapSafe
deriving/api/diagnostics Logger CollectingLogger log clear
""")
def messages():
    """Derive child message keys, safe parse result routing, order recovery and severity preservation."""
    guard("deriving/plug", "const DeriveExcludeName = deriveExcludeMacroName")
    guard("deriving/builtins/arbitrary", 'deriveExcludeMacroName = "DeriveExclude"')
    guard("deriving/utils_deriving", "Ok(parseDecl(input).unwrap())", "Err(cause)")
    guard("deriving/Derive", "case Ok(decl) => deriveImpl", "case Err(cause) => reportNonDeclInput")
    guard(
        "deriving/api/diagnostics",
        "error: false",
        "error: true",
        'if (error) { "[ERROR]" } else { "[WARNING]" }',
        "elements.clear()",
    )
    keys = []
    for child, field in zip(("Include", "Exclude", "Order"), ("includedId", "excludedId", "members")):
        name = "Derive" + child
        k = "deriving/" + name
        guard("deriving/Derive", "getChildMessages(" + name + "Name)")
        guard(k, "assertParentContext(DeriveName)", "insideParentContext(" + name + "Name)")
        s = source[k]
        key = re.search(r'const (\w+) = "' + field + r'"', s)[1]
        guard(k, "setItem(" + key, "msg.hasItem(" + key + ")", "msg.getTokens(" + key + ")")
        keys.append(re.search(r"prop Key: String \{\s*get\(\) \{ (\w+)", s)[1])
    witness(
        "Exclude.Key aliases Include.Key",
        keys == ["DeriveIncludeName", "DeriveIncludeName", "DeriveOrderName"],
    )

    # Both one-token and many-token diagnostics route through log with the same label.
    def logger(state):
        yield ()
        if len(state) < 4:
            for error in B:
                yield state + (("[ERROR]" if error else "[WARNING]", error),)

    machine(
        "logger",
        (),
        logger,
        lambda state: all((label == "[ERROR]") == is_error for label, is_error in state),
    )
    for child, decl in (("Include", "PropDecl"), ("Exclude", "VarDecl")):
        k = "deriving/Derive" + child
        guard(
            k,
            "case Ok(p: " + decl + ") where p.isStatic()",
            "case Ok(p: " + decl + ") =>",
            "Data(p.identifier).sendMessage()",
        )
    prop, field, static, nested, ok = z.Bools("property field static nested parsed")
    inc = z.And(ok, z.Not(nested), prop, z.Not(static))
    exc = z.And(ok, z.Not(nested), field, z.Not(static))
    prove(
        "mutually exclusive child messages",
        z.Not(z.And(prop, field)),
        z.And(z.Not(z.And(inc, exc)), z.Implies(z.Or(inc, exc), z.Not(static))),
        z.Implies(z.And(ok, prop, z.Not(nested)), z.Not(static)),
    )
    guard("deriving/DeriveOrder", "!canSkip(t.kind)", "result.add(comma)", "comma.kind != TokenKind.COMMA")
    # A separator slot holding an identifier reports an error but retains the name.
    for seq in words("ab,#!", 5):
        it = iter(v for v in seq if v != "#")
        out = []
        errors = []
        for v in it:
            if v not in "ab":
                errors.append(v)
                continue
            out.append(v)
            sep = next(it, None)
            if sep and sep != ",":
                if sep in "ab":
                    out.append(sep)
                errors.append(sep)
        check(
            out == [v for v in seq if v in "ab"]
            and (bool(errors) == (re.fullmatch(r"(?:[ab],)*[ab]?", "".join(seq).replace("#", "")) is None)),
            seq,
        )


@model("""
deriving/api/identifier Identifier value hashCode
deriving/api/qname QualifiedName simpleName validate
deriving/api/api DerivingTarget interfaceNames findIntefaceSettings
deriving/api/generics GenericDecl hasUpperBounds
deriving/api/constraints genericConstraints defaultGenericConstrtaints
deriving/api/typeQuery GenericsInjector noGenerics singleRecursive
""")
def names():
    """Identifier value equality, component validation, first matching settings and explicit bound overrides."""
    guard(
        "deriving/api/identifier",
        "token.kind != TokenKind.IDENTIFIER",
        "value == other.value",
        "value.hashCode()",
    )
    guard("deriving/api/qname", "tokens[tokens.size - 1]", "rune.isWhiteSpace()", "name == other.name")
    guard("deriving/api/api", "it.name == name", "it.name } |> collectArray", ".first()")
    guard("deriving/api/generics", "identifier.value.hashCode()", "upperBounds.size > 0")
    guard(
        "deriving/api/constraints",
        "explicit ?? defaultGenericConstrtaints",
        "!constraints.hasUpperBounds",
        "[constraints.toNode()]",
    )
    guard("deriving/api/typeQuery", "return input.toType()", "return iface.toType(constrainedType)")
    for chars in words("a.b ", 6):
        text = "".join(chars)
        empty = True
        for c in text:
            if c == "." and empty or c.isspace():
                empty = True
                break
            empty = c == "."
        pieces = text.split(".")
        check((not empty) == all(p and " " not in p for p in pieces), text)
    for offered in words(range(3), 4):
        for q in range(4):
            result = next((i for i, x in enumerate(offered) if q == x), None)
            check(result == (offered.index(q) if q in offered else None), offered)
    n = z.Int("explicitBounds")
    # -1 is absence, explicit empty bounds suppress the default.
    size = z.If(n < 0, 1, n)
    prove(
        "one constraint per bounded generic",
        n >= -1,
        (size > 0) == (n != 0),
        (z.If(n <= 0, 1, n) > 0) == (n != 0),
    )
    a, b = z.Ints("idA idB")
    h = z.Function("valueHash", z.IntSort(), z.IntSort())
    prove("identifier hash consistency", a == b, h(a) == h(b))


@model("""
deriving/api/declTypesImpl isNonFinal isFinal isSealedClass isAbstractClass
deriving/api/libast_ext hasModifier isStatic
deriving/impl/classLikeSettings applyFieldsOrder filterFields
deriving/impl/enumSettings settingsForEnum
deriving/impl/extract allFields unwrapParams argsToField
deriving/impl/filter settingsFor
deriving/impl/diagnostics diagnoseOrdering findDuplicates
""")
def selection():
    """Modifier gates, member extraction, user ordering, missing-name fallback and duplicate diagnostics."""
    guard(
        "deriving/api/declTypesImpl",
        "!isNonFinal",
        "TokenKind.OPEN",
        "TokenKind.ABSTRACT",
        "TokenKind.SEALED",
    )
    guard("deriving/api/libast_ext", "mod.keyword.kind == kind", "hasModifier(TokenKind.STATIC)")
    guard(
        "deriving/impl/extract",
        "!v.isStatic()",
        "!p.isStatic()",
        "p.isMemberParam()",
        "TargetEnumField(index, node)",
    )
    guard(
        "deriving/impl/filter",
        "ClassDecl => settingsForClassLike",
        "StructDecl => settingsForClassLike",
        "EnumDecl => settingsForEnum",
        "return None",
    )
    guard(
        "deriving/impl/classLikeSettings",
        "ordered.add(all: missing)",
        "includedSet.contains(it.identifier)",
        "!excludedSet.contains(it.identifier)",
    )
    guard("deriving/impl/enumSettings", "namedAttributesMap[id]", "includedProperties |> map")
    guard("deriving/impl/diagnostics", "!visited.add(name)", "!inputOptions.ordering.contains(f)")
    cls, op, abstract, sealed = z.Bools("class open abstract sealed")
    final = z.Not(z.And(cls, z.Or(op, abstract, sealed)))
    prove("sealed class cannot be final here", z.And(cls, sealed), z.Not(final), z.Or(op, abstract))
    prop, static, member, include, exclude = z.Bools("prop static ctorMember include exclude")
    eligible = z.And(z.Or(member, z.Not(static)), z.If(prop, include, z.Not(exclude)))
    prove(
        "only selected nonstatic properties",
        z.And(prop, z.Not(member)),
        eligible == z.And(include, z.Not(static)),
        eligible == z.Not(static),
    )
    for mask in range(8):
        allowed = tuple(x for x in range(3) if mask >> x & 1)
        for order in words(range(4), 4):
            found = set()
            dup = []
            for x in order:
                if x in found:
                    dup.append(x)
                found.add(x)
            check(len(dup) == len(order) - len(set(order)), order)
            head = [x for x in order if x in allowed]
            tail = [x for x in allowed if x not in order]
            check(
                set(head + tail) == set(allowed)
                and not set(head) & set(tail)
                and (dup or len(head + tail) == len(allowed)),
                order,
            )
            if set(order) <= set(allowed):
                lookup = {x: x for x in allowed}
                enum = tuple(lookup[x] for x in order) if order else allowed
                check(enum == (order or allowed), order)
    # Enum missing-name diagnostic sees a field set already projected onto the supplied order.
    props = {"p", "q"}
    order = ["p"]
    projected = {x: x for x in props}
    fields = {projected[x] for x in order}
    witness(
        "enum partial order hides omitted property", props - set(order) == {"q"} and not fields - set(order)
    )


@model("""
deriving/impl/parse_utils PushbackTokensIterator mark rewindTo
deriving/impl/parseDerive DeriveInputParser repalceWrongTokens createPrefixOptionType
""")
def cursors():
    """Pushback, mark and rewind bounds, option depth and split angle token positions."""
    k = "deriving/impl/parse_utils"
    guard(k, "index < 0 || index >= tokens.size", "index <= 0", "index--", "Mark(index)")
    k = "deriving/impl/parseDerive"
    guard(
        k,
        "createPrefixOptionType(createPrefixOptionType(",
        "case TokenKind.RSHIFT",
        "case TokenKind.LSHIFT",
        "tkn.pos.column + 1",
    )
    for n in range(6):

        def edges(s):
            pos, saved = s
            yield pos, pos
            yield min(pos + 1, n), saved
            if pos > 0:
                yield pos - 1, saved
            if saved < n:
                yield saved, saved

        states = machine("pushback", (0, 0), edges, lambda s: all(0 <= i <= n for i in s))
        check(len(states) == (n + 1) ** 2, n)
    witness(
        "end mark cannot be restored",
        (5, 5) in states
        and (4, 5) in states
        and "throw IndexOutOfBoundsException" in source["deriving/impl/parse_utils"],
    )
    a, b = z.Ints("question coalescing")
    prove("option prefix depth", z.And(a >= 0, b >= 0), a + b + b == a + 2 * b, a + b == a + 2 * b)
    for ts in words(("<<", ">>", "x"), 5):
        col = 1
        tokens = []
        for t in ts:
            tokens.append((col, t[0]))
            if len(t) == 2:
                tokens.append((col + 1, t[1]))
            col += len(t)
        check(tokens == list(enumerate("".join(ts), 1)), ts)


@model("""
deriving/api/deriving Deriving supportedInterfaces queryInterfaceInfo
deriving/api/registry Registration registerDeriving findDerivings interfacesBySimpleName
deriving/impl/derive collectInterfaceNames runDerivings
deriving/impl/interfaceResolve resolveInterface replaceSimpleName
deriving/builtins/arbitrary ArbitraryDeriving pickGenerator
deriving/builtins/comparable ComparableDeriving compareFuncBody
deriving/builtins/equatable EquatableDeriving enumCasesCompare
deriving/builtins/hashable HashableDeriving casesMatch
deriving/builtins/shrink ShrinkDeriving constructorShrink
deriving/builtins/tostring ToStringDeriving joinAppends
deriving/builtins/utils destructEnumCase isEnumHasEllipsis
""")
def derivations():
    """Builtin registration and dependency closure, ordinal and field consistency, generated argument selection."""
    guard("deriving/api/deriving", "prop supportedInterfaces", "func queryInterfaceInfo")
    guard(
        "deriving/api/registry",
        "all.addIfAbsent(name, candidate)",
        "registrations[name]",
        "all.values().iterator()",
    )
    guard(
        "deriving/impl/derive",
        "foundNames.add(name)",
        "nextStage.clear()",
        "nextStage.add(all: addedNames)",
        "result.append(deriving.derive",
    )
    guard(
        "deriving/impl/interfaceResolve", "results.size == 1", "Core + name", "components[lastIndex] = name"
    )
    prefix = "deriving/builtins/"
    names = "Arbitrary Comparable Equatable Hashable Shrink ToString".split()
    graph = {}
    for name in names:
        key = prefix + name.lower()
        guard(
            key,
            "registerDeriving(" + name + "Deriving())",
            "supportedInterfaces",
            "queryInterfaceInfo",
            "GenericsInjector."
            + ("noGenerics" if name in ("Hashable", "ToString") else "singleRecursive")
            + "()",
        )
        full, *parents = re.findall(r'QualifiedName\("([^"]+)"\)', source[key])
        check(full.split(".")[-1] == name, full)
        graph[name] = set(x.split(".")[-1] for x in parents)

    # Registration is modeled sequentially with distinct keys in each request.
    # Preflight every key before any update, then group matches by registration ID.
    def registrations(state):
        for mask in range(1, 8):
            keys = [i for i in range(3) if mask >> i & 1]
            if any(state[i] for i in keys):
                yield state
                continue
            owner = max(state) + 1
            new = tuple(owner if i in keys else x for i, x in enumerate(state))
            check(all(new[i] == old for i, old in enumerate(state) if old), state)
            yield new

    def groups(state):
        grouped = {}
        unresolved = []
        for key, owner in enumerate(state):
            if owner:
                grouped.setdefault(owner, []).append(key)
            else:
                unresolved.append(key)
        return sorted(unresolved + sum(grouped.values(), [])) == [0, 1, 2] and len(grouped) == len(
            set(state) - {0}
        )

    machine("registry", (0, 0, 0), registrations, groups)

    def close(s):
        known, pending = s
        if pending:
            new = frozenset().union(*(graph[x] for x in pending)) - known
            yield (known | new, new)

    for mask in range(64):
        init = frozenset(name for i, name in enumerate(names) if mask >> i & 1)
        wanted = init | ({"Equatable"} if "Comparable" in init else set())
        machine(
            "supertype closure",
            (init, init),
            close,
            lambda s: s[1] <= s[0] <= wanted and init <= s[0] and (bool(s[1]) or s[0] == wanted),
            lambda s: not s[1],
        )
    # Two names held by the same registration occur twice when enumerating map values.
    supported = ("demo.A", "demo.B")
    values = dict.fromkeys(supported, supported).values()
    candidates = [q for reg in values for q in reg if q.endswith(".A")]
    witness("one registration can duplicate a simple-name candidate", candidates == ["demo.A", "demo.A"])
    guard(prefix + "equatable", "quote($left == $right)", "ifEmpty: quote(true)")
    guard(
        prefix + "comparable",
        "case notEq => return notEq",
        "this.derivingOrdinal().compare(other.derivingOrdinal())",
    )
    guard(prefix + "hashable", "hasher.write($indexLiteral)", "hasher = hh(hasher, this.$member)")
    guard(
        prefix + "utils",
        "presentPositions.contains(f)",
        "TokenKind.WILDCARD",
        "en.ellipsis.kind == TokenKind.ELLIPSIS",
    )
    guard(prefix + "shrink", "if (!isIgnored)", "args.add(arg)", "if (seqIds.isEmpty())")
    guard(prefix + "arbitrary", "case 1 => generators[0]", "Generators.pick(random")
    guard(prefix + "tostring", 'sb.append(", ")', 'sb.append("(")', 'sb.append(")")')
    tag, x, y, other, u, v = z.Ints("tag payload field other payload2 field2")
    cmp = lambda a, b: z.If(a < b, -1, z.If(a > b, 1, 0))
    # Closed enum with one payload and one named field, total order on each.
    order = z.If(tag != other, cmp(tag, other), z.If(x != u, cmp(x, u), cmp(y, v)))
    equal = z.And(tag == other, x == u, y == v)
    prove(
        "compare zero iff equal",
        True,
        (order == 0) == equal,
        (z.If(x != u, cmp(x, u), cmp(y, v)) == 0) == equal,
    )
    I = z.IntSort()
    push = z.Function("write", I, I, I)
    fold = lambda t, p, f: push(push(push(0, t), p), f)
    prove("equal values yield equal hasher input folds", equal, fold(tag, x, y) == fold(other, u, v))
    for n in range(8):
        for present in product(B, repeat=n):
            selected = [i for i, p in enumerate(present) if p]
            args = [str(i) if i in selected else "_" for i in range(n)]
            shrink = [i for i in range(n) if present[i]]
            check(len(args) == n and [int(x) for x in args if x != "_"] == shrink, present)
            shown = "(" + ", ".join(map(str, selected)) + ")"
            check(
                shown.count(", ") == max(0, len(selected) - 1) and (shown == "()") == (not selected), shown
            )
    for count in range(1, 9):
        choices = (0,) if count == 1 else tuple(range(count))
        check(set(choices) == set(range(count)), count)


@model("""
deriving/resolve/scope Scope append lookup
deriving/resolve/patterns patternExpr optionType
deriving/resolve/blocks flow blockType
deriving/resolve/exprs integerLiteralType floatLiteralType
deriving/resolve/types Types isSame unionApprox
""")
def resolver():
    """First local binding wins, invalid locals shadow parents, tuple arity gates and literal type suffixes."""
    prefix = "deriving/resolve/"
    guard(prefix + "scope", "memebers.addIfAbsent(name, t)", "invalids.remove(name)", "parent.lookup(name)")
    guard(
        prefix + "patterns",
        "p.patterns.size != t.types.size",
        "patternIter(p.patterns, t.types, scope)",
        "ref.typeArguments[0]",
    )
    guard(prefix + "blocks", "lastExprType = constExprType(e, blockScope)", "blockScope.appendScopeType(t)")
    guard(
        prefix + "types",
        "a.types.size != b.types.size",
        "a.typeArguments |> zip(b.typeArguments)",
        "return Types.AnyType",
    )

    def update(old, value):
        if value == 0:
            return old
        if old > 0:
            return old
        return value

    def edges(s):
        p, c = s
        for t in (-1, 1, 2):
            yield (update(p, t), c)
            yield (p, update(c, t))

    # -1 invalid, 0 absent, positive values are distinct known types.
    def valid(s):
        parent, child = s
        resolved = child if child > 0 else (-1 if child == -1 else parent)
        return resolved == (child or parent) and all(
            update(child, x) == child for x in (-1, 1, 2) if child > 0
        )

    check(len(machine("scope", (0, 0), edges, valid)) == 16, "scope coverage")
    for kind, widths in (
        ("integer", ("i8", "u8", "i16", "u16", "i32", "u32", "i64", "u64")),
        ("float", ("f16", "f32", "f64")),
    ):
        text = source[prefix + "exprs"].split("func " + kind + "LiteralType(")[1].split("\n}")[0]
        suffixes = re.findall(
            r'endsWith\("(\w+)"\)\) \{\s*return (?:PrimitiveType\(quote\((\w+)\)\)|Types\.(\w+)Type)', text
        )
        actual = {s: a or b for s, a, b in suffixes}
        check(actual == {s: dict(i="Int", u="UInt", f="Float")[s[0]] + s[1:] for s in widths}, actual)
    for nodes in words(("decl", "unresolved", 1, 2), 5):
        last = None
        for node in nodes:
            if node != "decl":
                last = None if node == "unresolved" else node
        ref = next((x for x in reversed(nodes) if x != "decl"), None)
        check((last or "Unit") == (ref if ref in (1, 2) else "Unit"), nodes)
    # Equality of primitive type handles models known scalar types only.
    name = z.Int("lookup")
    local = z.Int("localType")
    value = z.Int("binding")
    post = z.If(local > 0, local, value)
    resolve = lambda cell: z.If(cell == 0, name, cell)
    prove(
        "resolved local shadows parent",
        z.And(local >= -1, value > 0),
        z.And(resolve(post) > 0, z.Implies(local > 0, resolve(post) == local)),
        resolve(value) == post,
    )
    p, t = z.Ints("patterns types")
    pairs = z.If(p == t, z.If(p < t, p, t), 0)
    prove(
        "tuple pattern binds all or none",
        z.And(p >= 0, t >= 0),
        pairs == z.If(p == t, p, 0),
        z.If(p < t, p, t) == pairs,
    )
    # RefType compares only the common prefix, unlike the TupleType overload.
    same = lambda a, b: all(x == y for x, y in zip(a, b))
    a, b, c = ("X",), (), ("Y",)
    witness("same-name reference equality is not transitive", same(a, b) and same(b, c) and not same(a, c))
    for x, y in product(range(4), repeat=2):
        join = lambda x, y: x if x == y else y if x == 0 else x if y == 0 else 3
        check(join(x, y) == join(y, x) and join(x, x) == x and join(x, 0) == x, (x, y))


def probes():
    """Exercise public SDK behavior and compile selected pinned helper bodies in a temporary package."""
    import subprocess, tempfile

    sdk = Path("/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie")
    env = dict(
        os.environ,
        CANGJIE_HOME=str(sdk),
        CJCJ_LANG="en",
        PATH=f"{sdk}/bin:{os.environ['PATH']}",
        LD_LIBRARY_PATH=f"{sdk}/runtime/lib/linux_x86_64_cjnative:{sdk}/tools/lib",
    )
    overloads = (
        source["deriving/resolve/types"]
        .split("    public static func isSame(", 1)[1]
        .split("    public static func isUnit")[0]
    )
    iterator = source["deriving/impl/parse_utils"].split("class PushbackTokensIterator", 1)[1]
    digest = source["crypto/digest/cryptolib"].split("public interface Digest", 1)[1]
    test = (
        """import std.ast.*
import std.collection.*
import std.io.InputStream
struct ProbeTypes {
    public static func isSame("""
        + overloads
        + """
}
class PushbackTokensIterator"""
        + iterator
        + """
public interface Digest"""
        + digest
        + """

class CounterDigest <: Digest {
    var count: UInt8 = 0
    public prop size: Int64 { get() { 1 } }
    public prop blockSize: Int64 { get() { 8 } }
    public prop algorithm: String { get() { "counter" } }
    public func write(buffer: Array<Byte>): Unit { count += UInt8(buffer.size) }
    public func finish(to!: Array<Byte>): Unit { to[0] = count }
    public func reset(): Unit { count = 0 }
}
class OneByte <: InputStream {
    var end = false
    public func read(buf: Array<Byte>): Int64 {
        if (end) { return 0 }
        end = true
        buf[0] = 2
        return 1
    }
}
func named(id: String): RefType {
    let t = RefType()
    t.identifier = Token(TokenKind.IDENTIFIER, id)
    return t
}
main() {
    var tk = Token(TokenKind.MULTILINE_RAW_STRING)
    tk.delimiterNum = 4
    let moved = tk.addPosition(7, 5, 3)
    println(moved.delimiterNum)
    for (v in [0,1,2,3,4].iterator().step(2)) { println(v) }
    let a = named("F")
    let b = named("F")
    let c = named("F")
    a.typeArguments.add(named("X"))
    c.typeArguments.add(named("Y"))
    println(ProbeTypes.isSame(a,b))
    println(ProbeTypes.isSame(b,c))
    println(ProbeTypes.isSame(a,c))
    let it = PushbackTokensIterator(Tokens(tk))
    let _ = it.next()
    let saved = it.mark()
    it.pushback()
    try { it.rewindTo(saved) }
    catch (_: IndexOutOfBoundsException) { println("end rejected") }
    let ctr = CounterDigest()
    let bytes: Array<Byte> = [2]
    ctr.write(bytes)
    println(digest(ctr, OneByte())[0])
    ctr.write(bytes)
    println(digest(ctr, bytes)[0])
    println(ctr.count)
}
"""
    )
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        Path(tmp, "probe.cj").write_text(test)

        def call(*args):
            p = subprocess.run(args, cwd=tmp, env=env, capture_output=True, text=True, timeout=120)
            must(p.returncode == 0, (args, p.stdout, p.stderr))
            return p.stdout.splitlines()

        call(sdk / "bin/cjc", "probe.cj", "-o", "probe")
        actual = call("./probe")
        must(actual == ["1", "0", "2", "4", "true", "true", "false", "end rejected", "2", "1", "0"], actual)
        print("Compiled witnesses verified:", actual)

        enum_test = """import std.deriving.*
@Derive[ToString]
@DeriveOrder[p]
enum Item {
    Found
    @DeriveInclude
    prop p: Int64 { get() { 1 } }
    @DeriveInclude
    prop q: Int64 { get() { 2 } }
}
main() { println(Item.Found) }
"""
        for order, expected in (("p", "Item.Found(p: 1)"), ("p,q", "Item.Found(p: 1, q: 2)")):
            Path(tmp, "item.cj").write_text(enum_test.replace("[p]", "[" + order + "]"))
            call(sdk / "bin/cjc", "item.cj", "-o", "item")
            must(call("./item") == [expected], order)
        struct_test = """import std.deriving.*
@Derive[ToString]
@DeriveOrder[p]
struct Item {
    @DeriveInclude
    prop p: Int64 { get() { 1 } }
    @DeriveInclude
    prop q: Int64 { get() { 2 } }
}
main() { println(Item()) }
"""
        Path(tmp, "item.cj").write_text(struct_test)
        bad = subprocess.run(
            [sdk / "bin/cjc", "item.cj", "-o", "item"],
            cwd=tmp,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        must(bad.returncode == 1 and "Not all attributes included: [q]" in bad.stderr, bad.stderr)
        print("SDK enum order omits q, equivalent struct reports q")

        # Compile protected helpers as one probe package, preserving their bodies.
        api = Path(tmp, "api")
        api.mkdir()
        for k, s in source.items():
            if k.startswith("deriving/api/") or k == "deriving/impl/interfaceResolve":
                body = re.sub(
                    r"^protected package std.deriving[.](?:api|impl)$", "package probes", s, flags=re.M
                )
                (api / (Path(k).name + ".cj")).write_text(body.replace("import std.deriving.api.*", ""))
        (api / "main.cj").write_text("""package probes
import std.ast.*
class Demo <: Deriving {
    public prop name: String { get() { "Demo" } }
    public prop description: String { get() { "Demo" } }
    public prop supportedInterfaces: Array<QualifiedName> {
        get() { [QualifiedName("demo.A"), QualifiedName("demo.B")] }
    }
    public func queryInterfaceInfo(name: QualifiedName): DerivingInterfaceInfo {
        DerivingInterfaceInfo(name, [], GenericsInjector.noGenerics())
    }
    public func derive(input: Tokens, _: DerivingTarget, _: Logger): Tokens { input }
}
main() {
    registerDeriving(Demo())
    println(interfacesBySimpleName("A").size)
    println(resolveInterface(Identifier("A")).name)
}
""")
        call(sdk / "bin/cjc", "-p", "api", "-o", "registration", "-Woff", "unused")
        must(call("./registration") == ["2", "std.core.A"], "registry resolution")
        print("Multi-interface registration returns two demo.A matches and resolves to std.core.A")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="audit and list the exact additions only")
    parser.add_argument("--probes", action="store_true", help="also run optional Cangjie SDK probes")
    args = parser.parse_args()
    files = audit()
    if args.list:
        print("\n".join(files))
        return
    for name, fn in models.items():
        old = len(proofs)
        fn()
        must(len(proofs) > old, name)
        print(f"PASS {name} ({len(proofs)-old} proofs)")
    must(len(controls) >= 10, "too few rejected controls")
    if args.probes:
        probes()
    print(
        f"PASS {len(models)} groups, {len(proofs)} SMT proofs, {len(controls)} rejected controls, {stats['finite']} finite checks, {stats['machines']} FSM instances, {stats['states']} states, {stats['transitions']} edges, {len(witnesses)} observations"
    )


if __name__ == "__main__":
    main()
