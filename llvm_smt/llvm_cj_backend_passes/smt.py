"""Small bit-vector layer that emits SMT-LIB2 and evaluates it with Z3.

Backend: the libz3 of the Python `z3` package when it imports, otherwise the system libz3
through ctypes. There is no fallback that skips solving: without Z3, load() raises.
"""
import ctypes
import ctypes.util
import glob
import os
import re

TIMEOUT_MS = 15000


def load():
    errors = []
    names = []
    try:
        import z3
        for path in z3.__path__:  # the wheel ships its own libz3
            names += sorted(glob.glob(os.path.join(path, "lib", "libz3.*")))
    except Exception as e:  # missing or broken package: use the system library
        errors.append(str(e))
    names += [ctypes.util.find_library("z3"), "libz3.so.4", "libz3.so", "libz3.dylib"]
    for n in names:
        if not n:
            continue
        try:
            return ctypes.CDLL(n), "ctypes " + n
        except OSError as e:
            errors.append(str(e))
    raise RuntimeError("Z3 not found (python3-z3 or libz3 required): " + "; ".join(errors))


class Solver:
    def __init__(self):
        self.lib, self.name = load()
        z = self.lib
        z.Z3_mk_config.restype = ctypes.c_void_p
        z.Z3_mk_config.argtypes = []
        z.Z3_mk_context.restype = ctypes.c_void_p
        z.Z3_mk_context.argtypes = [ctypes.c_void_p]
        z.Z3_del_context.argtypes = [ctypes.c_void_p]
        z.Z3_eval_smtlib2_string.restype = ctypes.c_char_p
        z.Z3_eval_smtlib2_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    def check(self, formulas):
        """Return ('sat', model) / ('unsat', {}) / (other text, {})."""
        decls = {}
        for f in formulas:
            decls.update(f.vars)
        lines = ["(set-option :timeout %d)" % TIMEOUT_MS]
        for n, w in sorted(decls.items()):
            lines.append("(declare-const %s %s)" % (n, "(_ BitVec %d)" % w if w else "Bool"))
        lines += ["(assert %s)" % f.s for f in formulas]
        text = "\n".join(lines)
        ctx = self.lib.Z3_mk_context(self.lib.Z3_mk_config())
        try:
            out = self.lib.Z3_eval_smtlib2_string(ctx, (text + "\n(check-sat)").encode()).decode()
            verdict = out.strip()
            if verdict != "sat" or not decls:
                return verdict, {}
            q = "(get-value (%s))" % " ".join(sorted(decls))
            vals = self.lib.Z3_eval_smtlib2_string(ctx, q.encode()).decode()
        finally:
            self.lib.Z3_del_context(ctx)
        model = {}
        for n, v in re.findall(r"\((\w+) (#x[0-9a-f]+|#b[01]+|true|false)\)", vals):
            model[n] = (v == "true") if v in ("true", "false") else int(v[2:], 16 if v[1] == "x" else 2)
        return "sat", model


class E:
    """An SMT expression: width 0 is Bool, otherwise a bit-vector."""

    def __init__(self, s, w, vars_=None):
        self.s, self.w, self.vars = s, w, vars_ or {}

    def _c(self, o):
        if isinstance(o, E):
            assert o.w == self.w, "width mismatch %d/%d" % (self.w, o.w)
            return o
        return bv(o, self.w)

    def _b(self, op, o, w=None):
        o = self._c(o)
        return E("(%s %s %s)" % (op, self.s, o.s), self.w if w is None else w, {**self.vars, **o.vars})

    def __add__(self, o): return self._b("bvadd", o)
    def __sub__(self, o): return self._b("bvsub", o)
    def __mul__(self, o): return self._b("bvmul", o)
    def __and__(self, o): return self._b("bvand", o)
    def __or__(self, o): return self._b("bvor", o)
    def __xor__(self, o): return self._b("bvxor", o)
    def __invert__(self): return E("(bvnot %s)" % self.s, self.w, self.vars)
    def __lshift__(self, o): return self._b("bvshl", o)
    def lshr(self, o): return self._b("bvlshr", o)
    def ashr(self, o): return self._b("bvashr", o)
    def udiv(self, o): return self._b("bvudiv", o)
    def sdiv(self, o): return self._b("bvsdiv", o)
    def srem(self, o): return self._b("bvsrem", o)
    def eq(self, o):
        if self.w == 0 and not isinstance(o, E):
            return self if o else Not(self)
        return self._b("=", o, 0)
    def ne(self, o): return Not(self.eq(o))
    def ult(self, o): return self._b("bvult", o, 0)
    def ule(self, o): return self._b("bvule", o, 0)
    def ugt(self, o): return self._b("bvugt", o, 0)
    def uge(self, o): return self._b("bvuge", o, 0)
    def slt(self, o): return self._b("bvslt", o, 0)
    def sle(self, o): return self._b("bvsle", o, 0)
    def sgt(self, o): return self._b("bvsgt", o, 0)
    def sge(self, o): return self._b("bvsge", o, 0)
    def zext(self, w): return E("((_ zero_extend %d) %s)" % (w - self.w, self.s), w, self.vars)
    def sext(self, w): return E("((_ sign_extend %d) %s)" % (w - self.w, self.s), w, self.vars)
    def bits(self, hi, lo): return E("((_ extract %d %d) %s)" % (hi, lo, self.s), hi - lo + 1, self.vars)


def bv(v, w): return E("(_ bv%d %d)" % (v % (1 << w), w), w)
def BV(n, w=64): return E(n, w, {n: w})
def Bool(n): return E(n, 0, {n: 0})


def _n(op, xs):
    v = {}
    for x in xs:
        v.update(x.vars)
    return E("(%s %s)" % (op, " ".join(x.s for x in xs)), 0, v)


def And(*xs): return _n("and", xs)
def Or(*xs): return _n("or", xs)
def Not(x): return _n("not", [x])
def Implies(a, b): return _n("=>", [a, b])


def Ite(c, a, b):
    return E("(ite %s %s %s)" % (c.s, a.s, b.s), a.w, {**c.vars, **a.vars, **b.vars})
