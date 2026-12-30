#!/usr/bin/env python3
"""Bounded exhaustive checks for the cjcj lexer and parser core (packages/lex, packages/parse).

  Part 1  Lexer: progress/termination on byte streams, UTF-8, comments, raw strings,
          interpolation nesting, integer literals, unicode escapes
  Part 2  Pratt loop: precedence classes, associativity, chained non-associative operators
  Part 3  Parser: generic `<` speculation, `>`/`?` recombination, error-recovery progress

The models are hand transcriptions of the functions named in anchors.json.
anchors.json pins the source text, so an edit to a pinned line fails the run; the
precedence table is read from Tokens.cj. Each model is compared with an oracle that
does not share its algorithm. A pass covers the stated finite domains, not the
Cangjie code itself and not larger inputs.

Every negative control changes one guard and must produce a counterexample.
[FIND] lines report discrepancies in the real source; they never fail the run.
Z3 is not used.
"""
import argparse
import itertools
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS, FINDS, CONTROLS = [], [], []


def check(name, bad, detail=""):
    print(f"[{'PASS' if bad is None else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    if bad is not None:
        FAILS.append(name)
        print(f"       counterexample: {bad}")


def control(name, bad):
    CONTROLS.append(name)
    print(f"[{'PASS' if bad is not None else 'FAIL'}] negative control: {name}: "
          + (f"counterexample {bad}" if bad is not None else "NO counterexample found"))
    if bad is None:
        FAILS.append("negative control: " + name)


def find(name, shown, where, evidence):
    if shown:
        FINDS.append(name)
        print(f"[FIND] {name} [{evidence}] {where}")
    else:
        print(f"[INFO] finding no longer shown by the model: {name}")


class Stuck(Exception):
    """The fuel bound was exceeded: the modelled loop does not terminate."""


def words(alphabet, lo, hi):
    for n in range(lo, hi + 1):
        yield from itertools.product(alphabet, repeat=n)


# ---------------------------------------------------------------- Part 1: lexer model

ERR = -2


def among(c, chars): return 0 <= c < 256 and c in chars
def is_digit(c): return 48 <= c <= 57
def is_hex(c): return is_digit(c) or 65 <= c <= 70 or 97 <= c <= 102
def is_alnum(c): return is_digit(c) or 65 <= c <= 90 or 97 <= c <= 122
def is_start(c): return c == 95 or (0 <= c <= 0x10ffff and not 0xd800 <= c <= 0xdfff and chr(c).isidentifier())
def is_cont(c): return 0 <= c <= 0x10ffff and not 0xd800 <= c <= 0xdfff and ("a" + chr(c)).isidentifier()


TWO = {b"~>", b"+=", b"++", b"-=", b"--", b"->", b"*=", b"**", b"&=", b"&&", b"^=", b"!=", b"!i", b"<=", b"<<",
       b"<:", b"<-", b">=", b">>", b"==", b"=>", b"%=", b"|=", b"||", b"|>", b"??", b"@!", b"::"}
THREE = {b"**=", b"&&=", b"||=", b"<<=", b">>="}


class Lexer:
    """Cursor model of Lexer.cj. c = pCurrent, n = pNext, ch = currentChar, ok = success."""

    def __init__(self, data, mut=None, quote=False):
        self.b, self.mut, self.quote = bytes(data), mut, quote
        self.c = self.n = 0
        self.ch, self.ok, self.diags = 0, True, 0
        self.kind = ""
        self.reads, self.fuel = 0, 400 + 60 * (len(self.b) + 1) ** 2
        self.depth = self.maxdepth = 0

    def tick(self):
        self.reads += 1
        if self.reads > self.fuel:
            raise Stuck(self.b)

    def byte(self, i): return self.b[i] if 0 <= i < len(self.b) else 0
    def nx(self, i): return self.byte(self.n + i)

    def err(self):
        if self.ok:
            self.diags += 1
            self.ok = False

    def lt(self):
        if 0 <= self.c < len(self.b):
            return self.b[self.c] == 10 or self.b[self.c:self.c + 2] == b"\r\n"
        return False

    def back(self): self.n = self.c

    # ReadUTF8Char + ReadUTF8CharFromMultiBytes (1069-1224)
    def read(self):
        self.tick()
        self.c = self.n
        size = len(self.b)
        if self.n >= size:
            self.ch = -1
            return
        f = self.b[self.n]
        if f < 0xc0:
            self.ch = f
            self.n += 2 if f == 13 and self.nx(1) == 10 else 1
            if f >= 0x80:
                self.err()
            return
        self.ch = self.multi(f, size)

    def multi(self, f, size):
        def cont(x): return 0x80 <= x < 0xc0
        if f >= 0xf8:
            self.err()
            self.n += 0 if self.mut == "utf8-lead5-no-advance" else 1
            return ERR
        need = 4 if f >= 0xf0 else 3 if f >= 0xe0 else 2
        if self.n + 2 > size:
            self.err(); self.n = size
            return ERR
        for k in range(1, need):
            if k == 2 and self.n + need > size:
                self.err(); self.n = size
                return ERR
            x = self.nx(k)
            if not cont(x):
                self.err()
                self.n += k if x < 0x80 else k + 1
                return ERR
        raw = self.b[self.n:self.n + need]
        cp = raw[0] & (0x7f >> need)
        for x in raw[1:]:
            cp = cp << 6 | x & 0x3f
        self.n += need
        low = {2: 0x80, 3: 0x800, 4: 0x10000}[need]
        bad = cp < low and self.mut != "utf8-accept-overlong"
        bad = bad or (need == 4 and cp > 0x10ffff)
        bad = bad or (need == 3 and 0xd800 <= cp <= 0xdfff and self.mut != "utf8-accept-surrogate")
        if bad:
            self.err()
            return ERR
        return cp

    # DecodeUTF8At (1149-1200)
    def decode_at(self, i):
        b, size = self.b, len(self.b)
        if not 0 <= i < size:
            return -1, i, False
        f = b[i]
        if f < 0x80:
            return f, i + 1, True
        if f < 0xc0 or f >= 0xf8:
            return f, i, False
        need = 4 if f >= 0xf0 else 3 if f >= 0xe0 else 2
        if i + need > size or any(not 0x80 <= x < 0xc0 for x in b[i + 1:i + need]):
            return f, i, False
        cp = f & (0x7f >> need)
        for x in b[i + 1:i + need]:
            cp = cp << 6 | x & 0x3f
        good = cp >= {2: 0x80, 3: 0x800, 4: 0x10000}[need] and cp <= 0x10ffff
        return cp, i + need, good and not (need == 3 and 0xd800 <= cp <= 0xdfff)

    # ProcessEscape / ProcessUnicodeEscape (1453-1556)
    def escape(self, byte_lit=False):
        self.read()
        if among(self.ch, b"tbrnfv0'\"\\"):
            return
        if not byte_lit and self.ch == 36:
            return
        if self.ch == 117:
            self.read()
            if self.ch != 123:
                self.err()                          # no Back() here
                return
            num = 0
            while True:
                self.read()
                if num == 8 or not is_hex(self.ch):
                    self.back()
                    break
                num += 1
            if num == 0:
                self.err()
            if num == 8 and is_hex(self.ch) and self.ok:
                self.err(); self.back()
            self.read()
            if self.ch != 125 and self.ok:
                self.back(); self.err()
            return
        self.err()
        self.back()

    # ScanStringOrJString (2168-2210)
    def string(self, js=False):
        if js:
            self.read()
        q = self.ch
        while True:
            self.read()
            if self.ch == q:
                return True
            if self.lt() or (self.ch == -1 and self.mut != "string-ignores-eof"):
                self.err()
                self.kind = "unterminated-string"
                return False
            if self.ch == 92:
                self.escape()
            elif self.ch == 36 and self.nx(0) == 123 and not js:
                if not self.interpolation(False):
                    return False

    # ScanMultiLineString (2327-2372)
    def mstring(self):
        q = self.ch
        self.read(); self.read()
        if not (self.nx(0) == 10 or (self.nx(0) == 13 and self.nx(1) == 10)):
            self.err()
        while True:
            self.read()
            if self.ch == 92:
                self.escape()
            elif self.ch == q and self.nx(0) == q and self.nx(1) == q:
                self.read(); self.read()
                return True
            elif self.ch == -1:
                self.err()
                return False
            elif self.ch == 36 and self.nx(0) == 123:
                if not self.interpolation(True):
                    return False

    # ScanInterpolationString and the balanced hole text (2212-2303)
    def interpolation(self, nl):
        self.read()
        return self.hole(nl) and self.ch == 125

    def hole(self, nl):
        self.depth += 1
        self.maxdepth = max(self.maxdepth, self.depth)
        try:
            while True:
                self.read()
                if self.ch == 74 and self.nx(0) in (34, 39):
                    if not self.string(js=True):
                        return False
                elif self.ch in (34, 39) and self.mut != "hole-ignores-strings":
                    multi = self.nx(0) == self.ch and self.nx(1) == self.ch
                    if not (self.mstring() if multi else self.string()):
                        return False
                elif self.ch == 35 and self.nx(0) in (35, 34, 39):
                    if not self.raw(self.c):
                        return False
                elif self.ch == 123 and self.mut != "hole-ignores-open-brace":
                    if not self.hole(nl):
                        return False
                elif self.ch == 125:
                    return True
                elif (self.ch == -1 and self.mut != "hole-ignores-eof") or self.lt():
                    if not (nl and self.lt()):
                        self.err()
                        return False
                elif self.ch == 47:
                    if not self.hole_comment(nl):
                        return False
        finally:
            self.depth -= 1

    def hole_comment(self, nl):
        if self.nx(0) == 47 and not nl:
            while True:
                self.read()
                if self.lt() or self.ch == -1:
                    break
            self.err()
            self.back()
            return False
        if self.nx(0) in (42, 47):
            return self.comment(nl)
        return True

    # ScanMultiLineRawString (2382-2441)
    def raw(self, start):
        num = 0
        while self.ch == 35:
            num += 1
            self.read()
        if self.ch not in (34, 39):
            if self.quote:
                self.c, self.n = start, start + (0 if self.mut == "raw-rewind-to-start" else 1)
                return False
            self.err()
            return False
        q = self.ch
        while True:
            self.read()
            if self.ch == q and self.nx(0) == 35:
                t, count = self.n, num
                while t < len(self.b) and self.b[t] == 35 and count > 0:
                    count -= 1
                    t += 1
                if count == 0 or self.mut == "raw-ignores-hash-count":
                    for _ in range(num):
                        self.read()
                    return True
            elif self.ch == -1:
                if self.ok and self.quote:
                    self.c, self.n = start, start + 1
                    return False
                self.err()
                return False

    # ScanComment / ScanMultiLineComment (2443-2480)
    def comment(self, nl=True):
        self.read()
        if self.ch != 42:
            while self.ch != -1 and not self.lt():
                self.read()
            if self.lt():
                self.back()
            return True
        level = 1
        while (self.ch != -1 or self.mut == "comment-ignores-eof") and level > 0:
            self.read()
            if self.lt() and self.ok and not nl:
                self.err()
                break
            if self.ch == 42 and self.nx(0) == 47:
                level -= 1
                self.read()
            elif self.ch == 47 and self.nx(0) == 42 and self.mut != "comment-not-nested":
                level += 1
                if self.mut != "comment-open-overlaps":
                    self.read()
        self.level = level
        if level > 0 and self.ok:
            self.err()
            return False
        return True

    # ProcessDigits / ScanNumber (1558-1900)
    def digits(self, base, has, fref):
        isf, idx = False, 0
        while True:
            if idx == 0 and fref and is_digit(self.ch):
                isf, self.kind = True, "float"
            if self.ch > 127:
                self.err()
            elif is_digit(self.ch):
                has = True
                if base <= 10 and self.ch >= 48 + base and self.mut != "digits-ignore-radix":
                    self.err()
            elif is_hex(self.ch):
                if base != 16 and self.ch in b"eEf":
                    break
                has = True
                if base != 16:
                    self.err()
            elif self.kind != "float" and has and self.ch in (105, 117):
                s = self.c
                if self.suffix(s) not in (b"64", b"32", b"8", b"16") and self.mut != "suffix-unchecked":
                    self.err(); self.diags = max(self.diags, 1)
                    self.kind = "illegal"
                self.back()
                return has, isf, True
            elif self.ch != 95:
                break
            self.read()
            idx += 1
        return has, isf, False

    def suffix(self, s):
        while is_alnum(self.ch):
            self.read()
        return self.b[s + 1:self.c]

    def leading_zero(self, s, e):
        if s > e or self.byte(s) != 48 or s + 1 > e:
            return False
        i = s + 1
        if is_digit(self.byte(i)):
            return True
        if self.byte(i) != 95:
            return False
        while i <= e and self.byte(i) == 95:
            i += 1
        return i <= e and is_digit(self.byte(i))

    def number(self, start):
        base, prefix, has, dot = 10, 100, False, -1
        if self.ch != 46:
            self.kind = "int"
            if self.ch == 48 and self.nx(0) in (105, 117, 102):
                has, _, suf = self.digits(10, True, False)
            else:
                if self.ch == 48:
                    self.read()
                    low = self.ch | 32 if among(self.ch, b"xXoObB") else 0
                    if low:
                        prefix, base = low, {120: 16, 111: 8, 98: 2}[low]
                        self.read()
                    else:
                        has = True
                if prefix != 100 and self.ch == 95:
                    self.err()
                has, _, suf = self.digits(base, has, False)
            if suf:
                if self.leading_zero(start, self.c):
                    self.diags += 1
                self.back()
                return
            dot = self.c
        isf = hasdot = False
        if self.ch == 46:
            nxt = self.nx(0)
            if not (is_hex(nxt) if prefix == 120 else is_digit(nxt)):
                if not has:
                    self.err()
                self.back()
                return
            if self.leading_zero(start, self.c):
                self.diags += 1
            if prefix in (111, 98):
                self.err()
            self.read()
            has, isf, _ = self.digits(base, False, True)
            hasdot = True
        elif self.leading_zero(start, self.c):
            self.diags += 1
        if not has:
            self.err()
        exp = (self.ch & 0xff) | 32 if 65 <= (self.ch & 0xff) <= 90 else self.ch & 0xff
        if exp in (101, 112):
            if prefix not in (100, 120) or (exp == 101) == (prefix == 120):
                self.err()
            isf, self.kind = True, "float"
            self.read()
            if self.ch == 45:
                self.read()
            if self.ch == 95:
                self.err()
            ehas, _, _ = self.digits(10, False, False)
            if not ehas:
                self.err()
        elif prefix == 120 and self.kind == "float" and isf:
            self.err()
        self.float_suffix(prefix, isf, hasdot)
        if not isf and hasdot and self.ok and dot > 0:
            self.n, self.c = dot, dot - 1

    def float_suffix(self, prefix, isf, hasdot):
        has = False
        if self.ch == 102:
            self.kind = "float"
            s = self.c
            if prefix != 100:
                self.err(); self.kind = "illegal"
            if self.suffix(s) not in (b"64", b"32", b"16"):
                self.err(); self.kind = "illegal"
            has = True
        s = self.c
        while is_alnum(self.ch) or self.ch in (46, 95):
            self.tick()
            if self.ch == 46 and self.nx(0) == 46 and self.nx(1) != 46:
                self.back()
                break
            if self.n >= len(self.b):
                break
            if self.ch == 46:
                cp, i, good = self.decode_at(self.n)
                if good and is_start(cp):
                    break
                self.ch = cp
                if not good:
                    break
                self.n = i
                continue
            self.read()
        adjacent = self.n - s == (2 if self.b[s:s + 2] == b"\r\n" else 1)
        if (not isf and has) or (s != self.n and not adjacent and (isf or not hasdot)):
            self.err()
        self.back()

    # Identifiers (1924-2082)
    def ident(self, start):
        if self.ch < 128 or is_start(self.ch):
            while self.n < len(self.b):
                self.tick()
                x = self.nx(0)
                if x < 128:
                    if not (is_alnum(x) or x == 95):
                        break
                    self.c = self.n
                    self.n += 1
                    continue
                self.c = self.n
                cp, i, good = self.decode_at(self.n)
                self.n = i if good else self.c + 1
                self.ch = cp
                if not good or not is_cont(cp):
                    self.err()
                    break
            return
        self.err()
        self.n = self.c                             # ScanUnicodeIdentifierStart 1975

    def backquoted(self, start):
        def part():
            self.read()
            if not is_start(self.ch):
                return False
            self.ident(self.c)
            if self.n < len(self.b):                # MoveCurrentToNextByte
                self.c, self.ch = self.n, self.b[self.n]
                self.n += 1
            else:
                self.c, self.ch = self.n, 0
            return True
        if part():
            while self.ch in (46, 45, 32):
                if not part():
                    self.err()
                    break
        if self.ch != 96:
            self.back()
            self.err()
            while self.ch not in (96, 32) and not self.lt() and (
                    self.ch != -1 or self.mut == "backquote-ignores-eof"):
                self.read()

    # Scan / ScanBase (2922-3012)
    def scan(self):
        if self.n >= len(self.b):
            return "END", self.n, self.n
        while self.nx(0) in (32, 9, 12):
            self.n += 1
        start, self.ok, self.kind = self.n, True, ""
        self.read()
        ch, kind = self.ch, "sym"
        if ch == -1:
            return "END", start, self.n
        if ch == 10 or self.b[self.c:self.c + 2] == b"\r\n":
            return "NL", start, self.n
        if ch in (98, 114) and (self.nx(0) == 39 or (ch == 114 and self.nx(0) == 34)):
            kind = "rune"
            self.rune(ch == 98)
        elif ch == 35:
            kind = "raw"
            self.raw(start)
        elif ch in (34, 39):
            kind = "str"
            self.closed = self.mstring() if self.nx(0) == ch and self.nx(1) == ch else self.string()
        elif ch == 74 and self.nx(0) == 34:
            kind = "str"
            self.string(js=True)
        elif is_start(ch) or (self.mut == "identifier-guard-removed" and ch > 127):
            kind = "id"
            self.ident(start)
        elif ch == 96:
            kind = "id"
            self.backquoted(start)
        elif is_digit(ch) or (ch == 46 and is_digit(self.nx(0))):
            self.number(start)
            kind = self.kind
        elif ch == 47 and self.nx(0) in (47, 42):
            kind = "comment"
            self.closed = self.comment()
        elif ch == 36:
            self.read()
            if is_start(self.ch):
                self.ident(self.c)
            elif self.ch == 96:
                self.backquoted(self.c)
            else:
                self.back()
        else:                                       # ScanSymbol*, ScanDotPrefixSymbol
            for k in (3, 2):
                if self.b[start:start + k] in (THREE if k == 3 else TWO) or (
                        self.b[start:start + k] in ((b"...", b"..=") if k == 3 else (b"..", b"/="))):
                    for _ in range(k - 1):
                        self.read()
                    break
        return kind, start, self.n

    def rune(self, byte_lit):
        self.read()
        q = self.ch
        self.read()
        if self.ch == q or self.lt():
            self.err()
            return
        if self.ch == 92:
            self.escape(byte_lit)
        self.read()
        if self.ch != q:
            while self.ch != q and not self.lt() and self.ch != -1:
                self.read()
            self.err()

    def tokens(self):
        out = []
        while True:
            t = self.scan()
            out.append(t)
            if t[0] == "END":
                return out
            if len(out) > len(self.b) + 1:
                raise Stuck(self.b)


def progress_violation(data, mut=None, quote=False):
    lx = Lexer(data, mut, quote)
    try:
        toks = lx.tokens()
    except Stuck:
        return "no termination"
    prev = 0
    for kind, start, end in toks:
        if kind != "END" and end <= start:
            return f"zero-width {kind} token at {start}"
        if end > len(lx.b):
            return f"cursor {end} past end of input"
        if start < prev or lx.b[prev:start].strip(b" \t\f"):
            return f"bytes {prev}..{start} skipped"
        prev = end
    if prev != len(lx.b) or lx.scan()[0] != "END":
        return "END is not absorbing at end of input"
    return None


def first_violation(stream, fn):
    for item in stream:
        bad = fn(item)
        if bad is not None:
            return item, bad
    return None


STRUCT = b"\"'#${}/*\\\nau`"
NUMS = b"01x bopef._iu8-"
UTF = bytes([0x80, 0xbf, 0xc3, 0xe0, 0xe2, 0xed, 0xf0, 0xf4, 0xf8, 0xff, 0x9f, 97, 34, 96, 49, 10, 13])


def lexer_progress():
    total = 0
    for name, alpha, quote, n in (("structure", STRUCT, False, 4), ("structure, quote context", STRUCT, True, 4),
                                  ("numbers", NUMS, False, 4), ("UTF-8 fragments", UTF, False, 4)):
        count = sum(len(alpha) ** k for k in range(n + 1))
        total += count
        check(f"lexer: every token advances, the cursor stays in bounds, END is absorbing: {name}",
              first_violation(words(alpha, 0, n), lambda w: progress_violation(w, None, quote)),
              f"all {count} streams up to {n} bytes over {len(alpha)} byte values")
    rng = random.Random(20260101)
    pool = STRUCT + NUMS + UTF + bytes(range(32, 127))
    fuzz = [bytes(rng.choice(pool) for _ in range(rng.randint(5, 40))) for _ in range(9000)]
    fuzz += [bytes(rng.randrange(256) for _ in range(rng.randint(5, 40))) for _ in range(3000)]
    check("lexer: same invariant on random byte streams", first_violation(fuzz, progress_violation),
          f"{len(fuzz)} streams, fixed seed; sampling, not a proof")
    for mut, seeds, quote in (
            ("utf8-lead5-no-advance", [b"\xff"], False), ("string-ignores-eof", [b'"a'], False),
            ("hole-ignores-eof", [b'"${'], False), ("comment-ignores-eof", [b"/*"], False),
            ("backquote-ignores-eof", [b"`"], False), ("raw-rewind-to-start", [b"#a"], True),
            ("identifier-guard-removed", ["\u20ac".encode()], False)):
        control(mut, first_violation(seeds, lambda w: progress_violation(w, mut, quote)))


def utf8_violation(raw, mut=None):
    try:
        cp = ord(bytes(raw).decode("utf-8"))
    except (UnicodeDecodeError, TypeError):
        cp = None
    lx = Lexer(raw, mut)
    lx.read()
    got = lx.ch if lx.ok and lx.n == len(raw) else None
    if got != cp:
        return f"ReadUTF8Char={got} strict decoder={cp}"
    value, end, good = lx.decode_at(0)
    if (value if good and end == len(raw) else None) != cp:
        return f"DecodeUTF8At={value, good} strict decoder={cp}"
    return None


def lexer_utf8():
    edge = [0x00, 0x7f, 0x80, 0x8f, 0x90, 0x9f, 0xa0, 0xbf, 0xc0, 0xff]
    dom = [bytes(p) for p in itertools.product(range(256), range(256))]
    dom += [bytes((a, *r)) for a in range(0xe0, 0xf0) for r in itertools.product(edge, repeat=2)]
    dom += [bytes((a, *r)) for a in range(0xf0, 0x100) for r in itertools.product(edge, repeat=3)]
    dom = [d for d in dom if d != b"\r\n"] + [bytes([a]) for a in range(256)]
    check("UTF-8: ReadUTF8Char and DecodeUTF8At accept exactly the strict encoding", first_violation(dom, utf8_violation),
          f"{len(dom)} sequences: all 1-2 byte, boundary 3-4 byte")
    control("utf8-accept-surrogate", first_violation(dom, lambda r: utf8_violation(r, "utf8-accept-surrogate")))
    control("utf8-accept-overlong", first_violation(dom, lambda r: utf8_violation(r, "utf8-accept-overlong")))


def comment_violation(w, mut=None):
    data = b"/*" + bytes(w)
    depth, end = 0, None
    for m in re.finditer(rb"/\*|\*/", data):
        depth += 1 if m.group() == b"/*" else -1
        if depth == 0:
            end = m.end()
            break
    lx = Lexer(data, mut)
    try:
        _, _, got = lx.scan()
    except Stuck:
        return "no termination"
    want = (True, end) if end else (False, len(data))
    return None if (lx.closed, got) == want else f"closed/end {lx.closed, got}, bracket count gives {want}"


def raw_violation(w, mut=None):
    data = b"#" + bytes(w)
    m = re.match(rb"(#+)([\"'])(.*?)\2\1", data, re.S)
    lx = Lexer(data, mut)
    _, _, got = lx.scan()
    return None if (lx.ok, got if lx.ok else None) == (bool(m), m.end() if m else None) else f"ok={lx.ok} end={got}, regex={m}"


def hole_oracle(s):
    """Explicit-stack recognizer for a single-line string that starts at s[0] == '"'."""
    stack, i = ["S"], 1
    while i < len(s):
        top, two = stack[-1], s[i:i + 2]
        if top == "S":
            if two == "${":
                stack.append("H"); i += 2
            elif s[i] == '"':
                stack.pop(); i += 1
                if not stack:
                    return i
            else:
                i += 1
        elif two == "//" or s[i:i + 3] == '"""':    # no newline in the domain: always an error
            return None
        elif two == "/*":
            depth, i = 1, i + 2
            while depth:
                m = re.compile(r"/\*|\*/").search(s, i)
                if not m:
                    return None
                depth += 1 if m.group() == "/*" else -1
                i = m.end()
        else:
            if s[i] == '"':
                stack.append("S")
            elif s[i] == "{":
                stack.append("B")
            elif s[i] == "}":
                stack.pop()
            i += 1
    return None


def hole_violation(w, mut=None):
    text = '"${' + "".join(w)
    want = hole_oracle(text)
    lx = Lexer(text.encode(), mut)
    try:
        _, _, end = lx.scan()
    except Stuck:
        return "no termination"
    got = end if lx.closed and lx.ok else None
    if lx.depth:
        return "hole depth not restored"
    return None if got == want else f"string end {got}, stack recognizer gives {want}"


def lexer_nesting():
    c = lambda: words(b"/*a\n", 0, 8)
    check("comments: a block comment ends exactly when the nesting count returns to 0", first_violation(c(), comment_violation),
          "all bodies up to 8 bytes over / * a newline")
    for mut in ("comment-not-nested", "comment-open-overlaps"):
        control(mut, first_violation(c(), lambda w: comment_violation(w, mut)))
    r = lambda: words(b"#\"'a\n", 0, 7)
    check("raw strings: closed only by the same quote and the same number of #", first_violation(r(), raw_violation),
          "all tails up to 7 bytes")
    control("raw-ignores-hash-count", first_violation(r(), lambda w: raw_violation(w, "raw-ignores-hash-count")))
    h = lambda: itertools.chain(words('{}"$', 0, 7), words('{}"$/*a', 0, 5))
    check("interpolation: braces, strings, comments and inner ${} balance", first_violation(h(), hole_violation),
          "all hole texts up to 7 over {}\"$ and up to 5 with / * a")
    for mut in ("hole-ignores-open-brace", "hole-ignores-strings"):
        control(mut, first_violation(h(), lambda w: hole_violation(w, mut)))


INT = re.compile(rb"(0[xX][0-9a-fA-F][0-9a-fA-F_]*|0[oO][0-7][0-7_]*|0[bB][01][01_]*|0_*|[1-9][0-9_]*)([iu](8|16|32|64))?")


def int_violation(w, mut=None):
    data = bytes(w)
    lx = Lexer(data, mut)
    kind, _, end = lx.scan()
    got = kind == "int" and lx.diags == 0 and end == len(data)
    want = INT.fullmatch(data) is not None
    return None if got == want else f"accepted={got}, literal grammar={want}"


def lexer_numbers():
    def dom():
        for w in words(b"0189xob_iua", 0, 4):
            for head in b"01":
                yield (head, *w)
        for body in (b"0", b"17", b"0x1f", b"0b1", b"0o7", b"0b2", b"0o8", b"0x_1", b"01"):
            for s in (b"i8", b"u16", b"i32", b"u64", b"i128", b"u6", b"i", b"u08"):
                yield tuple(body + s)
    check("integers: radix digits, underscores, leading zero and suffix follow the literal grammar",
          first_violation(dom(), int_violation), "all literals up to 5 bytes over 11 byte values, plus suffix table")
    for mut in ("digits-ignore-radix", "suffix-unchecked"):
        control(mut, first_violation(dom(), lambda w: int_violation(w, mut)))

    def overflow(limit):
        value = 0
        for _ in range(limit):
            value = value << 4 | 0xf
        return None if value < 1 << 32 else f"{limit} hex digits need {value.bit_length()} bits"
    check("unicode escape: UNICODE_MAX_NUM = 8 digits fit the UInt32 accumulator", overflow(8))
    control("unicode-escape-9-digits", overflow(9))


# ---------------------------------------------------------------- Part 2: Pratt loop

# Loosest to tightest. Only the order matters; the source numbers have gaps at 4 and 12.
LEVELS = [["ASSIGN"], ["PIPELINE", "COMPOSITION"], ["COALESCING"], ["OR"], ["AND"], ["BITOR"], ["BITXOR"], ["BITAND"],
          ["NOTEQ", "EQUAL"], ["LT", "GT", "LE", "GE", "IS", "AS"], ["RANGEOP", "CLOSEDRANGEOP"],
          ["LSHIFT", "RSHIFT"], ["ADD", "SUB"], ["MUL", "MOD", "DIV"], ["EXP"]]
RIGHT = {"EXP", "COALESCING"}
CHAIN = {"ASSIGN", "RANGEOP", "EQUAL", "LT"}        # representatives used by IsNoneAssociative


def read_precedence(cjcj):
    with open(os.path.join(cjcj, "packages/lex/src/Tokens.cj"), encoding="utf-8") as f:
        text = f.read()
    body = text.split("func TokenKindIndex(", 1)[1].split("func ", 1)[0]
    index = {k: int(v) for k, v in re.findall(r"case TokenKind\.(\w+) => (\d+)", body)}
    table = text.split("TOKEN_TO_OPERATOR_PRECEDENCE: Array<UInt8> = [", 1)[1].split("]", 1)[0]
    values = [int(v) for v in re.findall(r"(\d+)u8", table)]
    return {k: values[i] for k, i in index.items()}


def table_violation(prec):
    rank = [{prec[k] for k in level} for level in LEVELS]
    if any(len(r) != 1 for r in rank):
        return f"one level has several precedences: {rank}"
    order = [r.pop() for r in rank]
    if any(a >= b for a, b in zip(order, order[1:])):
        return f"levels are not strictly increasing: {order}"
    for op in RIGHT:
        if [k for k, v in prec.items() if v == prec[op]] != [op]:
            return f"{op} shares its level, so its associativity is ambiguous"
    known = {k for level in LEVELS for k in level} | {"QUEST"}
    extra = sorted(k for k, v in prec.items() if v and k not in known)
    return f"unexpected operator tokens {extra}" if extra else None


def pratt(ops, prec, mut=None):
    """ParseExpr (ParseExpr.cj 583-626) on `0 op 1 op 2 ...`. Returns (tree, chain diagnostic)."""
    pos, chained = 0, False
    chain = {prec[k] for k in CHAIN}

    def parse(prev):
        nonlocal pos, chained
        base = pos
        while pos < len(ops):
            tok = ops[pos]
            before, cur = prec[prev] if prev else 0, prec[tok]
            if before > cur or (mut == "pratt-equal-always-returns" and before == cur and prev):
                return base
            if before == cur:
                if prev and cur in chain and mut != "pratt-no-chain-diagnostic":
                    chained = True
                right = tok in RIGHT and mut != "pratt-no-right-associativity"
                if not right and not (prev is None and cur == 0):
                    return base
            pos += 1
            base = (base, tok, parse(tok))
        return base
    return parse(None), chained


def split_tree(ops, prec, lo=0, hi=None):
    """Oracle: split at the loosest operator, last one if left associative, first one if right."""
    hi = len(ops) if hi is None else hi
    if lo == hi:
        return lo
    low = min(prec[o] for o in ops[lo:hi])
    at = [i for i in range(lo, hi) if prec[ops[i]] == low]
    i = at[0] if ops[at[0]] in RIGHT else at[-1]
    return (split_tree(ops, prec, lo, i), ops[i], split_tree(ops, prec, i + 1, hi))


def chain_in(tree, prec):
    if not isinstance(tree, tuple):
        return False
    left, op, right = tree
    same = isinstance(left, tuple) and prec[left[1]] == prec[op] and prec[op] in {prec[k] for k in CHAIN}
    return same or chain_in(left, prec) or chain_in(right, prec)


def pratt_violation(ops, prec, mut=None):
    tree, chained = pratt(ops, prec, mut)
    want = split_tree(ops, prec)
    if tree != want:
        return f"tree {tree}, precedence order gives {want}"
    if chained != chain_in(want, prec):
        return f"chain diagnostic {chained}, tree says {not chained}"
    return None


def pratt_checks(prec):
    check("precedence: 15 levels, strictly ordered; ** and ?? are alone in their level", table_violation(prec),
          "values read from Tokens.cj")
    control("exp-moved-to-mul-level", table_violation({**prec, "EXP": prec["MUL"]}))
    control("add-moved-to-mul-level", table_violation({**prec, "ADD": prec["MUL"], "SUB": prec["MUL"]}))
    # IS and AS take a type on the right, so they are not binary operators over expressions.
    binary = [k for level in LEVELS for k in level if k not in ("IS", "AS")]
    binary += sorted(k for k in prec if k.endswith("_ASSIGN"))
    reps = [level[0] for level in LEVELS]
    dom = lambda: itertools.chain(words(binary, 0, 3), words(reps, 4, 4))
    count = sum(len(binary) ** k for k in range(4)) + len(reps) ** 4
    check("Pratt loop: the tree and the chained-operator diagnostic match precedence and associativity",
          first_violation(dom(), lambda o: pratt_violation(o, prec)),
          f"{count} operator sequences: all {len(binary)} operators to length 3, one per level at length 4")
    for mut in ("pratt-equal-always-returns", "pratt-no-right-associativity", "pratt-no-chain-diagnostic"):
        control(mut, first_violation(dom(), lambda o: pratt_violation(o, prec, mut)))


# ---------------------------------------------------------------- Part 3: speculation and recovery

class Cursor:
    """PeekView/Next/DetectPrematureEnd over a token list. END ('$') is absorbing."""

    def __init__(self, toks, mut=None):
        self.t, self.i, self.mut, self.dead, self.fuel = toks, 0, mut, False, 40 * (len(toks) + 2)

    def tok(self): return self.t[self.i] if self.i < len(self.t) else "$"

    def next(self):
        self.i = min(self.i + 1, len(self.t))
        if self.mut != "watchdog-not-reset":
            self.dead = False                       # PeekView 224

    def spend(self):
        self.fuel -= 1
        if self.fuel < 0:
            raise Stuck()

    def premature_end(self):                        # ParserUtils.cj 318-326
        if self.dead or self.tok() == "$":
            self.next()
            return True
        if self.mut != "watchdog-not-set":
            self.dead = True
        return False

    def consume_until(self, kind):                  # ConsumeUntil/ConsumeCommon/SkipPairedBrackets
        while self.tok() != kind:
            self.spend()
            if self.tok() == "$" and self.mut != "recovery-no-end-check":
                break
            close = {"(": ")", "[": "]", "{": "}"}.get(self.tok())
            if close and self.mut != "recovery-ignores-brackets":
                self.next()
                self.consume_until(close)
            self.next()


def watchdog_violation(item, mut=None):
    """A `while (!Seeing(close)) { if (DetectPrematureEnd()) break; body }` loop.
    The body consumes `eat[token]` tokens; 0 models a body that rejects the token."""
    toks, eat = item
    p = Cursor(toks, mut)
    try:
        while p.tok() != ")":
            p.spend()
            if p.premature_end():
                break
            for _ in range(eat[p.tok()]):
                p.next()
    except Stuck:
        return "loop does not terminate"
    if all(eat.values()) and 2 not in eat.values() and ")" in toks and p.i != toks.index(")"):
        return f"valid input cut at token {p.i}, closer is at {toks.index(')')}"
    return None


def skip_violation(toks, mut=None):
    p = Cursor(toks, mut)
    try:
        p.consume_until(")")
    except Stuck:
        return "recovery does not terminate"
    stack = []
    for i, t in enumerate(toks):
        if not stack and t == ")":
            return None if p.i == i else f"stopped at {p.i}, first unnested ')' is at {i}"
        if t in "([":
            stack.append(")" if t == "(" else "]")
        elif t in ")]":
            if not stack or stack.pop() != t:
                return None                         # mismatched input: only termination is claimed
    return None if p.i == len(toks) else f"stopped at {p.i} without a target"


def speculate(toks, mut=None):
    """ParseRefExpr after `a <` inside a comma list closed by ')'. Returns (generic, cursor, diags)."""
    pos, diags = 0, 0

    def at(): return toks[pos] if pos < len(toks) else "$"

    def args():
        nonlocal pos, diags
        out = []
        if at() == ">":
            pos += 1
            diags += 1
            return True, out
        while True:
            if at() != "a":
                diags += 1
                return False, out
            pos += 1
            if at() == "<":
                pos += 1
                if not args()[0]:
                    return False, out
            out.append("a")
            if at() != ",":
                break
            pos += 1
            if at() == ">":
                break
        if at() != ">":
            diags += 1
            return False, out
        pos += 1
        return True, out

    good, out = args()
    # TypesMaybeConfusedWithExprWithComma recurses into nested arguments, so every type built
    # from names alone is ambiguous with an expression list.
    if good and len(out) >= 2 and at() not in ")(,.<>" and mut != "generic-no-follow-check":
        good = False
    if good:
        return True, pos, diags
    return False, pos if mut == "generic-no-cursor-reset" else 0, diags if mut == "generic-keeps-diagnostics" else 0


ARG = "a"
for _ in range(3):
    ARG = rf"a(?:<(?:{ARG}(?:,{ARG})*,?)?>)?"
GENERIC = re.compile(rf"(?:{ARG}(?:,{ARG})*,?)?>")
CONFUSED = re.compile(rf"{ARG}(?:,{ARG})+,?>(?![)(,.<>])")


def generic_violation(w, mut=None):
    text = "".join(w)
    m = GENERIC.match(text)
    want = (True, m.end()) if m and not CONFUSED.match(text) else (False, 0)
    good, pos, diags = speculate(text, mut)
    if (good, pos) != want:
        return f"generic/cursor {good, pos}, grammar gives {want}"
    return "diagnostics survive a rejected speculation" if not good and diags else None


def combined(text, mut=None):
    """CombinedKind (ParserUtils.cj 499-519) over the split single-character tokens."""
    toks = [(c, i) for i, c in enumerate(text) if c != " "]
    order = [">>", ">>=", ">=", "??"] if mut == "combine-short-first" else [">>=", ">>", ">=", "??"]
    for kind in order:
        got = toks[:len(kind)]
        if "".join(c for c, _ in got) == kind and (
                mut == "combine-ignores-adjacency" or all(b[1] == a[1] + 1 for a, b in zip(got, got[1:]))):
            return kind
    return toks[0][0]


def combine_violation(w, mut=None):
    text = w[0] + "".join(w[1])
    want = re.match(r">>=|>>|>=|\?\?|>|\?", text).group()
    got = combined(text, mut)
    return None if got == want else f"{got!r}, maximal munch gives {want!r}"


def parser_checks():
    g = lambda: words("a<>,(1", 0, 7)
    check("generic `<`: accepted only for a complete argument list with a legal follower; otherwise full rollback",
          first_violation(g(), generic_violation), "all token strings after `a <` up to length 7, comma-list context")
    for mut in ("generic-no-follow-check", "generic-no-cursor-reset", "generic-keeps-diagnostics"):
        control(mut, first_violation(g(), lambda w: generic_violation(w, mut)))
    c = lambda: itertools.product(">?", words(">=? ", 0, 5))
    check("split `>` and `?` recombine to the maximal-munch operator, only when adjacent",
          first_violation(c(), combine_violation), "all strings up to length 6")
    for mut in ("combine-ignores-adjacency", "combine-short-first"):
        control(mut, first_violation(c(), lambda w: combine_violation(w, mut)))
    eats = [dict(zip("xy(", e)) for e in itertools.product((0, 1, 2), repeat=3)]
    w = lambda: ((t, e) for t in words("xy()", 0, 5) for e in eats)
    check("recovery watchdog: the loop ends for any body and never cuts valid input",
          first_violation(w(), watchdog_violation), "all token strings up to length 5, bodies consuming 0, 1 or 2 tokens")
    for mut in ("watchdog-not-set", "watchdog-not-reset"):
        control(mut, first_violation(w(), lambda x: watchdog_violation(x, mut)))
    s = lambda: words("x()[]", 0, 7)
    check("ConsumeUntil: ends on every stream and stops at the first unnested target",
          first_violation(s(), skip_violation), "all token strings up to length 7")
    for mut in ("recovery-no-end-check", "recovery-ignores-brackets"):
        control(mut, first_violation(s(), lambda x: skip_violation(x, mut)))


# ---------------------------------------------------------------- findings and entry point

def first_end(data):
    return Lexer(data).scan()[2]


def quote_reads(n):
    lx = Lexer(b'#" ' * n, quote=True)
    lx.tokens()
    return lx.reads


def findings(cjcj):
    src = os.path.join(cjcj, "packages/parse/src")
    text = "".join(open(os.path.join(src, f), encoding="utf-8").read() for f in sorted(os.listdir(src)) if f.endswith(".cj"))
    bound = re.search(r"(?i)max\w*(depth|nest|recurs)|(depth|nest|recurs)\w*(limit|max)", text)
    find("the parser has no nesting bound; deeply nested parentheses end in an uncaught StackOverflowError",
         bound is None, "ParseAtom.cj (ParseLeftParenExprInKind), ParseExpr.cj:583, ParserUtils.cj:136", "reproduced on a prebuilt cjc")
    lx = Lexer(b'"${' + b"{" * 60)
    lx.scan()
    find("the interpolation scanner recurses once per `{` with no bound", lx.maxdepth == 61, "Lexer.cj:2287",
         "reproduced on a prebuilt cjc")
    data = b'"x${1 /* c\n + 2}y"'
    find("a block comment cut by a newline in a single-line hole returns true at level > 0, so the string continues on the next line",
         first_end(data) == len(data), "Lexer.cj:2443-2465", "model; a compiler probe gave consistent diagnostics")
    find("an unterminated single-line string swallows its newline, so no NL token follows", first_end(b'"a\nb') == 3,
         "Lexer.cj:2188-2190", "model only")
    find("`\\u` without `{` consumes the next character, including the closing quote", first_end(b'"\\u"\nb') == 5,
         "Lexer.cj:1458-1467", "model only")
    small, large = quote_reads(100), quote_reads(200)
    find("in quote context each unterminated `#\"` rescans to end of input (quadratic)", large > 3.5 * small,
         "Lexer.cj:2421-2424", f"model only: {small} reads for 300 bytes, {large} for 600")


def check_anchors(cjcj):
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
        anchors = json.load(f)["anchors"]
    missing, total = [], 0
    for a in anchors:
        try:
            with open(os.path.join(cjcj, a["file"]), encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            text = ""
            print(f"       cannot read {a['file']}: {e.strerror}")
        total += len(a["symbols"])
        missing += [f"{a['file']}: {s}" for s in a["symbols"] if s not in text]
    check("source anchors", missing or None, f"{total} source lines in {len(anchors)} groups")
    return not missing


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated", help="cjcj source checkout (read only)")
    args = ap.parse_args()
    if not check_anchors(args.cjcj):
        print("RESULT: FAIL (source differs from the modelled text)")
        return 1
    lexer_progress()
    lexer_utf8()
    lexer_nesting()
    lexer_numbers()
    pratt_checks(read_precedence(args.cjcj))
    parser_checks()
    findings(args.cjcj)
    if FAILS:
        print(f"RESULT: FAIL ({len(FAILS)}): " + "; ".join(FAILS))
        return 1
    print(f"RESULT: PASS; negative controls: {len(CONTROLS)}; findings: {len(FINDS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
