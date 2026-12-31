"""Breadth-first mirror of SpecInteropC. Accepting cubes vs diagnostic checks."""
from collections import Counter, deque
from itertools import product

LEAVES = frozenset("Int8 Int16 Int32 Int64 UInt8 UInt16 UInt32 UInt64 IntNative UIntNative Bool Float32 Float64 Unit CString".split())
DEPS = dict(ptr=["Unit"], badPtr=["Array"], va=["Int32"], badVA=["CType"],
            ptrVA=["va"], nested=["badPtr"], pair=["ptr", "va"], empty=[],
            badField=["function"], callback=["pair", "Unit"],
            badSig=["nested", "Unit"], table=["callback"], handle=["table"])


SLOTS = {"parameter", "result", "field", "pointee", "element", "vararg"}
UNIVERSE = LEAVES.union(DEPS, {"Array", "CType", "function", "plainStruct"})


def derives(t):
    return t in LEAVES or (t in DEPS and all(map(derives, DEPS[t])))


# Each alternative is a conjunction. '-' negates a fact, omitted facts vary.
# Chapter sections and corresponding cjcj gates are listed in README.md.
CASES = {
    "cstruct": ("annotated generic interface enum capture nonCField unitField flex",
                ["annotated -generic -interface -enum -capture -nonCField -unitField -flex"]),
    "cdecl": ("top generic foreign annotated notFunction",
              ["top -generic -notFunction foreign", "top -generic -notFunction annotated"]),
    "foreign": ("body modifier missingParam missingResult ellipsis last badExtra",
                ["-body -modifier -missingParam -missingResult -badExtra " + k
                 for k in ("-ellipsis", "last")]),
    "signature": ("nonCParam unitParam nonCResult vaResult named default external",
                  ["-nonCParam -unitParam -nonCResult -vaResult -named -default -external"]),
    "capture": ("cLambda local outer receiver global nested",
                ["-cLambda", "-outer -receiver -nested"]),
    "call": ("unsafeFn cfunc block unsafeBody asValue",
             ["-unsafeFn -cfunc", "asValue -unsafeFn", "-asValue block", "-asValue unsafeBody"]),
    "pointer": ("add subtract read write cast block unsafeBody",
                ["block", "unsafeBody", "-add -subtract -read -write -cast"]),
    "inout": ("cfunc unsafe var ctype cstring unit class indirect zero",
              ["cfunc unsafe var ctype -cstring -unit -class -indirect"]),
    "array": ("arrayFormal ptrFormal arrayActual sameElem sameSize byref",
              ["arrayFormal -ptrFormal arrayActual sameElem sameSize byref",
               "-arrayFormal ptrFormal arrayActual sameElem byref"]),
    "convention": ("block foreign cfunc top explicit cdecl",
                   ["-explicit", "top cdecl block", "top cdecl foreign", "top cdecl cfunc"]),
    "iface": ("inherit implement extend implicit ctype",
              ["-inherit -implement -extend -implicit", "-inherit -implement -extend ctype"]),
}


def allowed(rule, flags):
    if rule in SLOTS:
        t, = flags
        return (derives(t) and (t != "Unit" or rule in {"pointee", "result"})
                and (t != "va" or rule != "result"))
    return any(all((term.lstrip("-") in flags) != term.startswith("-")
                   for term in cube.split()) for cube in CASES[rule][1])


def reject(rule, f, mutation, known):
    if rule in SLOTS:
        if not f <= known:
            return True
        return "va" in f if rule == "result" else rule != "pointee" and "Unit" in f
    if rule == "cstruct":
        return f != {"annotated"}
    if rule == "cdecl":
        return "top" not in f or f & {"generic", "notFunction"} or not f & {"foreign", "annotated"}
    if rule == "foreign":
        return f - {"last", "ellipsis"} or ("ellipsis" in f and "last" not in f)
    if rule == "signature":
        return bool(f)
    if rule == "capture":
        return mutation != "allowCapture" and "cLambda" in f and f & {"outer", "receiver", "nested"}
    if rule == "call":
        if "asValue" in f:
            return "unsafeFn" in f
        return f & {"cfunc", "unsafeFn"} and not f & {"block", "unsafeBody"}
    if rule == "pointer":
        return f and not f & {"block", "unsafeBody"}
    if rule == "inout":
        return (not {"var", "cfunc", "ctype", "unsafe"} <= f or
                f & {"cstring", "unit", "class", "indirect"} or
                (mutation == "banZero" and "zero" in f))
    if rule == "array":
        return (len(f & {"arrayFormal", "ptrFormal"}) != 1 or
                not {"byref", "arrayActual", "sameElem"} <= f or
                ("arrayFormal" in f and "sameSize" not in f))
    if rule == "convention":
        return "explicit" in f and (not {"top", "cdecl"} <= f or not f & {"block", "foreign", "cfunc"})
    if rule == "iface":
        return f & {"implement", "extend", "inherit"} or ("implicit" in f and "ctype" not in f)
    raise ValueError(rule)


def successors(state, mutation):
    known, phase, rule, flags, accepted, live = state
    if phase == "close":
        grown = known.union(t for t, deps in DEPS.items() if known.issuperset(deps))
        yield grown, "choose" if grown == known else "close", rule, flags, False, False
    elif phase == "choose":
        for slot in sorted(SLOTS):
            for t in sorted(UNIVERSE):
                yield known, "check", slot, frozenset([t]), False, False
        for key, (inputs, _) in CASES.items():
            names = inputs.split()
            for bits in product((False, True), repeat=len(names)):
                fs = frozenset(k for k, b in zip(names, bits) if b)
                yield known, "check", key, fs, False, False
    elif phase == "check":
        ok = not reject(rule, flags, mutation, known)
        loan = rule == "inout" and ok
        yield known, "during" if loan else "done", rule, flags, ok, loan
    elif phase == "during":
        yield known, "done", rule, flags, accepted, False
    else:
        yield state


def explore(mutation="none"):
    expected = {t for t in LEAVES.union(DEPS) if derives(t)}
    queue = deque([(LEAVES, "close", None, frozenset(), False, False)])
    seen, coverage, errors = set(), Counter(), []
    while queue:
        state = queue.popleft()
        if state in seen:
            continue
        seen.add(state)
        known, phase, rule, flags, accepted, live = state
        if not known <= expected or (phase != "close" and known != expected):
            raise AssertionError(("CType closure", state))
        if live != (phase == "during" and rule == "inout" and accepted):
            raise AssertionError(("Lifetime", state))
        if phase in ("during", "done") and accepted != allowed(rule, flags):
            errors.append(("Soundness" if accepted else "Completeness", rule, sorted(flags)))
        if phase == "done":
            coverage[rule, accepted] += 1
        queue.extend(successors(state, mutation))
    if mutation == "none":
        if errors or len(coverage) != 2 * (len(CASES) + len(SLOTS)):
            raise AssertionError((errors[:2], coverage))
        print(f"[BFS PASS] {len(seen)} states, {sum(coverage.values())} decisions, "
              f"{len(CASES)+len(SLOTS)} rules with both outcomes")
    return len(seen), errors


def main():
    size, _ = explore()
    for mutant, invariant in (("allowCapture", "Soundness"), ("banZero", "Completeness")):
        _, errors = explore(mutant)
        if {e[0] for e in errors} != {invariant}:
            raise AssertionError((mutant, errors[:2]))
        print(f"[BFS control] {mutant} violates {invariant} at {errors[0][1:]}")
    return size


if __name__ == "__main__":
    main()
