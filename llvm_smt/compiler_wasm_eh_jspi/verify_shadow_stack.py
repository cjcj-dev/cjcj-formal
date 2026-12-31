"""rt_wasm shadow-root chain: push/pop/unwind restoration and context park/restore."""
import z3
from z3 import And, BitVec, If, Or, Select, Store, UGT, ULT

W = z3.BitVecSort(32)


def run(suite, cjcj, rt):
    mem = z3.Array("mem", W, W)
    top, f, g, slot, val, junk = (BitVec(n, 32) for n in ("top", "f", "g", "slot", "val", "junk"))
    # Word-addressed frame: prev at f, slots at f+3 .. f+3+n. Frames live on a downward C stack.
    n = BitVec("nslots", 32)
    placed = [f != 0, ULT(f, 1 << 24), ULT(n, 1 << 20), UGT(slot, f + 2), ULT(slot, f + 3 + n)]
    pushed = Store(mem, f, top)
    written = Store(pushed, slot, val)

    suite.prove("normal return: pop restores the caller's root top", placed, Select(written, f) == top)
    suite.control("normal return: a slot store overlapping prev loses it",
                  [f != 0, z3.UGE(slot, f), ULT(slot, f + 3 + n), ULT(f, 1 << 24), ULT(n, 1 << 20)],
                  Select(written, f) == top)

    # An unwinding callee leaves an arbitrary root top; the handler restores the saved local.
    threw = z3.Bool("threw")
    callee_top = If(threw, junk, f)
    suite.prove("throw: restoring the saved top is independent of the callee's top", placed,
                If(threw, top, Select(written, f)) == top)
    suite.control("throw: popping through the callee's top leaks frames", [*placed, threw],
                  Select(written, callee_top) == top)

    # Rethrow through an inner frame g pushed on top of f.
    nested = Store(written, g, f)
    two = [*placed, g != 0, ULT(g, f), ULT(g + 3, f)]
    suite.prove("rethrow: inner handler restores f, outer restores top", two,
                And(Select(nested, g) == f, Select(nested, Select(nested, g)) == top))
    suite.control("rethrow: the inner restore alone does not reach the caller's top", two, Select(nested, g) == top)

    # Inductive step: a callee that preserves top, called inside a frame, preserves top.
    pres = z3.Function("callee_exit_top", W, W)
    suite.prove("induction: balanced callee inside a frame is balanced", [*placed, pres(f) == f],
                Select(written, pres(f)) == top)
    suite.control("induction: an unbalanced callee breaks the caller", placed, Select(written, pres(f)) == top)

    # markChain requires prev == 0 or prev > f.
    ordered = Or(top == 0, UGT(top, f))
    suite.prove("chain order: pushing below the current top keeps the chain ascending", [*two, ordered],
                And(UGT(Select(nested, g), g), Or(Select(nested, f) == 0, UGT(Select(nested, f), f))))
    suite.control("chain order: a frame above the current top would be cut off by markChain", [*placed, top != 0],
                  UGT(Select(written, f), f))

    # cjw_switch_context: cur.parkedTop := root; root := next.parkedTop.
    a, b, root, moved = (BitVec(x, 32) for x in ("ctxA", "ctxB", "root", "movedB"))

    def switch(parked, live, cur, nxt, park=True):
        parked = Store(parked, cur, live) if park else parked
        return parked, Select(parked, nxt)
    parked = z3.Array("parked", W, W)
    distinct = [a != b, a != 0, b != 0]
    p1, r1 = switch(parked, root, a, b)
    _, r2 = switch(p1, moved, b, a)
    suite.prove("context switch: suspend+resume round trip restores the host root", distinct, r2 == root)
    suite.prove("context switch: a parked context keeps its own root", distinct, And(Select(p1, a) == root, r1 == Select(parked, b)))
    q1, _ = switch(parked, root, a, b, park=False)
    _, s2 = switch(q1, moved, b, a)
    suite.control("context switch: skipping the park loses the root", distinct, s2 == root)
    suite.control("context switch: aliasing contexts mix up roots", [a != 0], r2 == root)

    # enterFiberEx(propagateExc): the in-flight exception is moved, not copied.
    exc = z3.Array("exc", W, W)
    e = Select(exc, a)
    after = If(e != 0, Store(Store(exc, a, 0), b, e), exc)
    suite.prove("resume_unwind moves the exception root to the fiber exactly once", [*distinct, e != 0],
                And(Select(after, a) == 0, Select(after, b) == e))
    suite.control("a missing clear would leave it rooted twice", [*distinct, e != 0], Select(Store(exc, b, e), a) == 0)
