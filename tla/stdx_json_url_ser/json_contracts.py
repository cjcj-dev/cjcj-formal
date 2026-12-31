"""Strict single-text contract. Source deviations are exercised separately."""
from collections import deque
from itertools import product
import json
import math
import re
import struct

ATOMS = ("number", "string", "null", "bool")
OPEN = ("[", "{")
CLOSE = ("]", "}")
FRAME = {"T": "root", "T+": "done", "A": "array", "A+": "items",
         "O": "object", "O+": "members"}


def operations(writer, named, limit, mutant=""):
    """JsonWriter.beforeName / beforeValue and closing guards."""
    top = writer[-1]
    values = ATOMS + (OPEN if len(writer) < limit or mutant == "depth" else ())
    if top == "T" or named:
        return values
    if top in ("A", "A+"):
        return values + ("]",)
    if top in ("O", "O+"):
        if top == "O" and mutant == "unnamed":
            return ("name", "}", "null")
        return ("name", "}")
    return ()


def write(writer, token):
    if token in CLOSE:
        return writer[:-1]
    parent = writer[:-1] + (writer[-1][0] + "+",)
    return parent + {"[": ("A",), "{": ("O",)}.get(token, ())


def read(reader, token, comma, limit, trailing=False):
    """One reader step. A comma obligates an item or name on the next peek."""
    top = reader[-1]
    if comma:
        top = {"members": "key", "items": "item"}.get(top, "invalid")
    rest = reader[:-1]
    if token == "name" and top in ("object", "key"):
        return rest + ("value",)
    if token == "}" and (top in ("object", "members") or (trailing and top == "key")):
        return rest
    if token == "]" and top in ("array", "items"):
        return rest
    if top in ("root", "array", "item", "value"):
        parent = rest + ({"root": "done", "value": "members"}.get(top, "items"),)
        if token in ATOMS:
            return parent
        if token in OPEN and len(reader) < limit:
            return parent + ("array" if token == "[" else "object",)
    raise ValueError((top, token, comma))


def bfs(limit, mutant=""):
    initial = (("T",), False, ("root",), None, False)
    queue = deque([initial])
    seen = {initial}
    completed = False
    while queue:
        writer, named, reader, token, comma = queue.popleft()
        expected = tuple(FRAME[f] for f in writer)
        if named:
            expected = expected[:-1] + ("value",)
        if reader != expected or not 1 <= len(reader) <= limit:
            raise AssertionError((writer, named, reader))
        if token is None:
            options = operations(writer, named, limit, mutant)
            if not options:
                if reader != ("done",):
                    raise AssertionError("stuck before end of text")
                completed = True
            successors = []
            for op in options:
                sep = ((writer[-1] == "A+" and op != "]") or
                       (writer[-1] == "O+" and op == "name"))
                successors.append((writer, named, reader, op, sep and mutant != "comma"))
        else:
            new = read(reader, token, comma, limit)
            successors = [(write(writer, token), token == "name", new, None, False)]
        for state in successors:
            if state not in seen:
                seen.add(state)
                queue.append(state)
    if not completed:
        raise AssertionError("no completed text")
    return len(seen)


# parseNumberSystem restricted to the RFC 8259 decimal grammar. Prefixes
# such as 0b and 0x are explicit stdx extensions, outside this contract.
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
DFA = {
    "start": {"-": "minus", "0": "zero", "digit": "int"},
    "minus": {"0": "zero", "digit": "int"},
    "zero": {".": "dot", "e": "exp"},
    "int": {"0": "int", "digit": "int", ".": "dot", "e": "exp"},
    "dot": {"0": "frac", "digit": "frac"},
    "frac": {"0": "frac", "digit": "frac", "e": "exp"},
    "exp": {"+": "sign", "-": "sign", "0": "power", "digit": "power"},
    "sign": {"0": "power", "digit": "power"},
    "power": {"0": "power", "digit": "power"},
}


def number(text):
    state = "start"
    for c in text:
        key = "digit" if "1" <= c <= "9" else "e" if c == "E" else c
        if key not in DFA[state]:
            return False
        state = DFA[state][key]
    return state in ("zero", "int", "frac", "power")


def quoted(text, pos):
    # parseJsonRawString / handleEscape. Model the Rune scalar policy.
    escapes = dict(zip('"\\/bfnrt', '"\\/\b\f\n\r\t'))

    def unit(i):
        if not re.fullmatch("[0-9a-fA-F]{4}", text[i:i+4]):
            raise ValueError("hex")
        return int(text[i:i+4], 16)

    chars = []
    while pos < len(text):
        c = text[pos]
        pos += 1
        if c == '"':
            return "".join(chars), pos
        if c == "\\":
            if pos >= len(text):
                raise ValueError("short escape")
            esc = text[pos]
            pos += 1
            if esc in escapes:
                chars.append(escapes[esc])
                continue
            if esc != "u":
                raise ValueError("escape")
            cp = unit(pos)
            pos += 4
            if 0xD800 <= cp <= 0xDBFF:
                if text[pos:pos+2] != "\\u":
                    raise ValueError("missing low surrogate")
                low = unit(pos+2)
                if not 0xDC00 <= low <= 0xDFFF:
                    raise ValueError("low surrogate")
                cp = 0x10000 + (((cp & 1023) << 10) | (low & 1023))
                pos += 6
            c = chr(cp)
        elif ord(c) < 32:
            raise ValueError("unescaped control")
        if 0xD800 <= ord(c) <= 0xDFFF:
            raise ValueError("lone surrogate")
        chars.append(c)
    raise ValueError("unterminated string")


def lex(text):
    pos = 0
    delimiters = " \t\r\n[]{}:,"
    while pos < len(text):
        start = pos
        c = text[pos]
        pos += 1
        if c in " \t\r\n":
            continue
        if c in "[]{}:,":
            yield c
        elif c == '"':
            _, pos = quoted(text, pos)
            yield "string"
        else:
            while pos < len(text) and text[pos] not in delimiters:
                pos += 1
            word = text[start:pos]
            if word in ("true", "false"):
                yield "bool"
            elif word == "null":
                yield "null"
            elif number(word):
                yield "number"
            else:
                raise ValueError(word)


def accepts(text, limit=101, trailing=False):
    tokens = lex(text)
    stack, comma = ("root",), False
    try:
        for token in tokens:
            if token == ",":
                if comma or stack[-1] not in ("members", "items"):
                    return False
                comma = True
                continue
            if token == "string" and stack[-1] in ("members", "object"):
                if next(tokens, None) != ":":
                    return False
                token = "name"
            stack = read(stack, token, comma, limit, trailing)
            comma = False
    except ValueError:
        return False
    return stack == ("done",) and not comma


def format_number(x):
    if type(x) is int:
        n = -(x + 1) + 1 if x < 0 else x
        digits = []
        while True:
            n, d = divmod(n, 10)
            digits.append(chr(48 + d))
            if not n:
                return ("-" if x < 0 else "") + "".join(reversed(digits))
    if not math.isfinite(x):
        raise ValueError("nonfinite")
    short = format(x, ".15g")
    if float(short).hex() != x.hex():
        return format(x, ".17g")
    return short


def check_json(limit):
    count = bfs(limit)
    for mutation in ("unnamed", "depth", "comma"):
        try:
            bfs(limit, mutation)
        except ValueError as err:
            print(f"[NEG] JSON {mutation} rejected {err}")
        else:
            raise AssertionError(mutation)

    for size in range(7):
        for chars in product("01+-.e", repeat=size):
            word = "".join(chars)
            if number(word) != bool(NUMBER.fullmatch(word)):
                raise AssertionError(word)
    for x in [-(1 << 63), (1 << 63)-1, *range(-1000, 1001)]:
        if format_number(x) != str(x):
            raise AssertionError(x)
    # Sample each binary64 exponent, both signs, including subnormals.
    for exponent, mantissa, sign in product(range(2047), (0, 1, (1 << 52)-1), (0, 1)):
        raw = ((sign << 63) | (exponent << 52) | mantissa).to_bytes(8, "big")
        x = struct.unpack(">d", raw)[0]
        spelling = format_number(x)
        if not number(spelling) or float(spelling).hex() != x.hex() or len(spelling) >= 32:
            raise AssertionError((x, spelling))
    for x in (math.nan, math.inf, -math.inf):
        try:
            format_number(x)
        except ValueError:
            continue
        raise AssertionError("nonfinite accepted")
    for cp in (0, 31, 34, 92, 0xD7FF, 0xE000, 0xFFFF, 0x10000, 0x1D11E, 0x10FFFF):
        text = json.dumps(chr(cp))
        if quoted(text, 1) != (chr(cp), len(text)):
            raise AssertionError(text)
    good = [' { "a" : [true, false,null, {"x":-0.25E+2} ] }\n', '""', '[]', '{}', '0']
    bad = ['', '1 2', 'truex', '[1,]', '[,]', '[1 2]', '[}', '{null}', '{"x"}',
           '{"x":}', '{"x":0,}', '{"x":0 "k":1}', '0x10', '01', '-.1', '1e+', '1.',
           '"\n"', '"', r'"\q"', r'"\u123"', r'"\uD800"', r'"\uDEAD"', r'"\uD800\u0000"']
    for text in good + bad:
        if accepts(text) != (text in good):
            raise AssertionError(text)
    for depth in (99, 100, 101):
        doc = "[" * depth + "0" + "]" * depth
        if accepts(doc) != (depth <= 100) or accepts(doc, 100) != (depth <= 99):
            raise AssertionError(depth)
    if accepts('{"x":0,}', trailing=True):
        print('[FIND] src/stdx/encoding/json/stream/json_reader.cj:155 '
              'peek accepts } in PEEK_STATE_NAME after a comma (line 76), allowing {"x":0,}.')
    if "null" in operations(("T+", "O"), False, limit, "unnamed"):
        print('[FIND] src/stdx/encoding/json/stream/json_writer.cj:197 '
              'beforeValue accepts EmptyObject. startObject/writeNullValue/endObject emits {null}.')
    print(f"[PASS] JSON BFS {count} states, lexer, depth, integer and binary64 formatting")
    return count
