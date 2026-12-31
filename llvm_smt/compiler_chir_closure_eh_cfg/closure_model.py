"""Capture boxing: the heap is a Z3 array and every actor reaches the variable through real loads."""
from harness import prove, z3

BV = z3.BitVecSort(16)
FRAME, LAMBDA, NESTED = 0, 1, 2


def bv(name):
    return z3.BitVec(name, 16)


def boxed(steps=4, copy=None, frame_keeps_slot=False, fresh=True):
    """One variable, its frame, a lambda and a lambda nested in it. Returns (hypotheses, claim).

    copy: None | "lambda" | "nested", the environment that stores a private copy instead of the box.
    """
    slot, box, env1, env2, spare = z3.Consts("slot box env1 env2 spare", BV)
    init, early = bv("init"), bv("early")
    mem = z3.Array("heap", BV, BV)
    hyp = [z3.Distinct(slot, box, env1, env2, spare)] if fresh else [z3.Distinct(slot, box, env2, spare)]
    own = slot if frame_keeps_slot else box
    mem = z3.Store(mem, own, init)
    mem = z3.Store(mem, own, early)              # a frame write before the closure exists
    cell = early                                 # reference semantics: one shared variable

    def capture(mem, env, pointer, private):
        if private:
            mem = z3.Store(mem, spare, z3.Select(mem, pointer))
            pointer = spare
        return z3.Store(mem, env, pointer)

    mem = capture(mem, env1, box, copy == "lambda")
    mem = capture(mem, env2, z3.Select(mem, env1), copy == "nested")
    good = []
    for i in range(steps):
        actor, write, value = z3.Int(f"actor{i}"), z3.Bool(f"write{i}"), bv(f"value{i}")
        hyp += [actor >= FRAME, actor <= NESTED]
        pointer = z3.If(actor == FRAME, own, z3.If(actor == LAMBDA, z3.Select(mem, env1), z3.Select(mem, env2)))
        good.append(z3.Or(write, z3.Select(mem, pointer) == cell))
        mem = z3.If(write, z3.Store(mem, pointer, value), mem)
        cell = z3.If(write, value, cell)
    return hyp, z3.And(good)


def snapshot(field_shared=False):
    """An SSA value stored in an environment field; later stores hit any address but that field."""
    env, nested = z3.Consts("snap_env snap_nested", BV)
    x = bv("captured")
    mem = z3.Store(z3.Array("snap_heap", BV, BV), env, x)
    mem = z3.Store(mem, nested, z3.Select(mem, env))
    hyp = [env != nested]
    for i in range(4):
        at, value = bv(f"at{i}"), bv(f"other{i}")
        if not field_shared:
            hyp += [at != env, at != nested]
        mem = z3.Store(mem, at, value)
    return hyp, z3.And(z3.Select(mem, env) == x, z3.Select(mem, nested) == x)


def loop_boxes(hoisted=False):
    """The box is allocated where the variable was, so each iteration owns a fresh cell."""
    box1, box2 = z3.Consts("iter_box1 iter_box2", BV)
    v1, v2 = bv("iter_v1"), bv("iter_v2")
    mem = z3.Store(z3.Store(z3.Array("iter_heap", BV, BV), box1, v1), box2, v2)
    return [box1 == box2 if hoisted else box1 != box2], z3.And(z3.Select(mem, box1) == v1, z3.Select(mem, box2) == v2)


def return_slot(copy_at_exit=True):
    """The caller reads the original return slot, so the box is copied back before EXIT."""
    slot, box = z3.Consts("ret_slot ret_box", BV)
    first, last = bv("ret_first"), bv("ret_last")
    mem = z3.Store(z3.Array("ret_heap", BV, BV), box, first)
    if not copy_at_exit:
        mem = z3.Store(mem, slot, z3.Select(mem, box))
    mem = z3.Store(mem, box, last)               # written by a closure or by the frame
    if copy_at_exit:
        mem = z3.Store(mem, slot, z3.Select(mem, box))
    return [slot != box], z3.Select(mem, slot) == last


def check(name, model, **mutants):
    hyp, claim = model()
    # A mutant changes the program, hence its claim too; bind the broken claim to a name prove() can negate.
    ok = z3.Bool(name + "_holds")
    prove(name, hyp + [ok == claim], ok,
          {label.replace("_", " "): h + [ok == c] for label, (h, c) in mutants.items()})


def run():
    check("closure.mutable_box_aliasing", boxed,
          lambda_env_copies_value=boxed(copy="lambda"), nested_env_copies_value=boxed(copy="nested"),
          frame_use_not_rewritten=boxed(frame_keeps_slot=True), box_not_fresh=boxed(fresh=False))
    check("closure.immutable_snapshot", snapshot, field_aliases_written_cell=snapshot(field_shared=True))
    check("closure.box_per_iteration", loop_boxes, box_hoisted_out_of_loop=loop_boxes(hoisted=True))
    check("closure.return_slot_copy", return_slot, copy_at_allocation=return_slot(copy_at_exit=False))
