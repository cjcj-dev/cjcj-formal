"""Separately specified laws on observable outputs of selected declarations."""

import z3 as z

from extract import free


def obligation(machine, key, post):
    m = machine
    normal = m.pc == m.targets["normal"]
    unwind = m.pc == m.targets["unwind"]

    def read(name, t="i64"):
        return m.term(free(t, name))

    def occurrences(prefix):
        seen = set()
        for p in post:
            for i, (label, args) in enumerate(p["events"]):
                if not label.startswith(prefix):
                    continue
                signature = (label, tuple(a[1] for a in args))
                if (i, signature) in seen:
                    continue
                seen.add((i, signature))
                hit = z.And(
                    z.UGT(m.after - m.before, i), m.slot(i, "event", "u16") == m.label(signature)
                )
                yield hit, [m.slot(i, j, a[1]) for j, a in enumerate(args)]
        if not seen:
            raise ValueError((key, prefix))

    def did(prefix):
        return z.Or(*(hit for hit, _ in occurrences(prefix)))

    def violates(prefix, predicate):
        return z.Or(*(z.And(hit, z.Not(predicate(*args))) for hit, args in occurrences(prefix)))

    if key == "NativeBufPool.init":
        # HTTP window/body pools use widths 4 and 1. Prove all buckets of take/put fit.
        width = read("width")
        tid, offset = z.BitVecs("thread.id bucket.offset", 64)
        i = (tid & 63) * width + offset
        active = z.And(z.Or(width == 1, width == 4), offset >= 0, offset < width)
        return "masked bucket fits allocation", z.And(
            active, violates("call Array(", lambda n, _: z.And(i >= 0, i < n))
        )
    if key == "NativeBuf.init":
        null = read("LibC.malloc<Byte>(count)#1", "ref64") == 0
        credit = "call liveBytes.fetchAdd("
        return "credit size only after non-null allocation", z.Or(
            unwind != null, did(credit) == null, violates(credit, lambda v: v == read("size"))
        )
    if key == "HttpNormalBody.init":
        n = read("body.read()#3")
        capacity = read("READ_CHUNK_SIZE")
        body = m.pc == m.targets["loop"]
        return "read count bounds slice and determines backedge", z.And(
            n >= 0,
            n <= capacity,
            z.Or(
                body != (n > 0),
                did("slice buf") != body,
                violates("slice buf", lambda a, b: z.And(a == 0, b == n, b <= capacity)),
            ),
        )
    if key == "HttpNormalBodyProvider.init":
        empty = read("contentLength") == 0
        return "cancel and set eof exactly for zero length", z.Or(
            did("call timer.cancel(") != empty,
            did("write eof") != empty,
            violates("write eof", lambda v: v),
        )
    if key in ("Server.init", "CoroutinePool.init"):
        prefix = "_servicePoolConfig." if key == "Server.init" else ""
        cap = read(prefix + "capacity")
        queue = read(prefix + "queueCapacity")
        pre = read(prefix + "preheat" if prefix else "preheatSize")
        bad = z.Or(cap <= 0, queue <= 0, pre < 0, pre > cap)
        errors = [normal == bad]
        if prefix:
            explicit = z.And(
                read("supplied._hasCustomServicePoolConfig", "bool"),
                read("_hasCustomServicePoolConfig", "bool"),
            )
            use = z.And(
                explicit,
                z.Or(
                    pre != 0,
                    cap != read("SERVER_COROUTINE_POOL_CAPACITY"),
                    queue != read("SERVER_COROUTINE_POOL_QUEUE_CAPACITY"),
                ),
            )
            errors.append(did("call CoroutinePool(") != z.And(normal, use))
            errors.append(violates("write pool", lambda v: (z.Extract(64, 64, v) == 1) == use))
        else:
            errors.append(did("call start(") != normal)
        return "positive capacities and inclusive preheat range", z.Or(*errors)
    if key == "HttpChunkedBodyProvider.init":
        tag = read("msg.tag", "u8")
        req = tag == 3
        valid = z.Or(req, tag == 4)
        return "reject unsupported messages and identify requests", z.Or(
            normal != valid,
            did("write isReq") != valid,
            violates("write isReq", lambda v: v == req),
        )
    if key == "HttpExpectBodyProvider.init":
        chunk = read("chunked", "bool")
        length = read("contentLength", "opt65")
        missing = z.And(z.Not(chunk), length == 0)
        return "chunking wins, missing length cancels and throws", z.Or(
            unwind != missing,
            did("call timer.cancel(") != missing,
            did("call HttpChunkedBodyProvider(") != chunk,
            did("call HttpNormalBodyProvider(") != z.And(z.Not(chunk), length != 0),
            violates("write request._bodySize", lambda v: v == z.If(chunk, 0, length)),
        )
    if key == "StressEngine.init":
        backoff = read("backoffGenerator", "opt65")
        supplied = z.And(read("supplied.backoffGenerator", "bool"), backoff != 0)
        return "fallback only for absent generator", z.Or(
            did("call BackoffGenerator(") == supplied,
            z.And(
                supplied,
                violates("write this.backoffGenerator", lambda v: v == z.Extract(63, 0, backoff)),
            ),
        )
    if key == "CsvParser.init":
        tag = z.If(read("supplied.header", "bool"), read("header.tag", "u8"), 0)
        return "header row and initialization by CSV mode", z.Or(
            violates("write isHeaderInitialized", lambda b: b == (tag != 0)),
            violates("write isHeaderRow", lambda b: b == (tag != 2)),
            did("call this.header.add(") != (tag != 0),
        )
    if key == "HttpRequest.init":
        # Omitted body size is Some(0), distinct from explicitly absent content length.
        return "GET and Some(0) defaults", z.Or(
            z.And(
                z.Not(read("supplied._method", "bool")),
                violates("capture _method", lambda v: v == m.term(["literal", "ref64", '"GET"'])),
            ),
            z.And(
                z.Not(read("supplied._bodySize", "bool")),
                violates("capture _bodySize", lambda v: v == 1 << 64),
            ),
        )
    if key == "HttpTimer.init":
        return "inactive slot and zero generation", z.Or(
            violates("initialize slot", lambda v: v == -1),
            violates("initialize gen", lambda v: v == 0),
        )
    if key == "Offset.init":
        return "origin coordinates", z.Or(
            violates("initialize line", lambda v: v == 0),
            violates("initialize column", lambda v: v == 0),
        )
    return None, None
