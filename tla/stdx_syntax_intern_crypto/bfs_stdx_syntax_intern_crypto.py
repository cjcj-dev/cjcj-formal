#!/usr/bin/env python3
"""Bounded wrapper, LRU and source-coordinate models. Run with Python 3.10+."""

from collections import deque
from itertools import product
from typing import NamedTuple


def bfs(name, initial, edges, expected=None):
    """Check every edge, including self loops and joins. Require a specific witness."""
    seen = {initial}
    queue = deque([(initial, ())])
    count = 0
    while queue:
        state, path = queue.popleft()
        for action, nxt, violation in edges(state):
            count += 1
            if violation:
                trace = " -> ".join(path + (action,))
                if violation != expected:
                    raise AssertionError(f"{name}: {violation} via {trace}")
                print(f"[PASS] {name} caught {violation} via {trace}")
                return
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, path + (action,)))
    if expected or count == 0:
        raise AssertionError(f"{name}: missing witness for {expected or 'any transition'}")
    print(f"[PASS] {name}: {len(seen)} states, {count} transitions")


# Stream model. Keep the actual list of nonempty Update arguments, so different
# partitions reach different states. The oracle sees just the caller's message.
LIMIT = 6
TAG = 2
CHUNKS = tuple("".join(c) for n in range(LIMIT + 1) for c in product("01", repeat=n))


class Stream(NamedTuple):
    phase: str = "open"
    updates: tuple = ()
    tail: str = ""
    receipt: str | None = None


def split_read(tail, chunk, tag, fault=""):
    """sm4.cj 644-688. Return Update arguments and the new retained suffix."""
    n = len(chunk)
    if len(tail) + n <= tag:
        return (), tail + chunk
    if n >= tag:
        parts = (tail, chunk[:n - tag])
        return tuple(part for part in parts if part), chunk[n - tag:]
    emit = len(tail) + n - tag
    if fault == "short-read":
        emit -= 1
    return (tail[:emit],), tail[emit:] + chunk


def invoke(kind, s, op, data, fault):
    if op == "reset":
        return "ready", Stream(updates=s.updates if fault == "dirty-reset" else ())
    if s.phase != "open" and fault != "reuse-" + op:
        return "reject", s
    if op == "bad-size" and fault != "accept-size":
        return "reject", s
    if op == "update":
        if not data and fault != "record-empty":
            return "updated", s
        if kind == "gcm":
            parts, tail = split_read(s.tail, data, TAG, fault)
        else:
            parts, tail = (data,), ""
        if fault == "drop" and s.updates:
            parts = ()
        return "updated", s._replace(updates=s.updates + parts, tail=tail)
    if kind == "gcm" and (len(s.tail) < TAG or op == "fail-final"):
        leaked = "".join(s.updates) if fault == "early-output" and s.updates else None
        return "error", s._replace(phase="error", receipt=leaked)
    return "done", s._replace(phase="done", receipt="".join(s.updates))


def stream_edges(kind, fault=""):
    def edges(state):
        s, message = state
        calls = [("finish", "")]
        if kind == "digest":
            calls.append(("bad-size", ""))
        if kind == "gcm":
            calls.append(("fail-final", ""))
        if kind == "digest" or s.phase != "open":
            calls.append(("reset", ""))
        calls.extend(("update", c) for c in CHUNKS
                     if s.phase != "open" or len(message) + len(c) <= LIMIT)
        for op, data in calls:
            reply, nxt = invoke(kind, s, op, data, fault)
            flat = message
            problem = None
            if op == "reset":
                flat = ""
                if reply != "ready" or nxt != Stream():
                    problem = "reset did not clear stream"
            elif s.phase != "open" or op == "bad-size":
                if reply != "reject" or nxt != s:
                    problem = "illegal reuse" if s.phase != "open" else "bad size consumed"
            elif op == "update":
                flat += data
                if reply != "updated" or nxt.phase != "open" or (not data and nxt != s):
                    problem = "update contract"
            else:
                failed = kind == "gcm" and (len(flat) < TAG or op == "fail-final")
                want = "error" if failed else "done"
                if reply != want or nxt.phase != want:
                    problem = "final status"
            payload, suffix = (flat[:-TAG], flat[-TAG:]) if kind == "gcm" else (flat, "")
            if not problem and ("".join(nxt.updates), nxt.tail) != (payload, suffix):
                problem = "chunk mismatch"
            if not problem and nxt.receipt != (payload if nxt.phase == "done" else None):
                problem = "final publication"
            action = f"update({data!r})" if op == "update" else op
            yield action, (nxt, flat), problem
    return edges


def check_streams():
    start = (Stream(), "")
    for kind in ("digest", "cipher", "gcm"):
        bfs(kind, start, stream_edges(kind))
    for kind, fault, violation in (
        ("digest", "reuse-update", "illegal reuse"),
        ("digest", "reuse-finish", "illegal reuse"),
        ("digest", "accept-size", "bad size consumed"),
        ("digest", "record-empty", "update contract"),
        ("digest", "dirty-reset", "reset did not clear stream"),
        ("cipher", "drop", "chunk mismatch"),
        ("gcm", "short-read", "chunk mismatch"),
        ("gcm", "early-output", "final publication"),
    ):
        bfs("negative/" + fault, start, stream_edges(kind, fault), violation)

    # Use unique positional symbols to test the actual read and tag size bounds.
    symbols = "".join(map(chr, range(4096 + 16)))
    count = 0
    for tag in range(12, 17):
        for t in range(tag + 1):
            for n in range(4097):
                parts, kept = split_read(symbols[:t], symbols[t:t+n], tag)
                whole = symbols[:t+n]
                if ("".join(parts), kept) != (whole[:-tag], whole[-tag:]):
                    raise AssertionError((tag, t, n))
                count += 1
    print(f"[PASS] SM4 tail lengths: {count} combinations")


# Interning. a0 and a1 model distinct backing stores for equal content.
# A miss uses the caller's String or a clone of its byte-array view.
class Pool(NamedTuple):
    capacity: int = 0
    items: tuple = ()
    order: tuple = ()  # most recent first
    pending: tuple = (None, None)


def pool_problem(before, after, strong):
    table = dict(after.items)
    if before.capacity and before.capacity != after.capacity:
        return "pool reconfigured"
    if len(table) != len(after.order) or set(table) != set(after.order):
        return "map/LRU mismatch"
    if len(set(table.values())) != len(table):
        return "noninjective representatives"
    if any(k not in ("a", "b", "c") or v[:-1] != k for k, v in table.items()):
        return "wrong content"
    if strong and any(k in table and table[k] != v for k, v in before.items):
        return "resident replaced"
    if not any(after.pending) and len(table) > after.capacity:
        return "quiescent capacity"
    return None


def pool_edges(serial=False, strong=False, fault=""):
    def edges(pool):
        # One successful compareAndSwap(None, pool). Invalid configurations
        # are rejected before publication. maxLength is fixed at one byte.
        for cap in (0, 1, 2):
            change = cap > 0 and (not pool.capacity or fault == "reconfigure")
            nxt = pool._replace(capacity=cap) if change else pool
            yield f"config({cap})", nxt, pool_problem(pool, nxt, strong)

        for tid, pc in enumerate(pool.pending):
            if serial and not pc and any(pool.pending):
                continue
            prefix = f"T{tid} "
            table = dict(pool.items)
            order = pool.order
            pending = list(pool.pending)
            if pc is None:
                for key in ("", "ab", "a", "b", "c"):
                    candidate = key + str(tid)
                    if not key or not pool.capacity or len(key) > 1:
                        # No cache access. Both overloads use the empty singleton.
                        result = candidate if key or fault == "fresh-empty" else "empty"
                        problem = "noncanonical empty" if not key and result != "empty" else None
                        yield prefix + f"bypass({key!r})={result}", pool, problem
                    elif key in table:
                        # BaseMemoryCache.get holds the lock through makeFirst.
                        result = candidate if fault == "fresh-hit" else table[key]
                        recent = (key,) + tuple(k for k in order if k != key)
                        nxt = pool._replace(order=recent)
                        problem = pool_problem(pool, nxt, strong)
                        if result != table[key]:
                            problem = "noncanonical hit"
                        yield prefix + f"hit({key})={result}", nxt, problem
                    else:
                        pending[tid] = ("put", key)
                        yield prefix + f"miss({key})", pool._replace(pending=tuple(pending)), None
                continue

            step, key = pc
            candidate = key + str(tid)
            pending[tid] = None
            if step == "put":
                # The locked put overwrites even if a peer inserted after get.
                value = next(iter(table.values())) if fault == "alias" and table else candidate
                table[key] = value
                order = (key,) + tuple(k for k in order if k != key)
                pending[tid] = ("size", key)
                label = f"put({candidate})"
            elif step == "size":
                # spoolIfNeeded samples size outside the put critical section.
                if len(table) > pool.capacity and fault != "skip-spool":
                    pending[tid] = ("release", key)
                    label = "schedule release(2)"
                else:
                    label = f"return {candidate}"
            else:
                for victim in order[-2:]:
                    del table[victim]
                if fault != "stale-lru":
                    order = order[:-2]
                label = f"release(2), return {candidate}"
            nxt = Pool(pool.capacity, tuple(sorted(table.items())), order, tuple(pending))
            yield prefix + label, nxt, pool_problem(pool, nxt, strong)
    return edges


def check_pool():
    bfs("serialized intern", Pool(), pool_edges(serial=True, strong=True))
    bfs("two-caller cache", Pool(), pool_edges())
    # Stronger requirement on the real split critical sections, no mutation.
    bfs("[FIND] concurrent intern", Pool(), pool_edges(strong=True), "resident replaced")
    for fault, violation in (
        ("fresh-hit", "noncanonical hit"),
        ("fresh-empty", "noncanonical empty"),
        ("alias", "noninjective representatives"),
        ("stale-lru", "map/LRU mismatch"),
        ("skip-spool", "quiescent capacity"),
        ("reconfigure", "pool reconfigured"),
    ):
        bfs("negative/" + fault, Pool(), pool_edges(fault=fault), violation)


# Syntax offsets are relative until the first newline, then the column
# is absolute and one-based. Positions and ranges all refer to one file.
LEAVES = ("x", "中", "@", "  ", "##", "\n\n", "a\r\n中", "\n")


def move(pos, delta):
    line, column = pos
    lines, width = delta
    return line + lines, width if lines else column + width


def offset(text):
    lines = text.replace("\r\n", "\n").split("\n")
    if len(lines) == 1:
        return 0, len(text)
    return len(lines) - 1, len(lines[-1]) + 1


def node_offset(leaves):
    result = (0, 0)
    for text in leaves:
        result = move(result, offset(text))
    return result


def scan(pos, text):
    line, column = pos
    for rune in text.replace("\r\n", "\n"):
        if rune == "\n":
            line, column = line + 1, 1
        else:
            column += 1
    return line, column


def span_problem(leaves, start, fault):
    parent_end = scan(start, "".join(leaves))
    # Nest at every possible split and compare with a flat text scan.
    for i in range(len(leaves) + 1):
        mid = move(start, node_offset(leaves[:i]))
        end = move(mid, node_offset(leaves[i:]))
        if not start <= mid <= end or end != parent_end:
            return "parent bounds"

    cursor = (0, 0)
    ref = previous = start
    for text in leaves:
        if text == "  ":  # skipped tokens still advance the offset
            if fault != "skip-space":
                cursor = move(cursor, (0, len(text)))
            ref = scan(ref, text)
            continue
        # A repeated terminal is expanded one token at a time in toTokens.
        parts = tuple(text) if text in ("##", "\n\n") else (text,)
        for part in parts:
            begin = move(start, cursor)
            cursor = move(cursor, offset(part))
            end = move(start, cursor)
            if fault == "reverse":
                begin, end = end, begin
            if fault == "overlap" and previous != start:
                begin = start
            if fault == "past-end":
                end = move(end, (0, 1))
            if begin < previous:
                return "token overlap"
            if not start <= begin <= end <= parent_end:
                return "token bounds"
            if begin != ref or end != scan(ref, part):
                return "token coordinates"
            ref = previous = end
    if move(start, cursor) != parent_end:
        return "cursor end"
    return None


def span_edges(start, fault=""):
    def edges(leaves):
        if len(leaves) < 4:
            for text in LEAVES:
                nxt = leaves + (text,)
                yield repr(text), nxt, span_problem(nxt, start, fault)
    return edges


def annotation_edges(state):
    # Annotation.getIdentifierPos adds String.size while the parent uses runes.
    if not state:
        for ident in ("A", "中"):
            begin = (1, 2)
            end = move(begin, (0, len(ident.encode("utf-8"))))
            parent_end = move((1, 1), node_offset(("@", ident)))
            problem = None if begin <= end <= parent_end else "identifier outside parent"
            yield f"@{ident} end={end} parent_end={parent_end}", ident, problem


def check_spans():
    for origin in ((1, 1), (3, 7)):
        bfs(f"syntax from {origin}", (), span_edges(origin))
    for fault, violation in (
        ("reverse", "token bounds"),
        ("overlap", "token overlap"),
        ("past-end", "token bounds"),
        ("skip-space", "cursor end"),
    ):
        bfs("negative/" + fault, (), span_edges((1, 1), fault), violation)
    bfs("[FIND] annotation", "", annotation_edges, "identifier outside parent")


if __name__ == "__main__":
    check_streams()
    check_pool()
    check_spans()
    print("[PASS] All bounded checks and expected counterexamples")
