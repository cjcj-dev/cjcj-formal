import ast
import re

import z3 as z
from z3 import And, Bool, Bools, BoolVal, If, Implies, Int, Ints, Not, Or

from vc import bounded, lower, src

parse = src("hle/src/tool/type_parser")
common = src("hle/src/tool/common")
conv = src("hle/src/tool/type_conversion")
entry = src("hle/src/entry/hle")
util = src("hle/src/tool/util")


def hle():
    i, n, k, d, c = Ints("i n k d c")
    live = And(i >= 0, i < n, n < 2**63)
    cursor = {"pos": i, "s.size": n}
    s = parse("Scanner.nextToken").need("skipWhite()", "return EOS", "let c = s[pos]")
    eof = s.guard("pos >= s.size", cursor)
    s.branch(
        "hle_dispatch",
        eof,
        bounded(i, n),
        lambda stop: If(stop, i >= n, i + 1 <= n),
        "initial dispatch cannot index EOF",
        i > n,
        "exclude equality at EOF",
    )
    s.need("case c == r'(' => pos++ Open", "case c == r')' => pos++ Close", "case c == r'.' => pos++ DOT")
    steps = [arm.count("pos++") for arm in s.body.split("case isAlpha")[0].split("case ")[1:]]
    assert len(steps) == 3
    step = If(c == 40, steps[0], If(c == 41, steps[1], steps[2]))
    s.check(
        "hle_delimiter",
        And(live, Or(c == 40, c == 41, c == 46)),
        i + step,
        i + step + 1,
        lambda j: And(j > i, j <= n),
        "delimiter makes progress within rune buffer",
        "double advance",
    )
    # Unrestricted loops are checked separately as findings. Their back edges
    # do not inherit the entry bound.
    for label, pat in [
        ("identifier", "while (isAlpha(s[pos])"),
        ("number", "while (isDigit(s[pos])"),
        ("quote", """while (s[pos] != r'"')"""),
    ]:
        s.need("pos++ } " + pat)
        cls = {"identifier": parse("isAlpha"), "number": parse("isDigit")}
        ch = {"identifier": 65, "number": 55, "quote": 34}[label]
        dispatch = lower(cls[label].body.removeprefix("return "), {"c": c}) if label in cls else c == 34
        s.witness(
            "scanner_" + label,
            live,
            Not(eof),
            dispatch,
            c == ch,
            n == 1,
            i + 1 >= n,
            rune=c,
            pos=i,
            size=n,
            read=i + 1,
        )
    s.need("Identifier(input[start..pos])", "num = num * 10 + Int64(UInt32(s[pos])")
    x = Int("prefix")
    radix = int(s.find(r"num = num \* (\d+)")[1])
    s.witness(
        "scanner_decimal",
        x == 922337203685477580,
        d == 8,
        x * radix + d > 2**63 - 1,
        prefix=x,
        digit=d,
        total=x * radix + d,
    )
    s.check(
        "hle_decimal_safe",
        And(x >= 0, x <= (2**63 - 1 - 9) // 10, d >= 0, d <= 9),
        x * radix + d,
        x * (radix + 1) + d,
        lambda v: And(v >= x, v < 2**63, v % 10 == d),
        "safe decimal prefix preserves final digit and Int64 range",
        "radix 11",
    )
    s = parse("Scanner.peek").need("let save = pos", "let result = nextToken()", "pos = save")
    end = Int("end")
    saved = s.find(r"pos = (\w+)")[1]
    s.check(
        "hle_peek_frame",
        And(live, end > i, end <= n),
        {"save": i}[saved],
        end,
        lambda j: j == i,
        "normal peek restores post-whitespace position",
        "drop cursor restoration",
    )
    s = parse("Scanner.skipWhite").need("pos++")
    g = s.expr("pos < s.size", cursor)
    white = Or(*[c == ord(ast.literal_eval(v)) for v in re.findall(r"s\[pos\] == r('.*?')", s.body)])
    s.check(
        "hle_whitespace",
        And(bounded(i, n), i <= n),
        If(And(g, white), i + 1, i),
        If(white, i + 1, i),
        lambda j: And(j <= n, (j > i) == And(i < n, Or(c == 32, c == 9, c == 10, c == 13))),
        "whitespace loop stops at EOF and consumes only four separators",
        "drop short-circuit bound",
    )
    s = parse("isAlpha")
    g = s.expr(s.body.removeprefix("return "), {"c": c})
    s.branch(
        "hle_ascii_alpha",
        g,
        And(c >= 0, c <= 0x10FFFF),
        lambda b: b == And(c % 32 >= 1, c % 32 <= 26, c >= 65, c <= 122),
        "identifier alphabet equals two ASCII letter ranges",
    )
    s = parse("isDigit")
    g = s.expr(s.body.removeprefix("return "), {"c": c})
    s.branch(
        "hle_digit_offset",
        g,
        True,
        lambda b: b == And(c - 48 >= 0, c - 48 < 10),
        "accepted rune decodes to decimal digit",
    )
    s = common("readFixedHex").need("return None", "for (k in start..start + count)", "runes[k]")
    reject = s.guard("start + count > runes.size", {"start": i, "count": d, "runes.size": n})
    s.branch(
        "hle_hex_window",
        reject,
        And(bounded(i, n), d >= 1, d <= 8, i <= k, k < i + d, i + d < 2**63),
        lambda no: Implies(Not(no), And(k >= 0, k < n)),
        "every admitted fixed-hex read is in bounds",
    )
    s = common("decodeBracedUnicode")
    loop = s.guard("j < runes.size && digits < 8", {"j": i, "runes.size": n, "digits": k})
    val = s.expr("value * 16 + d", {"value": x, "d": d})
    s.check(
        "hle_brace_uint32",
        And(loop, k >= 0, x >= 0, x < 16**7, d >= 0, d < 16),
        val,
        val * 2,
        lambda v: And(v <= 0xFFFFFFFF, v % 16 == d),
        "eighth hex digit fits UInt32",
        "shift accumulator one extra bit",
    )
    close = Bool("close")
    bad = s.guard(
        'digits == 0 || j >= runes.size || runes[j].toString() != "}"',
        {"digits": k, "j": i, "runes.size": n, 'runes[j].toString() != "}"': Not(close)},
    )
    s.branch(
        "hle_brace_terminal",
        bad,
        And(bounded(i, n), k >= 0, k <= 8),
        lambda b: Implies(Not(b), And(k >= 1, i < n, close)),
        "success has a digit and a live closing brace",
    )
    s = common("isLegalUnicodeScalar")
    g = s.expr(s.body, {"u": c})
    s.branch(
        "hle_unicode_scalar",
        g,
        And(c >= 0, c <= 0xFFFFFFFF),
        lambda ok: ok == And(c < 0x110000, c / 2048 != 27),
        "exclude surrogate block and values above Unicode limit",
    )
    s = common("decodeTsUnicode")
    hi = s.guard("v >= 0xD800 && v <= 0xDBFF", {"v": i})
    bad = s.guard("lv < 0xDC00 || lv > 0xDFFF", {"lv": k})
    base, a, shift, b = [
        int(n, 0)
        for n in s.find(r"combined = (0x\w+) \+ \(\(v - (0x\w+)\) << (\d+)\) \+ \(lv - (0x\w+)\)").groups()
    ]
    v = base + (i - a) * 2**shift + k - b
    s.check(
        "hle_surrogate_pair",
        And(hi, Not(bad)),
        v,
        v + (i - a) * 2**shift,
        lambda u: And(u >= 65536, u <= 0x10FFFF, (u - 65536) / 1024 == i - 55296, u % 1024 == k - 56320),
        "surrogate combination is scalar and both halves round trip",
        "shift by eleven",
    )
    lone = s.guard("v >= 0xDC00 && v <= 0xDFFF", {"v": i})
    s.branch(
        "hle_lone_low",
        lone,
        And(i >= 0, i < 65536, Not(hi)),
        lambda reject: Implies(Not(reject), Or(i < 55296, i >= 57344)),
        "standalone UTF-16 path excludes low surrogates",
    )
    s = util("isValidCJPackageName").need(
        'name.indexOf("::")', "body = name[i + 2..]", 'if (body.contains("::")) { return false'
    )
    after = s.expr("i + 2", {"i": i})
    s.check(
        "hle_org_prefix",
        And(i >= 0, i + 2 <= n),
        after,
        after - 1,
        lambda j: And(j <= n, j > i + 1, n - j == n - i - 2),
        "organization slice consumes both colons",
        "skip only one colon",
    )
    s = entry("A2CJ.addHeader").need(
        "Token(TokenKind.COMMENT, fileHead)", "Token(TokenKind.IDENTIFIER, moduleName)"
    )
    events = re.findall(r"out.append\((headToken|quote\(package \))|\b(addImport)\(", s.body)
    seq = [a or b for a, b in events]
    rank = lambda a: z.IntVal(seq.index(a)) + i
    s.check(
        "hle_header_order",
        i >= 0,
        (rank("headToken"), rank("quote(package )"), rank("addImport")),
        (rank("headToken"), rank("addImport"), rank("quote(package )")),
        lambda h, p, m: And(h == i, p > h, m > p),
        "package declaration separates file comment from imports",
        "swap package and import calls",
    )
    s = entry("A2CJ.addImport")
    calls = re.findall(r"handle(\w+)\(", s.body)
    stages = ["ThirdParty", "Default", "AsyncPlan", "UseBigInt", "UseContext", "HashMap", "TypeImport"]
    indices = tuple(i + calls.index(stage) for stage in stages)
    s.check(
        "hle_import_sequence",
        i >= 0,
        indices,
        indices[:-1] + (indices[1],),
        lambda *idx: And(*[b == a + 1 for a, b in zip(idx, idx[1:])]),
        "seven import phases in dependency order",
        "move type imports before feature imports",
    )
    s = entry("A2CJ.handleTypeImport").need(
        "for (i in gconfig.moduleMeta.importInfo)", "out.append(addComment(i) + nl)"
    )
    g = s.guard(
        "!gconfig.moduleMeta.importInfo.isEmpty()", {"gconfig.moduleMeta.importInfo.isEmpty()": n == 0}
    )
    s.check(
        "hle_import_notes",
        n >= 0,
        If(g, 1 + 2 * n, 0),
        If(g, n + 1, 0),
        lambda count: If(n == 0, count == 0, count - 1 == 2 * n),
        "import section has one banner and paired notes per item",
        "omit import text",
    )
    s = parse("TypeParser.parseTypeRef")
    array = Bool("array")
    one = s.guard('nameStr == "Array" && args.size == 1', {'nameStr == "Array"': array, "args.size": n})
    generic = s.guard("args.size > 0", {"args.size": n})
    s.need("TsArray(args[0])", "TsTypeRef(nameStr, args)", "TsTypeRef(nameStr)")
    s.check(
        "hle_ref_arity",
        n >= 0,
        If(one, 1, If(generic, 2, 0)),
        If(array, 1, If(generic, 2, 0)),
        lambda tag: And((tag == 0) == (n == 0), (tag == 1) == And(array, n == 1)),
        "array specialization consumes exactly one argument",
        "ignore Array arity",
    )
    s.need("tok = scanner.nextToken() // the right part", "name.append(right) scanner.peek()")
    update = s.find(r"name.append\(right\) (.*?)scanner.peek\(\)")[1]
    after = If(BoolVal("tok =" in update), k, i)
    s.witness("qualified_lookahead", i == 1, k == 2, after != k, storedIdentifier=after, actualDot=k)
    s = parse("TypeParser.parseGenerics").need(
        "case Close => TsGeneric(name)",
        "case Open => let ty = parseType() TsGeneric(name, constraint: ty)",
        "case x => syntaxError",
        "generics.add(result)",
    )
    cases = re.findall(r"case (Open|Close) => (.*?)(?= case )", s.body.split("let result = match")[1])
    values = {key: int("constraint: ty" in text) for key, text in cases}
    tag = Int("lookahead")
    result = If(tag == 1, values["Open"], If(tag == 2, values["Close"], -1))
    s.check(
        "hle_generic_constraint",
        True,
        result,
        If(tag == 1, 0, result),
        lambda r: And((r >= 0) == Or(tag == 1, tag == 2), (r == 1) == (tag == 1)),
        "only an opening type expression supplies a constraint",
        "discard parsed constraint",
    )
    s = parse("TypeParser.parseParameterList").need(
        'case Identifier("optional") => scanner.nextToken() true',
        "case Close => false",
        "if (let Close <- tok)",
        "params.add(TsParameter(name, pType, optional))",
    )
    uses = s.body.split("let optional = match")[1].split("params.add")[0].count("scanner.nextToken()")
    opt = Bool("optional")
    s.check(
        "hle_param_end",
        i >= 0,
        If(opt, i + uses, i + 1),
        i + uses,
        lambda j: j - i == If(opt, 2, 1),
        "optional marker consumes one additional token before closing",
        "consume marker on required parameter",
    )
    s = parse("TypeParser.parseType").need(
        'case Identifier("function")',
        "let generics = parseGenerics()",
        "let returnType = parseType()",
        "let params = parseParameterList()",
    )
    fields = s.find(r"TsFunction\((\w+), (\w+), (\w+)\)").groups()
    vals = dict(returnType=i, params=k, generics=n)
    s.check(
        "hle_function_signature",
        True,
        tuple(vals[f] for f in fields),
        (i, n, k),
        lambda r, p, g: And(r == i, p == k, g == n),
        "function signature preserves generic and formal lists separately",
        "swap formal and generic roles",
    )
    s = conv("toCJType", 66)
    single = s.guard("nonNullTypes.size == 1", {"nonNullTypes.size": n})
    s.need("case TsNull | TsUndefined => ()", 'return "Option<${toCJType(nonNullTypes[0])}>"')
    s.branch(
        "hle_nullable",
        single,
        n >= 0,
        lambda b: If(b, And(n > 0, n < 2), n != 1),
        "Option translation only for singleton non-null projection",
    )
    user, auto = Bools("user auto")
    known = s.guard(
        'isUserDefinedName(x) || x.startsWith("AutoGenType")',
        {"isUserDefinedName(x)": user, 'x.startsWith("AutoGenType")': auto},
    )
    s.need("case TsTypeRef(x, arr)", "arr.map(toCJType)")
    s.branch(
        "hle_generic_name",
        known,
        True,
        lambda enabled: Not(enabled) == And(Not(user), Not(auto)),
        "unknown generic names fall back unless generated",
        And(user, auto),
        "require both origins",
    )
    s = conv("toJSValue", 241)
    default = Bool("default")
    g = s.expr("isOptional && initValue.isNone()", {"isOptional": opt, "initValue.isNone()": Not(default)})
    s.need("case TsFunction", "if (optional)", "case None =>", "case Some(v) =>")
    s.branch(
        "hle_js_optional",
        g,
        True,
        lambda wrap: If(default, Not(wrap), wrap == opt),
        "defaulted functions bypass Option match",
        opt,
        "forget default precedence",
    )
    s = conv("fromJSValue", 422)
    comma = s.guard("index != elems.size - 1", {"index": i, "elems.size": n})
    s.branch(
        "hle_tuple_separator",
        comma,
        live,
        lambda emit: emit == (i + 1 < n),
        "tuple separator iff another element remains",
    )
    s.need('case TsTypeRef("HashMap", array) => let secondParam = array[1]')
    s.witness("from_map_arity", n == 1, k == 1, k >= n, arity=n, index=k)
    s = conv("genTo").need(
        "if (isHashMap)",
        "arr.getOrThrow()[0]",
        "arr.getOrThrow()[1]",
        "else if (isCallback)",
        "arr.getOrThrow()[0]",
        "else if (isAsyncCallback)",
        "arr.getOrThrow()[0]",
    )
    s.witness("to_map_arity", n == 1, k == 1, k >= n, arity=n, index=k)
    s.need("arr.getOrThrow()[0]")
    dispatch = conv("toJSValue", 241)
    dispatch.need(
        "case TsTypeRef(typeName) => genTo(tsType, gconfig, targetObj, ctxParam, Some(typeName), optional)"
    )
    assert "arr!: ?Array<TsType> = None" in s.header
    s.witness("callback_absent", n == 0, n < 1, argumentCount=n)
    s = conv("fromJSValue", 422).need('case TsTypeRef("Callback", array)', "array[0]")
    s.witness("callback_empty", n == 0, k == 0, k >= n, arity=n, index=k)
