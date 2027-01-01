"""Cross-function obligations and witnesses for mismatches between stages."""

import re

import z3 as z
from z3 import And, Bools, BoolVal, If, Implies, Int, Ints, Not, Or

from hle import common, conv, parse
from toml import lexer, lexstate, parser
from vc import src
from versions import M, dep
from visitors import lock


def refine():
    n, i, c, a, b = Ints("n i c a b")
    # The alias generator and the target-type printer use different sets
    # of ignorable union members. Compare their cardinalities.
    alias = common("TypeType.generate")
    printer = conv("toCJType", 66)

    def ignored(s):
        return set(s.find(r"case (TsNull .*?) => \(\)")[1].split(" | "))

    ai, pi = ignored(alias), ignored(printer)
    one = alias.guard("nonNullTypes.size != 1", {"nonNullTypes.size": n})
    alias.need("let ut = UnionType", "return tok", "tsType.toCJType()")
    alias.branch(
        "hle_union_enum",
        one,
        n >= 0,
        lambda enum: If(enum, Or(n == 0, n >= 2), n == 1),
        "non-singleton alias projection takes enum route",
        n > 1,
        "miss all-nullish union",
    )

    def projected(skip):
        return a + If(BoolVal("TsVoid" in skip), 0, b)

    alias.witness(
        "alias_void",
        a == 1,
        b == 1,
        projected(ai) == 1,
        projected(pi) != 1,
        aliasCount=projected(ai),
        printerCount=projected(pi),
    )
    # Scalar-to-byte advance for the actual quoted prefix of '"é" A)'.
    scanner = parse("Scanner.nextToken").need("Identifier(input[start..pos])")
    scanner.witness(
        "scanner_bytes",
        c == ord("é"),
        i == len('"é" '),
        a == i - 1 + If(c < 128, 1, If(c < 2048, 2, If(c < 65536, 3, 4))),
        i != a,
        runeStart=i,
        byteStart=a,
        wrongByte=z.IntVal(ord(" ")),
    )
    s = conv("genTo")
    count = Int("arity")
    maxindex = max(map(int, re.findall(r"arr.getOrThrow\(\)\[(\d+)\]", s.body)))
    s.branch(
        "hle_map_projection",
        count > maxindex,
        And(count >= 0, count <= 2),
        lambda safe: safe == (count == 2),
        "map key and value projections both live at arity two",
        count >= maxindex,
        "admit missing value",
    )
    # SemVer component filter and range lexer.
    check = src("cjpm/src/config/verify")
    s = check("versionComponentsInRange")
    s.need(
        "for (component in longComponent.findAll(text))",
        "if (Int64.tryParse(component.matchString()).isNone()) { return false }",
    )
    threshold = int(re.search(r'longComponent = Regex\("\[0-9\]\{(\d+),', s.prefix)[1])
    s.branch(
        "semver_component_limit",
        Or(n < 10 ** (threshold - 1), n <= M),
        n >= 0,
        lambda ok: Implies(ok, n < 2**63),
        "all decimal components too large for Int64 require successful parsing",
        Or(n < 10**threshold, n <= M),
        "delay tryParse by one digit",
    )
    s = check("isValidVersion")
    syntax, rangeOK = Bools("syntax in_range")
    g = s.expr(s.body, {"versionPattern.matches(text)": syntax, "versionComponentsInRange(text)": rangeOK})
    s.branch(
        "semver_validate",
        g,
        True,
        lambda accept: Implies(Or(Not(syntax), Not(rangeOK)), Not(accept)),
        "both syntax and representability required",
        syntax,
        "skip component check",
    )
    req = dep("RequireVersion.init", 124)
    req.need(
        'versionStr.split(" ")',
        'if (!brokenRequireArr[index].startsWith("[") && !brokenRequireArr[index].startsWith("("))',
    )
    separator = ord(req.find(r'versionStr.split\("(.)"\)')[1])
    assert r'REGEXP_DEP_REQUIRE: String = "^(\\s*' in s.prefix
    whitespace = Or(c == 32, And(c >= 9, c <= 13))
    req.witness(
        "require_tab",
        c == 9,
        whitespace,
        c != separator,
        c != ord("["),
        c != ord("("),
        leadingByte=c,
        strippedByte=z.IntVal(separator),
        singleBranch=And(c != 91, c != 40),
    )
    req.witness("empty_upper", n == 0, i == n - 1, i < 0, upperBytes=n, sliceStart=i)
    # A closing array bracket stops valueArray even with no members.
    # The same TomlArray tag is also used for literal arrays of scalars.
    s = parser("Parser.addContext")
    s.need("if (array)", "case hash: TomlArray => hash.append(TomlObject())")
    arr, table = Bools("array tag_table")
    append = And(arr, BoolVal("hash.append(TomlObject())" in s.body))
    s.witness(
        "static_table_append",
        arr,
        Not(table),
        n == 0,
        append,
        existingIsTableArray=table,
        before=n,
        after=If(append, n + 1, n),
    )
    s = lexer("Lexer.errorf").need("if (atEOF)", "pos.line--", "pos.start = this.pos - contentOffset - 1")
    lexstate("LexStateMachine.lexKeyEnd").need("case c == TOML_EOF => return lex.errorf")
    assert "var line = 1" in s.prefix
    s.witness(
        "toml_line_zero", n == 1, i == 1, n - 1 < 1, physicalLine=n, reportedLine=n - 1, byteStart=i - 1
    )
    # Use the source's accepted float punctuation to show that 1.2.3
    # survives the period check but cannot be a decimal float.
    s = parser("Parser.valueFloat").need("Float64.parse(val)", "catch (e: Exception)", "Invalid integer")
    lexstate("LexStateMachine.lexFloat").need("r'.'", "return LEXFLOAT")
    p = parser("numPeriodsOK")
    pending = BoolVal(False)
    accept = BoolVal(True)
    digits = [49, 46, 50, 46, 51]
    for v in digits:
        tok = z.IntVal(v)
        accept = And(
            accept,
            Not(
                p.guard(
                    "period && !isDigit(c)", {"period": pending, "isDigit(c)": And(tok >= 48, tok <= 57)}
                )
            ),
        )
        pending = p.guard("c == r'.'", {"c": tok})
    s.witness(
        "float_diagnostic",
        accept,
        Not(pending),
        n == digits.count(46),
        n > 1,
        decimalPoints=n,
        periodPass=accept,
    )
    # Distinct acquisitions of one reentrant mutex need distinct releases.
    s = lock("checkTryLocks")
    s.need("!acquired.contains(identity)", "record.released = true", "if (record.released) { continue }")
    s.witness(
        "lint_lock_depth",
        a == 2,
        b == 1,
        a > b,
        b > 0,
        acquired=a,
        released=b,
        outstanding=a - b,
        skip=b > 0,
    )
