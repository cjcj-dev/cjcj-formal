"""Independent labelled BFS for Http2StreamFlowModel.cfg, plus SETTINGS folds."""
from collections import deque
from typing import NamedTuple

LIMIT = 2
START = 1
MAX_WINDOW = 2**31 - 1
IDLE, RL, RR, OPEN, HL, HR, CLOSED = (
    "Idle", "ReservedLocal", "ReservedRemote", "Open",
    "HalfClosedLocal", "HalfClosedRemote", "Closed",
)
# Active sending/receiving rights. Reserved streams have no DATA rights.
RIGHTS = {IDLE: "", RL: "", RR: "", OPEN: "LR", HL: "R", HR: "L", CLOSED: ""}
HEADERS = {
    IDLE: (OPEN, HL, HR, RL, RR),
    RL: (HR, CLOSED),
    RR: (HL, CLOSED),
}


class State(NamedTuple):
    phase: tuple
    conn: int
    win: tuple
    initial: int


def replace(pair, i, value):
    return pair[:i] + (value,) + pair[i + 1:]


def resize(state, value, limit, mutation=None):
    delta = value - state.initial
    adjusted = tuple(w if p == CLOSED or (mutation == "skip second" and i == 1)
                     else w + delta
                     for i, (p, w) in enumerate(zip(state.phase, state.win)))
    if 0 <= value <= limit and max(adjusted) <= limit:
        return state._replace(initial=value, win=adjusted)
    return None  # terminal frame error has no successful successor


def steps(state, mutation):
    phase, conn, win, _ = state
    for i, p in enumerate(phase):
        targets = list(HEADERS.get(p, ()))
        if "L" in RIGHTS[p]:
            targets.append(HL if p == OPEN else CLOSED)
        if "R" in RIGHTS[p]:
            targets.append(HR if p == OPEN else CLOSED)
        if p not in (IDLE, CLOSED):
            targets.append(CLOSED)  # RST_STREAM
        if mutation == "reopen" and p == CLOSED:
            targets.append(OPEN)
        if mutation == "reverse push" and p == RL:
            targets.append(HL)
        for target in dict.fromkeys(targets):
            yield "move", i, 0, state._replace(phase=replace(phase, i, target))
        for n in range(1, LIMIT + 1):
            if p not in (IDLE, CLOSED) and (win[i] + n <= LIMIT or mutation == "stream overflow"):
                yield "stream", i, n, state._replace(win=replace(win, i, win[i] + n))
            if "L" in RIGHTS[p] and n <= conn and (n <= win[i] or mutation == "ignore stream"):
                debit = 0 if mutation == "omit debit" else n
                yield "data", i, n, State(phase, conn - debit, replace(win, i, win[i] - n), state.initial)
    for n in range(1, LIMIT + 1):
        if conn + n <= LIMIT or mutation == "conn overflow":
            yield "conn", None, n, state._replace(conn=conn + n)
    for value in range(LIMIT + 1):
        after = resize(state, value, LIMIT, mutation)
        if after:
            yield "settings", None, value, after


def violation(before, event, i, n, after):
    # Specify the postconditions independently of the generator.
    if not 0 <= after.conn <= LIMIT:
        return "connection bound"
    if max(after.win) > LIMIT or min(after.win) < -LIMIT:
        return "stream bound"
    if event == "move":
        old, new = before.phase[i], after.phase[i]
        if (old == CLOSED or new == IDLE or
                (old == RL and new not in (HR, CLOSED)) or
                (old == RR and new not in (HL, CLOSED)) or
                (old in (HL, HR) and new != CLOSED) or
                (old == OPEN and new not in (HL, HR, CLOSED)) or
                (old == IDLE and new == CLOSED)):
            return "lifecycle"
    elif before.phase != after.phase:
        return "phase changed"
    if event == "data" and (before.phase[i] not in (OPEN, HR) or after.win[i] < 0):
        return "illegal DATA"
    if event == "stream" and before.phase[i] in (IDLE, CLOSED):
        return "illegal stream update"
    if after.conn - before.conn != {"data": -n, "conn": n}.get(event, 0):
        return "connection accounting"
    if after.initial != (n if event == "settings" else before.initial):
        return "initial setting"
    for j, p in enumerate(before.phase):
        if event == "move" and j != i and after.phase[j] != p:
            return "wrong stream"
        delta = 0
        if event == "settings" and p != CLOSED:
            delta = n - before.initial
        elif j == i and event in ("stream", "data"):
            delta = n if event == "stream" else -n
        if after.win[j] - before.win[j] != delta:
            return "stream accounting"
        if after.phase[j] == IDLE and after.win[j] != after.initial:
            return "future stream"
        if after.phase[j] != CLOSED and after.win[j] < after.initial - LIMIT:
            return "signed credit"
    return None


def explore(mutation=None):
    root = State((IDLE, IDLE), START, (START, START), START)
    seen = {root}
    todo = deque([root])
    edges = 0
    while todo:
        state = todo.popleft()
        for event, i, n, after in steps(state, mutation):
            edges += 1
            error = violation(state, event, i, n, after)
            if error:
                if mutation:
                    return error
                raise AssertionError((error, state, event, i, n, after))
            if after not in seen:
                seen.add(after)
                todo.append(after)
    if mutation:
        raise AssertionError(f"undetected mutation: {mutation}")
    assert {s.phase[0] for s in seen} == set(RIGHTS)
    assert any(s.win[0] < 0 and s.phase[0] == OPEN for s in seen)
    assert any(s.phase == (OPEN, OPEN) and s.conn == 0 and max(s.win) > 0 for s in seen)
    assert any(s.win[0] == LIMIT and s.initial == 0 and s.phase[0] == OPEN
               and resize(s, 1, LIMIT) is None for s in seen)
    return len(seen), edges


def apply_settings(state, settings, pairs, *, ack=False, pending=False):
    """Ordered peer SETTINGS, or an empty ACK for one outstanding local frame."""
    if ack:
        if pairs or not pending:
            raise ValueError("invalid ACK")
        return state, settings, ()
    result = settings.copy()
    sizes = []
    for key, value in pairs:
        if not 0 <= value < 2**32:
            raise ValueError("not UInt32")
        if key in (2, 8, 9) and value > 1:
            raise ValueError("boolean setting")
        if key == 5 and not 2**14 <= value < 2**24:
            raise ValueError("frame size")
        if key == 4:
            state = resize(state, value, MAX_WINDOW)
            if state is None:
                raise ValueError("initial window or adjusted credit")
        if key == 1:
            sizes.append(min(value, 4096))  # default encoder cap
        if key in (1, 2, 3, 4, 5, 6, 8, 9):
            result[key] = value
    updates = ()
    if sizes:
        # Encoder emits the smallest pending limit first, then the final one.
        updates = (min(sizes), sizes[-1]) if min(sizes) < sizes[-1] else (sizes[-1],)
    return state, result, updates


def check_flow():
    count, edges = explore()
    mutants = {
        "reopen": "lifecycle", "reverse push": "lifecycle",
        "omit debit": "connection accounting", "ignore stream": "illegal DATA",
        "conn overflow": "connection bound", "stream overflow": "stream bound",
        "skip second": "stream accounting",
    }
    for mutation, expected in mutants.items():
        assert explore(mutation) == expected, mutation
    print(f"[PASS] BFS: {count} states, {edges} edges, {len(mutants)} mutants detected")

    base = State((OPEN, HR), 65535, (7, 65535), 65535)
    state, settings, sizes = apply_settings(base, {3: 9}, [
        (1, 64), (4, 1), (1, 32), (5, 16384), (4, 0), (1, 8192), (99, 1)])
    assert state == State((OPEN, HR), 65535, (-65528, 0), 0)
    assert settings == {1: 8192, 3: 9, 4: 0, 5: 16384} and sizes == (32, 4096)
    assert apply_settings(state, settings, [], ack=True, pending=True) == (state, settings, ())
    full = base._replace(win=(7, MAX_WINDOW))
    for pairs, ack in [
        ([(4, MAX_WINDOW + 1)], False), ([(4, 65536), (4, 0)], False),
        ([(2, 2)], False), ([(5, 16383)], False), ([(5, 2**24)], False),
        ([(1, 0)], True), ([], True),
    ]:
        try:
            apply_settings(full, {}, pairs, ack=ack)
        except ValueError:
            continue
        raise AssertionError(("accepted invalid SETTINGS", pairs, ack))
    print("[PASS] SETTINGS: ordered duplicates, active deltas, ACK and parameter bounds")
    return count, sizes
