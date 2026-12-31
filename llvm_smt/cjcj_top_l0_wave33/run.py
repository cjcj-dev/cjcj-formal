#!/usr/bin/env python3
"""Wave 33. Replay selected CHIR and sema contracts against a pinned CJCJ tree."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic

from z3 import (And, BitVecVal, UGE, ULE, BitVec, BitVecs, Bool, Bools, BoolVal, Extract, If,
                Implies, Int, Ints, Not, Or, Solver, sat, unsat, unknown)

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_int_cjcj")).resolve()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_sources():
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    anchors = data["anchors"]
    require(data["repo"] == "cjcj" and data["wave"] == 33 and len(anchors) == 50,
            "wrong suite or anchor count")
    files, seen = {}, set()
    for i, a in enumerate(anchors, 1):
        name, = a["symbols"]
        path, start, end = a["file"], a["line"], a["end_line"]
        require(a["repo"] == "cjcj" and a["rank"] == i and a["model"] == f"s{i:02}"
                and a["level"] == "L0" and (path, start) not in seen, f"bad anchor {i}")
        seen.add((path, start))
        src = (ROOT / path).resolve()
        require(ROOT in src.parents and re.match(r"packages/(chir|sema|codegen)/", path), path)
        if path not in files:
            files[path] = src.read_text(encoding="utf-8").splitlines()
        lines = files[path]
        body = "\n".join(lines[start - 1:end])
        header = " ".join(body[a["column"] - 1:].split("{", 1)[0].split())
        require(header == a["signature"] and name.split(".")[-1] in header and
                sha256(body.encode()).hexdigest() == a["sha256"],
                f"source drift at {path}:{start} {name}")
        a["body"] = body
    return anchors, files


def solve(label, wanted, *constraints):
    s = Solver()
    s.set(timeout=5000)
    s.add(*constraints)
    result = s.check()
    if result == unknown:
        raise RuntimeError(f"{label} unknown ({s.reason_unknown()})")
    if result != wanted:
        raise RuntimeError(f"{label} expected {wanted}, got {result} " +
                           (str(s.model()) if result == sat else ""))
    return s.model() if result == sat else None


def bit(b):
    return If(b, 1, 0)


def replay(anchors, files):
    done = set()

    def check(n, line, fragment, goal, actual, mutant, contract, *domain):
        """Try to violate one contract twice, changing only the implementation."""
        a = anchors[n - 1]
        name = a["symbols"][0]
        require(n not in done and (line, fragment, goal) == (a["proof_line"], a["patterns"][0], a["property"])
                and a["line"] <= line <= a["end_line"]
                and fragment in files[a["file"]][line - 1], f"bad model binding {n} {name}")
        tag = f'{a["model"]} {name}'
        solve(tag, unsat, *domain, Not(contract(actual)))
        # SAT also proves the shared input domain is inhabited.
        model = solve(tag + " mutant", sat, *domain, Not(contract(mutant)))
        values = ", ".join(f"{v}={model[v]}" for v in sorted(model, key=str))
        print(f"[PASS] {tag} L{line} UNSAT  {goal}")
        print(f'[SAT mutant] {a["model"]} {values}')
        done.add(n)

    # 01. Replay for an existing body with one finding. The barrier is between passes.
    dead, assign, errors = Bools("dead assign errors")
    early = Or(dead, assign)
    before = bit(early)
    after = bit(And(Not(errors), Not(early)))
    check(1, 182, "diag.GetErrorCount() != 0", "exactly one replay unless blocked",
          before + after, before + bit(Not(early)),
          lambda count: count == bit(Or(early, Not(errors))), Not(And(dead, assign)))

    # 02. Fold two top-level names, measuring how many entry nodes are marked.
    entries = Int("public_entries")
    generated, reserved, prior = Bools("compiler_added reserved_prefix previous_conflict")
    mark = lambda conflict: If(entries == 0, 0, If(conflict, entries, 0))
    check(2, 147, "!decl.TestAttr(Attribute.COMPILER_ADD)", "only user conflicts poison entries",
          mark(Or(prior, And(Not(generated), reserved))), mark(Or(prior, reserved)),
          lambda k: k == If(And(Not(prior), Or(generated, Not(reserved))), 0, entries),
          entries >= 0)

    # 03. Count scanned data operands, never a direct callee or CFG successor.
    direct, dispatch = Bools("direct dispatch")
    end = Int("first_successor")
    start = bit(Or(direct, dispatch))
    span = lambda lo: If(lo >= end, 0, end - lo)
    check(3, 2259, "IsDispatchCode(kind)", "callee plus data span partitions operands",
          span(start), span(bit(direct)), lambda size: size + start == end, end >= start, Implies(dispatch, end >= 2))

    # 04. Parameter branch after DCE/type exclusions. Count three possible users.
    debug, read, other, named, underscore = Bools("debug_live read other named underscore")
    count = bit(debug) + bit(read) + bit(other)
    report = lambda k: And(k == 1, Or(Not(named), Not(underscore)))
    check(4, 486, "liveUserCount == 1", "a real second live use suppresses unused",
          report(count), report(count - bit(read)),
          lambda flag: flag == Not(Or(read, other, And(named, underscore))), debug, Implies(underscore, named))

    # 05. Nominal path after specializations and CPointer exceptions.
    iface, free, opt, imported, generic, member = Bools("interface free O2 imported generic member")
    nominal = lambda fast: If(iface, False, If(fast, True, And(generic, member)))
    check(5, 101, "!decl.TestAttr(Attribute.IMPORTED)", "imported nominal needs a generic member",
          nominal(And(Or(free, opt), Not(imported))), nominal(Or(free, opt)),
          lambda b: b == And(Not(iface), Or(And(generic, member),
                                            And(Not(imported), free), And(Not(imported), opt))))

    # 06. Ordered argument iteration must be safe for every indexed list.
    argc, params, blames, idx = Ints("arguments parameters blames index")
    diag = Bool("need_diagnostics")
    valid = Not(Or(argc != params, And(diag, argc != blames)))
    check(6, 377, "argPack.argBlames.size", "diagnostic blame index is in bounds",
          valid, argc == params,
          lambda go: Implies(go, And(idx < params, Implies(diag, idx < blames))),
          idx >= 0, idx < argc, params >= 0, blames >= 0)

    # 07. Ordinary member dispatch after extern handling, including overlapping flags.
    builtin, primitive, alias, static, partial = Bools("builtin primitive alias static partial")
    route = lambda extend: If(builtin, 1, If(extend, 2, If(static, 3, If(partial, 4, 5))))
    check(7, 737, "isPrimitiveTypeAlias", "primitive aliases win over static access",
          route(Or(primitive, alias)), route(primitive),
          lambda k: And((k == 2) == And(Not(builtin), Or(alias, primitive)),
                        (k == 5) == Not(Or(builtin, primitive, alias, static, partial))),
          Implies(alias, static), Implies(partial, Not(Or(alias, static, builtin))))

    # 08. Detached parameter IDs use the low 29 bits. Keep the helper slot free.
    slot = Int("slot")
    helper = Bool("default_helper")
    check(8, 58, "2u32", "next slot follows parameter and optional default helper",
          slot + If(helper, 2, 1), slot + 1,
          lambda nxt: And(nxt - slot - 1 == bit(helper), nxt < 2**29),
          slot >= 0, slot + 2 < 2**29)

    # 09. Generic name reference. Omission clears stale instantiations before refill.
    explicit = Bool("explicit_syntax")
    old, arity = Ints("existing arity")
    fill = lambda kept: If(kept == 0, arity, kept)
    check(9, 3141, "ClearInstantiationTypes", "implicit arguments are always refreshed",
          fill(If(explicit, old, 0)), fill(old),
          lambda final: final == If(And(explicit, old > 0), old, arity),
          arity > 0, old >= 0)

    # 10. Encode the static discriminator and UInt8 mode as an injective integer key.
    sa, sb = Bools("static1 static2")
    ma, mb = Ints("mode1 mode2")
    key = lambda static, mode: If(static, 256, mode)
    check(10, 249, "PropertyMode(pd).WireValue()", "same-name property collisions respect mode",
          key(sa, ma) == key(sb, mb), sa == sb,
          lambda same: same == Or(And(sa, sb), And(Not(sa), Not(sb), ma == mb)),
          ma >= 0, ma < 256, mb >= 0, mb < 256)

    # 11. The external references map commits only after the whole walk succeeds.
    first, second = Bools("resolved1 resolved2")
    original, staged = Ints("original staged")
    check(11, 120, "if (valid[0])", "failure of a later lookup rolls back map publication",
          If(And(first, second), staged, original), If(first, staged, original),
          lambda v: And(Implies(Not(second), v == original),
                        Implies(And(first, second), v == staged)))

    # 12. Arithmetic branch. Builtins have priority, then child failure, then overloads.
    cached, left, right, builtin, invalid = Bools("cached left right builtin invalid_child")
    live = And(Not(cached), left, right)
    fallback = lambda reject: If(live, If(builtin, False, Not(reject)), False)
    check(12, 1453, "HasInvalidChild", "overload probing requires two valid children",
          fallback(invalid), fallback(BoolVal(False)),
          lambda b: b == Not(Or(cached, Not(left), Not(right), builtin, invalid)))

    # 13. In-place filtering, one loop step. Every iteration consumes one candidate.
    size, idx = Ints("size index")
    ctor, static, glob = Bools("constructor static global")
    drop = And(Not(ctor), Not(static), Not(glob))
    new_size = If(drop, size - 1, size)
    check(13, 943, "targets.remove(at: idx)", "removing a candidate cannot skip its successor",
          new_size - If(drop, idx, idx + 1), new_size - (idx + 1),
          lambda left: left == size - idx - 1, idx >= 0, idx + 1 < size)

    # 14. std.math.round after name checks. Signature length includes the result.
    owner, static, same, fp = Bools("owner static same_type supported_float")
    length = Int("argLen")
    count = length - bit(And(owner, Not(static), length > 1)) - 1
    accept = lambda bad: If(Or(bad, count != 1), False, And(same, fp))
    check(14, 381, "owner != ARENA_INVALID_ID", "round marker only for a free unary endomorphism",
          accept(owner), accept(BoolVal(False)),
          lambda b: b == And(Not(owner), length == 2, same, fp), length >= 1)

    # 15. APPLY. 0 invalid, 1 unchanged, 2 TRY_APPLY.
    fn, safe, foreign, sig, plain = Bools("direct no_throw foreign signature word2_zero")
    convert = lambda reject: If(And(fn, safe), 1, If(reject, 0, If(And(sig, plain), 2, 0)))
    check(15, 1273, "Attribute.FOREIGN", "potentially throwing foreign callees cannot use TRY_APPLY",
          convert(And(fn, foreign)), convert(BoolVal(False)),
          lambda k: And((k == 1) == And(fn, safe),
                        (k == 2) == And(sig, plain, Not(And(fn, Or(safe, foreign))))))

    # 16. Array hook length uses wrapping i64 multiplication followed by UInt32 cast.
    # Model the low word for a power-of-two element width independently as a shift.
    count64 = BitVec("elements", 64)
    check(16, 971, "ExprKind.MUL", "eight-byte array trace length modulo 2^32",
          Extract(31, 0, count64 * 8), Extract(31, 0, count64),
          lambda size: size == (Extract(31, 0, count64) << 3), count64 >= 0)

    # 17. One enum constructor added to the prefix maximum. -1 represents None.
    prior, width = Ints("prior_max payload_width")
    def slot_width(limit):
        peak = If(width > prior, width, prior)
        return If(width > limit, -1, If(peak == 0, 1, peak))
    limit_line = files[anchors[16]["file"]][12]
    require("ARENA_SROA_MAX_COMPOSITE_WIDTH: Int64 = 8" in limit_line, "slot cap changed")
    check(17, 713, "ctorWidth > ARENA_SROA_MAX_COMPOSITE_WIDTH", "enum slot is least adequate width",
          slot_width(8), slot_width(7),
          lambda w: If(width > 8, w == -1,
                       And(w >= 1, w >= prior, w >= width, Or(w == 1, w == prior, w == width))),
          prior >= 0, prior <= 8, width >= 0, width <= 16)

    # 18. Inverse of WireOverflow in ChirArenaSerializer.cj, lines 486-488.
    wire = Int("wire")
    encode = lambda v: If(v == 0, 0, If(And(v >= 2, v <= 4), v - 1, -1))
    check(18, 1140, "UInt64(v) + 1", "CR01 overflow strategies round trip including zero",
          If(wire == 0, 0, wire + 1), wire + 1, lambda v: encode(v) == wire,
          wire >= 0, wire <= 3)

    # 19. One outer type parameter. -1 means missing, -2 means generic (reject).
    owner, active = Ints("owner active")
    binding = lambda a, b: If(a == -1, b, a)
    check(19, 230, "binding.isNone()", "receiver binding dominates ambient substitution",
          binding(owner, active), binding(active, owner),
          lambda v: And(Implies(owner >= 0, v == owner),
                        (v == -2) == Or(owner == -2, And(owner == -1, active == -2)),
                        (v == -1) == And(owner == -1, active == -1)),
          owner >= -2, active >= -2)

    # 20. Otherwise valid foreign interface functions, classified by operator spelling.
    mut, op, index, call = Bools("mut operator index call")
    error = lambda special: If(mut, True, And(op, Not(special)))
    check(20, 48, 'name != "[]"', "only index and call operators pass the interface gate",
          error(Or(index, call)), error(index),
          lambda e: Not(e) == And(Not(mut), Or(Not(op), index, call)), Not(And(index, call)))

    # 21. Projection of location retention onto one declaration with an existing loc.
    capture, all_locs, func, fn_locs, warn, runtime = Bools(
        "capture all_locations function function_locations warnings runtime_constraint")
    keep = lambda diagnostics: If(capture, True, Or(all_locs, And(func, Or(fn_locs, diagnostics))))
    check(21, 284, "runtimeDiagnostics", "diagnostics preserve function locations only",
          keep(Or(warn, runtime)), keep(runtime),
          lambda b: b == Or(capture, all_locs, And(func, fn_locs), And(func, warn), And(func, runtime)))

    # 22. Extract all source arms. Intern strings to integer IDs, preserving equality.
    arms = re.findall(r'case TypeKind\.(\w+) => "(\w+)"', anchors[21]["body"])
    require(len(arms) == len(dict(arms)) == 32, "unexpected TypeKind table")
    ids = [sorted({v for _, v in arms}).index(v) for _, v in arms]
    i, j = Ints("kind1 kind2")
    def lookup(k, table):
        result = -1
        for idx, code in enumerate(table):
            result = If(k == idx, code, result)
        return result
    collision = ids[:-1] + [ids[0]]
    check(22, 131, 'TYPE_THIS => "This"', "different CHIR type kinds have distinct names",
          lookup(i, ids) == lookup(j, ids), lookup(i, collision) == lookup(j, collision),
          lambda equal: Not(equal), 0 <= i, i < j, j < len(arms))

    # 23. Constructor reuse depends on both parts of the payload span.
    sig, new_sig, start, new_start, length, new_length = Ints("sig converted start new_start len new_len")
    reuse = And(sig == new_sig, start == new_start, length == new_length)
    check(23, 2731, "payloads.start", "reusing a constructor preserves the converted payload range",
          reuse, And(sig == new_sig, length == new_length),
          lambda b: b == And(sig == new_sig, start == new_start, start + length == new_start + new_length),
          start >= 0, new_start >= 0, length > 0, new_length > 0)

    # 24. A safe prefix, then one more expression. All catch types are safe.
    size = Int("prefix")
    deleted, debug, prohibited, unsafe = Bools("deleted debug prohibited unsafe_type")
    ignored = Or(deleted, debug)
    process = lambda cap: If(ignored, size != 0, Not(Or(size + 1 > cap, prohibited, unsafe)))
    check(24, 184, "size > 40", "ignore tombstones and debug nodes at the import budget",
          process(40), process(39),
          lambda ok: ok == And(size + bit(Not(ignored)) > 0, size + bit(Not(ignored)) <= 40,
                               Or(ignored, Not(Or(prohibited, unsafe)))),
          size >= 0, size <= 40)

    # 25. Non-skipped, same-package source and terminal positions.
    pos, lo, hi = Ints("source_begin terminal_begin terminal_end")
    marked = Bool("marked")
    suppress = lambda inside: Or(pos == lo, And(Not(marked), pos > lo, inside))
    check(25, 830, "range.begin <= terminal.end", "unmarked terminal suppression includes both endpoints",
          suppress(pos <= hi), suppress(pos < hi),
          lambda skip: skip == If(marked, pos == lo, And(lo <= pos, pos <= hi)),
          lo >= 1, hi >= lo, pos >= 1)

    # 26. A load and a subfield projection of the same non-box aggregate.
    across, load_first, replace, field = Bools("across_cfg load_first replaceable valid_field")
    def collect(check_prefix):
        # The earlier use sets either paths or prefixes for the later one.
        load_ok = And(replace, Not(And(Not(across), Not(load_first), check_prefix)))
        field_ok = And(field, Not(And(Not(across), load_first)))
        return And(load_ok, field_ok)
    check(26, 900, "prefixes.contains(path)", "overlap rule is independent of visit order",
          collect(True), collect(False), lambda ok: ok == And(across, replace, field))

    # 27. Named argument with no default in a foreign class-like member.
    group, index, arity = Ints("list index arity")
    subscript, rest, broken = Bools("index_operator has_rest already_broken")
    exempt = And(group == 0, index == 1, arity == 2, subscript)
    diagnose = lambda skip: If(skip, False, And(Not(rest), Not(broken)))
    check(27, 1671, "list.params.size == 2", "index setter exemption is confined to its value parameter",
          diagnose(exempt), diagnose(And(group == 0, arity == 2, subscript)),
          lambda emit: emit == Not(Or(exempt, rest, broken)),
          group >= 0, index >= 0, index < arity)

    # 28. Member with valid base after syntax, super and direct generic tests failed.
    generic, enum, ctor, static, struct = Bools("generic enum constructor static generic_struct")
    classify = lambda allowed: If(And(generic, allowed), True, struct)
    check(28, 4391, "ASTKind.ENUM_DECL", "ordinary generic enum members require a separate reason",
          classify(Or(Not(enum), ctor, static)), classify(True),
          lambda b: b == Or(struct, And(generic, Not(And(enum, Not(ctor), Not(static))))),
          Implies(enum, Not(struct)), Implies(ctor, enum))

    # 29. Public non-const, internal linkage, no unconditional root attributes.
    reflect, hidden, executable, source, mono = Bools("reflection no_info executable source_import mono")
    root = lambda public: If(And(reflect, Not(hidden)), True, If(Or(executable, source), False, public))
    check(29, 1092, "GENERIC_INSTANTIATED", "internal monomorphs need a reflection root",
          root(Not(mono)), root(True),
          lambda b: b == Or(And(reflect, Not(hidden)), Not(Or(executable, source, mono))))

    # 30. One expression in the removal pass, including CanErase failure.
    erased, reachable, excluded, safe = Bools("deleted reachable excluded can_erase")
    live = And(reachable, Not(excluded))
    remove = lambda skip: If(safe, If(skip, 0, 1), 0)
    check(30, 1192, "body.IsDeleted(id)", "count each newly erased expression exactly once",
          remove(Or(erased, live)), remove(live),
          lambda count: count == bit(And(safe, Not(erased), Or(Not(reachable), excluded))),
          Implies(erased, Not(reachable)))

    # 31. Non-value RawArray without an initFunc. An initializer produces elements.
    arity = Int("args")
    is_fn, needs = Bools("valid_function second_needs_box")
    mark = lambda skip: If(skip, False, And(arity > 1, needs))
    check(31, 274, "secondTy.IsFunc()", "never box the two-argument RawArray initializer itself",
          mark(And(arity == 2, is_fn)), mark(False),
          lambda b: b == And(arity == 2, Not(is_fn), needs), arity >= 1, arity <= 2)

    # 32. Cached plan for an item. A lexical receiver is rebound in the new context.
    owner, cached, lexical, initial, concrete = Ints("owner cached lexical initial rebound")
    schedule = lambda reuse: If(reuse, If(lexical == -1, initial, concrete), -2)
    check(32, 455, "plan[0] == ownerId", "plan replay respects lexical scope and owner identity",
          schedule(owner == cached), schedule(True),
          lambda r: And((r == -2) == (owner != cached),
                        Implies(owner == cached, r == If(lexical >= 0, concrete, initial))),
          owner >= -1, cached >= -1, lexical >= -1, concrete >= 0, initial >= -1)

    # 33. After overload/property exceptions, check symmetry of the common/specific pair.
    left, right, lc, rc, private = Bools("from_common1 from_common2 common1 common2 private_split")
    forward = And(left != right, lc, Not(rc))
    reverse = And(left != right, Not(lc), rc)
    conflict = lambda allowed: And(Not(private), Not(allowed))
    check(33, 345, "multiPlat = multiPlat ||", "common/specific exemptions are order independent",
          conflict(Or(forward, reverse)), conflict(forward),
          lambda b: b == And(Not(private), Or(left == right, lc == rc)))

    # 34. For two mappings and two required parameters, filtering precedes the singleton fallback.
    a1, a2, b1, b2 = Bools("a_has_t a_has_u b_has_t b_has_u")
    remaining = bit(And(a1, a2)) + bit(And(b1, b2))
    check(34, 4145, "typeMappings.add(MultiTypeSubst())", "nonempty result with no extra fallback",
          If(remaining == 0, 1, remaining), remaining,
          lambda n: n == 1 + bit(And(a1, a2, b1, b2)))

    # 35. Fresh declaration with a pattern. Ignore mode-specific bookkeeping.
    has_init, valid_init, valid_ty, matches, total = Bools("initializer valid_init valid_type match irrefutable")
    bind = lambda ok: If(And(has_init, Not(valid_init)), False, And(If(valid_ty, matches, False), ok))
    check(35, 895, "patternMatches && isIrrefutable", "refutable patterns cannot publish bindings",
          bind(total), bind(True),
          lambda b: b == And(Implies(has_init, valid_init), valid_ty, matches, total))

    # 36. A fresh non-core struct with a function field and one possible type argument.
    static, c_abi, arg_ref = Bools("static c_function managed_type_arg")
    managed = lambda consider: If(And(consider, Not(c_abi)), True, arg_ref)
    check(36, 193, "!vd.TestAttr(Attribute.STATIC)", "static closure field is not instance storage",
          managed(Not(static)), managed(True),
          lambda b: Not(b) == And(Or(static, c_abi), Not(arg_ref)))

    # 37. Eight arbitrary declarations represented as bitsets, three uses of one parameter.
    a, b, c = BitVecs("first second third", 8)
    def narrow(old, new):
        removed = old & ~new
        return old & ~removed
    check(37, 389, "existing.remove(removedDecl)", "candidate intersection after all member uses",
          narrow(narrow(a, b), c), narrow(a, c), lambda final: final == (a & b & c))

    # 38. Runtime class tags: 0 Class, 1 ClassThis, 2 Enum, 3 RefEnum.
    tag = Int("tag")
    def copy(use_special):
        return If(And(use_special, tag == 1), 1, If(tag <= 1, 0, If(tag == 3, 3, 2)))
    check(38, 2599, "ClassThisTy", "specialized subclasses survive composite rebuilding",
          copy(True), copy(False), lambda result: result == tag, tag >= 0, tag <= 3)

    # 39. Tuple encoding of an enum whose constant selector occupies operand zero.
    selector, ctors, payload = Ints("selector constructors payload_index")
    offset = lambda start: If(selector < ctors, payload + start, -1)
    check(39, 3748, "CastArguments(body, expr, 1", "enum payload casts cannot target the selector",
          offset(1), offset(0),
          lambda operand: If(selector >= ctors, operand == -1,
                             And(operand > 0, operand - 1 == payload)),
          selector >= 0, ctors > 0, payload >= 0)

    # 40. For an allocation eligible by type: -2 untracked, -1 escaped, >=0 dense slot.
    loaded, escapes, aggregate = Bools("loaded escapes aggregate")
    count = Int("count")
    classify = lambda skip: If(skip, -2, If(escapes, -1, count))
    check(40, 294, "aggregate && escapes", "only loaded nonescaping values consume dense slots",
          classify(Or(Not(loaded), And(aggregate, escapes))), classify(Not(loaded)),
          lambda slot: And((slot >= 0) == And(loaded, Not(escapes)),
                           (slot == -1) == And(loaded, escapes, Not(aggregate))), count >= 0)

    # 41. Two array element types in the unresolved dynamic call fallback.
    c1, r1, c2, r2 = Ints("callee1 receiver1 callee2 receiver2")
    def uniform(require_receiver):
        valid = And(c1 != -1, r1 != -1, c2 != -1, r2 != -1)
        reject = Or(c2 != c1, And(require_receiver, r2 != r1))
        return If(valid, Not(reject), False)
    check(41, 1305, "r != sharedReceiver", "uniform devirtualization agrees on receiver and callee",
          uniform(True), uniform(False),
          lambda take: take == And(c1 >= 0, r1 >= 0, c1 == c2, r1 == r2),
          c1 >= -1, c2 >= -1, r1 >= -1, r2 >= -1)

    # 42. The parts of one source case can belong to different dispatch roots.
    t1, t2, r1, r2 = Bools("target1 target2 reachable1 reachable2")
    excluded = bit(Or(Not(t1), Not(r1))) + bit(Or(Not(t2), Not(r2)))
    check(42, 334, "excluded.size == parts.size", "merged warning requires all alternatives dead",
          excluded == 2, excluded > 0,
          lambda merge: merge == Not(Or(And(t1, r1), And(t2, r2))))

    # 43. Two otherwise admissible users, each either a distinct store or a load.
    u, v, initialized = Bools("store1 store2 initialized")
    def trace(reject_second):
        stored = If(u, 1, 0)
        reject = And(v, stored != 0, reject_second)
        return If(Or(reject, Not(initialized)), 0, If(v, 2, stored))
    check(43, 551, "stored != ARENA_INVALID_ID", "trace through one definitely initialized store only",
          trace(True), trace(False),
          lambda which: And((which == 1) == And(initialized, u, Not(v)),
                            (which == 2) == And(initialized, v, Not(u))))

    # 44. A pruned root with one child, before validation has failed.
    skip, type_node, checkable = Bools("skip type_node checkable")
    state = bit(And(checkable, Not(skip))) + 2 * bit(Or(skip, type_node))
    child_depth = If(state >= 2, 2, 0)
    post_child = If(child_depth > 1, child_depth - 1, child_depth)
    check(44, 131, "state >= 2u8", "prune depth is restored even for a checked type node",
          If(state >= 2, 0, post_child), If(state == 2, 0, post_child),
          lambda depth: depth == 0)

    # 45. Otherwise valid wrapper with matching entry name, begin and end.
    resolved, target, entry = Bool("resolved"), Int("target"), Int("entry")
    same_name, same_span = Bools("same_name same_span")
    identity = And(same_name, same_span)
    actual = And(identity, Or(Not(resolved), target == entry))
    check(45, 44, "re.ref.target == entry", "resolved wrapper call agrees with entry identity",
          actual, identity, lambda ok: Implies(And(ok, resolved), target == entry),
          target >= 0, entry >= 0)

    # 46. Generic owner path with a type and incomplete syntax, after extension lookup.
    other, generic, mapping_ok, promoted, valid, inst = Bools(
        "different_owner generic mapping_ok promoted valid_type instantiation_ok")
    need_mapping = And(other, generic)
    def candidate(reject):
        return If(reject, False, If(Not(promoted), True, And(valid, inst)))
    check(46, 3529, "CheckAndGetMappingForTypeDecl", "failed required mapping vetoes promotion fallback",
          candidate(And(need_mapping, Not(mapping_ok))), candidate(False),
          lambda b: b == And(Implies(need_mapping, mapping_ok), Implies(promoted, And(valid, inst))))

    # 47. A checked string part followed by an interpolation block.
    prefix, subtype, nothing = Bools("prefix_ok subtype nothing")
    def literal(prior):
        return If(Not(subtype), False, If(nothing, False, prior))
    check(47, 235, "!partValid", "later success cannot repair a failed literal prefix",
          literal(prefix), literal(True),
          lambda ok: ok == And(prefix, subtype, Not(nothing)), Implies(nothing, subtype))

    # 48. Balanced post-order even across early returns. Bit 2 is unrelated to depth.
    depth = Int("original_depth")
    decl, body, synthetic = Bools("push_decl enter_body check_type")
    flags = bit(decl) + 2 * bit(body) + 4 * bit(synthetic)
    pop = lambda mask: depth + bit(body) - bit((flags / mask) % 2 == 1)
    check(48, 491, "flags & 2u8", "body depth restored by the matching frame",
          pop(2), pop(1), lambda final: final == depth, depth >= 0,
          Implies(synthetic, And(Not(decl), depth + bit(body) > 0)))

    # 49. Observe the span write before the separate lambda signature conversion.
    lam = Bool("lambda")
    old0, old4, fresh = Ints("word0 word4 converted_span")
    def update(index):
        return If(index == 0, fresh, old0), If(index == 4, fresh, old4)
    check(49, 3133, "ExprKind.LAMBDA", "type argument span uses the format-specific slot",
          update(If(lam, 4, 0)), update(0),
          lambda words: If(lam, And(words[0] == old0, words[1] == fresh),
                           And(words[0] == fresh, words[1] == old4)),
          old0 >= 0, old4 >= 0, fresh > old0, fresh > old4)

    # 50. Candidate C function. Direct replacements only occur for nonlocal imports.
    local, external, abstract, direct, imported = Bools("local external abstract all_direct imported")
    create = And(Not(And(Not(local), Or(Not(external), abstract))),
                 Not(And(local, Not(external), direct)))
    rewrite = And(create, Or(And(local, Not(direct)), And(Not(local), imported)))
    check(50, 402, "replaceDirect: !local", "local direct calls stay attached to their original function",
          And(rewrite, Not(local)), rewrite,
          lambda replace: replace == And(Not(local), imported, external, Not(abstract)),
          Implies(local, Not(abstract)))

    require(done == set(range(1, 51)), "incomplete theorem set")
    return len(done)


def findings(anchors, files):
    """Repaired defects as theorems, plus preconditions of public default arguments."""
    def pin(n, line, token):
        path = anchors[n - 1]["file"]
        require(token in files[path][line - 1], f"finding drift {path}:{line}")

    def witness(label, conditions, **fields):
        model = solve(label, sat, *conditions)
        values = ", ".join(f"{key}={model.eval(term, model_completion=True)}"
                           for key, term in fields.items())
        print(f"[API-NOTE] {label} SAT  {values}")

    def fixed(label, impl, before, contract, *domain):
        solve(label, unsat, *domain, Not(contract(impl)))
        solve(label + " before fix", sat, *domain, Not(contract(before)))
        print(f"[FIXED] {label} UNSAT, code before the fix SAT")

    # F1. Repaired in v0.0.10. String.== traces min(left, right) bytes via a saturating subtraction.
    pin(16, 964, "ExprKind.SUB, [left, right]")
    pin(16, 965, "OverflowStrategy.SATURATING")
    pin(16, 966, "ExprKind.SUB, [left, excess]")
    left, right = BitVecs("left_bytes right_bytes", 32)
    excess = If(UGE(left, right), left - right, BitVecVal(0, 32))
    fixed("F1 hook length stays inside both strings", left - excess, left,
          lambda n: And(ULE(n, left), ULE(n, right), Or(n == left, n == right)))

    # F2. Repaired in v0.0.10. A part loses its type only through its own failure.
    pin(47, 235, "if (!partValid) {")
    pin(47, 241, "if (!literalValid) {")
    prior, subtype, nothing = Bools("prior_parts_ok subtype nothing")
    own = And(subtype, Not(nothing))
    fixed("F2 a part keeps its type unless that part is invalid", own, And(prior, own),
          lambda kept: kept == And(subtype, Not(nothing)))

    # F3. Pipeline or composition, both operands present, no cached desugaring.
    pin(12, 317, "TokenKind.PIPELINE || op == TokenKind.COMPOSITION")
    pin(12, 1410, "ctx!: Option<ASTContext> = None")
    pin(12, 1512, "ctx.getOrThrow()")
    pin(12, 937, "synthesizer.getOrThrow()")
    cached, lhs, rhs, flow, ctx, synth = Bools("cached lhs rhs flow context synthesizer")
    reach = And(Not(cached), lhs, rhs, flow)
    for label, failure in (("F3a", And(reach, Not(ctx), Not(synth))),
                           ("F3b", And(reach, ctx, Not(synth)))):
        witness(label, [failure], cached=cached, lhs=lhs, rhs=rhs, flow=flow, ctx=ctx, synth=synth)

    # F4. A single surviving non-generic static function with a non-generic base.
    pin(13, 932, "importManager!: Option<SemaImportManager> = None")
    pin(13, 1003, "importManager.getOrThrow()")
    static, target, alone, call, flow, pattern, manager = Bools(
        "static expected_type alone call flow pattern manager")
    infer = And(Not(target), Or(alone, Not(call)), Not(flow), Not(pattern))
    witness("F4", [static, infer, Not(manager), alone, Not(call)],
            static=static, expected_type=target, alone=alone, call=call, flow=flow,
            pattern=pattern, manager=manager)


def main():
    start = monotonic()
    anchors, files = load_sources()
    count = replay(anchors, files)
    findings(anchors, files)
    print(f"[PASS] Wave 33 | {len(files)} files | {count} UNSAT proofs | "
          f"{count} SAT mutants caught | 2 repaired findings, open=0 | 3 API-note witnesses | {monotonic()-start:.3f}s")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, RuntimeError) as exc:
        sys.exit(f"[FAIL] {exc}")
