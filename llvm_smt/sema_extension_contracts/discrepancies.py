"""Independent, executable SAT witnesses for the findings. No mutations here."""

from harness import *


def verify():
    out = {}

    def witness(name, *terms):
        out[name] = solve(And(*terms), sat)

    # Read the option defaults as well as the actual recursive calls.
    for loc, callee, target in [(4501, "ReadAllSuperTys", 1850), (4515, "HasSuperTy", 1892)]:
        caller = Site("TypeManager", loc)
        decl = Site("TypeManager", target)
        caller.get("let _ = withExtended")
        actuals = grab(callee + r"\(inheritedTy, ([^)]*)\)", caller.body)
        default = grab(r"withExtended!: Bool = (\w+)", decl.row["signature"])
        enabled, edge, extension, observed = bits("enabled edge extension observed")
        flag = enabled if "withExtended:" in actuals else BoolVal(default == "true")
        witness(
            callee,
            Not(enabled),
            edge,
            extension,
            observed == And(edge, flag, extension),
            observed != And(edge, enabled, extension),
        )

    # Extension Box<List<T>> implements I<T>. Compare recursive shape
    # matching with the direct cast on the outer List<T> argument.
    collect = Site("TypeManager", 4532)
    query = Site("TypeManager", 4564)
    collect.get("GenerateTypeMappingByTy(Some(extendedTy.TypeArgAt(idx)), Some(typeArgs[idx]))")
    query.get("extendedTy.getOrThrow().TypeArgAt(idx) as GenericsTy")
    Site("MultiTypeSubstUtils", 246).get(
        "generateTypeMappingByArgs(srcTy.typeArgs, instantiateTy.typeArgs)"
    )
    Site("MultiTypeSubstUtils", 511).get("return generateTypeMappingByArgs(extendedTypeArgs, typeArgs)")
    Site("TypeManager", 2300).get("GetInstantiatedTy(genericParamTys[idx], instantiateMap)")
    generic, concrete, collected, queried = bv("generic concrete collected queried")
    sameShape, direct = bits("sameShape direct")
    witness(
        "nested_extend",
        generic == 1,
        concrete == 2,
        sameShape,
        Not(direct),
        collected == If(sameShape, concrete, generic),
        queried == If(direct, concrete, generic),
        collected != queried,
    )

    # The argument-name helpers rely on a separate fixed-arity filter.
    for site in [Site("TypeCheckCall", 268), Site("TypeCheckCall", 3725)]:
        record = expr(site.guard("index <"))
        missing = expr(site.guard("!entry"))
        count, args = bv("count args")
        covered = Or(record(BitVecVal(0, 64), count), record(BitVecVal(1, 64), count))
        witness(
            site.name,
            count == 1,
            args == 2,
            Not(record(args - 1, count)),
            Not(missing(covered)),
            args > count,
        )
    # The foreign-token arm rewrites the position without advancing lastColumn.
    refresh = Site("@MacroEvaluation", 285)
    arm = refresh.body.split("} else {")[-1]
    require("lastColumn =" not in arm and "lastColumn + token.Value().size" in arm, arm)
    init = expr(grab(r"var lastColumn = (.*?) var tokenIdx", refresh.body))
    first, second, width, stop = bv("first second width stop")
    witness(
        "foreign_token_overlap",
        width == 2,
        first == init(BitVecVal(10, 64), width),
        second == first,
        stop == first + width,
        second < stop,
    )

    # The first synthetic-position calculation calls Token.Length before
    # the trivia and origin tests. Length requires one physical line.
    refresh.get("inputTokens[0].Length()")
    token = read_source("packages/lex/src/Token.cj")
    require("CJC_ASSERT(begin.line == end.line)" in token, "Length precondition changed")
    beginLine, endLine, count = bv("beginLine endLine count")
    witness(
        "multiline_first_token",
        count == 1,
        Not(expr(refresh.guard("inputTokens.isEmpty"))(count == 0)),
        beginLine == 1,
        endLine == 2,
        beginLine != endLine,
    )

    # Origin storage and restoration use value bytes, not the lexical width.
    Site("@MacroEvaluation", 667).get("originPos.add(tokensToParse[idx].Begin())")
    Site("@MacroEvaluation", 1119).get("originPos[idx] + tokensToParse[idx].Value().size")
    q = int(grab(r"doubleQuotesSize: Int64 = (\d+)", Site("@MacroCommon", 87).body))
    orig, restored = bv("orig restored")
    witness(
        "quoted_restore",
        first == 5,
        width == 1,
        orig == first + width + q,
        restored == first + width,
        restored != orig,
    )

    # Hash-only source-map keys. Both positions are valid in one file.
    pos = read_source("packages/basic/src/Position.cj")
    Site("@MacroProcess", 188).get("let originalKey = token.Begin().Hash64()")
    Site("@MacroProcess", 255).get("if (invocation.macroCallDiagInfo.isCurFile) { pos.Hash32() }")
    for size in (32, 64):
        line1, col1, line2, col2, key = bv("line1 col1 line2 col2 key", size)
        rhs = grab(r"func Hash" + str(size) + r"\(\): UInt\d+ \{\s*return ([^\n]+)", pos)
        shift = int(grab(r"\(line\) << (\d+)", rhs))
        filepart = 0 if size == 32 else 1 << int(grab(r"fileID << (\d+)", rhs))

        def project(line, col):
            return filepart ^ (line << shift) ^ col

        witness(
            "origin_key_" + str(size),
            line1 == 1,
            line2 == 2,
            col1 == 196609,
            col2 == 1,
            key == project(line1, col1),
            key == project(line2, col2),
            line1 != line2,
        )
    require("return line == rhs.line && column == rhs.column" in pos, "Position equality changed")
    eq = expr(Site("@MacroEvaluation", 68).guard("escapePos =="))
    f1, f2, line, col = bv("f1 f2 line col")
    l2, c2 = bv("otherLine otherCol")
    witness(
        "escape_file_identity",
        f1 == 1,
        f2 == 2,
        line == 7,
        col == 4,
        eq(Concat(line, col), Concat(l2, c2)),
        f1 != f2,
    )

    # Token streams store a subset of the coordinates and spelling.
    wire = Site("@TokenSerialization", 110)
    for field, src in [("tokens.size", 64), ("valueBytes.size", 64), ("token.delimiterNum", 32)]:
        width = int(grab(r"UInt(\d+)\(" + re.escape(field) + r"\)", wire.body))
        value = bv("value", src)[0]
        low = BitVec("low", width)
        witness(
            field,
            value == 1 << width,
            low == Extract(width - 1, 0, value),
            ZeroExt(src - width, low) != value,
        )
    for loc in [71, 92]:
        decode = Site("@TokenSerialization", loc)
        branch = decode.body.split("if (byte == 0u8) {")[1].split("}")[0]
        decoded = branch.count("value.add(")
        val, written, read = bv("val written read")
        witness(
            decode.name,
            val == 0,
            written == 1,
            read == If(val == 0, BitVecVal(decoded, 64), written),
            written != read,
        )
    # Check the public list reader's initial length contract.
    reader = Site("@TokenSerialization", 139)
    empty = expr(reader.guard("bytes.isEmpty"))
    step = int(grab(r"cursor.value \+= (\d+)", Site("@TokenSerialization", 37).body))
    available, needed = bv("available needed")
    witness(
        "short_count", available == 1, Not(empty(available == 0)), needed == step, needed > available
    )
    # Continuation requires one full kind and length, then the declared
    # payload, coordinates, flags and optional delimiter.
    u16 = int(grab(r"cursor.value \+= (\d+)", Site("@TokenSerialization", 31).body))
    length = bv("length")[0]
    witness(
        "short_record",
        available == 10,
        length == 1,
        needed == step + u16 + step + length + 3 * step + u16,
        needed > available,
    )
    return out


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
