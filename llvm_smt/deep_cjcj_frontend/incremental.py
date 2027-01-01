"""Revision semantics, key inputs and object-manifest codec."""

import re
from z3 import (
    And,
    BitVec,
    BitVecVal,
    BitVecs,
    Bool,
    BoolVal,
    Bools,
    Concat,
    Extract,
    If,
    Implies,
    Int,
    Ints,
    LShR,
    Not,
    Or,
    UGE,
    ULE,
    ULT,
    ZeroExt,
)
from core import check, condition, finding, one, path_for, pick, source, squash, unit, within

rev = unit("incremental_compilation", "RevisionTable")
ast = unit("incremental_compilation", "ASTCacheCalculator")
scope = unit("incremental_compilation", "IncrementalScopeAnalysis")
obj = unit("incremental_compilation", "CGUObjectCache")
plugin = unit("incremental_compilation", "PluginFingerprint")
maximum = 2**64 - 1


def revisions():
    inp = rev(
        "SetInput", "if (old.value != value)", "old.changedAt = revision", "RevisionInput(value, revision)"
    )
    probe = rev(
        "CanReuse",
        "memo.verifiedAt == revision",
        "memo.verifiedAt == 0u64",
        "ChangedAt(dependency) > memo.verifiedAt",
    )
    ev = rev(
        "Evaluate",
        "if (memo.verifiedAt == revision)",
        "var stale = memo.verifiedAt == 0u64",
        "let _ = Evaluate(dependency)",
        "depChangedAt > memo.verifiedAt",
        "memo.verifiedAt == 0u64 || memo.value != value",
        "memo.changedAt = revision",
        "memo.reads = reader.ReadLog()",
    )
    publish = rev(
        "Publish",
        "memo.verifiedAt == 0u64 || memo.value != value",
        "memo.changedAt = revision",
        "memo.verifiedAt = revision",
    )
    prior, last, now, v, d1, d2 = Ints("prior last now verified dep1 dep2")
    old, new = BitVecs("oldHash newHash", 64)
    history = And(1 <= prior, prior <= last, last < now, now <= maximum)

    def changed(m):
        guard = re.search(r"if \((old.value [!=]+ value)\)", inp)[1]
        return If(
            condition(
                guard,
                {"old.value != value": old != new, "old.value == value": old == new},
                ("!=", "==") if m else None,
            ),
            now,
            prior,
        )

    check(
        inp,
        "incr_input_idempotence",
        "fresh revision crosses verification boundary iff input changed",
        "invert input-change guard",
        history,
        lambda m: (changed(m) > last) == (old != new),
    )

    def can(m):
        return Or(v == now, And(v != 0, d1 <= v, (d2 < v if m else d2 <= v)))

    check(
        probe,
        "incr_probe_evaluate",
        "probe agrees with evaluator for fresh, cold and stale memos",
        "invalidate tied dependency",
        And(within(v, 0, now), within(d1, 1, now), within(d2, 1, now)),
        lambda m: can(m) == Not(And(v != now, Or(v == 0, d1 > v, d2 > v))),
    )
    check(
        publish,
        "incr_publish_cut",
        "external recomputation preserves old timestamp exactly on warm equal output",
        "omit cold initialization",
        And(history, Or(v == 0, v == last)),
        lambda m: (
            If(Or(And(v == 0, not m), old != new), now, prior) == If(And(v > 0, old == new), prior, now)
        ),
    )
    check(
        ev,
        "incr_stamp_monotone",
        "either reuse or recompute leaves changedAt between old stamp and new verification",
        "reset on equal recomputation",
        And(history, within(d1, 1, now)),
        lambda m: within(If(d1 > last, If(old != new, now, 0 if m else prior), prior), prior, now),
    )
    get = rev("Get", "if (!reads.contains(key)) { reads.add(key) }")
    x, y, z = Ints("x y z")
    check(
        get,
        "incr_log_cardinality",
        "three reads produce exactly one edge per distinct key",
        "deduplicate only adjacent reads",
        x != y,
        lambda m: 2 + If(And(z != y, Or(m, z != x)), 1, 0) == If(Or(z == x, z == y), 2, 3),
    )
    # Acyclic arbitrary read graph. Inputs 0,1 and up to four memo levels.
    edges = {(j, i): Bool(f"e{j}_{i}") for i in range(2, 6) for j in range(i)}
    seeds = Bools("file0 file1")
    passThrough = Bools("diff2 diff3 diff4 diff5")
    depOp = re.search(r"depChangedAt ([><=]+) memo.verifiedAt", ev)[1]
    compare = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b}
    effect = re.search(r"if \((memo.verifiedAt == 0u64 .*?)\)", ev)[1]

    def trace(seed, outputs, mut=""):
        stamps = [If(s, now, prior) for s in seed]
        runs = list(seed)
        for i in range(2, 6):
            stale = Or(
                *[
                    And(
                        edges[j, i],
                        compare[">=" if mut == "tie" else depOp](stamps[j], last),
                        not (mut == "skip" and j == i - 1),
                    )
                    for j in range(i)
                ]
            )
            runs.append(stale)
            update = condition(
                effect, {"memo.verifiedAt == 0u64": last == 0, "memo.value != value": outputs[i - 2]}
            )
            stamps.append(If(And(stale, Or(update, mut == "propagate")), now, prior))
        return runs, stamps

    def closure():
        reached = list(seeds) + [BoolVal(False)] * 4
        for _ in range(4):
            reached = [
                Or(reached[i], *[And(reached[j], e) for (j, k), e in edges.items() if k == i])
                for i in range(6)
            ]
        return reached

    reach = closure()
    check(
        ev,
        "incr_closure",
        "changing outputs invalidate exactly reachable vertices in any six-node DAG",
        "skip last dependency",
        history,
        lambda m: And(*[a == b for a, b in zip(trace(seeds, [True] * 4, "skip" if m else "")[0], reach)]),
    )
    check(
        ev,
        "incr_cut_subset",
        "equal-output cutoffs never create invalidation outside reachability",
        "treat tied stamps as changes",
        history,
        lambda m: And(
            *[Implies(a, b) for a, b in zip(trace(seeds, passThrough, "tie" if m else "")[0], reach)]
        ),
    )
    check(
        ev,
        "incr_cut_barrier",
        "when all intermediate outputs are stable only direct input consumers run",
        "propagate recomputation instead of change",
        history,
        lambda m: And(
            *[
                trace(seeds, [False] * 4, "propagate" if m else "")[0][i]
                == Or(*[And(edges[j, i], seeds[j]) for j in range(2)])
                for i in range(2, 6)
            ]
        ),
    )
    more = Bools("extra0 extra1")
    baseline = trace(seeds, passThrough)[0]
    check(
        ev,
        "incr_seed_monotonicity",
        "adding dirty inputs with fixed output-change decisions cannot decrease invalidation",
        "overwrite old dirty set",
        history,
        lambda m: And(
            *[
                Implies(a, b)
                for a, b in zip(
                    baseline, trace([Or(And(s, not m), t) for s, t in zip(seeds, more)], passThrough)[0]
                )
            ]
        ),
    )
    ev.require(
        "active.contains(key)",
        "if (item == key) { inCycle = true }",
        "if (inCycle) { path.add(item) }",
        "path.add(key)",
    )
    key = Int("key")
    check(
        ev,
        "incr_cycle_suffix",
        "three active keys yield a closed cycle excluding unrelated prefix",
        "include entire stack",
        And(x != y, y != z, x != z, one(key, [x, y, z])),
        lambda m: If(Or(m, x == key), x, If(y == key, y, z)) == key,
    )
    define = rev("Define", "memo.compute = compute")
    if "memo.verifiedAt =" in define:
        raise ValueError("recheck invalidation on Define")
    # A redefined constant query has an empty read log. Only a cold memo recomputes.
    fresh = And(v != now, v == 0)
    finding(
        "query_redefinition",
        And(last == 1, now == 2, v == last, old == 7, new == 9, If(fresh, new, old) != new),
        previousRevision=last,
        revision=now,
        cached=old,
        replacement=new,
    )
    finding(
        "same_revision_edit",
        And(now == 2, v == now, old == 3, new == 5, If(v == now, old, new) != new),
        verifiedAt=v,
        revision=now,
        cached=old,
        input=new,
    )
    publish.require("memo.reads = reads")
    rev("Dependencies", "return memo.reads")
    finding(
        "read_log_alias",
        And(last == 1, now == 2, d1 == now, x == 1, y == x - 1, y == 0, d1 > last),
        edgesPublished=x,
        afterClear=y,
        changedAt=d1,
        verifiedAt=last,
    )
    if ev.index("Evaluate(dependency)") > ev.index("active.add(key)"):
        raise ValueError("review dependency cycle")

    def validate(node):
        return If(And(last != now, last != 0), If(node == 0, 1, 0), -1)

    finding(
        "published_cycle",
        And(last == 1, now == 2, x == 0, y == validate(x), z == validate(y), z == x, x != y),
        first=x,
        dependency=y,
        revisit=z,
        revision=now,
        verifiedAt=last,
    )
    rev("BeginRevision", "revision++")
    finding("revision_limit", And(now == maximum, now + 1 > maximum), revision=now, successor=now + 1)


def keys():
    walk = ast(
        "Walk",
        "fileQueries.SetInput(inputKey, fingerprint)",
        "fileQueries.CanReuse(queryKey) && memoizedFiles.contains(path)",
        "misses.add((path, queryKey, fingerprint, targetFile))",
        "fileQueries.Publish(miss[1], miss[2]",
        "missIndex++",
    )
    serial = ast(
        "WalkFileWithMemo",
        "fileQueries.Query(queryKey",
        "reads.Get(inputKey)",
        "memoizedFiles[path] = result",
        "return fingerprint",
    )
    old, new = BitVecs("old new", 64)
    hit, exists = Bools("hit exists")
    last, now = Ints("last now")
    check(
        walk,
        "incr_file_invalidation",
        "changed file fingerprint schedules a miss even with old worker result",
        "accept cached path alone",
        And(old != new, last > 0, now > last, now <= maximum),
        lambda m: Not(And(Or(m, If(old != new, now, last) <= last), exists)),
    )

    def namespaces(b):
        return dict(re.findall(r'let (\w+Key) = "(.*?)" \+ path', b))

    sn, pn = namespaces(serial), namespaces(walk)
    path, other = BitVecs("path other", 16)

    def key(s, x):
        return Concat(BitVecVal(int.from_bytes(s.encode(), "big"), 96), x)

    check(
        serial,
        "incr_file_key_namespaces",
        "parallel and serial query namespaces agree and never alias input keys",
        "reuse file input namespace",
        And(path != 0, other != 0),
        lambda m: And(
            key(sn["queryKey"], path) == key(pn["queryKey"], path),
            key(sn["inputKey" if m else "queryKey"], path) != key(pn["inputKey"], other),
        ),
    )
    idx, miss, total = Ints("idx miss total")
    check(
        walk,
        "incr_worker_merge",
        "index into compacted misses advances exactly on absent cached slots",
        "advance on hits too",
        And(0 <= miss, miss <= idx, idx < total),
        lambda m: And(
            miss + If(And(hit, not m), 0, 1) == idx + 1 - (idx - miss + If(hit, 1, 0)),
            miss + If(hit, 0, 1) <= total,
        ),
    )
    decl = ast(
        "HashDeclForRevision",
        "for (member in members)",
        "HashDeclForRevision(result, member)",
        "HashDeclForRevision(result, nested)",
    )
    fields = re.findall(r"ASTHasher\.(\w+Hash)\(decl", decl)
    vals = BitVecs("body1 sig1 use1 body2 sig2 use2", 64)

    def preimage(v, m):
        args = dict(zip(("BodyHash", "SigHash", "SrcUseHash"), v))
        return Concat(*[args[k] for k in fields if not (m and k == "SrcUseHash")])

    check(
        decl,
        "incr_decl_key",
        "body, signature and source-use hashes all affect the pre-combine record",
        "omit source-use field",
        Or(*[a != b for a, b in zip(vals, vals[3:])]),
        lambda m: preimage(vals[:3], m) != preimage(vals[3:], m),
    )
    fp = ast(
        "FileRevisionFingerprint",
        "GlobalAsmFingerprint(file)",
        "if (decl is GlobalAsmDecl) { continue }",
        "HashDeclForRevision(result, decl)",
        "UInt64(file.decls.size)",
    )
    ast("GlobalAsmFingerprint", "decl as GlobalAsmDecl", "count++", "if (count == 0) { return None }")
    flags = Bools("asm0 asm1 asm2")
    count = sum(If(f, 1, 0) for f in flags)
    check(
        fp,
        "incr_assembly_partition",
        "assembly and ordinary paths account for every declaration exactly once",
        "also hash assembly as regular declaration",
        Or(*flags),
        lambda m: count + sum(If(And(f, not m), 0, 1) for f in flags) == len(flags),
    )
    gate = scope(
        "IncrementalScopeAnalysis",
        "serializedArgs.size != previousCache.compileArgs.size",
        "serializedArgs[idx] != previousCache.compileArgs[idx]",
        "PackageInputHash(args.srcPackage) != previousCache.specs",
        "hashes.signatureHash != previousCache.importHashes.signatureHash || hashes.exportBodyHash != previousCache.importHashes.exportBodyHash",
    )
    a, b, c, d, e, f = vals
    argc, previous, i = Ints("argc previous i")
    check(
        gate,
        "incr_argument_vector",
        "changed length or first mismatching argument bars cache reuse",
        "skip final argument",
        And(argc >= 0, previous >= 0, Or(argc != previous, And(within(i, 0, argc - 1), a != b))),
        lambda m: Or(argc != previous, And(i < argc - int(m), a != b)),
    )
    abiGuard = (
        squash(gate).split("let hashes = ImportHashes(args.importer")[1].split("if (")[1].split(") {")[0]
    )

    def abiChanged(m):
        return condition(
            abiGuard,
            {
                "hashes.signatureHash != previousCache.importHashes.signatureHash": c != d,
                "hashes.exportBodyHash != previousCache.importHashes.exportBodyHash": e != f,
            },
            (" || hashes.exportBodyHash != previousCache.importHashes.exportBodyHash", "") if m else None,
        )

    check(
        gate,
        "incr_abi_cut",
        "both imported digest lanes and package key must match before reuse",
        "ignore exported body",
        Or(a != b, c != d, e != f),
        lambda m: Or(a != b, abiChanged(m)),
    )
    # The relevant order on fingerprints is inclusion of differing lanes.
    # Only the equality tests in the consumer observe a fingerprint.
    next_sig, next_body = BitVecs("next_sig next_body", 64)

    def invalidates(sig, body, mutant):
        facts = {
            "hashes.signatureHash != previousCache.importHashes.signatureHash": sig != d,
            "hashes.exportBodyHash != previousCache.importHashes.exportBodyHash": body != f,
        }
        if mutant:
            left, right = abiGuard.split(" || ")
            return facts[left] != facts[right]
        return condition(abiGuard, facts)

    check(
        gate,
        "incr_abi_monotone",
        "adding changed ABI lanes cannot restore eligibility for incremental reuse",
        "combine lane changes with XOR",
        And(Implies(c != d, next_sig != d), Implies(e != f, next_body != f)),
        lambda m: Implies(invalidates(c, e, m), invalidates(next_sig, next_body, m)),
    )
    imp = scope(
        "ImportHashes",
        "TreeMap<String, CjoExportHashes>()",
        "if (refEq(pkg, source)) { continue }",
        "CombineHash(signature, key), hashes.signatureHash",
        "CombineHash(body, key), hashes.exportBodyHash",
    )

    def import_stream(k, m):
        return Concat(c, d) if m else Concat(k, c, k, d)

    check(
        imp,
        "incr_import_pairing",
        "both pre-combine streams bind sorted package identities even for equal digests",
        "drop package identity",
        a != b,
        lambda m: import_stream(a, m) != import_stream(b, m),
    )
    plug = plugin("PluginFingerprint", "for (path in options.pluginPaths)", "entries.add((id, key, value))")
    fieldnames = re.findall(r"hash.field\((\w+)(?:.toArray\(\))?\)", plug)

    def inputs(values, m):
        rec = dict(zip(["path", "data", "id", "key", "value"], values))
        return Concat(*[rec[k] for k in fieldnames if not (m and k == "data")])

    l = BitVecs("path1 data1 id1 key1 value1", 8)
    r = BitVecs("path2 data2 id2 key2 value2", 8)
    check(
        plug,
        "incr_plugin_fields",
        "one fixed-width path, binary and option triple survive framing before hashing",
        "omit plugin bytes",
        Or(*[x != y for x, y in zip(l, r)]),
        lambda m: inputs(l, m) != inputs(r, m),
    )
    order = plug.nums(r"a\[(\d)\] < b")

    def sorted_pair(left, right, m=False):
        less = BoolVal(False)
        for j in reversed(order[1:] if m else order):
            less = If(left[j] == right[j], less, ULT(left[j], right[j]))
        return If(less, Concat(*left, *right), Concat(*right, *left))

    check(
        plug,
        "incr_plugin_canonical",
        "two option triples have insertion-independent canonical order",
        "skip plugin ID in comparator",
        l[2] != r[2],
        lambda m: sorted_pair(l[2:], r[2:], m) == sorted_pair(r[2:], l[2:], m),
    )
    length = plugin("writeLength", "& 255")
    lastByte = length.num(r"\((\d) - i\)")
    check(
        length,
        "incr_plugin_lengths",
        "eight big-endian bytes recover every nonnegative Int64 length",
        "zero high byte",
        ULE(old, 2**63 - 1),
        lambda m: (
            Concat(
                *[
                    Extract(7 + 8 * i, 8 * i, old) if i != 7 or not m else BitVecVal(0, 8)
                    for i in range(lastByte, -1, -1)
                ]
            )
            == old
        ),
    )


def objects():
    enc = obj(
        "Encode",
        "Put(out, UInt64(splitNum), 8)",
        "Put(out, UInt64(entries.size), 4)",
        "let indices = TreeSet<Int64>()",
    )
    put = obj("Put", "width == 4 && n > UInt64(UInt32.Max)", "& 0xffu64")
    dec = obj(
        "Decode",
        "bytes.size < header.size + 12",
        "count > splitCount",
        "idxU64 >= splits",
        "map.contains(idx)",
        "cursor.value != bytes.size",
    )
    stride = put.num(r"i \* (\d)")
    step = dec.num(r"UInt64\((\d) \* i\)")
    x = BitVec("x", 64)

    def roundtrip(width, m):
        acc = BitVecVal(0, 64)
        for i in range(width):
            acc |= (LShR(x, i * stride) & 255) << (i * (step - int(m)))
        return acc

    check(
        put,
        "incr_manifest_integer",
        "little-endian integer codec is lossless for counts and indices",
        "pack read bytes seven bits apart",
        BoolVal(True),
        lambda m: And(roundtrip(8, m) == x, Implies(ULE(x, 2**32 - 1), roundtrip(4, m) == x)),
    )
    n, k, left, slots, i, j = Ints("count cursor remaining splits index other")
    width = sum(enc.nums(r"Put\(out, (?:UInt64\(idx\)|hash.\w+), (\d+)\)"))
    budget = dec.num(r"cursor.value\) / (\d+)")
    check(
        dec,
        "incr_manifest_remaining",
        "accepted count covers all remaining fixed-width reads",
        "budget one byte less per record",
        And(within(n, 0, 2**32 - 1), left >= 0, n <= slots),
        lambda m: Implies(n <= left / (budget - int(m)), width * n <= left),
    )
    check(
        dec,
        "incr_manifest_exact",
        "accepted stream has no trailing or missing record bytes",
        "allow trailing bytes",
        And(k >= 0, n > 0, left >= width * n),
        lambda m: Implies(Or(m, k + width * n == k + left), left == 24 * n),
    )
    check(
        dec,
        "incr_manifest_indices",
        "two accepted records denote distinct valid slots",
        "allow duplicate index",
        And(slots >= 2, i >= 0, j >= 0, i < slots, j < slots),
        lambda m: Implies(Or(m, i != j), And(i != j, within(i, 0, slots - 1), within(j, 0, slots - 1))),
    )
    commit = obj(
        "CommitPendingCGUEntries",
        "existing.splitNum == splitNum",
        "merged[entry.cguIdx] = newHash",
        "merged.remove(entry.cguIdx)",
    )
    present, insert = Bools("present insert")

    def merge(has, slot, put, remove=False):
        return If(slot == i, If(put, True, And(remove, has)), has)

    check(
        commit,
        "incr_manifest_delete",
        "deletion dominates an inherited matching cache slot",
        "leave existing mapping",
        And(i >= 0, i < slots, j >= 0, j < slots),
        lambda m: merge(merge(present, j, insert), i, False, m) == False,
    )
    if "entry.splitNum != splitNum" in commit:
        raise ValueError("recheck heterogeneous splits")
    finding(
        "mixed_splits",
        And(slots == 2, n == 3, i == 1, i < slots, i < n, slots != n),
        manifestSplits=slots,
        pendingSplits=n,
        index=i,
    )
    commit.require("try { let _ = removeIfExists(manifestPath) } catch (_: Exception) {}", "return allOk")
    failure = Bool("removeThrows")
    initialOK, writeOK = Bools("initialOK writeOK")
    # One package and one previously present slot. None removes the final entry.
    empty = Not(insert)
    surviving = And(present, empty, failure)
    result = If(empty, initialOK, And(initialOK, writeOK))
    finding(
        "manifest_removal",
        And(initialOK, surviving, result),
        removeThrew=failure,
        oldSlotStillPresent=surviving,
        returned=result,
    )
    h1, h2, h3 = BitVecs("entry old next", 64)
    finding(
        "pending_reversion",
        And(h1 == 1, h2 == 2, h3 == h1, h1 != h2, h2 != h3),
        firstOld=h1,
        firstNew=h2,
        finalHash=h3,
        scheduledDelete=h1,
    )


def prove():
    revisions()
    keys()
    objects()
    cache_codec()


def cache_codec():
    fmt = obj("FormatUInt64Hex", "HEX_DIGITS[Int64((value >> shift) & 0xfu64)]")
    parse = obj(
        "ParseUInt64Hex", "b >= b'0' && b <= b'9'", "b >= b'a' && b <= b'f'", "b >= b'A' && b <= b'F'"
    )
    raw = source(path_for("incremental_compilation", "CGUObjectCache"))
    alphabet = [ord(v) for v in re.findall(r"b'(.)'", raw.split("let HEX_DIGITS:")[1].split("]")[0])]
    x, y = BitVecs("hi lo", 64)
    digit = BitVec("digit", 4)

    def decode(c, m=False):
        return If(
            And(UGE(c, 48), ULE(c, 57)),
            c - 48,
            If(
                And(UGE(c, 97), ULE(c, 102)),
                c - 97 + 10 - int(m),
                If(And(UGE(c, 65), ULE(c, 70)), c - 65 + 10, 255),
            ),
        )

    check(
        parse,
        "incr_hex_alphabet",
        "every printer alphabet digit decodes to its four-bit value",
        "offset lowercase hex by nine",
        BoolVal(True),
        lambda m: (
            decode(pick(digit, {i: BitVecVal(c, 8) for i, c in enumerate(alphabet)}), m) == ZeroExt(4, digit)
        ),
    )
    # Compose the digit inverse above with the two shifts in the UInt64 codec.
    high = fmt.num(r"\((\d+) - i\)")
    width = fmt.num(r"\* (\d+)")
    shift = parse.num(r"acc << (\d+)")

    def decode_lane(v, m):
        result = BitVecVal(0, 64)
        for i in range(high + 1):
            result = (result << (shift + int(m))) | (LShR(v, (high - i) * width) & 15)
        return result

    check(
        fmt,
        "incr_hex_lane",
        "sixteen decoded digits reconstruct the full unsigned lane",
        "shift decoder by five",
        BoolVal(True),
        lambda m: decode_lane(x, m) == x,
    )
    pair = obj("FromHex", "Some(CGUContentHash(hi, lo))")
    obj("ToHex", "FormatUInt64Hex(hi) + FormatUInt64Hex(lo)")
    slices = [(int(a), int(b)) for a, b in re.findall(r"hex\[(\d+)\.\.(\d+)\]", pair)]

    def decoded(m):
        digits = Concat(x, y)
        return Concat(
            *[Extract(127 - 4 * a, 128 - 4 * b, digits) for a, b in (slices[::-1] if m else slices)]
        )

    check(
        pair,
        "incr_content_address",
        "high and low slices reconstruct the entire 128-bit cache address",
        "swap hash lanes",
        BoolVal(True),
        lambda m: decoded(m) == Concat(x, y),
    )
    push = obj("PushByte", "tailLen++", "totalBytes++", "CompressWord(tail)", "tailLen = 0")
    limit = push.num(r"tailLen == (\d)")
    update = obj("UpdateUInt64", "if (tailLen == 0)", "CompressWord(value)")
    amount = update.num(r"totalBytes \+= (\d+)")
    count, n = Ints("words tailLen")
    check(
        push,
        "incr_tail_rank",
        "stream tail represents total bytes modulo word width before and after flush",
        "flush one byte early",
        And(count >= 0, within(n, 0, limit - 1)),
        lambda m: (
            (count + If(n + 1 == limit - int(m), 1, 0)) * 8 + If(n + 1 == limit - int(m), 0, n + 1)
            == count * 8 + n + 1
        ),
    )
    octets = update.num(r"for \(shift in 0\.\.(\d+)")
    step = update.num(r"shift \* (\d+)")
    check(
        update,
        "incr_word_packing",
        "aligned and bytewise updates feed identical octets to the compressor",
        "shift source by seven bits",
        BoolVal(True),
        lambda m: And(
            amount == octets,
            Concat(*[Extract(7, 0, LShR(x, i * (step - int(m)))) for i in reversed(range(octets))]) == x,
        ),
    )
    enabled = obj("ShouldUseCGUObjectCache")
    options = {
        "options." + n: Bool("flag" + str(i))
        for i, n in enumerate(
            [
                "enIncrementalCompilation",
                "IsLTOEnabled()",
                "target.IsWasm()",
                "saveTemps",
                "NeedDumpIRToScreen()",
            ]
        )
    }
    flags = list(options.values())
    check(
        enabled,
        "incr_cache_eligibility",
        "enabled cache implies incremental mode and no incompatible output request",
        "allow saved intermediates",
        BoolVal(True),
        lambda m: (
            condition(
                enabled.split("return ")[1].rsplit("}", 1)[0],
                options,
                (" && !options.saveTemps", "") if m else None,
            )
            == And(flags[0], Not(Or(*flags[1:])))
        ),
    )
