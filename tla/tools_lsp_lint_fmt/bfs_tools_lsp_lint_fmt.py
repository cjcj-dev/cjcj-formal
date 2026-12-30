#!/usr/bin/env python3
"""Finite, deterministic models. No server, compiler, gcov, file or network I/O."""

from collections import Counter, deque
from functools import lru_cache
from itertools import product
import re
from typing import NamedTuple


class Violation(AssertionError):
    def __init__(self, rule, trace):
        super().__init__(f"{rule} | {trace}")
        self.rule = rule


def control(check, mode, rule):
    """A crash, wrong witness or surviving mutation is a test failure."""
    try:
        check(mode)
    except Violation as error:
        if error.rule != rule:
            raise
        print(f"[PASS] negative {mode} -> {error}")
        return
    raise AssertionError(f"no witness for {mode}")


# protocol/src/Documents.cj. Model the byte scan independently of the oracle,
# which slices Unicode strings using UTF-16LE prefixes of regex-delimited lines.
class Invalid(ValueError):
    pass


@lru_cache(maxsize=16384)
def offset(text, pos, mode):
    row, col = pos
    if min(row, col) < 0:
        raise Invalid
    data = text.encode()
    i = 0
    while row and i < len(data):
        if data[i] in (10, 13):
            row -= 1
            if mode != "split-crlf" and data[i:i+2] == b"\r\n":
                i += 1
        i += 1
    while col and i < len(data) and data[i] not in (10, 13):
        lead = data[i]
        size = 1 if lead < 128 else 2 if lead < 224 else 3 if lead < 240 else 4
        col -= 2 if size == 4 and mode != "scalar-columns" else 1
        if col < 0:
            raise Invalid
        i += size
    return i


def position_at(text, byte):
    data = text.encode()
    if not 0 <= byte <= len(data) or data[byte-1:byte+1] == b"\r\n":
        raise Invalid
    try:
        prefix = data[:byte].decode()
    except UnicodeDecodeError:
        raise Invalid from None
    lines = prefix.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return len(lines) - 1, sum(1 + (ord(c) > 0xFFFF) for c in lines[-1])


@lru_cache(maxsize=16384)
def scalar_index(text, pos):
    row, col = pos
    if min(row, col) < 0:
        raise Invalid
    start = 0
    for line, match in enumerate(re.finditer(r"\r\n|[\r\n]|\Z", text)):
        if line == row:
            raw = text[start:match.start()].encode("utf-16-le")
            try:
                return start + len(raw[:2*col].decode("utf-16-le"))
            except UnicodeDecodeError:
                raise Invalid from None
        start = match.end()
    return len(text)


def result(fn, *args):
    try:
        return fn(*args)
    except Invalid:
        return None


def boundaries(text, mode):
    legal = {}
    for pos in product(range(-1, len(text)+2), range(-1, 2*len(text)+2)):
        index = result(scalar_index, text, pos)
        want = None if index is None else len(text[:index].encode())
        got = result(offset, text, pos, mode)
        if got != want:
            raise Violation("UTF-16 offset", (text, pos, got, want))
        # Enumeration is ordered, so the first alias is canonical (EOL/EOF).
        if want is not None:
            legal.setdefault(want, pos)
    for i in range(-1, len(text.encode())+2):
        point = result(position_at, text, i)
        if point != legal.get(i) or (point is not None and offset(text, point, mode) != i):
            raise Violation("byte round trip", (text, i, point))
    return tuple(legal.values())


def change(snapshot, version, batch, mode):
    old, text = snapshot
    if version < old or (version == old and mode != "allow-equal"):
        return snapshot
    staged = text
    for span, insert in batch:
        if span is None:
            staged = insert
            continue
        try:
            base = text if mode == "old-base" else staged
            lo, hi = (offset(base, point, mode) for point in span)
            if lo > hi:
                raise Invalid
        except Invalid:
            return (old, staged) if mode == "partial-commit" else snapshot
        data = staged.encode()
        staged = (data[:lo] + insert.encode() + data[hi:]).decode()
    return version, staged


def reference_change(snapshot, version, batch):
    if version <= snapshot[0]:
        return snapshot
    text = snapshot[1]
    for span, insert in batch:
        if span is None:
            text = insert
        else:
            i, j = (result(scalar_index, text, point) for point in span)
            if i is None or j is None or i > j:
                return snapshot
            text = text[:i] + insert + text[j:]
    return version, text


def edits(mode="source"):
    words = tests = rejected = 0
    for n in range(4):
        for letters in product("aé中😀\r\n", repeat=n):
            text = "".join(letters)
            words += 1
            points = boundaries(text, mode) + ((0, 1), (0, 9), (9, 0), (-1, 0))
            for start, end in product(points, repeat=2):
                for insert in ("", "中", "😀\n"):
                    batch = (((start, end), insert),)
                    before = (2, text)
                    want = reference_change(before, 4, batch)
                    got = change(before, 4, batch, mode)
                    if got != want:
                        raise Violation("range splice", (text, batch, got, want))
                    tests += 1
                    rejected += want == before
    points = ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (2, 5))
    spans = (None, *product(points, repeat=2))
    changes = tuple(product(spans, ("", "a", "😀", "\r\n")))
    for text in ("", "a😀", "é\r\n中", "😀\ra\n"):
        before = (2, text)
        for version in (1, 2, 4):
            for batch in product(changes, repeat=2):
                want = reference_change(before, version, batch)
                got = change(before, version, batch, mode)
                if got != want:
                    raise Violation("atomic ordered change", (before, version, batch, got, want))
                tests += 1
                rejected += want == before
    print(f"[PASS] UTF-16 | {words} texts, {tests} batches, {rejected} rejected")


# server/src/Worker.cj. A single unstarted slot and FIFO deferred requests.
# IDs are their indices in issued. A reply is counted when its owner claims
# the ID under the mutex. Sending a successful result is a separate step.
class State(NamedTuple):
    history: tuple = ()
    pending: int = 0
    completed: int = 0
    work: str = "idle"
    ticket: int = 0
    issued: tuple = ()
    answered: int = 0
    cancels: int = 0
    stopped: bool = False

    @property
    def gen(self):
        return len(self.history)

    def version(self, ticket):
        return self.history[ticket-1] if ticket else 0


def steps(s, mode):
    g = s.gen
    live = s.version(g)
    i = s.answered
    ticket = s.ticket
    idle = dict(work="idle", ticket=0)
    if s.stopped:
        return

    # Stop claims all remaining IDs, including an active query. Model the
    # worker observing activeRequest=None when it later tries to reply.
    count = len(s.issued) + int(mode == "double-stop" and s.work == "query")
    yield "stop", s._replace(stopped=True, pending=0, answered=count, **idle)

    if g < 4:
        if not live:
            yield "open v1", s._replace(history=s.history+(1,), pending=g+1)
        else:
            yield f"close + clear v{live}", s._replace(history=s.history+(0,), pending=g+1)
            for v in (1, 2, 3):
                if v == live or (v < live and mode != "accept-old"):
                    continue
                yield f"change v{v}", s._replace(history=s.history+(v,), pending=g+1)

    if live and len(s.issued) < 2:
        yield f"request {len(s.issued)}", s._replace(issued=s.issued+(g,))
    for req in range(i, len(s.issued)):
        # Ghost bits record the ignored notification for the stronger probe.
        if not s.cancels & (1 << req):
            yield f"cancel {req}", s._replace(cancels=s.cancels | (1 << req))

    if s.work == "idle":
        if s.pending:
            yield "take", s._replace(work="build", ticket=s.pending, pending=0)
        elif i < len(s.issued):
            if s.issued[i] != g and mode != "skip-queue-check":
                yield f"changed {i}", s._replace(answered=i+1)
            else:
                yield f"start {i}", s._replace(work="query", ticket=g)
    elif s.work == "build":
        if ticket == g or mode == "stale-commit":
            job = dict(work="notice", ticket=ticket) if s.version(ticket) else idle
            yield "commit", s._replace(completed=ticket, **job)
        else:
            yield "retire", s._replace(**idle)
    elif s.work == "notice":
        if ticket == g or mode == "stale-publish":
            yield f"publish v{s.version(ticket)}", s._replace(**idle)
        else:
            yield "drop notice", s._replace(**idle)
    elif s.work == "query":
        same = ticket == g
        if mode == "version-only":
            same = s.version(ticket) == live
        if same or mode == "skip-recheck":
            yield f"claim {i}", s._replace(work="send", answered=i+1)
        else:
            yield f"changed {i}", s._replace(answered=i+1, **idle)
    elif s.work == "send":
        yield f"send {i-1}", s._replace(**idle)


def workers(mode="source"):
    queue = deque([(State(), ())])
    visited = {State()}
    counts = Counter()
    while queue:
        s, path = queue.popleft()
        for event, t in steps(s, mode):
            action = event.split()[0]
            counts[action] += 1
            trace = path + (event,)
            if action == "change" and t.history[-1] <= s.history[-1]:
                raise Violation("version order", trace)
            if action == "commit" and t.completed != s.gen:
                raise Violation("current commit", trace)
            if action == "publish" and not (
                s.ticket == s.gen == s.completed and s.version(s.gen) > 0
                and event == f"publish v{s.version(s.gen)}"
            ):
                raise Violation("current diagnostic", trace)
            if action == "start" and s.issued[s.answered] != s.completed:
                raise Violation("queue generation", trace)
            if action == "claim":
                if s.issued[s.answered] != s.gen or s.completed != s.gen:
                    raise Violation("decision generation", trace)
                if mode == "require-client-cancel" and s.cancels & (1 << s.answered):
                    raise Violation("success after client cancel", trace)
            if action == "changed" and s.issued[s.answered] >= s.gen:
                raise Violation("spurious content change", trace)
            if action == "send" and mode == "require-wire-current" and s.ticket != s.gen:
                raise Violation("superseded after decision", trace)
            if not (s.answered <= t.answered <= len(t.issued)) or (
                t.stopped and t.answered != len(t.issued)
            ):
                raise Violation("reply ownership", trace)
            if t.pending not in (0, t.gen) or (
                not t.stopped and t.completed < t.gen and not t.pending
                and (t.work != "build" or t.ticket != t.gen)
            ):
                raise Violation("latest slot", trace)
            if t not in visited:
                visited.add(t)
                queue.append((t, trace))
    for action in ("commit", "publish", "drop", "retire", "cancel", "changed", "claim", "send"):
        if not counts[action]:
            raise AssertionError(f"unreached action {action}")
    print(f"[PASS] worker BFS | {len(visited)} states, {sum(counts.values())} transitions")


# cjcov/core/parsecov.cj. Model a body after the Source header. Keep the
# current source line across branch records and skip call/function summaries.
class Coverage(NamedTuple):
    noncode: set
    missed: set
    hits: set
    branches: dict


def parse_body(body, mode):
    data = Coverage(set(), set(), set(), {})
    line = -1
    for record in body:
        fields = record.strip().split(":", 2)
        first = fields[0].strip()
        if first.startswith(("call", "function", "=")):
            continue
        if len(fields) > 1:
            line = int(fields[1])
            if line == -1:
                raise Invalid
        if first.startswith("-") or "@Test" in record:
            data.noncode.add(line)
        elif first.startswith("#"):
            data.missed.add(line)
        elif first[0].isdigit():
            int(first)  # numeric validation, including the source rule for zero
            data.hits.add(line)
        elif first.startswith("branch"):
            _, branch, _, count = first.split()
            key = (line + int(mode == "next-line-branch"), int(branch))
            data.branches[key] = 0 if count == "executed" else int(count)
        else:
            raise Invalid
    return data


def merge(a, b, mode):
    hits = a.hits | b.hits
    missed = a.missed | b.missed
    noncode = (a.noncode | b.noncode) - hits - missed
    if mode != "keep-misses":
        missed -= hits
    branches = a.branches.copy()
    for key, n in b.branches.items():
        branches[key] = n if mode == "overwrite-branch" else branches.get(key, 0) + n
    return Coverage(noncode, missed, hits, branches)


def report(data, nrows, mode):
    # CoverageData.allLines excludes noncode. HTML looks up one-based rows.
    total = len(data.missed) + len(data.hits)
    first = 0 if mode == "zero-based" else 1
    rows = tuple("Y" if line in data.hits else "N" if line in data.missed else ""
                 for line in range(first, first+nrows))
    return total, sorted(data.hits), rows


# Each cell describes an independent source row, its rank in the merge and
# its branch counts. The expected result never parses the rendered records.
CELLS = (
    (None, 0, ()),
    ("-", 1, ()),
    ("1", 1, ()),  # actual @Test declaration
    ("#####", 2, ()),
    ("#####", 2, (0,)),
    ("1", 3, ()),
    ("2", 3, (2, 0)),
)


def render(cells):
    body = ["-:0:Graph:sample.gcno"]
    for line, (token, rank, branches) in enumerate(cells, 1):
        if token is None:
            continue
        text = "@Test" if rank == 1 and token == "1" else "f(x: y)"
        body.append(f"{token}:{line}:{text}")
        if branches:
            body.append("call 0 returned 1")
        for branch, n in enumerate(branches):
            body.append(f"branch {branch} taken {n}" if n else f"branch {branch} never executed")
    return body


def coverage(mode="source"):
    runs = [(cells, parse_body(render(cells), mode)) for cells in product(CELLS, repeat=3)]
    for (left, a), (right, b) in product(runs, repeat=2):
        actual = merge(a, b, mode)
        ranks = [max(x[1], y[1]) for x, y in zip(left, right)]
        groups = [{i for i, r in enumerate(ranks, 1) if r == k} for k in (1, 2, 3)]
        groups[0].add(0)  # gcov metadata, never executable
        if actual[:3] != tuple(groups):
            raise Violation("line precedence", (left, right, actual[:3]))
        expected = Counter()
        for run in (left, right):
            for line, cell in enumerate(run, 1):
                for branch, n in enumerate(cell[2]):
                    expected[line, branch] += n
        if actual.branches != dict(expected):
            raise Violation("branch mapping", (left, right, actual.branches))
        rows = tuple(("", "", "N", "Y")[k] for k in ranks)
        if report(actual, 3, mode) != (sum(r >= 2 for r in ranks), sorted(groups[2]), rows):
            raise Violation("report mapping", (left, right, actual))
    print(f"[PASS] cjcov | {len(runs)**2} ordered run pairs, 3 source rows")


def source_probe(mode):
    """Stronger input/semantic contracts that the actual rules do not enforce."""
    body = {
        "past-eof": ["1:4:x"],
        "line-zero": ["#####:0:x"],
        "orphan-branch": ["branch 0 taken 1"],
        "zero-hits": ["0:1:x"],
        "test-literal": ['1:1:println("@Test")'],
    }[mode]
    data = merge(parse_body(body, mode), parse_body([], mode), mode)
    total, hits, rows = report(data, 3, mode)
    if total != sum(bool(row) for row in rows):
        raise Violation("unrendered executable line", (body, total, rows))
    if any(not 1 <= line <= 3 for line, branch in data.branches):
        raise Violation("unrendered branch", (body, data.branches))
    if mode == "zero-hits" and hits:
        raise Violation("zero counted as hit", (body, hits))
    if mode == "test-literal" and rows[0] != "Y":
        raise Violation("literal excluded", (body, rows))


def main():
    edits()
    workers()
    coverage()
    for mode in ("scalar-columns", "split-crlf"):
        control(edits, mode, "UTF-16 offset")
    for mode in ("partial-commit", "old-base", "allow-equal"):
        control(edits, mode, "atomic ordered change")
    for mode, rule in (
        ("accept-old", "version order"),
        ("stale-commit", "current commit"),
        ("stale-publish", "current diagnostic"),
        ("skip-queue-check", "queue generation"),
        ("skip-recheck", "decision generation"),
        ("version-only", "decision generation"),
        ("double-stop", "reply ownership"),
    ):
        control(workers, mode, rule)
    control(coverage, "keep-misses", "line precedence")
    control(coverage, "zero-based", "report mapping")
    for mode in ("next-line-branch", "overwrite-branch"):
        control(coverage, mode, "branch mapping")

    print("Stronger contracts against unchanged source rules")
    control(workers, "require-client-cancel", "success after client cancel")
    control(workers, "require-wire-current", "superseded after decision")
    for mode in ("past-eof", "line-zero"):
        control(source_probe, mode, "unrendered executable line")
    control(source_probe, "orphan-branch", "unrendered branch")
    control(source_probe, "zero-hits", "zero counted as hit")
    control(source_probe, "test-literal", "literal excluded")


if __name__ == "__main__":
    main()
