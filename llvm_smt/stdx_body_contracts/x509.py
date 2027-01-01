"""Certificate adapters and name selection; native chain verification is opaque."""
import z3 as z

from contract import Contract


def wildcard():
    # Interned labels: 0 empty, 1 literal '*', 2 other star-containing,
    # >=3 arbitrary nonempty star-free. Equal IDs mean equal labels.
    p, d = z.Ints('patternCount dnsCount')
    pattern = z.Ints('p0 p1 p2 p3 p4')
    dns = z.Ints('d0 d1 d2 d3 d4')
    ip = z.Bool('ip')
    domain = z.And(p >= 0, p <= len(pattern), d >= 0, d <= len(dns),
                   *[v >= 0 for v in pattern+dns])
    star = z.Or(*[z.And(i < d, z.Or(v == 1, v == 2)) for i, v in enumerate(dns)])

    def matches(minimum):
        ok = z.And(z.Not(star), z.Not(ip), p == d, p >= minimum, pattern[0] == 1)
        for i, label in enumerate(dns):
            ok = z.And(ok, z.Or(i >= d, label != 0))
        for i in range(1, len(pattern)):
            ok = z.And(ok, z.Or(i >= p, z.And(pattern[i] > 2, pattern[i] == dns[i])))
        return ok

    # A single substitution of a nonempty first label, with a literal suffix.
    spec = z.Or(*[z.And(z.Not(ip), p == n, d == n, pattern[0] == 1, dns[0] >= 3,
                        *[z.And(dns[i] >= 3, pattern[i] == dns[i]) for i in range(1, n)])
                  for n in range(3, len(pattern)+1)])
    return Contract('X509Certificate.matchWildcard', z.And(matches(3), d == 3),
                    matches(3) == spec, matches(2) == spec, domain)


def dns_name(updated):
    # Values are after normalizeDnsName (0 = None); abstract the result of
    # isIpLiteral and the wildcard helper checked separately above.
    host, n = z.Ints('normalizedHost count')
    ip = z.Bool('ip')
    star = z.Function('containsStar', z.IntSort(), z.BoolSort())
    wildcard_hit = z.Function('wildcardHit', z.IntSort(), z.IntSort(), z.BoolSort())
    patterns = z.Ints('san0 san1 san2')
    eligible = z.And(host != 0, z.Not(star(host)), z.Not(z.And(updated, ip)))
    hits = []
    result = z.BoolVal(False)
    for i, pat in enumerate(patterns):
        wild = z.And(z.Not(ip), wildcard_hit(pat, host))
        hit = z.And(i < n, pat != 0, z.If(star(pat), wild, pat == host))
        result = z.If(hit, True, result)
        hits.append(z.And(i < n, pat != 0, z.Or(pat == host, z.And(star(pat), wild))))
    accepted = z.And(eligible, result)
    spec = z.And(host > 0, z.Not(star(host)), z.Or(z.Not(ip), not updated), z.Or(*hits))
    domain = z.And(host >= 0, n >= 0, n <= len(patterns))
    exact_ip = z.And(ip, host > 0, z.Not(star(host)), n == 1, patterns[0] == host)
    return Contract('X509Certificate.matchDnsName', z.And(accepted, patterns[0] == 0, patterns[1] == host, n == 2),
                    accepted == spec, z.And(eligible, hits[0]) == spec, domain,
                    (z.And(exact_ip, accepted == (not updated)),))


def x509(updated):
    yield wildcard()
    yield dns_name(updated)

    start, now, end, status = z.Ints('notBefore time notAfter chainStatus')
    requested, matched = z.Bools('requested matched')
    invalid = z.Or(now < start, now > end, z.And(requested, z.Not(matched)))
    # -1 denotes an exception, not an ordinary rejection.
    result = z.If(invalid, 0, z.If(status == 0, 0, z.If(status > 0, 1, -1)))
    eligible = z.And(start <= now, now <= end, z.Implies(requested, matched))

    def verdict(value):
        return z.And((value == 1) == z.And(eligible, status > 0),
                     (value == -1) == z.And(eligible, status < 0),
                     (value == 0) == z.Or(z.Not(eligible), status == 0))

    yield Contract('X509Certificate.verify', z.And(result == 1, now == end, requested), verdict(result),
                   verdict(z.If(result < 0, 0, result)), examples=(result == -1, z.And(result == 0, status > 0)))

    roots, intermediates, i, held = z.Ints('roots intermediates index handlesAcquired')
    alloc, second, complete = z.Bools('certsAllocated chainsAllocated writesComplete')
    total = 1 + roots + intermediates
    entered = z.And(alloc, second)
    called = z.And(entered, complete)
    domain = z.And(roots >= 0, intermediates >= 0, total < 2**63, i >= 0, i < total,
                   held >= 0, held <= total, z.Implies(z.Not(entered), held == 0),
                   z.Implies(called, held == total))
    # Root and intermediate offsets partition [1,total). Even partial writes
    # enter finally; failure of the second allocation frees only the first.
    is_root = z.And(i >= 1, i < 1 + roots)
    is_intermediate = z.And(i >= 1 + roots, i < total)
    frees = z.If(alloc, z.If(second, 2, 1), 0)

    def cleanup(released):
        return z.And(frees == z.If(alloc, 1, 0) + z.If(entered, 1, 0), released == held,
                     z.Implies(called, z.PbEq([(i == 0, 1), (is_root, 1), (is_intermediate, 1)], 1)))

    yield Contract('verifyCertChain', z.And(called, roots > 0, intermediates > 0),
                   cleanup(z.If(entered, held, 0)), cleanup(z.If(called, held, 0)), domain,
                   (z.And(alloc, z.Not(second), frees == 1), z.And(entered, z.Not(complete), held > 0)))

    key = z.BitVec('nativeUsage', 16)
    usage = z.If(z.UGT(key, 6), z.BitVecVal(7, 16), key)
    spec = z.If(z.BV2Int(key) < 7, z.BV2Int(key), 7)
    yield Contract('ExtKeyUsage.fromNative', z.And(key == 65535, usage == 7),
                   z.BV2Int(usage) == spec, z.BV2Int(key) == spec)
