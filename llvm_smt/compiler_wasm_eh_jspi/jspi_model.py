"""Exhaustive BFS of JSPI suspend/resume with per-context shadow roots (mirrors WasmJspiRoots.tla).

One JS thread, two promising exports (fibers 1, 2) and one ordinary export E. A stack pointer is
(region, depth): region 0 is the host C stack, region i is fiber i's slab. Context 0 is the host.
"""
from collections import deque
from typing import NamedTuple

ASM = "packages/rt_wasm/asm/wasm_eh_jspi.cj"
FIBERS = (1, 2)
MAX_SUSPENDS = 2


class State(NamedTuple):
    ctl: tuple      # synchronous activations, innermost last: fiber id, or "E"
    sp: tuple       # __stack_pointer
    active: int     # g_activeFiber
    ctx: int        # current CjwExecContext
    root: str       # live WORKER_ROOT slot ("" = empty chain)
    parked: tuple   # parkedTop per context 0..2
    status: tuple   # new | run | susp | done
    host_sp: tuple  # fiber->hostSP
    parent: tuple
    host: tuple     # fiber->host
    local4: tuple   # hostSP held in cjw_fiber_import's local 4
    left: tuple     # suspensions still allowed


INIT = State((), (0, 0), 0, 0, "", ("", "", ""), ("new",) * 2, ((0, 0),) * 2, (0, 0), (0, 0), ((0, 0),) * 2,
             (MAX_SUSPENDS,) * 2)


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


def switch(s, nxt, mutant):
    """cjw_switch_context: park the live root top, load the next context's."""
    parked = s.parked if mutant == "no-park" else put(s.parked, s.ctx, s.root)
    root = s.root if mutant == "no-restore" else parked[nxt]
    return s._replace(parked=parked, root=root, ctx=nxt)


def enter(s, i, host_sp, mutant):
    """enterFiberEx."""
    k = i - 1
    prev = s.ctx
    s = s._replace(host_sp=put(s.host_sp, k, host_sp), parent=put(s.parent, k, s.active))
    s = switch(s, i, mutant)
    return s._replace(host=put(s.host, k, prev), active=i, sp=(i, 1), status=put(s.status, k, "run"))


def suspend(s, i, mutant):
    """cjw_fiber_suspend followed by the pivot to hostSP."""
    k = i - 1
    s = switch(s, s.host[k], mutant)
    return s._replace(active=s.parent[k], sp=s.host_sp[k], local4=put(s.local4, k, s.host_sp[k]),
                      status=put(s.status, k, "susp"))


def steps(s, rule, nested, leaky, mutant):
    top = s.ctl[-1] if s.ctl else None
    idle = top is None
    for i in FIBERS:
        k = i - 1
        # A promising export is called from the event loop, or from a non-suspending import that
        # ran directly on the caller's stack (WasmJspiCodeGen only pivots bindings that suspend).
        if s.status[k] == "new" and (idle or nested):
            t = enter(s, i, s.sp, mutant)
            yield f"start{i}", t._replace(ctl=s.ctl + (i,), root=f"r{i}")
        if s.status[k] == "susp" and idle:
            yield f"resolve{i}", enter(s, i, s.sp, mutant)._replace(ctl=(i,))
            yield f"reject{i}", enter(s, i, s.sp if rule in ("global", "split") else s.local4[k], mutant)._replace(ctl=(i,))
    if idle and s.active == 0:
        yield "export", s._replace(ctl=("E",), sp=(0, s.sp[1] + 1), root="rE")
    if top == "E":
        yield "export-return", s._replace(ctl=s.ctl[:-1], sp=(s.sp[0], s.sp[1] - 1), root="")
    if top in FIBERS:
        k = top - 1
        if s.left[k]:
            t = suspend(s, top, mutant)._replace(left=put(s.left, k, s.left[k] - 1))
            yield f"suspend{top}", t._replace(ctl=s.ctl[:-1])
            if leaky:   # the import throws synchronously with its own C frame still on the host stack
                now = (t.sp[0], t.sp[1] + 1)
                back = now if rule == "global" else t.local4[k]
                yield f"sync-throw{top}", enter(t._replace(sp=now), top, back, mutant)
        # cjw_jspi_entry epilogue + destroyFiberEx: root := 0, back to hostSP, slab freed.
        t = switch(s._replace(root=""), s.host[k], mutant)
        yield f"finish{top}", t._replace(ctl=s.ctl[:-1], sp=s.host_sp[k], active=s.parent[k],
                                         status=put(s.status, k, "done"))


def violations(s, mutant):
    top = s.ctl[-1] if s.ctl else None
    if s.sp[0] and s.status[s.sp[0] - 1] == "done":
        yield "SP in freed slab"
    if top is None and s.sp != (0, 0):
        yield "SP not restored at the event loop"
    if top is None and (s.active, s.ctx) != (0, 0):
        yield "fiber still active at the event loop"
    if top in FIBERS and (s.sp[0], s.ctx, s.active) != (top, top, top):
        yield "running fiber on the wrong stack or context"
    live = {f"r{i}" for i in FIBERS if s.status[i - 1] in ("run", "susp")} | ({"rE"} if "E" in s.ctl else set())
    seen = {s.root}
    if mutant != "scan-current-only":
        seen |= {s.parked[c] for c in (0, *FIBERS) if c != s.ctx and (c == 0 or s.status[c - 1] != "done")}
    if live - seen:
        yield "live GC root not reachable"


def explore(rule="local4", nested=False, leaky=True, mutant=None):
    """(states, {violated property: shortest trace})"""
    seen, queue, found = {INIT: ()}, deque([INIT]), {}
    while queue:
        s = queue.popleft()
        bad = list(violations(s, mutant))
        for v in bad:
            found.setdefault(v, seen[s])
        if bad:
            continue
        for label, t in steps(s, rule, nested, leaky, mutant):
            if t not in seen:
                seen[t] = seen[s] + (label,)
                queue.append(t)
    return len(seen), found


def run(suite, cjcj, rt):
    n, bad = explore()
    suite.bounded(f"shipped protocol, top-level fibers: SP, active fiber and GC roots hold ({n} states)", not bad, str(bad))
    n, bad = explore(rule="split", nested=True)
    suite.bounded(f"nested fibers hold if a rejection uses the SP at resumption ({n} states)", not bad, str(bad))
    n, bad = explore(nested=True)
    suite.bounded(f"shipped protocol, nested fibers: only SP properties fail ({n} states)",
                  all(p.startswith("SP") for p in bad), str(bad))
    for mutant in ("no-park", "no-restore", "scan-current-only"):
        _, lost = explore(mutant=mutant, nested=True, rule="split")
        suite.reject(f"mutant {mutant} loses a live root", "live GC root not reachable" in lost, str(lost))
    _, lost = explore(rule="global")
    suite.reject("always using the current SP leaks a synchronously throwing import's frame", bool(lost))
    src = (rt / ASM).read_text()
    fixed_split = "global.get __stack_pointer\n    local.get 4\n    local.get 3\n    global.set __stack_pointer\n    call cjw_fiber_resume_unwind" in src
    if fixed_split:
        suite.bounded("shipped assembly passes both live __stack_pointer and saved hostSP to cjw_fiber_resume_unwind (split rule fixed)",
                      True)
    else:
        lines = src.splitlines()
        shipped = all(lines[n - 1].strip() == "local.get 4" for n in (159, 301))
        for prop, what in (("SP not restored at the event loop", "__stack_pointer stays lowered"),
                           ("SP in freed slab", "__stack_pointer points into a freed fiber slab")):
            suite.fence(prop, shipped and prop in bad,
                        "packages/rt_wasm/asm/wasm_eh_jspi.cj:159 (legacy) and :301 (try_table) resume a rejected import with "
                        f"the hostSP saved at suspension: {what}. Trace: {' > '.join(bad.get(prop, ()))}")
