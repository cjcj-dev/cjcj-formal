"""Check selected executable expressions and locate concrete source witnesses.
This is a partial transcription, not a Cangjie compiler or a full parser.
"""

import ast
import base64
import json
import operator
import re
from itertools import product

import z3

from stdx_source import byte, capture, escape_map, require, tables


def ordered(code, *terms):
    cursor = 0
    for term in terms:
        where = code.find(term, cursor)
        require(where >= 0, f"source binding missing or out of order: {term}")
        cursor = where + len(term)


def function(code, name):
    start = code.index("func " + name + "(")
    end = code.index("\n    }", start)
    return code[start:end]


def bindings(s):
    ordered(
        s["actors/actors"],
        "startActorLoop(mailbox)",
        "spawn {",
        "hasPendingCancellation",
        "mailbox.remove(timeout: Duration.Zero)",
        "f()",
        "return",
        "mailbox.remove(timeout: Duration.second)",
        "f()",
        "mailbox.add((this, fut.execute)",
        "threadHandle.cancel()",
    )
    ordered(
        s["actors/mailbox"],
        "priority <= 0 || priority > MAX_MAILBOX_PRIORITY",
        "queue.add(item)",
        "queue.tryRemove()",
        "queue.remove(timeout)",
    )
    ordered(
        s["actors/priority_queue"],
        "queuePool[priority - 1].add(item)",
        "semaphore.signal()",
        "semaphore.wait(timeout)",
        "for (i in 0..numOfPriorities)",
        "index = i",
        "queuePool[index].remove()",
    )
    ordered(
        s["actors/actor_future"],
        "func execute()",
        "Okay(closure())",
        "Exc(e)",
        "Err(e)",
        "synchronized(mtx)",
        "this.result = outcome",
        "isReady.store(true)",
        "cond.notifyAll()",
    )
    ordered(
        s["syntax/parser"],
        "if (!refreshPos)",
        "startIndex < tokens.size && tokens.get",
        "if (startIndex < tokens.size)",
        "tokens.get(startIndex).pos.line",
    )
    ordered(
        s["syntax/public_parse_apis"],
        "set.contains(pos.fileID)",
        "set.add(curFileId)",
        "cur.column > pos.column",
        "cur.moveString(token.value)",
        "if (tokens.size == 0)",
        "!refreshPos && !checkPos(tokens)",
    )
    ordered(
        s["syntax/syntax_tree_node"],
        "func toTokens()",
        "nodePos.begin",
        "nodeImpl.flatter()",
        "TokenKind.ILLEGAL",
        "offset.moveNode(tk)",
        "continue",
        "token.addPosition(startPos + offset)",
    )
    ordered(
        s["syntax/offset"],
        'str.replace("\\r\\n", "\\n")',
        "toRuneArray().size + 1",
        "str.toRuneArray().size",
        "this.line += Int32(rt.repeat)",
        "this.column = 1",
    )
    ordered(
        s["log/logger"],
        "this.level <= level",
        "if (this.enabled(level))",
        "log(record)",
        "if (this.enabled(level))",
        "message()",
        "log(record)",
    )
    ordered(
        s["logger/common_logger"],
        "_attrs.clone()",
        "attrs.add(all: record.attrs)",
        "synchronized(_state.ioLock)",
        "if (_state.closed.load())",
        "case LogStyle.TEXT",
        "case LogStyle.JSON",
        'lw.writeKey("level")',
        'lw.writeKey("msg")',
        "writeAttrs(lw, record.attrs)",
        "lw.writeKey(key)",
        "lw.writeValue(value)",
    )
    ordered(
        s["logger/json_logger"],
        "func writeString",
        "jw.writeValue(v)",
        "func writeKey",
        "jw.writeName(v)",
        "jw.writeWrap()",
        "jw.flush()",
    )
    ordered(s["encoding/json/stream/json_writer"], "func writeName", "beforeName()", "name.toJson(this)")
    ordered(
        s["logger/text_logger"],
        "func writeString",
        "quotedReplace(bo, v)",
        "func writeKey",
        "needsQuoting(v)",
        "quotedReplace(bo, v)",
        "bo.writeByte(b':')",
        "bo.writeByte(b'=')",
        "func beforeName",
        "bo.writeByte(b',')",
        "bo.writeByte(b' ')",
    )
    ordered(
        s["effect/common"],
        "func perf<",
        "var i = rest.size",
        "i--",
        "rest[i].tryHandle",
        "frame.second",
        "frame.first",
        "maybeFrame = frame.parent",
        "cmd.defaultImpl()",
    )
    ordered(
        s["effect/immediate"],
        "let oldFrame = box.ref",
        "box.ref = frame.parent",
        "this.h(cmd)",
        "case Exc(e) => throw e",
        "case Err(e) => throw e",
        "finally",
        "box.ref = oldFrame",
        "box.ref = this",
        "fn()",
        "finally",
        "box.ref = previous",
        "this.finalizer()",
    )
    ordered(
        s["string_intern/intern_string"],
        "poolRef.compareAndSwap(None,",
        "capacity <= 0",
        "strMaxLength <= 0",
    )
    ordered(
        s["string_intern/intern_string_pool"],
        "spoolChunkSize: 1",
        "value.size > _maxLength",
        "_cache.putObjectIfAbsent(value, value)",
        "tmp.clone()",
        "_cache.putObjectIfAbsent(str, str)",
    )
    ordered(
        s["string_intern/base_memory_cache"],
        "func putIfAbsent",
        "synchronized(lock)",
        "get(key)",
        "return cobjOp",
        "put(cobj)",
    )
    ordered(
        s["string_intern/base_double_linked_list_memory_cache"],
        "popLast()",
        "spoolIfNeeded()",
        "size > config.maxObjects",
        "min(size - 1, max(overflow",
        "release(chunkSize)",
    )
    print("[source] queue, publication, parser, logging, handler and cache bindings verified")


def expression(text):
    """Compile the small bit-expression grammar of the actual codec assignments."""
    ops = {
        ast.BitOr: operator.or_,
        ast.BitAnd: operator.and_,
        ast.LShift: operator.lshift,
        ast.RShift: operator.rshift,
    }

    def build(node):
        if isinstance(node, ast.Name):
            return lambda env: env[node.id]
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return lambda env: node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            fn, a, b = ops[type(node.op)], build(node.left), build(node.right)
            return lambda env: fn(a(env), b(env))
        raise ValueError(f"unsupported codec expression {text}")

    return build(ast.parse(text, mode="eval").body)


def codecs(src):
    lut = tables(src)
    alphabet, dec = lut["base64"]
    digits, hx = lut["hex"]
    standard = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    require(alphabet == standard + b"=" and digits == b"0123456789abcdef", "encoding alphabets")
    for b in range(256):
        require(dec[b] == (standard.index(b) if b in standard else 255), f"base64 byte {b}")
        ref = int(chr(b), 16) if b in digits + b"ABCDEF" else (254 if b in b" \t\r\n" else 255)
        require(hx[b] == ref, f"hex byte {b}")
    code = src["encoding/base64/base64_string"]
    enc = [expression(x) for x in re.findall(r"= alphabet\[(.+)\]", code)]
    unpack = [expression(x) for x in re.findall(r"output\[outIdx.*?\] = (.+)", code)]
    require(len(enc) == 9 and len(unpack) == 6, "base64 assignment count")
    ordered(
        code,
        "(n & 3) != 0",
        "(t0 | t1) & 0xC0u8",
        "c3 == b'='",
        "c2 == b'='",
        "t1 & 0x0Fu8",
        "t2 & 0xC3u8",
        "(t2 | t3) & 0xC0u8",
        "(d0 | d1 | d2 | d3) & 0xC0u8",
        "padding < 2",
        "padding == 0",
    )
    for length in range(1, 4):
        for data in product([0, 1, 3, 15, 16, 63, 64, 127, 128, 254, 255], repeat=length):
            env = dict(zip(("s1", "s2", "s3"), data), last=data[-1])
            rules = {1: enc[4:6], 2: enc[6:], 3: enc[:4]}[length]
            wire = bytes(alphabet[f(env)] for f in rules) + b"=" * (3 - length)
            require(wire == base64.b64encode(bytes(data)), f"encode {data}")
            for prefix, rules in [("t", unpack[3:]), ("d", unpack[:3])]:
                if prefix == "d" and length != 3:
                    continue
                sextets = {prefix + str(i): dec[x] if x != 61 else 0 for i, x in enumerate(wire)}
                require(tuple(f(sextets) & 255 for f in rules[:length]) == data, f"decode {wire}")
    hexcode = src["encoding/hex/hex_string"]
    pairs = [expression(x) for x in re.findall(r"out\[outIdx.*?\] = (.+)", hexcode)]
    require(len(pairs) == 6, "hex assignment count")
    ordered(
        hexcode,
        "d6 | d7) >= 16u8",
        "(d0 | d1) & 0xF0u8",
        "d != HEX_WHITESPACE",
        "haveHigh || outIdx == 0",
        "out[0..outIdx]",
    )
    for b in range(256):
        raw = bytes([b, b ^ 85, b ^ 170, b ^ 255])
        inp = raw.hex().encode()
        env = {f"d{i}": hx[x] for i, x in enumerate(inp)}
        env.update(high=b >> 4, d=b & 15)
        require(bytes(f(env) for f in pairs) == raw + bytes([b, b]), "hex fast/scalar")
    print("[source] codec LUTs, quartet, tail and hex packing expressions passed differential tests")


def syntax(src):
    creator = src["syntax/syntax_node_impl_creator"]
    decl = function(creator, "binaryOpPrecedence")
    ops = {}
    for cases, power in re.findall(r"case (.+?) => (\d+)", decl):
        for name in re.findall(r"BinaryOpKind\.(\w+)", cases):
            ops[name] = int(power)
    ordered(
        function(creator, "needsBinaryParens"),
        "childPrec < parentPrec",
        "childPrec == parentPrec",
        "BinaryOpKind.Exp | BinaryOpKind.Coalescing => return !isRhs",
        "case _ => return isRhs",
    )
    names = ["Add", "Sub", "Mul", "Div", "Mod", "Exp"]

    def tree(text):
        return ast.dump(ast.parse(text, mode="eval"))

    for parent, child, right in product(names, names, [False, True]):

        def token(name):
            return capture("case " + name + r'Token => "(.+)"', src["syntax/syntax_node_kind"])

        p, c = token(parent), token(child)
        nested = f"y {c} z" if right else f"x {c} y"

        def render(group, nested=nested, p=p, right=right):
            inner = "(" + nested + ")" if group else nested
            return f"x {p} " + inner if right else inner + f" {p} z"

        group = ops[child] < ops[parent] or (ops[child] == ops[parent] and (right != (parent == "Exp")))
        require(tree(render(group)) == tree(render(True)), f"changed grouping {render(group)}")
    # Reference scanner over rune strings, including normalized CRLF and trailing lines.
    for parts in product(["", "a", "名", "\r\n", "\n", "  ", "\t", "字\n名"], repeat=3):
        line, col = 1, 1
        for part in parts:
            chunks = part.replace("\r\n", "\n").split("\n")
            line += len(chunks) - 1
            col = (col if len(chunks) == 1 else 1) + len(chunks[-1])
        text = "".join(parts).replace("\r\n", "\n")
        require((line, col) == (text.count("\n") + 1, len(text) - text.rfind("\n")), "offset fold")
    print("[source] 72 binary trees reparsed, 512 rune/CRLF offset folds checked")


def logging(src):
    levels = {k: int(v, 0) for k, v in re.findall(r'LogLevel\("(\w+)", ([-\w]+)\)', src["log/log_level"])}
    names = ["ALL", "TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL", "OFF"]
    for i, a in enumerate(names):
        for j, b in enumerate(names[1:-1], 1):
            require((levels[a] <= levels[b]) == (i <= j), "level order")
    for f in ["logger/str_ext", "encoding/json/stream/string_serialize"]:
        code = src[f]
        short = escape_map(code)
        alphabet = capture(r'let hex = "(.+?)"', code).encode()
        ordered(code, "for (i in 0..32)", "[127] = ")

        def quote(text, short=short, alphabet=alphabet):
            out = bytearray(b'"')
            for b in text.encode():
                if b in short:
                    out.extend([92, short[b]])
                elif b < 32 or b == 127:
                    out.extend(b"\\u00" + bytes([alphabet[b >> 4], alphabet[b & 15]]))
                else:
                    out.append(b)
            return bytes(out) + b'"'

        for text in [chr(i) + "中" for i in range(128)] + ["a" * 4095 + '\n"\\\x00😃']:
            record = b"{" + quote(text) + b":" + quote(text) + b"}\n"
            require(json.loads(record) == {text: text} and record.count(b"\n") == 1, f)
    print("[source] 48 level pairs and 258 quoted key/value round trips passed")


def witness(conditions, observable):
    """Solve a source counterexample separately from the positive proof envelope."""
    s = z3.Solver()
    s.set(timeout=15000)
    s.add(*conditions)
    result = s.check()
    require(result != z3.unknown, s.reason_unknown())
    if result == z3.sat:
        return tuple(s.model().eval(term, model_completion=True).as_long() for term in observable)
    return None


def bad_key(code):
    # needsQuoting omits a backslash from its test. Derive the ordinary byte
    # delimiters the predicate checks, then search for an unquoted field join.
    checked = [byte(t) for t in re.findall(r"b == (b'.+?')", code)]
    join, bind = z3.Ints("join bind")
    cond = [join == ord(","), bind == ord(":")]
    for c in (join, bind):
        cond += [c >= 32, c < 127, c != 34, c != 92] + [c != x for x in checked]
    return witness(cond, (join, bind))


def findings(src, root):
    """Report only when the relevant source path still matches the witness."""
    count = 0

    def report(key, offset, reason, tag="UNSOUND"):
        nonlocal count
        line = src[key].count("\n", 0, offset) + 1
        print(f"[FIND-{tag}] src/stdx/{key}.cj:{line} {reason}")
        count += 1

    def at(key, term, reason, within=None, tag="UNSOUND"):
        text = src[key]
        block = function(text, within) if within else text
        report(key, text.index(block) + block.index(term), reason, tag)

    # Documented zero-timeout semantics differ from tests/backports/wave18b_actors_internal_test.cj.
    key = "actors/actor_future"
    guide = root / "doc/libs_stdx_en/actors/actors_package_api/actors_package_classes.md"
    if (
        guide.is_file()
        and "set to zero, it means there is no time limit" in guide.read_text()
        and re.search(r"if \(timeout <= Duration.Zero\) \{\s*return None", src[key])
    ):
        at(
            key,
            "timeout <= Duration.Zero",
            "API guide mismatch. Pending get(Zero) polls and returns None "
            "as tested, although the guide promises unlimited waiting.",
        )
    # A callback can submit work to the same dispatcher without waiting on a future.
    key = "actors/mailbox"
    cap = int(capture(r"DEFAULT_MAILBOX_CAPACITY = (\d+)", src[key]))
    if "queue.add(item)" in src[key] and "mailbox.add((this, fut.execute)" in src["actors/actors"]:
        at(
            key,
            "queue.add(item)",
            f"Progress hazard. A running closure posting {cap + 1} callbacks to "
            f"its own initially empty FIFO blocks on post {cap + 1}. Only this worker can free a slot.",
        )

    tr = "syntax/syntax_node_impl_translator"
    impl = src[tr]
    unary = function(impl, "transUnaryExpr").split("let operandPropInfo")[0]
    if (
        "lp.offset.move" not in unary
        and "lp.moveOffset" not in unary
        and "cur++" in function(impl, "consume")
    ):
        at(
            tr,
            "let operandPropInfo",
            "UnaryExpr(-x) places x at column 1 instead of 2. "
            "consume advances the index but leaves the operator width out of the offset.",
            "transUnaryExpr",
        )
    ref = function(impl, "transSymbolRef")
    parser = src["syntax/parser_impl"]
    if (
        'case "this" =>' in parser
        and 'case "super" =>' in parser
        and 'var name = ""' in ref
        and "ThisToken" not in ref
        and "SuperToken" not in ref
    ):
        at(
            tr,
            "lp.lookAndConsume(SyntaxNodeKind.IdentToken)",
            "RefExpr for this/super uses keyword terminals. SymbolRef keeps an empty name and (0,0) "
            "identifier position (parser_impl.cj transRefExpr).",
            "transSymbolRef",
        )
    quoted = function(impl, "transStringLitConstExpr")
    if (
        "builder.buildTripleQuote(isSingle)" in parser
        and "TripleSingleQuoteToken" not in quoted
        and "var isSingleQuote = false" in quoted
    ):
        at(
            tr,
            "case SyntaxNodeKind.SingleQuoteToken",
            "Parsed triple single quotes lose isSingleQuote "
            "because only a one-character quote sets the flag.",
            "transStringLitConstExpr",
        )
    # Known full-spelling vs token.value difference, independent of downstream FFI decisions.
    key = "syntax/public_parse_apis"
    if (
        "cur.moveString(token.value)" in src[key]
        and "Token(tokenKind, strVal)" in src["syntax/syntax_tree_node"]
    ):
        body = "x"
        next_col = z3.Int("nextCol")
        end = 1 + len(json.dumps(body))
        overlap = witness([next_col >= 1 + len(body), next_col < end], (next_col,))
        if overlap:
            at(
                key,
                "cur.moveString(token.value)",
                'checkPos accepts an overlap. A string token "x" '
                f"at column 1 ends at {end}, but a second token at {overlap[0]} passes this guard.",
            )
    key = "syntax/syntax_tree_node"
    if (
        "this.addPosition(0, pos.line, pos.column)" in src[key]
        and 'FileInfos("", "")' in src["syntax/parser"]
    ):
        at(
            key,
            "this.addPosition(0, pos.line, pos.column)",
            "Token provenance is lost. parseTokens(refreshPos: false) of identifier x in file 7 "
            "followed by toTokens emits file 0 under a file-ID round-trip contract.",
        )
    # Group identical byte/rune mistakes by file, with an exact location for every site.
    width = re.compile(
        r"\b(?:(?:name|aliasName|identifier|id)|(?:texts|prefixes|packageNameIdentifiers|"
        r"featureNameIdentifiers_)\[i\])\.size\b"
    )
    for key in [
        "syntax/expr",
        "syntax/decl",
        "syntax/syntax_tree_node",
        "syntax/package",
        "syntax/type_annotation",
    ]:
        hits = list(width.finditer(src[key]))
        if hits and "toRuneArray().size" in src["syntax/offset"]:
            more = ", ".join(
                f"{key.split('/')[-1]}.cj:{src[key].count(chr(10), 0, m.start()) + 1}" for m in hits[1:]
            )
            report(
                key,
                hits[0].start(),
                "Range width uses bytes while Offset counts runes. "
                "名 advances 3 columns instead of 1." + (" Also " + more if more else ""),
            )
    creator = "syntax/syntax_node_impl_creator"
    for name, term, actual, intended in [
        ("createUnaryExprImpl", "parts.add(operand.nodeImpl)", "-x + y", "-(x + y)"),
        ("createMemberAccessImpl", "ret.add(base.nodeImpl)", "x + y.z", "(x + y).z"),
        ("createSubscriptExprImpl", "ret.add(base.nodeImpl)", "x + y[i]", "(x + y)[i]"),
    ]:
        code = function(src[creator], name)
        if term in code and "ParenExpr" not in code and "BinaryExpr" not in code:
            require(ast.dump(ast.parse(actual)) != ast.dump(ast.parse(intended)), "grouping witness")
            at(creator, term, f"{name} prints {actual} for {intended}, changing the parse tree.", name)
    key = "logger/str_ext"
    quote = src[key].split("func needsQuoting(")[1].split("\n}")[0]
    if bad_key(quote) and "writeLogObject(w, this)" in src["log/log_value"]:

        def render(kvs):
            return "{" + ",".join(f"{k}:{v}" for k, v in kvs) + "}"

        if render([("a:1,b", 2)]) == render([("a", 1), ("b", 2)]):
            at(
                key,
                "b'='",
                'Nested TextLogger keys collide. One key "a:1,b" with value 2 and '
                "two keys a=1,b=2 both emit {a:1,b:2}.",
            )
    key = "logger/common_logger"
    if (
        "tw.writeMessage(record.message)" in src[key]
        and "v.rawData()" in src["logger/text_logger"]
        and "bo.writeByte(b'\\n')" in src["logger/text_logger"]
    ):
        at(
            key,
            "tw.writeMessage(record.message)",
            r"SimpleLogger writes a raw message. Under one-line "
            r'framing, "a\nb" yields two physical lines. TextLogger and JsonLogger escape this input.',
        )
    key = "string_intern/intern_string"
    if re.search(r"String\.withRawData\(value\)\s*\}\s*return raw\s*\}", src[key]):
        # String.withRawData constructs a view. A snapshot instead has its own array.
        buf = z3.Array("input", z3.IntSort(), z3.IntSort())
        old, new = z3.Ints("beforeWrite afterWrite")
        view = z3.Store(buf, 0, new)
        alias = witness([old == buf[0], old >= 65, old < new, new <= 90, view[0] != buf[0]], (old, new))
        if alias:
            a, b = alias
            at(
                key,
                "String.withRawData(value)",
                f"Before pool configuration, intern([{a}]) returns a String "
                f"aliasing the caller array. Changing byte 0 to {b} changes {chr(a)} to {chr(b)}. "
                "The configured path clones on miss.",
            )
    return count
