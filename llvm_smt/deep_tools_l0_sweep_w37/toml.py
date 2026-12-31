import re

from z3 import And, Bool, Bools, BoolVal, If, Implies, Ints, Not, Or

from vc import byte, lower, src

parser = src("cjpm/src/toml/parser")
lexer = src("cjpm/src/toml/lexer")
lexstate = src("cjpm/src/toml/lex_state")


def toml():
    i, n, a, b, k = Ints("i n a b k")
    s = parser("numHasLeadingZero")
    tests = re.findall(r"if \((.*?)\) \{ return true", s.body)
    first, second = [lower(t, {"s.size": n, "s[0]": a, "s[1]": b}) for t in tests]
    s.branch(
        "toml_zero_short",
        Or(first, second),
        And(n >= 0, n <= 1),
        lambda fail: Not(fail),
        "empty or singleton part never reads a second byte",
        a == 48,
        "drop length guards",
    )
    s.branch(
        "toml_signed_zero",
        second,
        And(Or(a == 43, a == 45), n >= 2, byte(b)),
        lambda fail: fail == And(b == 48, n - 2 >= 1),
        "lone signed zero allowed but following digit prohibited",
        And(b == 48, n >= 2),
        "treat sign as a digit",
    )
    s.branch(
        "toml_radix",
        first,
        And(n >= 2, a == 48, byte(b)),
        lambda bad: Not(bad) == Or(b == 98, b == 111, b == 120),
        "only binary octal and hex prefixes exempt from zero rule",
    )
    s = parser("numPeriodsOK").need("return false", "period =", "return !period")
    digit = And(a >= 48, a <= 57)
    past = Bool("period")
    fail = s.guard("period && !isDigit(c)", {"period": past, "isDigit(c)": digit})
    dot = s.guard("c == r'.'", {"c": a})
    s.branch(
        "toml_fraction_next",
        fail,
        past,
        lambda reject: Implies(Not(reject), And(a - 48 >= 0, a - 48 <= 9)),
        "after decimal point only decimal digits progress",
    )
    s.branch(
        "toml_fraction_eof",
        And(Not(fail), Not(dot)),
        a == 46,
        lambda ok: Not(ok),
        "decimal point cannot terminate a float",
        Not(fail),
        "omit final pending-period test",
    )
    s = parser("numUnderscoresOK").need(
        "var accept = false",
        "if (c == r'_') { if (!accept) { return false",
        "accept = isHexadecimal(c)",
        "return accept",
    )
    sep = s.guard("c == r'_'", {"c": a})
    hexDigit = src("cjpm/src/toml/char_util")("isHexadecimal")
    hx = hexDigit.expr(hexDigit.body.removeprefix("return "), {"c": a})
    s.branch(
        "toml_separator_pair",
        And(sep, hx),
        byte(a),
        lambda double: Not(double),
        "first underscore clears acceptance for next separator",
        sep,
        "retain preceding digit state",
    )
    s = parser("Parser.valueFloat").need(
        "case '.' | 'e' | 'E' => return true",
        "for (part in parts)",
        "throw ParseException",
        "Float64.parse(val)",
    )
    valid, zero, period = Bools("valid zero period")
    under = s.guard("!numUnderscoresOK(part)", {"numUnderscoresOK(part)": valid})
    lead = s.guard(
        "parts.size > 0 && numHasLeadingZero(parts[0])",
        {"parts.size": n, "numHasLeadingZero(parts[0])": zero},
    )
    periods = s.guard("!numPeriodsOK(it.val)", {"numPeriodsOK(it.val)": period})
    s.branch(
        "toml_float_pipeline",
        Not(Or(under, lead, periods)),
        n > 0,
        lambda parse: Implies(parse, And(valid, Not(zero), period)),
        "conversion requires all per-part and whole-number checks",
        Not(Or(lead, periods)),
        "bypass separator check",
    )
    nan = s.guard('val == "+nan" || val == "-nan"', {"val": a, '"+nan"': 1, '"-nan"': 2})
    s.need('val = "nan"')
    s.check(
        "toml_nan",
        True,
        If(nan, 0, a),
        If(a == 1, 0, a),
        lambda result: If(And(a >= 1, a <= 2), result == 0, result == a),
        "both NaN signs normalize without changing infinity or ordinary tokens",
        "omit negative NaN case",
    )
    s = parser("Parser.valueArray").need(
        "this.expect(ITEMTYPE.TEXT)",
        "comments.append(comment.val)",
        "this.value(item, true)",
        "array.add(val)",
        "types.add(typ)",
        "item = this.next()",
    )
    env = {"item.typ": k, "ITEMTYPE.ARRAYEND": 0, "ITEMTYPE.COMMENTSTART": 1}
    cont = s.guard("item.typ != ITEMTYPE.ARRAYEND", env)
    comment = s.guard("item.typ == ITEMTYPE.COMMENTSTART", env)
    add = If(And(cont, Not(comment)), 1, 0)
    s.check(
        "toml_array_parallel",
        n >= 0,
        (n + add, n + add),
        (n + add, n + If(cont, 1, 0)),
        lambda v, t: And(v == t, v == If(Or(k == 0, k == 1), n, n + 1)),
        "array and type counts stay aligned across comments",
        "count comment as type",
    )
    s.check(
        "toml_array_consumption",
        i >= 0,
        i + If(cont, If(comment, 2, 1), 0),
        i + If(cont, 1, 0),
        lambda j: If(k == 0, j == i, If(k == 1, j == i + 2, j == i + 1)),
        "comment path consumes TEXT and next lookahead outside nested value",
        "skip comment body",
    )
    s = parser("Parser.valueInlineTable")
    s.need(
        "outerContext = this.context.clone()",
        "outerKey = this.currentKey",
        "wasInInline = this.inInlineTable",
        "let prevContext = this.context.clone()",
        "this.context = prevContext",
        "this.inInlineTable = wasInInline",
        "this.context = outerContext",
        "this.currentKey = outerKey",
    )
    old = Bool("oldInline")
    env = {"outerContext": a, "outerKey": b, "wasInInline": old}
    restored = tuple(env[x] for x in re.findall(r"this\.\w+ = (wasInInline|outerContext|outerKey)", s.body))
    s.check(
        "toml_inline_restore",
        True,
        restored,
        (BoolVal(False), a, b),
        lambda mode, ctx, key: And(mode == old, ctx == a, key == b),
        "nested inline return restores mode context and key",
        "reset mode unconditionally",
    )
    s.need(
        "this.context = this.context.add(this.currentKey)",
        "let prevContext = this.context.clone()",
        "hash[this.currentKey] = val",
        "this.context = prevContext",
    )
    s.check(
        "toml_inline_siblings",
        And(n >= 0, k >= 0),
        n + 1,
        n + 1 + k,
        lambda depth: depth - n == 1,
        "saved parent depth independent of dotted sibling length",
        "retain nested context",
    )
    s = parser("Parser.addContext").need(
        "if (!inInlineTable)",
        "info.tomlType.typeString() == TOML_INLINE_TABLE.typeString()",
        "throw ParseException",
    )
    inline, prev = Bools("inline previousInline")
    reject = And(s.guard("!inInlineTable", {"inInlineTable": inline}), prev)
    s.branch(
        "toml_sealed_table",
        reject,
        prev,
        lambda fail: Implies(Not(inline), fail),
        "outside inline parse a sealed prefix rejects extension",
    )
    s.need("case ja: TomlArray => let jv = ja[ja.size - 1]")
    idx = s.expr("ja.size - 1", {"ja.size": n})
    s.check(
        "toml_table_last",
        n > 0,
        idx,
        idx + 1,
        lambda j: And(j >= 0, j < n, j + 1 == n),
        "nonempty table array selects last object",
        "index one past last",
    )
    s.witness("empty_array_context", n == 0, idx < 0, size=n, index=idx)
    s = parser("Parser.setValue").need("case ja: TomlArray => let jv = ja[ja.size - 1]")
    s.witness("empty_array_value", n == 0, n - 1 < 0, size=n, index=n - 1)
    exists, implicit = Bools("exists implicit")
    g = s.guard("hash.contains(key)", {"hash.contains(key)": exists})
    imp = s.guard("isImplicit(keyContext)", {"isImplicit(keyContext)": implicit})
    s.need("removeImplicit(keyContext) return", "throw ParseException", "hash.put(key, value)")
    s.check(
        "toml_duplicate_key",
        True,
        If(g, If(imp, 1, -1), 0),
        If(g, 1, 0),
        lambda r: And((r < 0) == And(exists, Not(implicit)), (r == 0) == Not(exists)),
        "explicit duplicates throw and only fresh keys write",
        "treat explicit keys as implicit",
    )
    s = lexstate("LexStateMachine.lexInlineTableValueEnd").need(
        "lex.skip(isWhitespace)", "trailing comma not allowed"
    )
    g = s.guard("lex.peek() == r'}'", {"lex.peek()": a})
    s.branch(
        "toml_inline_comma",
        g,
        byte(a),
        lambda fail: Implies(Not(fail), a != 125),
        "closing brace forbidden after comma and blanks",
    )
    s = parser("Parser.topLevel")
    g = s.guard(
        "name.typ != ITEMTYPE.TABLEEND && name.typ != ITEMTYPE.EOF",
        {"name.typ": a, "ITEMTYPE.TABLEEND": 1, "ITEMTYPE.EOF": 0},
    )
    s.need(
        "assertEqual(ITEMTYPE.TABLEEND, name.typ)",
        "addContext(key, false",
        "assertEqual(ITEMTYPE.ARRAYTABLEEND, name.typ)",
        "addContext(key, true",
    )
    s.branch(
        "toml_header_stop",
        g,
        True,
        lambda step: Implies(step, And(a != 0, a != 1)),
        "table-name accumulation cannot cross EOF or closing bracket",
        a != 1,
        "omit EOF condition",
    )
    s = lexer("Lexer.next").need(
        "if (pos >= input.size)", "atEOF = true", "return Lexer.TOML_EOF", "Rune.fromUtf8", "pos += w"
    )
    eof = s.guard("pos >= input.size", {"pos": i, "input.size": n})
    s.check(
        "toml_utf8_progress",
        And(i >= 0, i <= n, k >= 1, k <= 4, Implies(i < n, k <= n - i)),
        If(eof, i, i + k),
        i + k,
        lambda j: And(j <= n, (j > i) == (i < n)),
        "successful decode progresses and EOF is stationary",
        "advance at EOF",
    )
    s = lexer("Lexer.backup").need("atEOF = false return", "if (nprev < 1)", "nprev--", "pos -= w")
    s.check(
        "toml_backup",
        And(i >= k, k >= 1, k <= 4, n >= 1, n <= 4),
        (i - k, n - 1),
        (i + k, n - 1),
        lambda p, h: And(p >= 0, p + k == i, h >= 0, h < 4),
        "history pop reverses one complete rune",
        "add width on backup",
    )
