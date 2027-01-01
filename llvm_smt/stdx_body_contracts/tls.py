"""TLS adapters, configuration, and linearization points."""
import z3 as z

from contract import Contract


def versions():
    v12, v13, other, query13 = z.Bools('v12 v13 other query13')
    empty = z.Not(z.Or(v12, v13, other))
    contains = z.If(query13, v13, v12)
    enabled = z.Or(empty, contains)
    disabled = z.And(z.Not(empty), z.Or(z.And(query13, z.Not(v13)), z.And(z.Not(query13), z.Not(v12))))
    yield Contract('isVersionEnabled', z.And(empty, enabled), enabled == z.Not(disabled),
                   contains == z.Not(disabled))

    ret = z.Int('nativeResult')
    call = z.And(z.Not(empty), z.Or(v12, v13))
    throws = z.If(empty, False, z.If(call, ret <= 0, True))
    lo, hi = z.If(v12, 0, 1), z.If(v13, 1, 0)

    def exact(lower, upper):
        return z.And(call == z.Or(v12, v13), z.Implies(empty, z.Not(throws)),
                     z.Implies(z.And(other, z.Not(call)), throws),
                     z.Implies(call, z.And(lower <= upper, (lower == 0) == v12,
                                            (upper == 1) == v13, z.Not(throws) == (ret > 0))))

    yield Contract('setProtoVersions', z.And(call, lo < hi, z.Not(throws)), exact(lo, hi), exact(lo, lo),
                   examples=(empty, z.And(other, z.Not(call), throws), z.And(call, ret == 0, throws)))

    s = z.String('property')
    throws = z.Contains(s, '\x00')
    yield Contract('checkString', z.And(s == 'abc', z.Not(throws)),
                   throws == (z.IndexOf(s, '\x00', 0) >= 0), z.PrefixOf('\x00', s) == throws)

    # Bounded byte scan, including empty input and a colon after a non-digit.
    n = z.Int('length')
    chars = z.Ints('c0 c1 c2 c3 c4 c5 c6 c7')
    dot = colon = z.BoolVal(False)
    valid = z.BoolVal(True)
    for i, c in enumerate(chars):
        colon = z.Or(colon, z.And(i < n, c == 58))
        dot = z.If(z.And(i < n, c == 46), True, dot)
        valid = z.If(z.Or(i >= n, c == 46), valid, z.And(valid, c >= 48, c <= 57))
    result = z.If(n == 0, False, z.If(colon, True, z.And(valid, dot)))

    def count(predicate):
        return z.Sum([z.If(z.And(i < n, predicate(c)), 1, 0) for i, c in enumerate(chars)])

    dots = count(lambda c: c == 46)
    digits = count(lambda c: z.And(c >= 48, c <= 57))
    heuristic = z.Or(count(lambda c: c == 58) > 0, z.And(dots > 0, dots + digits == n))
    yield Contract('isIpLiteral', z.And(result, dots == 3, digits == 4), result == heuristic,
                   z.Or(colon, valid) == heuristic, z.And(n >= 0, n <= len(chars)),
                   (z.And(n == 1, dots == 1, result), z.And(n == 0, z.Not(result))))


def context_key():
    # Field and element IDs capture one arbitrary slot of a cloned array.
    # Optional suites and roots use -1 for absence, distinct from empty.
    mode, key_size, key, slot, edit, value = z.Ints('mode keySize key slot edit value')
    valid, has12, has13 = z.Bools('allRootsX509 has12 has13')
    cfg = z.Array('config', z.IntSort(), z.IntSort())
    later = z.Store(cfg, edit, value)
    der = z.Function('encodedDER', z.IntSort(), z.IntSort())
    digest = z.Function('digest', z.IntSort(), z.IntSort())
    custom, trust = mode == 2, mode == 1
    success = z.If(custom, valid, True)
    roots = z.If(custom, der(cfg[5]), -1)
    key_digest = z.If(key_size == 0, -1, digest(key))

    def snapshot(source):
        # versions, ALPN, two optional suite arrays, cert chain, roots
        fields = [source[0], source[1], z.If(has12, source[2], -1),
                  z.If(has13, source[3], -1), der(source[4]), roots]
        saved = z.K(z.IntSort(), z.IntVal(-1))
        for i, field in enumerate(fields):
            saved = z.Store(saved, i, field)
        absent = z.Or(z.And(slot == 2, z.Not(has12)), z.And(slot == 3, z.Not(has13)),
                      z.And(slot == 5, z.Not(custom)))
        expected = z.If(absent, -1, z.If(slot >= 4, der(cfg[slot]), cfg[slot]))
        return z.And(z.Not(success) == z.And(custom, z.Not(valid)),
                     z.Implies(success, z.And(saved[slot] == expected, z.Implies(trust, roots == -1),
                                              z.If(key_size > 0, key_digest == digest(key), key_digest == -1))))

    return Contract('ContextKey.init', z.And(success, custom, key_size > 0, cfg[slot] != later[slot]),
                    snapshot(cfg), snapshot(later), z.And(key_size >= 0, slot >= 0, slot < 6),
                    (z.Not(success), z.And(trust, success, key_size == 0)))


def lazy():
    # A producer can only be replaced by a value. Neither configure nor set
    # restores an empty holder or replaces a producer with another producer.
    empty, producer, value = 0, 1, 2
    loaded, current = z.Ints('loaded current')
    domain = z.And(loaded >= empty, loaded <= current, current <= value)
    won = z.And(loaded == empty, current == loaded)

    def configured(success):
        after = z.If(success, producer, current)
        return z.And(success == (current == empty), z.Implies(success, after == producer),
                     z.Implies(z.Not(success), after == current))

    yield Contract('Lazy.configure', won, configured(won), configured(loaded == empty), domain,
                   (z.And(loaded == empty, current == producer, z.Not(won)),))

    candidate, cached, winner = z.Ints('created cached competingValue')
    producing = loaded == producer
    cas = z.And(producing, current == producer)
    # A losing CAS reloads a published value. Reads that saw HasValue before
    # a concurrent set linearize at the initial load, not at the later set.
    returned = z.If(producing, z.If(cas, candidate, winner), z.If(loaded == value, cached, -1))

    def published(result):
        return z.And((result == -1) == (loaded == empty), z.Implies(loaded == value, result == cached),
                     z.Implies(z.And(producing, current == value), result == winner),
                     z.Implies(z.And(producing, current != value), result == candidate))

    yield Contract('Lazy.compute', z.And(cas, returned == candidate), published(returned),
                   published(z.If(producing, candidate, returned)),
                   z.And(domain, candidate >= 0, cached >= 0, winner >= 0),
                   (z.And(producing, z.Not(cas), returned != candidate), returned == -1))


def adapters(updated):
    ctx, other, store, count = z.Ints('context otherContext store refCount')
    stores = z.K(z.IntSort(), z.IntVal(-1))
    stores = z.Store(stores, ctx, store)
    yield Contract('Bridge.storeForContext', z.And(other == ctx, stores[other] == store),
                   stores[other] == z.If(other == ctx, store, -1),
                   stores[other] == z.If(other == ctx, count, -1), z.And(store >= 0, count > 0))

    cap, n, i = z.Ints('capacity requested index')
    size = z.If(cap < n, n, cap)
    data = z.Array('bytes', z.IntSort(), z.IntSort())
    view = z.If(cap < n, z.K(z.IntSort(), z.IntVal(0)), data)

    def fits(after):
        return z.And(after >= n, after >= cap, z.Or(after == cap, after == n),
                     z.Implies(i < n, z.If(n <= cap, view[i] == data[i], view[i] == 0)))

    yield Contract('TransportBuffer.view', z.And(n > cap, size == n), fits(size), fits(cap),
                   z.And(cap >= 4096, n >= 0, i >= 0))

    disposed, shutdown = z.Bools('disposed shutdown')
    peer = z.Int('nativePeerResult')  # 0 None, positive chain ID, -1 exception
    result = z.If(z.Or(disposed, shutdown), -1, peer)
    yield Contract('TlsRawSocket.getPeerCertificate', result > 0,
                   z.If(z.And(z.Not(disposed), z.Not(shutdown)), result == peer, result == -1),
                   z.If(z.Not(disposed), result == peer, result == -1), peer >= -1)

    name = z.String('name')
    accepted = z.Not(name == '')
    yield Contract('CipherSuite.init', accepted, accepted == (z.Length(name) > 0),
                   accepted == (z.Length(name) > 1))

    found = z.Bool('cryptoFreeFound')
    # CRYPTO_free checks DynMsg and may throw before LibC.free(suite).
    name_ptr, suite_ptr = z.Ints('namePtr suitePtr')
    # A trace of deallocated addresses, not just a count: releasing the name
    # requires reading suite first, so reversing these actions is not valid.
    released = z.If(found, z.Concat(z.Unit(name_ptr), z.Unit(suite_ptr)), z.Empty(z.SeqSort(z.IntSort())))

    def release_order(trace):
        return z.If(found, z.And(z.Length(trace) == 2, trace[0] == name_ptr, trace[1] == suite_ptr),
                    z.Length(trace) == 0)

    yield Contract('freeTlsCipherSuite', z.Length(released) == 2, release_order(released),
                   release_order(z.Concat(z.Unit(suite_ptr), z.Unit(name_ptr))), name_ptr != suite_ptr,
                   (z.And(z.Not(found), z.Length(released) == 0),))

    loaded = z.Bool('listSymbolFound')
    ptr = z.Int('listPtr')
    ret = z.If(loaded, ptr, -1)
    cleaned = z.And(updated, z.Not(loaded), ptr != 0)

    def list_post(result):
        return z.And(z.If(loaded, result == ptr, result == -1),
                     cleaned == z.And(updated, result == -1, ptr > 0))

    yield Contract('CJ_TLS_GetAllCipherSuites', ret > 0, list_post(ret), list_post(ptr), ptr >= 0,
                   (z.And(z.Not(loaded), ptr > 0, cleaned == updated),))

    created, now, timeout = z.Ints('createdAt now timeout')
    age = now - created
    remaining = timeout - age
    yield Contract('WaitQueueEntry.age', age > 0, z.And(age >= 0, age+created == now),
                   created-now >= 0, now >= created)
    yield Contract('WaitQueueEntry.remaining', remaining > 0, remaining+now == created+timeout,
                   z.If(remaining < 0, 0, remaining)+now == created+timeout,
                   z.And(now >= created, timeout >= 0), (remaining < 0, remaining == 0))

    start, end, consumed, produced, limit = z.Ints('inputStart outputEnd consumed produced limit')
    domain = z.And(start >= 0, end >= 0, consumed >= 0, produced >= 0,
                   start+consumed <= limit, end+produced <= limit, limit < 2**63)

    def commit(s, e, c, p):
        return s+c, e+p, 0, 0

    def accounted(s, e, c, p):
        s2, e2, _, _ = commit(s, e, c, p)
        return z.And(s-start == consumed, e-end == produced, s <= limit, e <= limit, s2 == s, e2 == e)

    after = commit(start, end, consumed, produced)
    yield Contract('TlsRawSocket.commitIO', z.And(consumed > 0, produced > 0), accounted(*after),
                   accounted(after[0], after[1], consumed, 0), domain)

    closes = z.Int('underlyingCloses')
    self_closed = z.Bool('selfClosed')

    def close(again):
        # Repeated closes must preserve both the close count and origin flag.
        count = z.If(again, closes+1, closes)
        origin = z.Or(again, self_closed)
        return z.And(count == closes, origin == self_closed)

    yield Contract('SocketClosed.close', z.And(self_closed, closes == 1), close(False), close(True), closes >= 0)


def tls(updated):
    yield from versions()
    yield context_key()
    yield from lazy()
    yield from adapters(updated)
