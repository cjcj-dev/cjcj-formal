"""Field layouts, optional values, and ownership at the C++ object boundary."""
import z3 as z

from contract import Contract


def record(name, fields, defaults=None, *, expected=None):
    # Opaque fields are value IDs. Read back every slot after all writes so
    # aliasing a slot, dropping an assignment or reordering arguments is visible.
    values = {key: z.Int(key) for key in fields.split()}
    values.update(defaults or {})
    before = z.Array('before', z.IntSort(), z.IntSort())
    state = before
    for i, value in enumerate(values.values()):
        previous = state
        state = z.Store(state, i, value)

    spec = values | (expected or {})

    def post(heap):
        return z.And(*[heap[j] == spec[key] for j, key in enumerate(values)])

    return Contract(name, z.And(post(state), state != before), post(state), post(previous))


def records():
    yield record('Pem.init', 'items')
    yield record('DerParser.init', 'body', {'offset': 0})
    yield record('X500Principal.init', 'seq')
    supplied, primitive = z.Bools('supplied primitive')
    yield record('DerType.init', 'derClass typeIdentifier',
                 {'primitive': z.If(supplied, z.If(primitive, 1, 0), 1)},
                 expected={'primitive': z.If(z.Or(z.Not(supplied), primitive), 1, 0)})
    yield record('CertPublicKey.init', 'blob')
    yield record('CertRequestPublicKey.init', 'csrBlob')
    yield record('Bridge.init', 'socket ssl context sessionStore keylogCallback verifyCallback server')
    yield record('CachedContext.init', 'key context now')
    yield record('SocketReady.init', 'socket config')
    yield record('SocketInHandshake.init', 'socket')
    yield record('SocketClosed.init', 'selfClosed')
    yield record('SocketConnected.init', 'stream socket myCertificate isClient bridge',
                 {'producerStream': z.Int('stream'), 'peerFetches': 0, 'holder': 1})
    yield record('TlsClientConfig.init', '', dict(domain=0, alpnCount=0, certificate=0, signatures=0,
                                                level=2, verifyDefault=1, versions=0, suiteCount=0))
    yield record('builder', 'nodePtr', dict(initialSize=65536, unsupported=0))

    blob = z.Int('blob')
    describe = z.Function('describe', z.IntSort(), z.BoolSort())
    outcome = z.If(describe(blob), blob, -1)

    def validated(result):
        return z.And((result == -1) == z.Not(describe(blob)), z.Implies(result != -1, result == blob))

    yield Contract('GeneralDHParameters.init', outcome == blob, validated(outcome), validated(blob), blob >= 0)

    # Separate the four projections even if two fields happen to hold equal IDs.
    fields = z.Array('blobFields', z.IntSort(), z.IntSort())
    for i, prop in enumerate(('dnsNames', 'IPAddresses', 'keyUsage', 'extKeyUsage')):
        j, other = z.Ints('changedSlot replacement')
        updated = z.Store(fields, j, other)
        expected = z.If(i == j, other, fields[i])
        yield Contract('X509Certificate.' + prop, z.And(j == i, updated[i] != fields[i]),
                       updated[i] == expected, updated[(i+1) % 4] == expected)

    for package in ('crypto', 'tls'):
        tag = z.Int('optionTag')
        exists = z.If(tag == 1, True, False)
        yield Contract(package + '.Option.missing', z.Not(exists), z.Not(exists) == (tag == 0),
                       exists == (tag == 0), z.Or(tag == 0, tag == 1))

        n, i = z.Ints('capacity index')
        empty = z.K(z.IntSort(), z.BoolVal(False))

        def initialized(capacity, some):
            return z.And(capacity == n, z.Implies(z.And(i >= 0, i < capacity), z.Not(some[i])))

        yield Contract(package + '.ArrayBuilder.init', z.And(n > 0, i == n-1, z.Not(empty[i])),
                       initialized(n, empty), initialized(n, z.Store(empty, 0, True)), n >= 0)

    n, i = z.Ints('oldCapacity index')
    old = z.Array('items', z.IntSort(), z.IntSort())
    new = n * 3 / 2 + 1

    def grown(capacity, copied):
        item = z.If(i < copied, old[i], -1)
        return z.And(capacity > n, capacity == n + n/2 + 1,
                     z.If(i < n, item == old[i], item == -1))

    yield Contract('ArrayBuilder.grow', z.And(n == 0, new == 1), grown(new, n), grown(new, n-1),
                   z.And(n >= 0, n*3 < 2**63, i >= 0, i < new))

    for bits, size in ((256, 64), (512, 128)):
        blocks = z.Int('blocks')
        yield Contract(f'SHA{bits}.blockSize', blocks == 1, blocks*size*8 == blocks*2*bits,
                       blocks*(size//2)*8 == blocks*2*bits, blocks >= 0)

    for overload in ('text', 'tokens'):
        args = ['input', 'diag', 'sourceManager'] + (['position'] if overload == 'text' else []) + ['attach']
        # Parser base and unique implementation must agree on the entire argument vector.
        base = z.Array('base', z.IntSort(), z.IntSort())
        impl = z.Array('impl', z.IntSort(), z.IntSort())
        for i, arg in enumerate(args):
            base = z.Store(base, i, z.Int(arg))
            impl = z.Store(impl, i, z.Int(arg))
        slot = z.Int('slot')
        yield Contract('ParserSyntax.' + overload, z.And(slot == i, impl[slot] == 1),
                       impl[slot] == base[slot], z.Store(impl, i, 0)[slot] == base[slot],
                       z.And(slot >= 0, slot < len(args)))

    # Empty destructor bodies: no explicit delete; each owned member is then
    # destroyed once by C++. Model an arbitrary member and a borrowed reference.
    for name, owned in [('NodeWriter', ('builder', 'bufferData')), ('ParserSyntax', ('implSyntax',)),
                        ('ParserSyntaxImpl', ('lexer',))]:
        slot = z.Int('slot')
        releases = z.K(z.IntSort(), z.IntVal(0))
        for i in range(len(owned)):
            releases = z.Store(releases, i, releases[i] + 1)
        expected = z.If(slot < len(owned), 1, 0)
        yield Contract(name, releases[slot] == 1, releases[slot] == expected,
                       z.Store(releases, 0, releases[0]+1)[slot] == expected, slot >= 0)
