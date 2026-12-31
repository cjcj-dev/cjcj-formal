#!/usr/bin/env python3
"""Inductive and local obligations over mathematical integers and token arrays.

For each theorem Z3 must find a feasible premise and refute a counterexample.
For each mutant the *same* assumptions must admit a counterexample. No compiler
or external build is invoked. Source reads bind the operator classes to cjcj.
"""
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(os.environ.get("CJCJ_ROOT", "/tmp/wt_cjcj_integrated"))
TIMEOUT = 15000
RIGHT = {"EXP", "COALESCING"}
NONASSOC = {0, 9, 10, 11}


def source(path):
    return (ROOT / "packages" / path).read_text(encoding="utf-8")


def operators():
    """Map via TokenKindIndex, since the precedence array has spare entries."""
    tokens = source("lex/src/Tokens.cj")
    expr = source("parse/src/ParseExpr.cj")
    diag = source("parse/src/ParserDiag.cj")
    table = tokens.split("TOKEN_TO_OPERATOR_PRECEDENCE:", 1)[1].split("]", 1)[0]
    levels = [int(x) for x in re.findall(r"(\d+)u8", table)]
    prec = {k: levels[int(i)] for k, i in re.findall(r"case TokenKind\.(\w+) => (\d+)", tokens)}
    assignment = expr.split("func IsAssignment(", 1)[1].split("=> true", 1)[0]
    assign = set(re.findall(r"TokenKind\.(\w+)", assignment))
    result = {k: p for k, p in prec.items() if p or k in assign}
    expected = {
        0: "ASSIGN ADD_ASSIGN SUB_ASSIGN MUL_ASSIGN EXP_ASSIGN DIV_ASSIGN MOD_ASSIGN "
           "AND_ASSIGN OR_ASSIGN BITAND_ASSIGN BITOR_ASSIGN BITXOR_ASSIGN LSHIFT_ASSIGN RSHIFT_ASSIGN",
        1: "PIPELINE COMPOSITION QUEST", 2: "COALESCING", 3: "OR", 5: "AND",
        6: "BITOR", 7: "BITXOR", 8: "BITAND", 9: "NOTEQ EQUAL",
        10: "LT GT LE GE IS AS", 11: "RANGEOP CLOSEDRANGEOP", 13: "LSHIFT RSHIFT",
        14: "ADD SUB", 15: "MUL MOD DIV", 16: "EXP",
    }
    ties = expr.split("else if (preP == curP)", 1)[1].split("return base", 1)[0]
    right = set(re.findall(r"tok.kind != TokenKind\.(\w+)", ties))
    none = diag.split("func IsNoneAssociative(", 1)[1].split("}", 1)[0]
    nonassoc = {prec[k] for k in re.findall(r"Precedence\(TokenKind\.(\w+)\)", none)}
    if (result != {k: p for p, names in expected.items() for k in names.split()}
            or prec["DOT"] != 0 or right != RIGHT or nonassoc != NONASSOC
            or "preT.Begin().IsZero()" not in ties or "preP > curP" not in expr):
        raise AssertionError("review updated precedence or associativity rules")
    return result


def z3_run(script):
    if shutil.which("z3"):
        return subprocess.run(["z3", "-in", "-smt2"], input=script, text=True,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ImportError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)
    # Support hosts with only the system shared library.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Z3 required (z3, z3-solver or libz3)")
    ptr, string = ctypes.c_void_p, ctypes.c_char_p
    for fn, args, ret in (
        (lib.Z3_mk_config, [], ptr), (lib.Z3_del_config, [ptr], None),
        (lib.Z3_mk_context, [ptr], ptr), (lib.Z3_del_context, [ptr], None),
        (lib.Z3_eval_smtlib2_string, [ptr, string], string),
    ):
        fn.argtypes, fn.restype = args, ret
    config = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(config)
    lib.Z3_del_config(config)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


class Proofs:
    def __init__(self):
        self.script = [f"(set-option :timeout {TIMEOUT})"]
        self.expected = []

    def prove(self, name, integers, assumptions, claim, mutant=None, definitions=""):
        lines = self.script
        lines.append("(push)")
        lines.extend(f"(declare-const {x} Int)" for x in integers.split())
        lines.extend([definitions, f"(assert {assumptions})", "(check-sat)"])
        self.expected.append((name, "feasibility", "sat"))
        for prop, kind, verdict in [(claim, "proof", "unsat"), (mutant, "mutation", "sat")]:
            if prop:
                lines.extend(["(push)", f"(assert (not {prop}))", "(check-sat)", "(pop)"])
                self.expected.append((name, kind, verdict))
        lines.append("(pop)")

    def check(self):
        results = z3_run("\n".join(self.script)).splitlines()
        if len(results) != len(self.expected):
            raise RuntimeError(f"unexpected SMT output {results}")
        for (name, kind, want), got in zip(self.expected, results):
            if got != want:
                raise AssertionError(f"{name} {kind} expected {want}, got {got}")
            if kind == "proof":
                print(f"[PASS] Z3 {name} (SAT premises, UNSAT negation)")
            elif kind == "mutation":
                print(f"[NEG] Z3 {name} mutant admits a counterexample")


def pratt(p, ops):
    # Quotient by precedence after checking that right-binding classes are
    # homogeneous. DOT is the synthetic zero-position caller. IS/AS consume
    # a type instead of pushing another expression frame.
    rights = {ops[k] for k in RIGHT}
    if {k for k in ops if ops[k] in rights} != RIGHT:
        raise AssertionError("mixed right-associative class")
    levels = " ".join(f"(= x {n})" for n in sorted(set(ops.values())))
    ties = " ".join(f"(= b {n})" for n in sorted(rights))
    defs = f"""
    (define-fun valid ((x Int)) Bool (or {levels}))
    (declare-const initial Bool)
    (define-fun right () Bool (or {ties}))
    (define-fun j () Int (+ i skipped width))
    (define-fun take () Bool
      (not (or (> a b) (and (= a b) (not right) (not (and initial (= b 0)))))))
    (define-fun tighter () Bool
      (or (> b a) (and (= b a) (or right initial) (> j i))))"""
    guards = """(and (valid a) (valid b) (=> initial (= a 0))
                     (<= 0 i) (>= skipped 0) (<= 1 width) (<= width 3))"""
    p.prove("Pratt strict precedence except right ties and synthetic root",
            "a b i skipped width", guards,
            """(and (= take tighter) (=> take (or (> b a) (and (= b a) (> j i))))
                    (=> (and take (not initial) (not right)) (> b a))
                    (=> (and take (not initial) (= b a)) right)
                    (=> (and (not initial) (= a b) right) take))""",
            "(= (>= b a) tighter)", defs)
    # To include returns, charge two units per remaining token and one per frame.
    p.prove("Pratt push, type RHS and return rank", "n frames width delta",
            """(and (>= n 0) (> frames 0)
               (or (and (= width 0) (= delta (- 1)))
                   (and (<= 1 width) (<= width 3) (<= width n)
                        (or (= delta 1) (= delta 0)))))""",
            """(and (>= (+ frames delta) 0) (>= (- n width) 0)
                    (< (+ (* 2 (- n width)) frames delta) (+ (* 2 n) frames)))""",
            "(< (+ (* 2 n) frames delta) (+ (* 2 n) frames))")
    p.prove("synchronization consumes input or unwinds at END", "n d",
            "(and (>= n 0) (>= d 0) (> (+ n d) 0))",
            """(and (>= next 0) (< next (+ (* 2 n) d)))""",
            definitions="""(declare-const opens Bool)
              (define-fun next () Int
                 (ite (= n 0) (- d 1) (+ (* 2 (- n 1)) d (ite opens 1 0))))""")


def lex(p):
    # k = length of the maximal hash run after the candidate quote.
    # i = tmp - pNext. count is the remaining UInt32, lifted to Int.
    inv = "(and (<= 1 h) (<= h 4294967295) (<= 0 i) (<= i k) (>= count 0) (= (+ i count) h))"
    p.prove("raw delimiter loop entry", "h k",
            "(and (<= 1 h) (<= h 4294967295) (>= k 0))",
            f"(let ((i 0) (count h)) {inv})")
    p.prove("raw delimiter loop induction and decreasing count", "h k i count",
            f"(and {inv} (< i k) (> count 0))",
            f"(let ((before count) (i (+ i 1)) (count (- count 1))) (and {inv} (< count before)))",
            f"(let ((i (+ i 1))) {inv})")
    p.prove("raw matching quote, exact consumption and residual hashes", "h k i count pos",
            f"(and {inv} (>= pos 0) (or (= i k) (= count 0)))",
            """(and (= closes (and same (>= k h)))
                    (=> closes (and (= i h) (= (- (+ pos 1 k) end) (- k h))))
                    (=> (not closes) (= end (+ pos 1))))""",
            "(= closes (and same (= k h)))",
            """(declare-const same Bool)
               (define-fun closes () Bool (and same (> k 0) (= count 0)))
               (define-fun end () Int (+ pos 1 (ite closes h 0)))""")
    # Initial opening already consumed. Only positive levels execute a step.
    p.prove("comment base after /*", "depth opens closes",
            "(and (= depth 1) (= opens 1) (= closes 0))",
            "(and (> depth 0) (= depth (- opens closes)))")
    p.prove("nested comment prefix balance and first zero", "depth opens closes event",
            """(and (> depth 0) (>= closes 0) (= depth (- opens closes))
                    (<= (- 1) event) (<= event 1))""",
            """(and (= next (- (+ opens (ite (= event 1) 1 0))
                                  (+ closes (ite (= event (- 1)) 1 0))))
                    (>= next 0) (= (= next 0) (and (= depth 1) (= event (- 1)))))""",
            "(= next (ite (= event 1) depth (+ depth event)))",
            "(define-fun next () Int (+ depth event))")


def splice(p):
    # ParseQuoteDollarInterpolationWithParen leaves its matching RPAREN to
    # the caller's Next(). A balanced payload cannot discharge an outer '('.
    p.prove("splice close returns to the saved quote depth", "outer opened closed",
            "(and (> outer 0) (>= closed 0) (>= opened closed))",
            """(and (>= after outer) (= (= after outer) (= opened closed))
                    (=> (> opened closed) (> after outer)))""",
            "(> after outer)",
            """(define-fun before () Int (+ outer 1 (- opened closed)))
               (define-fun after () Int (- before 1))""")
    # Replace the entire $id or $(expr) span [lo,hi) by m tokens, possibly
    # empty. For arbitrary output j, each selected source index is in bounds.
    defs = """
      (declare-const original (Array Int Int))
      (declare-const fragment (Array Int Int))
      (define-fun end () Int (+ lo m))
      (define-fun size () Int (+ end (- n hi)))
      (define-fun src () Int (+ j (- hi end)))
      (define-fun emitted () Int
        (ite (< j lo) (select original j)
          (ite (< j end) (select fragment (- j lo)) (select original src))))"""
    p.prove("quote splice partitions tokens without loss or overlap", "lo hi n m j",
            """(and (<= 0 lo) (< lo hi) (<= hi n) (>= m 0) (<= 0 j) (< j size))""",
            """(and (= size (+ n m (- lo hi)))
                (=> (< j lo) (and (< j n) (= emitted (select original j))))
                (=> (and (<= lo j) (< j end))
                    (and (<= 0 (- j lo)) (< (- j lo) m)
                         (= emitted (select fragment (- j lo)))))
                (=> (>= j end) (and (<= hi src) (< src n)
                                    (= emitted (select original (+ hi (- j end)))))))""",
            "(=> (>= j end) (= emitted (select original (+ src 1))))", defs)
    # Conversely, every untouched token has an output position. This also
    # checks deletion (m = 0) and insertion before the final suffix.
    p.prove("splice preserves each untouched source index", "lo hi n m i",
            """(and (<= 0 lo) (< lo hi) (<= hi n) (>= m 0) (<= 0 i) (< i n)
                 (or (< i lo) (>= i hi)))""",
            """(and (<= 0 j) (< j size) (or (< j lo) (>= j end))
                    (= emitted (select original i)))""",
            definitions="(define-fun j () Int (ite (< i lo) i (+ i m (- lo hi))))" + defs)
    p.prove("escaped delimiter span and dollar dispatch", "start width",
            "(and (>= start 0) (> width 0))",
            """(and (= wide escaped) (= dispatch (and dollar (not escaped)))
                    (= (- stop (ite escaped (+ start 1) start)) width)
                    (=> escaped (= depthDelta 0)))""",
            "(= dispatch dollar)",
            """(declare-const escaped Bool) (declare-const dollar Bool)
               (declare-const leftParen Bool)
               (define-fun stop () Int (+ start width (ite escaped 1 0)))
               (define-fun wide () Bool (= stop (+ start width 1)))
               (define-fun dispatch () Bool (and (not wide) dollar))
               (define-fun depthDelta () Int
                  (ite (or wide dollar) 0 (ite leftParen 1 (- 1))))""")


def main():
    proofs = Proofs()
    pratt(proofs, operators())
    lex(proofs)
    splice(proofs)
    proofs.check()


if __name__ == "__main__":
    main()
