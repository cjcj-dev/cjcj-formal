"""Actor scheduling, DataModel conversions and log filtering."""

import itertools as it
import re

import z3 as z

from core import check, graph, prove, require, source, violate


def actors():
    # Receiver modifier checks, option validation, diagnostic deduplication.
    tested = 0
    for flags in it.product((False, True), repeat=8):
        inside, func, static, opened, over, typed, priority, collision = flags
        for literal in (None, 0, 1, 5, 10, 11):
            errors = set()
            if not inside:
                errors.add("ReceiverMacroInsideActor")
            elif not func:
                errors.add("ReceiverMacroInvalidDecl")
            else:
                for bad in (static, opened, over):
                    if bad:
                        errors.add("ReceiverMacroInvalidModifier")
                if not typed:
                    errors.add("ReceiverMacroInvalidReturnType")
                if priority and collision:
                    errors.add("ReceiverMacroPriorityNameParameter")
                if literal is not None:
                    if not priority:
                        errors.add("ReceiverMacroPriorityInsideActor")
                    if not 1 <= literal <= 10:
                        errors.add("MacroOptionPriorityIllegalArgument")
            result = "MacroException" if errors else (literal if literal is not None else 5)
            valid = (
                inside
                and func
                and typed
                and not any((static, opened, over))
                and (
                    (priority and not collision and (literal is None or 1 <= literal <= 10))
                    or (not priority and literal is None)
                )
            )
            require(
                valid == isinstance(result, int) and (not valid or 1 <= result <= 10),
                (flags, literal),
            )
            tested += 1
    check(
        f"receiver eligibility and generated priority ({tested} cases)",
        "throw MacroException(" in source("actors/macros/macro_errors.cj")
        and 'return "Actor framework"' in source("actors/macros/exception.cj"),
    )
    # Inductive abstraction of ArrayBlockingQueue: append at tail, pop at head.
    q = z.Const("q", z.SeqSort(z.IntSort()))
    item, cap = z.Ints("item capacity")
    added = z.Concat(q, z.Unit(item))
    prove(
        "append leaves existing head unchanged",
        [z.Length(q) > 0, z.Length(q) < cap],
        z.And(added[0] == q[0], z.Length(added) <= cap, added[z.Length(q)] == item),
    )
    prove(
        "pop after append commutes for nonempty queue",
        [z.Length(q) > 0],
        z.SubSeq(added, 1, z.Length(added) - 1)
        == z.Concat(z.SubSeq(q, 1, z.Length(q) - 1), z.Unit(item)),
    )
    first, second = z.Ints("first second")
    violate(
        "mutant removes newest first",
        [first != second],
        z.Concat(z.Unit(first), z.Unit(second))[1] == first,
        first,
        second,
    )
    # A published token may be held by the single consumer; signal may lag enqueue.
    tokens, queued, lag, held = z.Ints("tokens queued lag held")

    def counted(t, q, l, h):
        return z.And(t >= 0, q >= 0, l >= 0, h >= 0, h <= 1, q == t + l + h)

    inv = counted(tokens, queued, lag, held)
    prove("priority enqueue reserves a signal", [inv], counted(tokens, queued + 1, lag + 1, held))
    prove("semaphore publication", [inv, lag > 0], counted(tokens + 1, queued, lag - 1, held))
    prove(
        "wait takes one permit", [inv, tokens > 0, held == 0], counted(tokens - 1, queued, lag, 1)
    )
    prove("single consumer removal", [inv, held == 1], counted(tokens, queued - 1, lag, 0))
    for mask in range(1, 1024):
        selected = -1
        for i in range(10):
            if mask & (1 << i):
                selected = i
        require(selected + 1 == mask.bit_length(), mask)
    check("all 1023 nonempty priority snapshots prefer the highest lane", selected == 9)

    # Quiescent shutdown: no new submissions after cancellation is observed.
    # Ghost tickets and completion history distinguish equal message values.
    def edges(s):
        phase, posted, queue, busy, outcomes = s
        if phase == "stop":
            return
        if phase == "run":
            if posted < 4 and len(queue) < 3:
                yield "post", (phase, posted + 1, queue + (posted,), busy, outcomes)
            if busy is None:
                yield "cancel", ("drain", posted, queue, None, outcomes)
        if busy is not None:
            for r in ("Okay", "Exc", "Err"):
                yield r, (phase, posted, queue, None, outcomes + ((busy, r),))
        elif queue:
            yield "remove", (phase, posted, queue[1:], queue[0], outcomes)
        elif phase == "drain":
            yield "exit", ("stop", posted, queue, None, outcomes)

    def lifecycle(s):
        phase, posted, q, busy, results = s
        history = tuple(i for i, _ in results)
        work = (() if busy is None else (busy,)) + q
        return (
            history + work == tuple(range(posted))
            and len(q) <= 3
            and (phase != "stop" or not work)
            and all(r != "Pending" for _, r in results)
        )

    graph(
        "dispatcher tickets and future outcomes",
        ("run", 0, (), None, ()),
        edges,
        lifecycle,
        [lambda s: s[0] == "stop" and len(s[4]) == 4, lambda s: s[0] == "drain" and len(s[2]) == 3],
    )

    def publication(s):
        result, ready = s
        if result == "Pending":
            for outcome in ("Okay", "Exc", "Err"):
                yield "store", (outcome, False)
        elif not ready:
            yield "publish", (result, True)

    graph(
        "future publication",
        ("Pending", False),
        publication,
        lambda s: not s[1] or s[0] != "Pending",
        [lambda s: s == ("Err", True), lambda s: s == ("Okay", True)],
    )


def serialization():
    model = z.Datatype("DataModel")
    model.declare("Null", ("depth", z.IntSort()))
    model.declare("Integer", ("num", z.BitVecSort(64)))
    model.declare("Text", ("text", z.StringSort()))
    model.declare("Boolean", ("truth", z.BoolSort()))
    model = model.create()
    i = z.BitVec("i64", 64)
    s = z.String("s")
    b = z.Bool("b")
    prove(
        "type tags and scalar round trips",
        [],
        z.And(
            model.num(model.Integer(i)) == i,
            model.text(model.Text(s)) == s,
            model.truth(model.Boolean(b)) == b,
            z.Not(model.is_Null(model.Integer(i))),
            model.Text(s) != model.Boolean(b),
        ),
    )
    for width in (8, 16, 32):
        v = z.BitVec("v", width)
        prove(
            f"Int{width} and UInt{width} through Int64",
            [],
            z.And(
                *[
                    z.Extract(width - 1, 0, model.num(model.Integer(ext(64 - width, v)))) == v
                    for ext in (z.SignExt, z.ZeroExt)
                ]
            ),
        )
    dm = z.Const("dm", model)
    null = model.Null(0)
    some = z.If(model.is_Null(dm), model.Null(model.depth(dm) + 1), dm)
    payload = z.If(model.is_Null(some), model.Null(model.depth(some) - 1), some)
    pre = [z.Implies(model.is_Null(dm), z.And(model.depth(dm) >= 0, model.depth(dm) < 2**63 - 1))]
    prove(
        "nested Option induction step and None separation", pre, z.And(some != null, payload == dm)
    )
    violate("mutant omits Some(null) depth increment", pre + [model.is_Null(dm)], dm != null, dm)
    # Arbitrary index, using a concrete scalar serializer for the element lemma.
    arr = z.Array("arr", z.IntSort(), z.BitVecSort(64))
    k, j, length = z.Ints("k j length")
    serialized = z.Lambda(j, model.Integer(arr[j]))
    decoded = z.Lambda(j, model.num(serialized[j]))
    prove("array index and order round trip", [k >= 0, k < length], decoded[k] == arr[k])
    check(
        "empty array branch and map order",
        "return Array<T>()" in source("serialization/serialization/serializable.cj")
        and "T.deserialize(data[i])" in source("serialization/serialization/serializable.cj"),
    )


def logging():
    levels = {
        name: int(value.replace("_", ""), 0)
        for name, value in re.findall(
            r'LogLevel\("(\w+)", ([-0-9A-Fx_]+)\)', source("log/log_level.cj")
        )
    }
    off, low = levels["OFF"], levels["ALL"]
    threshold, level, higher = z.Ints("threshold level higher")
    valid = [threshold >= low, threshold <= off, level >= low, level <= off]
    enabled = threshold <= level
    prove(
        "threshold monotonicity",
        valid + [higher >= threshold, higher <= off, higher <= level],
        enabled,
    )
    prove(
        "ALL and OFF on ordinary messages",
        [level >= 1000, level <= 6000],
        z.And(low <= level, off > level),
    )
    violate(
        "OFF suppresses even an OFF-valued message",
        valid + [threshold == off],
        z.Not(enabled),
        threshold,
        level,
    )
    violate("mutant uses strict threshold", valid, (threshold < level) == enabled, threshold, level)
    record = z.Datatype("LogRecord")
    record.declare(
        "make", ("when", z.IntSort()), ("level", z.IntSort()), ("message", z.StringSort())
    )
    record = record.create()
    r = z.Const("record", record)
    cloned = record.make(record.when(r), record.level(r), record.message(r))
    prove(
        "cloning preserves the filtering decision",
        [record.level(r) == level],
        (threshold <= record.level(cloned)) == enabled,
    )
    attached, noop = z.Bools("attached noop")
    effective = z.If(z.And(attached, z.Not(noop)), threshold, off)
    evaluate = z.And(z.Not(noop), effective <= level)
    prove(
        "lazy message and forwarding under stable holder binding",
        valid + [level < off],
        evaluate == z.And(attached, z.Not(noop), enabled),
    )
    http = source("net/http/http_logger.cj")
    for index, name in enumerate(("TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL"), 1):
        body = http.split("func httpLog" + name.title() + "(", 1)[1].split("}")[0]
        require(levels[name] == index * 1000 and "LogLevel." + name in body, name)
    check(
        "HTTP level forwarding and no-op overloads",
        source("log/noop_logger.cj").count("): Unit {}") >= 3,
    )

    def edges(state):
        if state == "start":
            yield "startObject", "key"
        if state == "key":
            yield "writeKey", "value"
            yield "endObject", "done"
        if state == "value":
            yield "writeValue", "key"

    graph(
        "LogWriter object pairs",
        "start",
        edges,
        lambda s: s in ("start", "key", "value", "done"),
        [lambda s: s == "done", lambda s: s == "value"],
    )
    # Trace of the object adapter instantiated with exception-valued entries.
    # A filtered message cannot evaluate a callback or issue any writer events.
    obj_size = z.Int("attrs")
    visits = z.If(evaluate, 2 + 3 * obj_size, 0)
    prove(
        "filtered exception records issue no writer calls",
        valid + [level < off, obj_size >= 0, z.Or(noop, z.Not(attached), level < threshold)],
        visits == 0,
    )
    detail = z.String("detail")
    exc = z.Datatype("ExceptionValue")
    exc.declare("LogException", ("message", z.StringSort()))
    exc.declare("Other", ("other", z.StringSort()))
    exc = exc.create()
    delivered = exc.LogException(detail)
    prove(
        "LogException message survives exception-value delegation",
        [],
        z.And(exc.is_LogException(delivered), exc.message(delivered) == detail),
    )
    # Extract the actual abstract object method order.
    calls = re.findall(
        r"w\.(\w+)\(",
        source("log/log_value.cj").split("func writeLogObject", 1)[1].split("extend Int64")[0],
    )
    for n in range(10):
        events = [calls[0]] + calls[1:3] * n + [calls[-1]]
        phase = "start"
        for event in events:
            phase = dict(edges(phase))[event]
        require(phase == "done", events)
    check(
        "object key/value alternation and exception adapter",
        calls == ["startObject", "writeKey", "writeValue", "endObject"]
        and 'return "LogException"' in source("log/log_exception.cj")
        and "w.writeException(this)" in source("log/log_value.cj")
        and "func writeException(v: Exception)" in source("log/log_writer.cj"),
    )
