#!/usr/bin/env python3
"""Check source anchors, bounded reachability, contract proofs and witnesses.

Usage: python3 -B run_compiler_lex_parse_deep.py [--cjcj CHECKOUT]
CJCJ_ROOT sets the default checkout. TLA2TOOLS_JAR and JAVA_HOME override
tool discovery. The compiler is never invoked. [FIND] is a non-blocking
source-level counterexample, independent of the reference model verdict.
"""

import collections
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

sys.dont_write_bytecode = True

import check_lex_parse_smt as smt
from check_lex_parse_smt import (
    ATOM,
    EXPR,
    HERE,
    LEX,
    PARSER,
    UTIL,
    body,
    require,
)


def sources(root):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(
        data["repo"] == "cjcj" and data["suite"] == "tla/compiler_lex_parse_deep",
        "Invalid anchor manifest",
    )
    src = {}
    total = 0
    for a in data["anchors"]:
        path = a["file"]
        require(a["model"] == "LexParseModel" and a["repo"] == "cjcj", path)
        require(re.fullmatch(r"packages/(lex|parse)/src/\w+\.cj", path), path)
        text = (root / path).read_text(encoding="utf-8")
        src[path] = text
        for name in a["symbols"]:
            require(
                re.search(
                    r"\b(?:func|let|var|class|struct|enum)\s+" + re.escape(name) + r"\b", text
                ),
                f"{path} missing {name}",
            )
            total += 1
        for pattern in a.get("patterns", []):
            require(re.search(pattern, text), f"{path} missing {pattern}")
    print(f"[PASS] {len(src)} files, {total} symbol declarations in {root}")
    return src


class State(NamedTuple):
    pc: str
    n: int
    stack: tuple = ()
    depth: int = 0
    hashes: int = 0
    count: int = 0
    nl: bool = False
    op: int = -1
    radix: int = 0
    part: str = "off"

    def rank(self):
        stage = {"number": 5, "scan": 4, "recover": 4, "bind": 4, "parse": 3, "trial": 2, "done": 0}
        trial = self.pc == "trial"
        return (
            self.pc in ("number", "scan"),
            self.count if trial else self.n,
            stage[self.pc],
            self.n if trial else len(self.stack) + self.depth,
        )


CODE = {"root", "hole", "brace"}
WIDTH = {"str": 1, "multi": 3, "J": 2}
RANKS = (0, 1, 2, 10, 14, 16)


def successors(state, fault):
    pc, n, s, d, h, c, nl, op, r, part = state
    top = s[-1] if s else "root"
    if pc == "scan":

        def read(k, stack=s, depth=d, hashes=h, emit=0):
            if k <= n:
                yield State(pc, n - k, stack, depth, hashes, c + emit)

        if not n:
            yield State("parse", c + int(bool(s or h)))
        elif d:
            yield from read(1)
            yield from read(2, depth=d + 1)
            yield from read(2, depth=d - (2 if fault == "comment" else 1))
        elif h:
            yield from read(1)
            yield from read(h + 1 - int(fault == "raw"), hashes=0, emit=int(not s))
        elif top in CODE:
            for k in range(int(fault != "utf8"), 5):
                yield from read(k, emit=int(not s))
            if not s:
                yield State("number", n - 1, count=c, radix=10, part="int")
                yield State("number", n - 1, count=c, radix=10, part="dot")
                if n >= 2:
                    for base in (2, 8, 16):
                        yield State("number", n - 2, count=c, radix=base, part="prefix")
            yield from read(2, depth=1)
            for hashes in (1, 2):
                yield from read(hashes + 1, hashes=hashes)
            for frame, k in WIDTH.items():
                yield from read(k, stack=s + (frame,))
            if s:
                yield from read(1, stack=s + ("brace",))
                yield from read(1, stack=s[:-1])
        else:
            yield from read(1)
            yield from read(2)
            if top != "J" or fault == "hole":
                yield from read(2, stack=s + ("hole",))
            yield from read(3 if top == "multi" else 1, stack=s[:-1], emit=int(len(s) == 1))
    elif pc == "number":
        yield State("scan", n, count=c + 1)
        moves = []
        if part in ("int", "prefix"):
            moves.append((1, "int"))
            if r in (10, 16):
                moves.append((1, "dot"))
        if part in ("dot", "fraction"):
            moves.append((1, "fraction"))
        if part in ("int", "fraction") and (r in (10, 16) or fault == "exponent"):
            moves.append((1, "exp"))
        if part == "exp":
            moves.append((1, "minus"))
        if part in ("exp", "minus", "power"):
            moves.append((1, "power"))
        if part == "int":
            moves.extend([(2, "integerSuffix"), (3, "integerSuffix")])
        if part in ("fraction", "power") and r == 10:
            moves.append((3, "floatSuffix"))
        for width, stage in moves:
            if n >= width:
                yield state._replace(n=n - width, part=stage)
    elif pc == "parse":
        if not n:
            yield State("done", 0)
            return
        yield State(pc, n - 1, s, nl=True)
        yield State(pc, n - 1)
        yield State(pc, n - 1, s)
        yield State("recover", n - 1)
        yield State("trial", n - 1, s, count=n, nl=nl)
        if n >= 2:
            for rank in RANKS:
                yield State("bind", n - 2, s, op=rank)
                if rank in (1, 14):  # QUEST or SUB in prefix position
                    yield State(pc, n - 2) if nl else State("bind", n - 2, s, op=rank)
    elif pc == "trial":
        if n:
            yield state._replace(n=n - 1)
            yield State("parse", n - 1, s)
        yield State("bind", c if fault == "rollback" else c - 1, s, op=10)
    elif pc == "bind":
        if not s or top < op or (top == op and (op in (2, 16) or fault == "tie")):
            yield State("parse", n, s + (op,))
        else:
            yield state._replace(stack=s[:-1])
    elif pc == "recover":
        if not n:
            yield state._replace(depth=d - 1) if d else State("parse", 0)
            return
        yield state._replace(n=n - int(fault != "retry"))
        yield State(pc, n - 1, depth=d + 1)
        if d:
            yield State(pc, n - 1, depth=d - 1)
        else:
            yield State("parse", n)
            yield State("parse", n - 1, nl=True)
            yield State("parse", n - 1)


def violation(old, new, bound):
    pc, n, s, d, h, c, _nl, op, r, part = new
    if new.rank() >= old.rank():
        return "no descent"
    if not (0 <= n <= bound and 0 <= c <= bound and 0 <= d <= bound and 0 <= h <= 2):
        return "bounds"
    if (op not in RANKS if pc == "bind" else op != -1) or (pc == "trial" and n >= c):
        return "pending operator/checkpoint"
    if pc == "number":
        if n + c >= bound or s or r not in (2, 8, 10, 16):
            return "number budget"
        if (part == "floatSuffix" and r != 10) or (part == "prefix" and r == 10):
            return "numeric prefix or suffix"
        if r in (2, 8) and part not in ("prefix", "int", "integerSuffix"):
            return "non-floating radix"
    elif r or part != "off":
        return "stale numeric state"
    if pc == "scan":
        if old.hashes and not h and old.n - n != old.hashes + 1:
            return "short raw fence"
        if n + c + len(s) + 2 * d + h > bound or d * h or (d + h and s and s[-1] not in CODE):
            return "scanner accounting"
        parent = "root"
        for f in s:
            allowed = {"hole": {"str", "multi"}, "brace": {"hole", "brace"}}.get(f, CODE)
            if parent not in allowed:
                return "interpolation parent"
            parent = f
    else:
        if h or n + d + len(s) > bound or (pc == "done" and (n or s or d)):
            return "parser accounting"
        if any(p not in RANKS for p in s) or any(
            a > b or (a == b and a not in (2, 16)) for a, b in itertools.pairwise(s)
        ):
            return "binding order"
    return None


def bfs(bound, fault=None):
    initial = State("scan", bound)
    queue = collections.deque([initial])
    distance = {initial: 0}
    generated = 1
    while queue:
        old = queue.popleft()
        if old.pc == "done":
            generated += 1  # TLC terminal self-loop
            continue
        edges = list(successors(old, fault))
        require(edges, f"Deadlock {old}")
        for new in edges:
            generated += 1
            problem = violation(old, new, bound)
            if problem:
                if fault:
                    print(f"  [NEG] BFS {fault} caught at step {distance[old] + 1} ({problem})")
                    return
                raise AssertionError(f"{problem}: {old} -> {new}")
            if new not in distance:
                distance[new] = distance[old] + 1
                queue.append(new)
    require(not fault, f"Undetected BFS mutant {fault}")
    require(
        State("done", 0) in distance
        and max(t.depth for t in distance if t.pc == "scan") >= 2
        and any(t.stack == ("str", "hole", "str", "hole") for t in distance)
        and any(t.stack == (16, 16) for t in distance),
        "Missing BFS coverage",
    )
    print(
        f"[PASS] BFS {len(distance)} states, {generated} generated, depth {max(distance.values()) + 1}"
    )
    return len(distance), generated


def tlc(counts):
    java = shutil.which("java")
    if os.environ.get("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    java = java or (os.getenv("JAVA") or shutil.which("java") or "java")
    candidates = [
        HERE / "tla2tools.jar",
        Path("/usr/share/java/tla2tools.jar"),
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
    ]
    jar = os.environ.get("TLA2TOOLS_JAR") or os.environ.get("TLA2TOOLS")
    if not jar:
        jar = next((p for p in candidates if p.is_file()), None)
    if not jar or not Path(java).is_file():
        if os.environ.get("TLA2TOOLS_JAR") or os.environ.get("TLA2TOOLS"):
            raise RuntimeError("Check JAVA_HOME and TLA2TOOLS_JAR")
        print("[SKIP] TLC unavailable, BFS and SMT remain active")
        return
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        for ext in ("tla", "cfg"):
            shutil.copy(HERE / f"LexParseModel.{ext}", tmp)
        cmd = [
            str(Path(java).resolve()),
            "-XX:-UsePerfData",
            "-XX:+UseParallelGC",
            "-Xmx512m",
            f"-Djava.io.tmpdir={tmp}",
            f"-Duser.home={tmp}",
            "-cp",
            str(Path(jar).resolve()),
            "tlc2.TLC",
            "-workers",
            "1",
            "-cleanup",
            "-config",
            "LexParseModel.cfg",
            "LexParseModel",
        ]

        def invoke():
            return subprocess.run(
                cmd,
                cwd=tmp,
                env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=120,
                check=False,
            )

        run = invoke()
        require(run.returncode == 0 and "No error has been found" in run.stdout, run.stdout)
        stats = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left", run.stdout)
        require(stats, run.stdout)
        generated, distinct = (int(x.replace(",", "")) for x in stats.groups())
        require(counts == (distinct, generated), f"TLC/BFS mismatch {stats.group()} vs {counts}")
        print(f"[PASS] TLC safety, progress and termination, counts match BFS ({distinct})")
        # Mutate a disposable copy. Require the intended invariant failure,
        # never a parse error, startup error or timeout.
        spec = Path(tmp) / "LexParseModel.tla"
        spec.write_text(spec.read_text().replace("depth-1,0,0)", "depth-2,0,0)", 1))
        bad = invoke()
        require(bad.returncode != 0 and "Invariant Bounds is violated" in bad.stdout, bad.stdout)
        print("  [NEG] TLC double comment pop violates Bounds")


def generic_tests(src):
    """Run the reference-type fragment of ParseTypeArguments on token strings.

    A,B,T are ambiguous references. I represents a primitive type. The input
    starts at LT. On rollback even the LT remains for comparison parsing.
    """
    operators = smt.tables(src)[0]
    follow = body(src[EXPR], "IsLegFollowForGenArgInExprWithComma")
    groups = re.findall(r"SeeingAny\(\s*\[([^]]+)\]", follow)
    veto, allow = [set(re.findall(r"TokenKind\.(\w+)", g)) for g in groups]

    def trial(text, comma_context=True, closing="RPAREN"):
        def angle(i, outer):
            i += 1
            if text[i : i + 1] == ">":
                return i + 1, True  # diagnosed empty type list
            count = 0
            ambiguous = True
            while i < len(text):
                if text[i] not in "ABTI":
                    return None
                ambiguous &= text[i] != "I"
                i += 1
                count += 1
                if text[i : i + 1] == "<":
                    nested = angle(i, False)
                    if not nested:
                        return None
                    i, refs = nested
                    ambiguous &= refs
                if text[i : i + 1] != ",":
                    break
                i += 1
                if text[i : i + 1] == ">":
                    break
            if not count or text[i : i + 1] != ">":
                return None
            i += 1
            if outer and comma_context and count > 1 and ambiguous:
                tail = text[i:]
                nl = tail.startswith("\n")
                tail = tail.lstrip("\n")
                k = {
                    "(": "LPAREN",
                    ")": "RPAREN",
                    "]": "RSQUARE",
                    "[": "LSQUARE",
                    "{": "LCURL",
                    ",": "COMMA",
                    ".": "DOT",
                    "-": "SUB",
                    "?": "QUEST",
                    "+": "ADD",
                    ">": "GT",
                    "=": "ASSIGN",
                }.get(tail[:1], "OTHER")
                if k != closing:
                    if nl and k in veto:
                        return None
                    if k not in allow and not operators.get(k, 0):
                        return None
            return i, ambiguous

        parsed = angle(0, True)
        return parsed[0] if parsed else 0

    cases = {
        "<B": 0,
        "<B(": 0,
        "<B>": 3,
        "<>": 2,
        "<A<B>>(": 6,
        "<A<B>,T>y": 0,
        "<A,B>d": 0,
        "<A,B>(": 5,
        "<A,B>\n(": 0,
        "<A,B>\n-": 0,
        "<A,B>\n??": 0,
        "<A,B>\n+": 5,
        "<A,B>)": 5,
        "<A,B>=": 0,
        "<A,I>d": 5,
        "<T,>": 4,
    }
    for text, end in cases.items():
        require(trial(text) == end, f"LT disambiguation {text!r}")
    require(
        trial("<A,B>d", False) == 5 and trial("<A,B>]", closing="RSQUARE") == 5,
        "Generic context guard",
    )
    print(f"[PASS] {len(cases) + 2} LT/comparison, split GT, comma and newline cases")


def recovery_tests():
    """Differentially check recursive recovery against an explicit stack."""

    pairs = {"(": ")", "[": "]"}

    def recursive(text, i, targets):
        while i < len(text) and text[i] not in targets:
            if text[i] in pairs:
                i = recursive(text, i + 1, pairs[text[i]])
            i = min(i + 1, len(text))
        return i

    def iterative(text):
        stack = []
        for i, t in enumerate(text):
            if not stack and t in ";\n":
                return i
            if t in pairs:
                stack.append(pairs[t])
            elif stack and t == stack[-1]:
                stack.pop()
        return len(text)

    total = 0
    for length in range(6):
        for text in itertools.product("()[];\nx", repeat=length):
            i = recursive(text, 0, ";\n")
            j = iterative(text)
            for consume in (False, True):
                after = i + int(i < len(text) and (consume or text[i] == "\n"))
                expected = j if j == len(text) or (not consume and text[j] == ";") else j + 1
                require(after == expected and after <= len(text), f"Recovery {text!r}")
                total += 1
    print(f"[PASS] {total} recovery cases with nested pairs and retained targets")


def findings(src):
    """Small source-level traces. Locate the actual statement in its own
    function and re-check its branch guards before reporting. These are not
    claims about downstream semantic diagnostics or compiler execution.
    """
    seen = 0
    lex = src[LEX]

    def report(path, fn, statement, witness, message, *guards):
        nonlocal seen
        code = body(src[path], fn)
        if witness and statement in code and all(g in code for g in guards):
            offset = src[path].index(code) + code.index(statement)
            line = src[path].count("\n", 0, offset) + 1
            print(f"[FIND] {path}:{line} {message}")
            seen += 1

    def read(data):
        padded = list(data) + [0] * 4
        step = smt.decoder(lex, *padded[:4], len(data))[-1]
        return smt.z.simplify(step).as_long()

    # Minimal ill-formed prefixes before a closing quote and a valid scalar.
    truncated = bytes.fromhex("f0 90 22")
    if "func CheckArraySize(" in lex:
        report(
            LEX,
            "ReadUTF8CharFromMultiBytes",
            "if (!CheckArraySize(4))",
            read(truncated) == 3 and "pNext = bytes.size" in body(lex, "CheckArraySize"),
            "F0 90 22 at EOF consumes the closing quote before checking byte 3.",
        )
    restart = bytes.fromhex("c2 c2 80")
    report(
        LEX,
        "ReadUTF8CharFromMultiBytes",
        "pNext += if (byte2",
        read(restart) == 2 and restart[1:].decode() == "\x80",
        "C2 C2 80 consumes the next valid lead C2 and strands its continuation.",
    )
    report(
        LEX,
        "ScanIdentifierOrKeyword",
        "res.kind = LookupKeyword(res.text)",
        "res.kind = TokenKind.ILLEGAL" in body(lex, "ScanIdentifierContinue")
        and not "a☃".isidentifier()
        and "if (res.kind" not in body(lex, "ScanIdentifierOrKeyword"),
        "For a☃ the ASCII-start path overwrites the ILLEGAL continuation result with IDENTIFIER.",
        "res = ScanIdentifierContinue(res, pStart)",
    )
    # A failed raw opener returns a span ending before the offending byte
    # while the next scanner cursor still lies after that byte.
    raw = body(lex, "ScanMultiLineRawString")
    failure = raw.split("lex_expected_quote_in_raw_string")[-1].split("let quoteChar")[0]
    report(
        LEX,
        "ScanMultiLineRawString",
        'return (ScannedToken(TokenKind.MULTILINE_RAW_STRING, "", pos, GetPos(pCurrent))',
        "Back()" not in failure and "pNext =" not in failure,
        "In normal mode #x returns a span ending before x but advances past x.",
        "delimiterNum++",
        "ReadUTF8Char()",
    )
    # In a single-line interpolation, newline sets success=false and
    # breaks with a positive level. The error-return branch is then disabled.
    comment = body(lex, "ScanMultiLineComment")
    report(
        LEX,
        "ScanMultiLineComment",
        "if (level > 0 && success)",
        bool(re.search(r"DiagUnterminatedInterpolation\(\)\s+success = false\s+break", comment)),
        r"An open /* at a forbidden interpolation newline diagnoses then returns true at positive depth.",
        "offset: pStart), true)",
    )
    multi = body(lex, "ScanMultiLineString")
    report(
        LEX,
        "ScanMultiLineString",
        "res = processed[1] == 1",
        "if (!res)" not in multi and "return (ret, res)" in multi,
        r'In a multiline string, ${"a\n${x} resets a failed hole to success after the next valid hole.',
        "ProcessStringInterpolation(",
    )
    # 0x.a : a is a hex digit, but the fraction sets FLOAT only for an
    # initial decimal digit. The integer side has no digit on rewind.
    digits = body(lex, "ProcessDigits")
    candidate = "0x.a"
    dot = candidate.index(".")
    fraction = candidate[dot + 1 :]
    has_digit = bool(re.fullmatch("[A-Fa-f0-9]+", fraction))
    is_float = fraction[0].isdigit()
    report(
        LEX,
        "ScanNumber",
        "pNext = dotPos",
        has_digit
        and not is_float
        and not candidate[2:dot]
        and "digitIndex == 0 && isFloatRef && isDigit(currentChar)" in digits,
        "0x.a borrows a fractional hex digit then rewinds to '.', emitting digitless INTEGER_LITERAL 0x.",
        "hasDigit = decimalPart[0]",
        "!isFloat && hasDot && success && dotPos > 0",
    )

    # ProcessNumberFloatSuffix enters with z already read. At EOF it
    # breaks before advancing pCurrent, hiding the final alphanumeric.
    def suffix_end(text):
        start = current = 1
        nxt = current + 1
        while current < len(text) and text[current].isalnum():
            if nxt >= len(text):
                break
            current = nxt
            nxt += 1
        return current, nxt - start > 1

    report(
        LEX,
        "ProcessNumberFloatSuffix",
        "if (pNext >= bytes.size)",
        suffix_end("1z") == (1, False) and suffix_end("1z ") == (2, True),
        "1z at EOF leaves z unconsumed without an unknown-suffix diagnostic, unlike 1z followed by space.",
        "!IsAdjacent(suffixBegin, pNext)",
        "Back()",
    )

    # Speculative parsing of b as a type peeks '(' to test the next
    # suffix. Reset restores LT. Replaying b(c) pushes '(' again.
    scope = body(src[PARSER], "ResetParserScope")
    peek = body(src[PARSER], "PeekView")
    replay = []
    for token in "(()":
        if token == "(":
            replay.append(token)
        elif replay:
            replay.pop()
    report(
        PARSER,
        "ResetParserScope",
        "ref.lexer.Reset()",
        replay
        and "bracketsStack" not in scope
        and "bracketsStack.add" in peek
        and "scope.ResetParserScope()" in src[ATOM],
        "Failed generic trial in a < b(c) leaks the peeked '(' into bracketsStack, leaving one extra opener.",
    )
    report(
        PARSER,
        "ResetParserScope",
        "ref.newlineSkipped = oldNewlineSkipped",
        "firstNLPosition" not in scope and "firstNLPosition =" in body(src[PARSER], "Next"),
        r"In a\n< b\n+ c rollback restores the newline flag but the LT warning uses the later newline.",
    )
    # Mismatched ')' above a '{' should recover to the nearest '('.
    match = body(src[UTIL], "CanMatchBracketInStack")
    stack = "(({"
    report(
        UTIL,
        "CanMatchBracketInStack",
        "var bracketIndex: Int64 = 0",
        stack.index("(") != stack.rindex("(") and "bracketIndex++" in match,
        "Recovering ')' on stack (({ removes both '(' frames by selecting the oldest match.",
        "bracketsStack.remove(at: bracketIndex)",
    )
    report(
        UTIL,
        "GetMemberAccessEndPos",
        "memberAccess.end = memberAccess.rightAnglePos",
        "ret.rightAnglePos = lastView.Begin()" in src[EXPR]
        and "expr.end = expr.rightAnglePos + 1" in src[ATOM]
        and "memberAccess.rightAnglePos + 1" not in src[UTIL],
        "a.b<T> ends at the start of '>' and excludes it from the member span.",
    )
    report(
        ATOM,
        "ParseTupleLitForParenExpr",
        "commaPosVector.add(PeekView().Begin())",
        "Next()\n            commaPosVector" in src[ATOM],
        "In (a,b) the fast tuple path records b's position for the comma.",
    )
    report(
        ATOM,
        "ParseTupleLitForParenExprComma",
        "tupleLit.rightParenPos = PeekView().Begin()",
        "if (!Skip(TokenKind.RPAREN))" in body(src[ATOM], "ParseTupleLitForParenExprComma"),
        "In (1,2)+3 the tuple records '+' as the position of ')'.",
    )
    print(f"[INFO] {seen} non-blocking source findings")
    return seen


def main():
    start = time.monotonic()
    src = sources(smt.arguments())
    config = (HERE / "LexParseModel.cfg").read_text()
    bound = int(re.search(r"Budget\s*=\s*(\d+)", config)[1])
    counts = bfs(bound)
    for fault in ("utf8", "comment", "raw", "hole", "exponent", "rollback", "tie", "retry"):
        bfs(bound, fault)
    tlc(counts)
    smt.run(src)
    generic_tests(src)
    recovery_tests()
    findings(src)
    print(f"[PASS] compiler_lex_parse_deep completed in {time.monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
