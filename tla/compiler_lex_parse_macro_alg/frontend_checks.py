"""Finite differential checks on the indicated frontend language fragments."""
from itertools import product
import re

from check_lex_parse_macro_smt import NONASSOC, RIGHT, operators, source


def check(condition, witness):
    if not condition:
        raise AssertionError(witness)


def scan_raw(text):
    """Return (payload, exclusive end) or None. ASCII indices are byte offsets."""
    h = len(text) - len(text.lstrip("#"))
    if not h or h == len(text) or text[h] not in "\"'":
        return None
    for i in range(h + 1, len(text)):
        if text[i] == text[h]:
            remaining, j = h, i + 1
            while remaining and j < len(text) and text[j] == "#":
                j += 1
                remaining -= 1
            if not remaining:
                return text[h + 1:i], j
    return None


def integer(text):
    """Unsuffixed ScanNumberIntegerPart. Domain excludes exponent markers."""
    radix = {"0x": 16, "0o": 8, "0b": 2}.get(text[:2].lower(), 10)
    i = 2 if radix != 10 else 0
    ok = i == 0 or text[i:i+1] != "_"
    value = 0
    seen = False
    while i < len(text):
        if text[i] != "_":
            digit = int(text[i], 16)
            seen = True
            ok &= digit < radix
            value = value * radix + digit
        i += 1
    if radix == 10 and re.match(r"0_*[0-9]", text):
        ok = False
    return value if ok and seen else None


def block_comment(text, allow_newline):
    """Begin after /*. Return exclusive end, level, helper result, diagnostic."""
    i, level, success = 2, 1, True
    while level and i < len(text):
        pair = text[i:i+2]
        if text[i] == "\n" and success and not allow_newline:
            success = False
            i += 1
            break
        if pair in ("/*", "*/"):
            level += 1 if pair == "/*" else -1
            i += 2
        else:
            i += 1
    if level > 0 and success:
        return i, level, False, True
    return i, level, True, not success


def comment_checks():
    # Compare against leftmost nonoverlapping delimiter matches. A complete
    # comment ends at the first prefix where the balance reaches zero.
    delimiters = re.compile(r"/\*|\*/")
    for n in range(9):
        for letters in product("*/x", repeat=n):
            text = "/*" + "".join(letters)
            depth, end = 1, len(text)
            for match in delimiters.finditer(text, 2):
                depth += 1 if match[0] == "/*" else -1
                if not depth:
                    end = match.end()
                    break
            check(block_comment(text, True) == (end, depth, not depth, bool(depth)), text)
    print("[PASS] nested comment depth, delimiter overlap and first close through 8 bytes")
    # In a single-line string the helper's Boolean is returned to the hole
    # scanner at Lexer.cj:2236 independently of the global diagnostic flag.
    text = "/*\n}*/"
    end, level, returned, diagnosed = block_comment(text, False)
    if returned and diagnosed and level and text[end] == "}":
        finding("lex/src/Lexer.cj", "ScanMultiLineComment", "offset: pStart), true)",
                ("!allowNewLine", "success = false", "if (level > 0 && success)"),
                r"on /*\n}*/ in a single-line hole, the lexer diagnoses a newline but "
                "ScanMultiLineComment returns true at depth 1, exposing the inner '}'")


def lexical_checks():
    for h, q, candidate, k, close in product(range(1, 7), "'\"", "'\"", range(9), (False, True)):
        ending = q + "#" * h
        text = "#" * h + q + "a" + candidate + "#" * k + "b" + ending * close
        at = text.find(ending, h + 1)
        expected = None if at < 0 else (text[h+1:at], at + len(ending))
        check(scan_raw(text) == expected, text)
    # The underscore branch in ProcessDigits permits repeated/trailing '_'.
    # A prefixed integer must start with a digit, and 0_1 is a leading zero.
    count = 0
    for prefix, base, digits in [("0b", 2, "01"), ("0O", 8, "0-7"),
                                  ("0x", 16, "0-9a-fA-F"), ("", 10, "0-9")]:
        pattern = re.compile(f"[{digits}][{digits}_]*" if prefix else "0_*|[1-9][0-9_]*")
        for length in range(5):
            for chars in product("012789aF_", repeat=length):
                body = "".join(chars)
                if not prefix and not body[:1].isdigit():
                    continue
                expect = int(body.replace("_", ""), base) if pattern.fullmatch(body) else None
                check(integer(prefix + body) == expect, prefix + body)
                count += 1
    print(f"[PASS] raw quote/hash runs and {count} radix/separator cases")


def pratt_chain(chain, levels):
    """Ordinary infix fragment. Return tree and nonassociativity diagnostic bit."""
    index, diagnosed = 0, False

    def expression(previous):
        nonlocal index, diagnosed
        lhs = index
        while index < len(chain):
            token = chain[index]
            a, b = levels.get(previous, 0), levels[token]
            if a > b:
                break
            if a == b and previous is not None:
                diagnosed |= b in NONASSOC
                if token not in RIGHT:
                    break
            op = index
            index += 1
            rhs = expression(token)
            lhs = (op, lhs, rhs)
        return lhs

    tree = expression(None)
    check(index == len(chain), chain)
    return tree, diagnosed


def precedence_oracle(chain, levels, lo, hi):
    """Split at the weakest link, selecting the root by associativity."""
    if lo == hi:
        return lo, False
    weakest = min(map(levels.get, chain[lo:hi]))
    matches = [i for i in range(lo, hi) if levels[chain[i]] == weakest]
    root = matches[0] if chain[matches[0]] in RIGHT else matches[-1]
    left, dl = precedence_oracle(chain, levels, lo, root)
    right, dr = precedence_oracle(chain, levels, root+1, hi)
    return (root, left, right), dl or dr or (len(matches) > 1 and weakest in NONASSOC)


def speculate(tokens, closer, newline, levels):
    """Speculative ParseRefExpr after the identifier, cursor on '<'.

    R is a reference, P a primitive. Nested lists are well formed in this
    fragment. Return the committed cursor and diagnostics, or the checkpoint.
    """
    pos = 0
    diagnostics = []

    def skip(kind):
        nonlocal pos
        if pos < len(tokens) and tokens[pos] == kind:
            pos += 1
            return True
        return False

    def args():
        if not skip("<"):
            return None
        refs = []
        if skip(">"):
            diagnostics.append("empty")
            return refs
        while True:
            if skip("P"):
                refs.append(False)
            elif skip("R"):
                nested = args()
                refs.append(nested is None or all(nested))
            else:
                diagnostics.append("type")
                return None
            if not skip(",") or tokens[pos:pos+1] == (">",):
                break
        if not skip(">"):
            diagnostics.append("close")
            return None
        return refs

    saved = pos, tuple(diagnostics)
    types = args()
    if types is None:
        return saved
    if closer and len(types) > 1 and all(types):
        follow = tokens[pos]
        if follow != closer:
            if newline and follow in {"LCURL", "QUEST", "LPAREN", "LSQUARE", "SUB"}:
                return saved
            if (follow not in {"LPAREN", "LSQUARE", "COMMA", "DOT", "LCURL", "combined"}
                    and not levels.get(follow, 0)):
                return saved
    return pos, tuple(diagnostics)


def parser_checks():
    levels = operators()
    # IS/AS have a type RHS. Their level and tie class are checked in operators().
    binary = set(levels) - {"IS", "AS"}
    for chain in product(binary, repeat=3):
        check(pratt_chain(chain, levels) == precedence_oracle(chain, levels, 0, 3), chain)
    print(f"[PASS] {len(levels)} operators, {len(binary)**3} infix chains vs weakest-link oracle")
    # Generate by grammar with independently labelled ambiguity. Test legal
    # followers even for single arguments, where the guard must be bypassed.
    types = {"R": True, "P": False, "R<R>": True, "R<P>": False, "R<R<R>>": True}
    followers = set(levels) | {"ID", "END", "RPAREN", "RSQUARE", "DOT", "COMMA",
                               "LPAREN", "LSQUARE", "LCURL", "combined"}
    count = 0
    for closer, nl, follower in product((None, "RPAREN", "RSQUARE"), (False, True), followers):
        legal = {k for k, v in levels.items() if v}
        legal.update({closer, "DOT", "COMMA", "LPAREN", "LSQUARE", "LCURL", "combined"})
        if nl:
            legal -= {"LCURL", "QUEST", "LPAREN", "LSQUARE", "SUB"}
        for n in (1, 2):
            for group in product(types, repeat=n):
                for trailing in ("", ","):
                    body = "<" + ",".join(group) + trailing + ">"
                    ambiguous = closer and n > 1 and all(types[t] for t in group)
                    commit = not ambiguous or follower in legal
                    tokens = (*body, follower)
                    got = speculate(tokens, closer, nl, levels)
                    check(got == (len(body) if commit else 0, ()), (tokens, closer, nl, got))
                    count += 1
        for body in ("<", "<R", "<R,P", "<P,", "<,"):
            check(speculate((*body, follower), closer, nl, levels) == (0, ()), body)
        check(speculate(("<", ">", follower), closer, nl, levels) == (2, ("empty",)), "<>")
    print(f"[PASS] {count} generic follower cases, missing '>' rollback, diagnosed '<>' commit")


def quote_parts(tokens, escapes):
    """ParseQuoteTokens, normalized to consume each closing ')' on arrival.

    Input starts just after the outer '('. Parenthesized expressions are
    opaque balanced token streams. Malformed expressions are outside scope.
    """
    parts, literals = [], []
    depth, i = 1, 0

    def flush():
        if literals:
            parts.append(("literal", tuple(literals)))
            literals.clear()

    while i < len(tokens):
        t = tokens[i]
        i += 1
        if t == "\\":
            if i == len(tokens) or tokens[i] not in escapes:
                return None
            literals.append(tokens[i])
            i += 1
        elif t == "$id":
            flush()
            parts.append(("ref", "id"))
        elif t == "$":
            if tokens[i:i+1] != ("(",):
                return None
            flush()
            i += 1
            begin, inner = i, 1
            while inner and i < len(tokens):
                inner += (tokens[i] == "(") - (tokens[i] == ")")
                i += 1
            if inner or i == begin + 1:
                return None
            parts.append(("expr", tokens[begin:i-1]))
        else:
            depth += (t == "(") - (t == ")")
            if depth == 0:
                flush()
                return parts, i
            literals.append(t)
    return None


def quote_checks():
    # Compare both lists of escapable token kinds, including DOLLAR_IDENTIFIER.
    groups = []
    for path in ("lex/src/Tokens.cj", "macro/src/MacroCommon.cj"):
        body = source(path).split("func GetEscapeTokenKinds()", 1)[1].split("}", 1)[0]
        groups.append(set(re.findall(r"TokenKind\.(\w+)", body)))
    spellings = {"AT": "@", "DOLLAR": "$", "LPAREN": "(", "RPAREN": ")", "DOLLAR_IDENTIFIER": "$id"}
    check(groups[0] == groups[1] == set(spellings), groups)
    escapes = set(spellings.values())
    # Compose independently labelled pieces, with boundaries on both sides
    # of every interpolation. Check empty runs and adjacent splices as well.
    chunks = [(("x",), ("x",)), (("(", "x", ")"), ("(", "x", ")")),
              (("$id",), ("REF",)), (("$", "(", "(", "x", ")", ")"), ("EXPR",))]
    chunks += [(("\\", k), (k,)) for k in escapes]
    count = 0
    for group in product(chunks, repeat=4):
        body = sum((g[0] for g in group), ())
        expected = sum((g[1] for g in group), ())
        parsed = quote_parts((*body, ")", "tail"), escapes)
        check(parsed is not None and parsed[1] == len(body) + 1, body)
        out, prev = [], None
        for kind, value in parsed[0]:
            if kind == "literal":
                check(value and prev != kind, parsed)
                out.extend(value)
            elif kind == "ref":
                check(value == "id", parsed)
                out.append("REF")
            else:
                check(value == ("(", "x", ")"), parsed)
                out.append("EXPR")
            prev = kind
        check(tuple(out) == expected, (body, out))
        count += 1
    for broken in [("(", ")"), ("$", "(", "x", ")"), ("\\", ")"), ("$", ")"), ("\\",)]:
        check(quote_parts(broken, escapes) is None, broken)
    print(f"[PASS] {count} quote/splice streams, escape sets, malformed tails")


# Formatter fragment with one canonical spelling per token. Position, indentation
# and horizontal whitespace are erased. Raw payloads are checked separately.
VOCAB = {
    "IDENTIFIER": "x", "INTEGER_LITERAL": "7", "ADD": "+", "MUL": "*",
    "LPAREN": "(", "RPAREN": ")", "LSQUARE": "[", "RSQUARE": "]",
    "AT": "@", "DOLLAR_IDENTIFIER": "$id", "COMMA": ",", "SEMI": ";",
    "LCURL": "{", "RCURL": "}", "NL": "\n", "STRING_LITERAL": '"s"',
    "MULTILINE_RAW_STRING": '##"a"#b"##',
}
LEXEME = re.compile(r' +|\$?[a-z][a-z0-9]*|[0-9]+|\+\+|\*\*|"[^"]*"|.')
KINDS = {v: k for k, v in VOCAB.items()}


def relex(text):
    i, kinds = 0, []
    while i < len(text):
        if text[i] == "#":
            raw = scan_raw(text[i:])
            if raw is None:
                raise AssertionError(text)
            end = i + raw[1]
        elif text[i] == "\n":
            end = i + 1
        else:
            end = LEXEME.match(text, i).end()
        spelling = text[i:end]
        if not spelling.startswith(" "):
            kinds.append(KINDS.get(spelling, "unexpected:" + spelling))
        i = end
    return tuple(kinds)


def format_raw(value, h):
    delimiter = "#" * h + '"'
    return delimiter + value + delimiter[::-1]


def formatter_checks():
    common = source("macro/src/MacroCommon.cj")
    after, before = [set(re.findall(r"noSpace" + side + r"\.add\(TokenKind\.(\w+)\)", common))
                     for side in ("After", "Before")]
    check(after and before, "missing CheckAddSpace tables")

    def render(stream):
        result = []
        for i, k in enumerate(stream):
            if i and stream[i-1] not in after and k not in before:
                result.append(" ")
            result.append(VOCAB[k])
        return "".join(result)

    for stream in product(VOCAB, repeat=3):
        text = render(stream)
        check(relex(text) == stream, (stream, text))
    # Missing a separator must be observable through maximal munch.
    check(relex("xx") != ("IDENTIFIER", "IDENTIFIER"), "undetected fusion")
    print(f"[PASS] {len(VOCAB)**3} formatter triples modulo indentation")
    print("[NEG] re-lexing caught fused identifiers")

    # A single-quoted raw token may contain a double-quoted closing delimiter.
    original = """#'a"#b'#"""
    payload, end = scan_raw(original)
    check(end == len(original) and payload == 'a"#b', original)
    text = format_raw(payload, 1)
    if scan_raw(text) != (payload, len(text)):
        finding("macro/src/MacroCommon.cj", "getMultiRawStringValue",
                r'return delimiter + "\"" + token.Value() + "\"" + delimiter', (),
                f"getMultiRawStringValue changes {original} to {text}, closing after 'a'")

    # ProcessTokensInQuoteExpr up to the first CreateChildMacroCall dispatch.
    # The splice closes at index 4, so index 5 belongs to literal quote text.
    tokens = ("(", "$", "(", "x", ")", "@", "M", "(", ")", ")")
    parts, end = quote_parts(tokens[1:], set())
    check(parts == [("expr", ("x",)), ("literal", ("@", "M", "(", ")"))]
          and end == len(tokens)-1, parts)
    balance, pending = 0, False
    for i, token in enumerate(tokens):
        if pending and token == "@":
            if balance == 1:
                finding("macro/src/MacroEvaluation.cj", "ProcessTokensInQuoteExpr",
                        "if (inQuoteInterpolation", ("inQuoteInterpolation = true", "balance--"),
                        "quote($(x) @M()) dispatches @M outside the splice. "
                        "The close leaves inQuoteInterpolation set")
            break
        if tokens[i:i+2] == ("$", "("):
            pending = True
        balance += (token == "(") - (token == ")")
        if balance == 0:
            break


def finding(path, symbol, marker, guards, message):
    """Attach a source location only while the corresponding code still exists."""
    text = source(path)
    start = text.index("func " + symbol + "(")
    body = re.split(r"\n\s*(?:private |public |internal )?func ", text[start:], maxsplit=1)[0]
    if marker not in body or not all(guard in body for guard in guards):
        print(f"[REVIEW] changed {path} {symbol}, recheck the witness")
        return
    line = text.count("\n", 0, start + body.index(marker)) + 1
    print(f"[FIND] packages/{path}:{line} {message}")
