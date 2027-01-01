"""Windows FILETIME argument selection and dynamic-library call contracts."""
import z3 as z

from contract import Contract


def timestamp(field, updated):
    t = z.Int('seconds')
    path, handle, written = z.Bools('widePath validHandle setSucceeded')
    ticks = (t + 11644473600) * 10000000
    representable = z.And(ticks > 0, ticks < 2**63)
    guard = z.And(t >= -11644473599, t <= 910692730085) if updated else z.BoolVal(True)
    allocated = z.And(guard, path)
    opened = z.And(allocated, handle)
    rc = z.If(opened, z.If(written, 0, -1), -1)
    # The pin casts through time_t and has no range check. Restrict that
    # proof to 64-bit time_t and positive, representable FILETIMEs.
    domain = z.And(t >= -(2**63), t < 2**63, z.Or(updated, representable))
    hi, lo = ticks / 2**32, ticks % 2**32

    def post(access):
        packed = hi*2**32 + lo
        atime, mtime = (packed, 0) if access else (0, packed)
        selected, untouched = (atime, mtime) if field == 'Access' else (mtime, atime)
        return z.And((rc == 0) == z.And(representable, path, handle, written),
                     allocated == z.And(representable, path), opened == z.And(representable, path, handle),
                     z.Implies(opened, z.And(untouched == 0, selected == ticks,
                                             hi >= 0, hi < 2**31)))

    access = field == 'Access'
    examples = (z.And(t == -11644473599, rc == 0), z.And(opened, rc == -1))
    if updated:
        examples += tuple(z.And(t == boundary, z.Not(allocated), path, rc == -1)
                          for boundary in (-11644473600, 910692730086))
    return Contract(f'CJ_TAR_Set{field}Time', z.And(rc == 0, t == 910692730085),
                    post(access), post(not access), domain, examples)


def native(updated):
    for field in ('Access', 'Modification'):
        yield timestamp(field, updated)

    ctx, cipher, key, iv = z.Ints('ctx cipher key iv')
    msg, prior = z.Bools('hasMessage priorFound')
    init = z.Function('InitCipher', *([z.IntSort()]*4), z.BoolSort(), z.IntSort())
    found = z.If(msg, True, prior)
    func_name = z.Int('priorName')
    after_name = z.If(msg, 0, func_name)

    def forwarded(encrypt):
        result = init(ctx, cipher, key, iv, encrypt)
        return z.And(z.Implies(msg, z.And(found, after_name == 0)),
                     z.Implies(z.Not(msg), z.And(found == prior, after_name == func_name)),
                     result == init(ctx, cipher, key, iv, True))

    yield Contract('DYN_EVP_EncryptInit_ex', z.And(msg, found, init(ctx, cipher, key, iv, True) == 1),
                   forwarded(True), forwarded(False))

    available = z.Bool('dlopenAvailable')
    h = z.Int('dlopenResult')
    one = z.If(available, h, 0)
    yield Contract('TryDlopenOne', one != 0, z.If(available, one == h, one == 0),
                   z.If(available, True, h == 0))

    # Unroll four candidate paths, allowing an empty list and shared handles.
    n = z.Int('count')
    handles = z.Ints('h0 h1 h2 h3')
    selected = last = z.IntVal(0)
    for i, handle in enumerate(handles):
        hit = z.And(i < n, available, handle != 0)
        selected = z.If(z.And(selected == 0, hit), handle, selected)
        last = z.If(hit, handle, last)

    def earliest(result):
        none = z.And(*[z.Or(i >= n, h == 0, z.Not(available)) for i, h in enumerate(handles)])
        return z.And((result == 0) == none, *[
            z.Implies(z.And(available, i < n, h != 0, *[p == 0 for p in handles[:i]]), result == h)
            for i, h in enumerate(handles)])

    yield Contract('TryDlopen', z.And(handles[0] == 0, selected != 0), earliest(selected), earliest(last),
                   z.And(n >= 0, n <= len(handles)))

    lookup = z.Bool('dlsymAvailable')
    symbols = z.Bools('TLS_client_method SSL_CTX_new SSL_CTX_free SSL_new SSL_free '
                      'CRYPTO_free BIO_new BIO_s_mem OPENSSL_init')
    available = lookup
    for present in symbols:
        previous = available
        available = z.If(available, present, False)
    complete = z.Sum([z.If(p, 1, 0) for p in symbols]) == len(symbols)
    yield Contract('MainImageBackendAvailable', available, available == z.And(lookup, complete),
                   previous == z.And(lookup, complete))

    loads, mode = z.Ints('priorLoads backendMode')

    def lazy(extra_loads):
        return z.And(loads + extra_loads == loads, z.If(extra_loads > 0, 1, mode) == mode)

    yield Contract('Singleton', z.And(loads == 0, mode == 0), lazy(0), lazy(1), loads >= 0)

    resolved = z.Bool('callbackCtrlResolved')
    cb = z.Int('callback')
    ctrl = z.Function('servernameCallbackCtrl', z.IntSort(), z.IntSort(), z.IntSort())
    code = ctrl(ctx, cb)
    ret = z.If(resolved, code, -1)
    yield Contract('DYN_SSL_CTX_set_tlsext_servername_callback', z.And(resolved, ret > 0, cb != 0),
                   z.If(resolved, ret == code, ret == -1), z.If(resolved, ret == ctrl(ctx, 0), ret == -1))
