"""EH trampolines of rt_wasm: the shipped assembly is parsed, stack-validated and executed symbolically."""
import re

import z3
from z3 import And, BitVec, BitVecVal

ASM = "packages/rt_wasm/asm/wasm_eh_jspi.cj"
SIG = {"cjw_fiber_create": (1, 1), "cjw_fiber_destroy": (2, 0), "cjw_fiber_destroy_unwind": (2, 0),
       "cjw_fiber_suspend": (2, 1), "cjw_fiber_resume": (2, 0), "cjw_fiber_resume_unwind": (3, 0)}
HOST_SP = z3.Function("fiber_hostSP", z3.BitVecSort(32), z3.BitVecSort(32))


class Invalid(Exception):
    pass


def types(text):
    return [t.strip() for t in text.strip("() ").split(",") if t.strip()]


def parse(source):
    """{'legacy'|'standard': {function: (params, results, locals, [instruction])}}"""
    out = {}
    for block in re.findall(r'globalAsm\(#"\n(.*?)"#', source, re.S):
        if "catch_all" not in block:
            continue
        funcs = {}
        for name, body in re.findall(r"^(\w+):\n(.*?end_function)", block, re.S | re.M):
            params, results, local, code = [], [], [], []
            for line in filter(None, (x.split("//")[0].strip() for x in body.splitlines())):
                if line.startswith(".functype"):
                    m = re.search(r"\((.*?)\) -> \((.*?)\)", line)
                    params, results = types(m[1]), types(m[2])
                elif line.startswith(".local"):
                    local = types(line[6:])
                else:
                    code.append(line)
            funcs[name] = (params, results, local, code)
        out["standard" if "try_table" in block else "legacy"] = funcs
    return out


def catch_clause(ins):
    m = re.fullmatch(r"try_table \((catch_all|catch_all_ref) (\d+)\)", ins)
    if not m:
        raise Invalid(f"unsupported {ins}")
    return m[1] == "catch_all_ref", int(m[2])


def signature(ins):
    if ins.startswith("call_indirect"):
        m = re.search(r"\((.*?)\) -> \((.*?)\)", ins)
        return len(types(m[1])) + 1, len(types(m[2]))
    return SIG[ins.split()[1]]


def validate(fn):
    """Wasm spec validation for the opcodes in use: operand types, block heights and label types."""
    params, results, local, code = fn
    slots = params + local
    stack, frames = [], [["func", results, 0, False]]

    def pop(t):
        _, _, height, dead = frames[-1]
        if len(stack) == height:
            if dead:
                return
            raise Invalid("operand stack underflow")
        got = stack.pop()
        if got != t:
            raise Invalid(f"expected {t}, got {got}")

    def leave():
        for t in reversed(frames[-1][1]):
            pop(t)
        if len(stack) != frames[-1][2]:
            raise Invalid("values left on the stack at end of block")

    def dead():
        del stack[frames[-1][2]:]
        frames[-1][3] = True

    def label(n):
        if n >= len(frames):
            raise Invalid("label out of range")
        return frames[-1 - n]
    for ins in code:
        op, *rest = ins.split()
        if not frames:
            raise Invalid("code after end_function")
        if op in ("local.get", "local.set", "local.tee"):
            t = slots[int(rest[0])]
            if op != "local.get":
                pop(t)
            if op != "local.set":
                stack.append(t)
        elif op in ("global.get", "i32.const"):
            stack.append("i32")
        elif op == "global.set":
            pop("i32")
        elif op == "i32.load":
            pop("i32")
            stack.append("i32")
        elif op in ("call", "call_indirect"):
            takes, gives = signature(ins)
            for _ in range(takes):
                pop("i32")
            stack.extend(["i32"] * gives)
        elif op in ("block", "try"):
            frames.append([op, types(ins.split("->")[1]) if "->" in ins else [], len(stack), False])
        elif op == "try_table":
            ref, n = catch_clause(ins)
            # Catch labels are resolved in the context that encloses the try_table.
            if label(n)[1] != (["exnref"] if ref else []):
                raise Invalid(f"catch label {n} has type {label(n)[1]}")
            frames.append([op, [], len(stack), False])
        elif op == "catch_all":
            if frames[-1][0] != "try":
                raise Invalid("catch_all outside try")
            leave()
            frames[-1][0], frames[-1][3] = "catch", False
        elif op in ("end_try", "end_try_table", "end_block", "end_function"):
            want = {"end_try": ("try", "catch"), "end_try_table": ("try_table",), "end_block": ("block",),
                    "end_function": ("func",)}[op]
            if frames[-1][0] not in want:
                raise Invalid(f"{op} closes {frames[-1][0]}")
            leave()
            stack.extend(frames.pop()[1])
        elif op == "rethrow":
            if label(int(rest[0]))[0] != "catch":
                raise Invalid("rethrow label is not a catch")
            dead()
        elif op == "throw_ref":
            pop("exnref")
            dead()
        elif op == "return":
            for t in reversed(results):
                pop(t)
            dead()
        else:
            raise Invalid(f"unsupported {ins}")
    if frames:
        raise Invalid("missing end_function")


def execute(fn, args, sp0, outcomes):
    """Run one path. Indirect call i returns or throws per outcomes[i]; either way it may move SP."""
    _, results, local, code = fn
    slots = list(args) + [BitVecVal(0, 32)] * len(local)
    sp, stack, ctrl, trace = sp0, [], [], []
    calls, pc = 0, 0

    def closing(start):
        depth = 0
        for k in range(start, len(code)):
            head = code[k].split()[0]
            if head in ("block", "try", "try_table"):
                depth += 1
            elif head in ("end_block", "end_try", "end_try_table"):
                depth -= 1
                if depth == 0:
                    return k
        raise Invalid("unclosed block")

    def catcher(start):
        depth = 0
        for k in range(start, len(code)):
            head = code[k].split()[0]
            depth += head in ("block", "try", "try_table")
            depth -= head in ("end_block", "end_try", "end_try_table")
            if head == "catch_all" and depth == 1:
                return k
        raise Invalid("try without catch_all")

    def unwind(exn):
        """Next pc, or None when the exception leaves the function."""
        while ctrl:
            kind, start, height, _ = ctrl.pop()
            if kind == "try":
                del stack[height:]
                ctrl.append(("catch", start, height, exn))
                return catcher(start) + 1
            if kind == "try_table":
                ref, n = catch_clause(code[start])
                _, target, height, _ = ctrl[-1 - n]
                del ctrl[len(ctrl) - 1 - n:]
                del stack[height:]
                stack.extend([exn] if ref else [])
                return closing(target) + 1
        return None
    while True:
        ins = code[pc]
        op, *rest = ins.split()
        pc += 1
        thrown = None
        if op == "local.get":
            stack.append(slots[int(rest[0])])
        elif op == "local.set":
            slots[int(rest[0])] = stack.pop()
        elif op == "local.tee":
            slots[int(rest[0])] = stack[-1]
        elif op == "global.get":
            stack.append(sp)
        elif op == "global.set":
            sp = stack.pop()
        elif op == "i32.const":
            stack.append(BitVecVal(int(rest[0]), 32))
        elif op == "i32.load":
            stack.append(HOST_SP(stack.pop()))
        elif op == "call":
            takes, gives = signature(ins)
            argv = [stack.pop() for _ in range(takes)][::-1]
            trace.append((rest[0], argv, sp))
            if gives:
                stack.append(BitVec("fiber", 32) if "create" in ins else HOST_SP(argv[0]))
        elif op == "call_indirect":
            takes, _ = signature(ins)
            argv = [stack.pop() for _ in range(takes)][::-1]
            trace.append(("indirect", argv, sp))
            if outcomes[calls] == "throw":
                sp, thrown = BitVec(f"sp_throw{calls}", 32), f"exn{calls}"
            elif outcomes[calls] == "moved":
                sp = BitVec(f"sp_resume{calls}", 32)
            calls += 1
        elif op in ("block", "try", "try_table"):
            ctrl.append((op, pc - 1, len(stack), None))
        elif op == "catch_all":
            pc = closing(ctrl.pop()[1]) + 1
        elif op in ("end_try", "end_block", "end_try_table"):
            ctrl.pop()
        elif op == "rethrow":
            thrown = ctrl[-1 - int(rest[0])][3]
            del ctrl[len(ctrl) - 1 - int(rest[0]):]
        elif op == "throw_ref":
            thrown = stack.pop()
        elif op in ("return", "end_function"):
            return "return", stack[len(stack) - len(results):], sp, None, trace
        if thrown is not None:
            pc = unwind(thrown)
            if pc is None:
                return "throw", [], sp, thrown, trace


def edited(fn, old, new):
    """Replace the first occurrence of consecutive instructions `old` by `new`."""
    code = fn[3]
    for k in range(len(code)):
        if code[k:k + len(old)] == old:
            return (*fn[:3], code[:k] + new + code[k + len(old):])
    raise AssertionError(f"mutation site not found: {old}")


A = [BitVec(f"arg{i}", 32) for i in range(3)]
SP, F = BitVec("sp0", 32), BitVec("fiber", 32)
T0, R0, HOST = BitVec("sp_throw0", 32), BitVec("sp_resume0", 32), HOST_SP(A[0])
ONE, ZERO = BitVecVal(1, 32), BitVecVal(0, 32)
# function, path, how it leaves, results, final SP, exception, [(callee, args, SP at the call)]
SPECS = [
    ("cjw_call_catching", ["return"], "return", [ONE], SP, None, [("indirect", [A[1], A[0]], SP)]),
    ("cjw_call_catching", ["throw"], "return", [ZERO], SP, None, [("indirect", [A[1], A[0]], SP)]),
    ("cjw_call_with_cleanup", ["return", "return"], "return", [], SP, None,
     [("indirect", [A[1], A[0]], SP), ("indirect", [A[1], ZERO, A[2]], SP)]),
    ("cjw_call_with_cleanup", ["throw", "return"], "throw", [], SP, "exn0",
     [("indirect", [A[1], A[0]], SP), ("indirect", [A[1], ONE, A[2]], SP)]),
    ("cjw_jspi_entry", ["return"], "return", [], HOST_SP(F), None,
     [("cjw_fiber_create", [SP], SP), ("indirect", [F, A[1], A[0]], F), ("cjw_fiber_destroy", [F, F], HOST_SP(F))]),
    ("cjw_jspi_entry", ["throw"], "throw", [], HOST_SP(F), "exn0",
     [("cjw_fiber_create", [SP], SP), ("indirect", [F, A[1], A[0]], F),
      ("cjw_fiber_destroy_unwind", [F, T0], HOST_SP(F))]),
    ("cjw_fiber_import", ["moved"], "return", [], SP, None,
     [("cjw_fiber_suspend", [A[0], SP], SP), ("indirect", [A[2], A[1]], HOST), ("cjw_fiber_resume", [A[0], R0], SP)]),
    ("cjw_fiber_import", ["throw"], "throw", [], SP, "exn0",
     [("cjw_fiber_suspend", [A[0], SP], SP), ("indirect", [A[2], A[1]], HOST),
      ("cjw_fiber_resume_unwind", [A[0], T0, HOST], SP)]),
]


def goal(fn, spec):
    """The path's symbolic result equals the spec; False when its shape already differs."""
    _, path, leaves, results, sp, exn, trace = spec
    got = execute(fn, A[:len(fn[0])], SP, path)
    if got[0] != leaves or got[3] != exn or len(got[1]) != len(results) or \
            [(t[0], len(t[1])) for t in got[4]] != [(t[0], len(t[1])) for t in trace]:
        return z3.BoolVal(False)
    eqs = [got[2] == sp, *(x == y for x, y in zip(got[1], results))]
    for (_, xs, xsp), (_, ys, ysp) in zip(got[4], trace):
        eqs += [xsp == ysp, *(x == y for x, y in zip(xs, ys))]
    return And(*eqs)


def rejected(fn):
    try:
        validate(fn)
        return False
    except Invalid:
        return True


def run(suite, cjcj, rt):
    asm = parse((rt / ASM).read_text())
    suite.bounded("both encodings define the same trampolines",
                  set(asm) == {"legacy", "standard"} and all(set(f) == {s[0] for s in SPECS} for f in asm.values()))
    for enc, funcs in asm.items():
        for name, fn in funcs.items():
            error = ""
            try:
                validate(fn)
            except Invalid as e:
                error = str(e)
            suite.bounded(f"{enc} {name}: stack heights, block types and labels validate", not error, error)
        for spec in SPECS:
            suite.prove(f"{enc} {spec[0]} {'/'.join(spec[1])}: SP, callee args, flag and exception", [],
                        goal(funcs[spec[0]], spec))

    catch_, clean, entry, imp = ("cjw_call_catching", "cjw_call_with_cleanup", "cjw_jspi_entry", "cjw_fiber_import")
    pivot = "global.set __stack_pointer"
    legacy, standard = asm["legacy"], asm["standard"]
    suite.reject("legacy: rethrow 1 names no catch", rejected(edited(legacy[clean], ["rethrow 0"], ["rethrow 1"])))
    suite.reject("legacy: missing end_try", rejected(edited(legacy[imp], ["end_try"], [])))
    suite.reject("standard: catch label counted from inside the try_table",
                 rejected(edited(standard[clean], ["try_table (catch_all_ref 0)"], ["try_table (catch_all_ref 1)"])))
    suite.reject("standard: catch_all drops the exnref the block expects",
                 rejected(edited(standard[imp], ["try_table (catch_all_ref 0)"], ["try_table (catch_all 0)"])))
    suite.reject("standard: untyped landing block", rejected(edited(standard[entry], ["block () -> (exnref)"], ["block"])))
    for enc, funcs in asm.items():
        suite.reject(f"{enc}: missing call operand", rejected(edited(funcs[imp], ["local.get 2"], [])))
        for title, name, old, new in (
                ("catch without SP restore", catch_, ["local.get 2", pivot], []),
                ("cleanup without SP restore", clean, ["local.get 3", pivot], []),
                ("cleanup told the call succeeded", clean, ["i32.const 1"], ["i32.const 0"]),
                ("fiber body run on the host stack", entry, ["local.tee 2", pivot], ["local.set 2"]),
                ("import run on the fiber stack", imp, ["local.tee 4", pivot], ["local.set 4"]),
                ("resume left on the host stack", imp, ["local.get 3", pivot], [])):
            mutant = edited(funcs[name], old, new)
            if rejected(mutant):
                raise AssertionError(f"mutant must stay well-typed: {title}")
            suite.control(f"{enc}: {title}", [], And(*[goal(mutant, spec) for spec in SPECS if spec[0] == name]))
