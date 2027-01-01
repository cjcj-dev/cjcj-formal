from engine import (
    A,
    I,
    K,
    N,
    O,
    ROOT,
    V,
    absent,
    any_missing,
    bind,
    bits,
    body,
    capture,
    cmp,
    dispatch,
    expr,
    file,
    flags,
    fold_guard,
    group,
    local,
    member,
    predicates,
    proof,
    re,
    z,
)

REV = "i/RevisionTable"
AST = "i/ASTCacheCalculator"
SCOPE = "i/IncrementalScopeAnalysis"


def revisions():
    check, law = group(REV), local(REV)
    x, y, r, t, u, v, w, k = bits(8)
    a, b, c, d = flags(4)

    def start(s):
        step = 1 if "revision++" in s else -1
        return A(r != K(-1, 64), z.ULE(r + step, r))

    check(
        "BeginRevision",
        "epoch_increase",
        "strict increase before UInt64 exhaustion",
        ("revision++", "revision--"),
        start,
    )

    def readlog(s):
        s.need("reads.add(key)", "engine.Evaluate(key)")
        seen = [z.BoolVal(False), x == y, O(x == w, y == w)]
        count = sum(I(expr(s.g(), {"reads.contains(key)": p}), 1, 0) for p in seen)
        return count != I(A(x == y, y == w), 1, I(O(x == y, x == w, y == w), 2, 3))

    check(
        "Get",
        "deduplicated_log",
        "three symbolic reads contribute exactly distinct keys",
        ("!reads", "reads"),
        readlog,
    )

    def stamps(s):
        s.need("old.value = value", "old.changedAt = revision", "RevisionInput(value, revision)")
        stamp = I(expr(s.g(2), {"old.value": x, "value": y}), r, t)
        return A(z.UGT(r, t), z.UGT(stamp, t) != (x != y))

    check("SetInput", "input_change_stamp", "existing input advances iff value changes", ("!=", "=="), stamps)
    law(
        "Define",
        "disjoint_query_namespace",
        0,
        {"inputs.contains(key)": x == y},
        N(x != y),
        steps=("throw IllegalStateException", "queries.get(key)"),
    )

    def reuse(s):
        s.need(
            "?? return false",
            "return true",
            "return false",
            "Evaluate(dependency)",
            "return false",
            "memo.verifiedAt = revision",
        )
        env = {"memo.verifiedAt": t, "revision": r}
        dirty = O(*[expr(s.g(2), {**env, "ChangedAt(dependency)": j}, True) for j in (u, v, w)])
        allowed = A(a, O(expr(s.g(), env), A(N(expr(s.g(1), env)), N(dirty))))
        return A(
            r != 0,
            z.ULE(t, r),
            *[z.ULE(j, r) for j in (u, v, w)],
            allowed != A(a, t != 0, *[z.ULE(j, t) for j in (u, v, w)]),
        )

    check(
        "CanReuse",
        "three_dependency_cutoff",
        "current or previously verified and no newer dependencies",
        ("> memo", ">= memo"),
        reuse,
    )

    def publish(s):
        s.need("memo.changedAt = revision", "memo.reads = reads", "memo.verifiedAt = revision")
        stamp = I(expr(s.g(), bind("memo.verifiedAt;memo.value;value", t, x, y)), r, u)
        return A(z.ULT(u, r), z.UGT(stamp, u) != N(A(t != 0, x == y)))

    check(
        "Publish",
        "publish_early_cutoff",
        "first observation always publishes even zero",
        ("||", "&&"),
        publish,
    )

    def chain(s):
        # Two prior memos and one source input. The intermediate function
        # projects the low byte and the parent consumes its entire output.
        s.need(
            "Evaluate(dependency)",
            "ChangedAt(dependency)",
            "stale = true",
            "memo.compute(reader)",
            "memo.changedAt = revision",
        )
        env = {"memo.verifiedAt": t, "revision": r}

        def update(stamp, old, new):
            stale = expr(capture(r"var stale = (.*?) if", s), env)
            later = expr(s.g(6), {**env, "depChangedAt": stamp}, True)
            run = A(N(expr(s.g(4), env)), O(stale, later))
            change = expr(s.g(-1), {**env, "memo.value": old, "value": new})
            return run, I(A(run, change), r, t)

        trigger = expr(body(REV, "SetInput").g(2), {"old.value": x, "value": y})
        mid, ts = update(I(trigger, r, t), x & 255, y & 255)
        root, _ = update(ts, x & 255, y & 255)
        return A(t != 0, z.UGT(r, t), O(mid != (x != y), root != (z.Extract(7, 0, x) != z.Extract(7, 0, y))))

    check(
        "Evaluate",
        "transitive_revision",
        "propagation across two memos with projection cutoff",
        ("depChangedAt >", "depChangedAt >="),
        chain,
    )

    def cycle(s):
        s.need("active.contains(key)", "throw QueryCycleException", "active.add(key)", "memo.compute(reader)")
        p = expr(s.g(1), {"active.contains(key)": O(x == k, y == k, w == k)})
        return A(z.Distinct(x, y, w), p != N(A(k != x, k != y, k != w)))

    check(
        "Evaluate",
        "active_stack_cycle",
        "reentry at any active frame throws before compute",
        ("if (active", "if (!active"),
        cycle,
    )

    def stack(s):
        s.need("active.add(key)", "catch", "throw e", "memo.computeCount++")
        pops = [int(n) for n in re.findall(r"active.remove\(at: active.size - (\d+)\)", s)]
        return I(a, x + 1 - pops[0], x + 1 - pops[1]) != x

    check(
        "Evaluate",
        "unwind_stack_top",
        "normal and exceptional exits select pushed index",
        ("size - 1", "size - 2"),
        stack,
    )

    def query(s):
        # Return old value when queried in an already verified revision.
        run = expr(s.g(4), {"memo.verifiedAt": t, "revision": r})
        return A(r != 0, t == r, I(run, x, y) != x)

    check(
        "Evaluate",
        "same_revision_hit",
        "no recomputation within an immutable revision",
        ("verifiedAt == revision", "verifiedAt != revision"),
        query,
    )


def caches():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t, u, v = bits(8)
    tag = "i/CGUObjectCache"
    check, law = group(tag), local(tag)
    law(
        "ShouldUseCGUObjectCache",
        "cache_backend_eligibility",
        "r",
        bind(
            "options.enIncrementalCompilation;options.IsLTOEnabled();options.target.IsWasm();options.saveTemps;options.NeedDumpIRToScreen()",
            a,
            b,
            c,
            d,
            e,
        ),
        absent(N(a), b, c, d, e),
    )
    for fn, op in [("==", "equal"), ("!=", "different")]:
        law(
            fn,
            "digest_" + op,
            "r",
            bind("hi;rhs.hi;lo;rhs.lo", x, y, w, q),
            cmp(fn, z.Concat(x, w), z.Concat(y, q)),
        )
    law("ParseUInt64Hex", "hex_width_reject", 0, {"hex.size": x}, O(x < 16, x > 16))

    def hexpair(s):
        splits = [(int(l), int(h)) for l, h in re.findall(r"hex\[(\d+)\.\.(\d+)\]", s)]
        ranges = [A(x >= l, x < h) for l, h in splits]
        return A(x >= 0, x < 32, N(z.Xor(*ranges)))

    check(
        "FromHex",
        "hex_halves",
        "each nibble belongs to exactly one 64-bit lane",
        ("16..32", "17..32"),
        hexpair,
    )
    for which, prefix in [(tag, "cgu"), ("i/CodeGenSplitCache", "split")]:
        sub = local(which)
        sub(
            "Put",
            prefix + "_field_narrowing",
            0,
            bind("width;n;UInt64(UInt32.Max)", x, y, 2**32 - 1),
            A(x == 4, z.Extract(63, 32, y) != 0),
            u=True,
        )
        sub(
            "Decode",
            prefix + "_cursor_truncation",
            1,
            bind("width;bytes.size;cursor.value", x, y, w),
            x > y - w,
        )
        header = re.search(r"header: .*? = \[(.*?)\]", (ROOT / file(which)).read_text())[1]
        magic = [expr(k, {}) for k in header.split(",")]
        expect = int.from_bytes(b"CGUO\1\0\0\0" if prefix == "cgu" else b"CGCA\1\10\0\0", "big")
        sub(
            "Decode",
            prefix + "_version_header",
            0,
            bind(
                "bytes.size;header.size;bytes[0..header.size];header",
                x,
                len(magic),
                y,
                int.from_bytes(bytes(magic), "big"),
            ),
            N(A(x >= (20 if prefix == "cgu" else 8), y == expect)),
        )
    law("Decode", "object_split_range", 2, bind("splits;UInt64(Int64.Max)", x, 2**63 - 1), x <= 0, u=True)
    law(
        "Decode",
        "object_record_domain",
        (4, 5, 6),
        bind("idxU64;splits;map.contains(idx);cursor.value;bytes.size", x, y, a, w, q),
        A(z.ULT(x, y), N(a), w == q),
        u=True,
    )
    law("Encode", "entry_in_range", "CJC_ASSERT:1", bind("idx;splitNum", x, y), N(O(x < 0, x >= y)))
    split = local("i/CodeGenSplitCache")
    split(
        "Decode",
        "split_count_domain",
        2,
        bind("splits;UInt64(bytes.size)", x, y),
        N(A(x != 0, z.ULE(x, y))),
        u=True,
    )
    split(
        "Decode",
        "section_record_domain",
        (4, 5),
        bind("length;bytes.size;cursor.value;index;splits;table.contains(name)", x, y, w, q, r, a),
        A(z.ULE(x, y - w), z.ULT(q, r), N(a)),
        u=True,
    )
    law(
        "CommitPendingCGUEntries",
        "preserve_matching_partition",
        5,
        bind(
            "let Some(existing) <- CGUObjectManifest.Read(manifestPath);existing.splitNum;splitNum", a, x, y
        ),
        absent(N(a), x != y),
    )
    law(
        "CommitPendingCGUEntries",
        "pending_index_skip",
        6,
        bind("entry.cguIdx;splitNum", x, y),
        N(A(x >= 0, x < y)),
    )
    law(
        "CommitPendingCGUEntries",
        "evict_changed_object",
        8,
        bind("let Some(oldHash) <- entry.oldHash;oldHash;newHash", a, x, y),
        N(O(N(a), x == y)),
    )
    law(
        "AtomicCopyFileToCache",
        "copy_only_readable_nonempty",
        (0, 1),
        bind("FileUtil.FileExist(sourcePath);ok;bytes.isEmpty()", a, b, c),
        absent(N(a), N(b), c),
    )
    law(
        "CopyCachedObjectToOutput",
        "hit_preflight",
        (0, 1, 2),
        bind("FileUtil.FileExist(cachedPath);FileInfo(cachedPath).size;ok;bytes.isEmpty()", a, x, b, c),
        A(a, x > 0, b, N(c)),
    )
    law(
        "AtomicWriteBytes",
        "mkdir_failure",
        0,
        bind('dir.isEmpty();FileUtil.FileExist(dir);FileUtil.CreateDirs(dir + "/")', a, b, x),
        absent(a, b, x == 0),
    )
    law(
        "RemoveSupersededCachedObject",
        "retain_identical_object",
        0,
        bind("oldHash;newHash", z.Concat(x, y), z.Concat(w, q)),
        A(x == w, y == q),
    )
    tag = "i/CompilationCacheSerialization"

    def load(s):
        s.need(
            "return None",
            "GetHashedPackage",
            "packageInfo.version()",
            "fileMap.clear()",
            "return Some(cached)",
        )
        present = "version() ?? return None" in s
        return A(
            N(expr(s.g(), {"VerifyData()": a})),
            b if present else True,
            N(expr(s.g(1), {"version.str()": x, "CANGJIE_VERSION": y})),
        ) != absent(N(a), N(b), x != y)

    proof(
        tag,
        "TryDeserializeData",
        "ast_version_gate",
        "verification, version presence and identity before hydration",
        ("!=", "=="),
        load,
    )

    def lane(s):
        src = {"importSignatureHash": x, "importBodyHash": y}
        keys = re.findall(r"packageInfo\.(import\w+Hash)\(\)", s)
        return z.Concat(*[src[k] for k in keys]) != z.Concat(x, y)

    proof(
        tag,
        "TryDeserializeData",
        "import_digest_lanes",
        "signature and exported body roundtrip into separate fields",
        ("importBodyHash", "importSignatureHash"),
        lane,
    )


def differences():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t, u, v = bits(8)
    tag = "i/ASTDiff"
    check, law = group(tag), local(tag)
    for line, fields, label in [
        (28, "sig srcUse body", "common"),
        (60, "instVar virtFun sig srcUse body order !changed !added !del", "type"),
        (107, "!added !deletedTypeAlias !deletes !types !commons !orderChanges !aliases", "package"),
    ]:
        vs = flags(len(fields.split()))
        env = {
            (k[1:] + ".isEmpty()" if k.startswith("!") else k): (N(p) if k.startswith("!") else p)
            for k, p in zip(fields.split(), vs)
        }
        law("HasChange@" + str(line), label + "_change_mask", "r", env, N(A(*[N(p) for p in vs])))
    for fn, lhs, rhs in [
        ("CommonCompare", "left", "right"),
        ("CompareMemberDecl", "cached", "cur"),
        ("CompareTypeDecl", "cached", "cur"),
    ]:

        def compare(s):
            pairs = re.findall(r"(\w+\.\w+) (!=|==) (\w+\.\w+)", s)
            fields = (["instVarHash", "virtHash"] if fn == "CompareTypeDecl" else []) + [
                "sigHash",
                "srcUse",
                "bodyHash",
            ]
            vals = bits(len(fields) * 2)
            env = {
                p + "." + k: v
                for (p, k), v in zip(((side, key) for side in [lhs, rhs] for key in fields), vals)
            }
            n = len(fields)
            return O(
                *[cmp(op, env[l], env[r]) != (vals[i] != vals[i + n]) for i, (l, op, r) in enumerate(pairs)]
            )

        check(
            fn,
            fn.lower() + "_change_vector",
            "individual cache field differences preserve lane identity",
            ("!=", "=="),
            compare,
        )
    law(
        "IsGV",
        "global_pattern_order",
        "r",
        bind("IsGlobalOrStaticVar(decl);decl.astKind;ASTKind.VAR_WITH_PATTERN_DECL", a, x, 1),
        N(A(N(a), x != 1)),
    )

    def maximum(s):
        m = I(expr(s.g(1), dict(currentGvid=x, last=y)), x, y)
        return O(m < x, m < y, A(m != x, m != y))

    check("BuildMaxids", "prefix_max", "prefix bound dominates and is attained", (" > ", " < "), maximum)
    law(
        "FindRecompileDeclsFromOrder",
        "order_inversion",
        1,
        bind("currentGvid;maxids[rid]", x, I(x > y, x, y)),
        x < y,
    )
    law(
        "FindRecompileDeclsFromFileMove",
        "moved_decl_candidate",
        (0, 1),
        bind("exclude.contains(cur[idx].rawMangleName);oldNames.contains(cur[idx].rawMangleName)", a, b),
        absent(a, b),
        ("if (exclude", "if (!exclude"),
    )
    law(
        "CompareTopLevelDecl",
        "alias_signature_only",
        1,
        bind("cachedDecl.sigHash;curDecl.sigHash", x, y),
        N(x == y),
    )

    # Stable merge advances the lower side, or both on equality.
    def merge(s):
        env = {"sortedCache[cachedIdx].rawMangle": x, "sortedCur[curIdx].rawMangle": y}
        l, r = [expr(s.g(i), env) for i in (4, 5)]
        return O(N(l) != (x >= y), A(N(l), N(r)) != (x == y))

    check(
        "CompareMembers",
        "merge_partition",
        "ordered deletion, addition and equality paths",
        ("rawMangle < sortedCur", "rawMangle <= sortedCur"),
        merge,
    )
    tag = "i/PollutionAnalyzer"
    rule = predicates(tag)
    dispatch(
        tag,
        "IncreKindIndex",
        "result_kind_encoding",
        r"case IncreKind\.(\w+) => (\d+)",
        "NO_CHANGE INCR ROLLBACK EMPTY_PKG INVALID",
        "0 1 2 3 4",
    )
    rule(
        "FallBack",
        "unresolved_changes_force_rollback",
        "r",
        ";".join(
            k + ".isEmpty()"
            for k in "typeAliases sealedHierarchyChanges unfoundExtends unfoundNames removedNotSupported".split()
        ),
        any_missing,
    )
    rule(
        "Get",
        "no_change_after_pollution",
        -1,
        "result.declsToRecompile.isEmpty();result.deleted.isEmpty()",
        lambda a, b: absent(N(a), N(b)),
    )
    rule(
        "PollutionForSealedHierarchyChange",
        "sealed_parent_eligibility",
        3,
        "parentDecl.TestAttr(Attribute.IMPORTED);parentDecl.TestAttr(Attribute.SEALED);parentDecl.GetGeneric().isNone()",
        lambda a, b, c: absent(a, N(b), N(c)),
    )
    rule(
        "PollutionForChangedTypeDecl",
        "member_instantiation_invalidation",
        -1,
        "change.added.isEmpty();change.del.isEmpty();change.changed.isEmpty()",
        any_missing,
    )
    rule(
        "PollutionForChangedTypeDecl",
        "private_import_cutoff",
        1,
        "decl.TestAttr(Attribute.IMPORTED);decl.TestAttr(Attribute.PRIVATE)",
        lambda a, b: absent(N(a), N(b)),
    )
    rule(
        "AdditionPollutionForAddedExtendDecl",
        "empty_extension_cutoff",
        0,
        "decl.inheritedTypes.isEmpty();decl.GetMemberDeclPtrs().isEmpty()",
        lambda a, b: absent(N(a), N(b)),
    )
    rule(
        "PollutionForAddedNonTypeDecl",
        "import_body_or_generic",
        -1,
        "srcImported;genericImported",
        lambda a, b: N(absent(a, b)),
    )
    rule(
        "AddToPollutedDecls",
        "imported_body_expansion",
        1,
        "IsImported(funcDecl);funcDecl.funcBody.isSome()",
        lambda a, b: absent(N(a), N(b)),
    )

    def propagation(s):
        changes = {"sig": a, "srcUse": b, "body": c}
        actual = {
            k: expr(p, {"change." + f: v for f, v in changes.items()})
            for p, k in re.findall(r"if \((change\.\w+)\) \{ PollutionFor(\w+)ChangedDecl", s)
        }
        return O(*[actual[k] != v for k, v in zip(["Sig", "SrcUse", "Body"], changes.values())])

    proof(
        tag,
        "PollutionForChangedNonTypeDecl",
        "independent_propagation",
        "combined changes fan out without priority suppression",
        ("change.sig", "change.body"),
        propagation,
    )

    def visit(s):
        s.need(
            "if (record.chirOpt)", "return", "for (user in affected)", "PolluteCHIROptAffectDecl(extendDecl)"
        )
        mark = expr(capture("record.chirOpt = (\\w+)", s), {})
        # Two extend users with reciprocal edges. Count actual expansions.
        seen = [a, b]
        reach = z.BoolVal(True)
        expanded = []
        for idx in (0, 1, 0):
            reach = A(reach, N(expr(s.g(4), {"record.chirOpt": seen[idx]})))
            expanded.append(reach)
            seen[idx] = I(reach, mark, seen[idx])
        return O(expanded[2], expanded[1] != absent(a, b))

    proof(
        tag,
        "PolluteCHIROptAffectDecl",
        "chir_cycle_cut",
        "two reciprocal extend edges expand each vertex at most once",
        ("chirOpt = true", "chirOpt = false"),
        visit,
    )


def verify():
    revisions()
    caches()
    differences()
    preflight()


def preflight():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t, u, v = bits(8)
    check, law = group(SCOPE), local(SCOPE)

    def path(s):
        # One potentially different argv element, two independent import lanes.
        s.need(
            "return TerminateAnalysisAndRollback",
            "compilationArgsChange = true",
            "result.kind = IncreKind.NO_CHANGE",
            "return result",
            "return TerminateAnalysisAndRollback",
            "PollutionAnalyzer.Get",
        )
        env = bind(
            "loadingResult.isNone();FileUtil.FileExist(cjoPath);serializedArgs.size;previousCache.compileArgs.size;serializedArgs[idx];previousCache.compileArgs[idx];PackageInputHash(args.srcPackage);previousCache.specs;hashes.signatureHash;previousCache.importHashes.signatureHash;hashes.exportBodyHash;previousCache.importHashes.exportBodyHash;imported[4];diffResult.changedDecls.HasChange();diffResult.changedDecls.aliases.isEmpty();ImportPackageWalker.CollectHashedDependencies(args, imported);IsCCOutFuncNeedToRecompileOrDelete(previousCache, pollutionRes)",
            N(a),
            b,
            x,
            y,
            w,
            q,
            r,
            t,
            u,
            v,
            V("body", 64),
            V("cached", 64),
            c,
            d,
            N(e),
            f,
            g,
        )
        test = lambda i: expr(s.g(i), env)
        env["compilationArgsChange"] = expr(capture("var compilationArgsChange = (.*?) if", s), env)
        env["compilationArgsChange"] = O(env["compilationArgsChange"], A(test(1), x != 0, test(2)))
        fail = O(*[test(i) for i in (0, 3, 4, 5, 6)])
        actual = I(fail, 2, I(test(7), 0, I(O(test(8), test(9), test(10)), 2, 1)))
        ok = A(a, b, x == y, O(x == 0, w == q), r == t, u == v, V("body", 64) == V("cached", 64), c)
        return actual != I(A(ok, N(d)), 0, I(A(ok, d, N(e), f, N(g)), 1, 2))

    check(
        "IncrementalScopeAnalysis",
        "rollback_dominance",
        "cache miss, argument, package and import drift precede no-change and pollution",
        ("signatureHash ||", "signatureHash &&"),
        path,
    )
    law(
        "IsCCOutFuncNeedToRecompileOrDelete",
        "closure_rollback_delete",
        1,
        {"preCache.ccOutFuncs.contains(rawMangle)": member(x, [y, w])},
        N(A(x != y, x != w)),
        ("if (preCache.ccOutFuncs.contains(rawMangle)", "if (!preCache.ccOutFuncs.contains(rawMangle)"),
    )
    rule = predicates(SCOPE)
    rule(
        "CollectHashedDependencies",
        "skip_self_and_legacy",
        0,
        "refEq(item.srcPackage, args.srcPackage);item.srcPackage.cjoExportHashes.isNone()",
        lambda a, b: N(absent(a, b)),
    )
    rule(
        "ImportPackageWalker.Get",
        "legacy_declaration_filter",
        0,
        "refEq(packageDecl.srcPackage, sourcePackage);packageDecl.srcPackage.cjoExportHashes.isSome()",
        lambda a, b: N(absent(a, b)),
    )

    def digest(s):
        # CombineHash treated as an arbitrary deterministic function. Sorted
        # folds of two distinct package names must agree for either input order.
        s.need("sorted[pkg.fullPackageName] = hashes", "for ((name, hashes) in sorted)")
        H = z.Function("combine", *[z.BitVecSort(64)] * 3)
        rows = re.findall(
            r"(signature|body) = ASTHasher.CombineHash\(ASTHasher.CombineHash\((\w+), key\), hashes\.(\w+)\)",
            s,
        )

        def compute(reverse):
            state = {"signature": K(0, 64), "body": K(0, 64)}
            ordered = "TreeMap<" in s
            first = (x < y) if ordered else z.BoolVal(not reverse)
            for left in (first, N(first)):
                val = {"signatureHash": I(left, w, q), "exportBodyHash": I(left, r, t)}
                for dest, src, field in rows:
                    state[dest] = H(H(state[src], I(left, x, y)), val[field])
            return z.Concat(state["signature"], state["body"])

        return A(x != y, compute(False) != compute(True))

    check(
        "ImportHashes",
        "canonical_package_fold",
        "two distinct dependency names, both digest lanes, any deterministic combine",
        ("TreeMap<", "LinkedHashMap<"),
        digest,
    )

    def options(s):
        s.need(
            "sort(entries",
            "hash.field(id.toArray())",
            "hash.field(key.toArray())",
            "hash.field(value.toArray())",
        )
        out = K(0, 8)
        for left, op, right, res in reversed(
            re.findall(r"if \(a\[(\d)\] ([<>]) b\[(\d)\]\) \{ return Ordering\.(\w+)", s)
        ):
            out = I(
                cmp(op, [x, w, r][int(left)], [y, q, t][int(right)], True),
                K(-1 if res == "LT" else 1, 8),
                out,
            )
        p, zq = z.Concat(x, w, r), z.Concat(y, q, t)
        return out != I(p == zq, K(0, 8), I(z.ULT(p, zq), K(-1, 8), K(1, 8)))

    proof(
        "i/PluginFingerprint",
        "PluginFingerprint",
        "canonical_plugin_options",
        "sort id, key, value by rank before fingerprinting",
        ("a[1] <", "a[1] >"),
        options,
    )
    rule(
        "UpdateMangleNameAndCollectDep",
        "function_has_concrete_body",
        2,
        "funcDecl.funcBody.isSome();funcDecl.funcBody.getOrThrow().body.isSome()",
        lambda a, b: absent(N(a), N(b)),
    )

    def merge(s):
        env = {"affected.isEmpty()": N(a), "lastCachedMap.contains(src)": b}
        preserved = I(expr(s.g(), env), b, A(b, N(expr(s.g(1), env))))
        return A(b, N(preserved))

    check(
        "MergeCHIROptEffectMap",
        "effect_union",
        "prior edges persist for empty and nonempty additions",
        ("!lastCachedMap", "lastCachedMap"),
        merge,
    )
    rule = predicates(AST)
    law = local(AST)
    law(
        "Walk",
        "parallel_walk_gate",
        1,
        bind("pkg.files.size;effectiveJobs;HasUniqueFileNames(pkg.files)", x, y, a),
        absent(x <= 1, y <= 1, N(a)),
    )
    rule(
        "Walk",
        "resident_verified_hit",
        3,
        "fileQueries.CanReuse(queryKey);memoizedFiles.contains(path)",
        lambda a, b: absent(N(a), N(b)),
    )

    def unique(s):
        tests = [z.BoolVal(True), x != y, A(w != x, w != y)]
        return A(*[N(expr(s.g(), {"seen.add(file.fileName)": test})) for test in tests]) != z.Distinct(
            x, y, w
        )

    proof(
        AST,
        "HasUniqueFileNames",
        "file_key_uniqueness",
        "three-name duplicate detection",
        ("!seen", "seen"),
        unique,
    )

    def direct(s):
        return A(
            *[
                expr(
                    s.g(i),
                    bind(
                        "let Some(extendDecl) <- (decl as ExtendDecl);extendDecl.inheritedTypes.isEmpty()",
                        a,
                        b,
                    ),
                )
                for i in (1, 2)
            ]
        ) != absent(N(a), N(b))

    proof(
        AST,
        "WalkDecl",
        "direct_extend_path",
        "only extensions without inherited types are deferred",
        ("if (extendDecl", "if (!extendDecl"),
        direct,
    )
    rule(
        "HashLocalBody", "position_sensitive_export", 1, "srcInfo[0];srcInfo[1]", lambda a, b: N(absent(a, b))
    )
    law(
        "GlobalAsmFingerprint",
        "assembly_presence",
        1,
        {"count": z.ZeroExt(63, z.If(a, K(1, 1), K(0, 1))) + z.ZeroExt(63, z.If(b, K(1, 1), K(0, 1)))},
        absent(a, b),
    )

    def fieldhash(s):
        env = bind(
            "member.astKind;ASTKind.VAR_DECL;IsInstance(member);let None <- memberVar.typeNode", x, 1, a, N(b)
        )
        return fold_guard(s, env, (0, 1, 2)) != absent(x != 1, N(a), b)

    proof(
        AST,
        "VisitMemberVariables",
        "inferred_layout_body",
        "body enters inferred instance field hash",
        ("==", "!="),
        fieldhash,
    )

    def collisions(s):
        s.need("mangled2Decl.get(mangled)", "mangled2Decl[mangled] = decl")
        entries = [
            x if name == "decl" else y for name in re.findall(r"duplicatedMangleNames.add\((\w+)\)", s)
        ]
        return A(x != y, O(N(member(x, entries)), N(member(y, entries))))

    proof(
        AST,
        "CollectDecl",
        "duplicate_mangle_pair",
        "both colliding declarations flagged",
        ("add(oldDecl)", "add(decl)"),
        collisions,
    )
    rule = predicates("i/Utils")
    rule(
        "IsInstance",
        "layout_member",
        "r",
        "decl.TestAttr(Attribute.STATIC);decl.TestAttr(Attribute.CONSTRUCTOR)",
        absent,
    )
    rule(
        "IsTyped",
        "typed_function_result",
        lambda s: capture(r"return (funcBody.retType.*?) \}", s),
        "funcBody.retType.isSome();funcDecl.isGetter;funcDecl.isSetter;funcDecl.TestAttr(Attribute.CONSTRUCTOR);funcDecl.IsFinalizer()",
        lambda *xs: N(absent(*xs)),
    )
    local("i/Utils")(
        "IsOOEAffectedDecl",
        "ordering_sensitive_kinds",
        2,
        bind("decl.astKind;ASTKind.MACRO_DECL;ASTKind.MAIN_DECL;ASTKind.PRIMARY_CTOR_DECL", x, 1, 2, 3),
        A(x > 0, x < 4),
    )
