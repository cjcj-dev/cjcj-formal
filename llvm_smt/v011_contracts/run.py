"""Offline v0.0.11 contracts. snapshot.py checks the separate feature revisions."""
import json
from pathlib import Path

import z3 as z

SOURCE = json.loads(Path(__file__).with_name('snapshot.json').read_text())


def check(name, domain, live, violation, mutant):
    solver = z.Solver()
    solver.set(timeout=10000)
    solver.add(domain)
    for side, query, expected in [('live', live, z.sat), ('fixed', violation, z.unsat), ('neg', mutant, z.sat)]:
        solver.push()
        solver.add(query)
        got = solver.check()
        witness = str(solver.model()).replace('\n', '') if got == z.sat else ''
        if got != expected:
            raise AssertionError((name, side, got, witness))
        if side != 'live':
            print(f'[PASS] {name}/{side}: z3 {str(got).upper()} {witness}')
        solver.pop()


def compiler_scope():
    # Compiler identities are opaque. Zero represents an absent override.
    cli, cjpm, cjc, host = z.Ints('cli CJPM_CJC CJC host')
    available, failed = z.Bools('hasHostCompiler failed')
    target = host
    for choice in (cjc, cjpm, cli):
        target = z.If(choice != 0, choice, target)
    override = z.Or(cli != 0, cjpm != 0, cjc != 0)
    domain = z.And(host > 0, cli >= 0, cjpm >= 0, cjc >= 0)

    def scope(leak=False):
        outer = z.And(available, override)
        nested = z.Or(outer, z.And(available, override))
        build_dep = z.If(nested, host, target)
        script = z.If(outer, host, target)
        # finally restores the previous mode even when the action failed.
        after = z.If(z.And(outer, failed, leak), host, target)
        wanted = z.If(cli != 0, cli, z.If(cjpm != 0, cjpm, z.If(cjc != 0, cjc, host)))
        return z.Or(after != wanted, build_dep != script, script != z.If(available, host, wanted))

    check('cjpm.compiler_restore', domain, z.And(available, failed, target != host), scope(), scope(True))
    check('cjpm.host_isolation', domain, z.And(available, target != host),
          z.And(available, z.If(z.And(available, override), host, target) != host),
          z.And(available, target != host))


def environment():
    # String values are interned to integers; -1 denotes an omitted key.
    cross, debug = z.Bools('cross debug')
    host, dest, arch, os, triple_env = z.Ints('host dest arch os tripleEnv')
    jobs, opt, pkg, ver, manifest, links, ar, sdk, compiler, out = z.Ints(
        'jobs opt pkg version manifest links ar sdk compiler out')
    # OS: 0..4 Unix, 5 Windows, 6 WASI, 7 none. Arch: x64, arm64, arm, wasm32.
    unix, win = os < 5, os == 5
    family = z.If(win, 2, z.If(unix, 1, z.If(arch == 3, 3, 0)))
    inputs = dict(outDir=out, target=z.If(cross, dest, host), host=host, numJobs=jobs, optLevel=opt,
                  manifestDir=manifest, links=links, pkgName=pkg, pkgVersion=ver, cjc=compiler, ar=ar, sdkRoot=sdk)
    inputs.update({'isDebug.toString()': z.If(debug, 1, 0),
                   'if (isDebug) { "debug" } else { "release" }': z.If(debug, 2, 3),
                   'triple.os': os, 'triple.arch': arch, 'triple.env': triple_env, 'triple.family': family,
                   'triple.pointerWidth': z.If(arch >= 2, 32, 64), '"1"': 1})
    optional = {'CJPM_AR': ar >= 0, 'CJPM_MANIFEST_LINKS': links >= 0,
                'CJPM_CFG_UNIX': unix, 'CJPM_CFG_WINDOWS': win}
    expected = dict(OUT_DIR=out, TARGET=z.If(cross, dest, host), HOST=host, NUM_JOBS=jobs, OPT_LEVEL=opt,
                    DEBUG=z.If(debug, 1, 0), PROFILE=z.If(debug, 2, 3), CJPM_MANIFEST_DIR=manifest,
                    CJPM_MANIFEST_LINKS=links, CJPM_PKG_NAME=pkg, CJPM_PKG_VERSION=ver, CJPM_CJC=compiler,
                    CJPM_AR=ar, CJPM_SDK_ROOT=sdk, CJPM_CFG_TARGET_OS=os, CJPM_CFG_TARGET_ARCH=arch,
                    CJPM_CFG_TARGET_ENV=triple_env, CJPM_CFG_TARGET_FAMILY=family,
                    CJPM_CFG_TARGET_POINTER_WIDTH=z.If(arch < 2, 64, 32), CJPM_CFG_UNIX=z.If(family == 1, 1, -1),
                    CJPM_CFG_WINDOWS=z.If(family == 2, 1, -1))
    if len(SOURCE['env']) != len(expected) or set(dict(SOURCE['env'])) != set(expected):
        raise ValueError('unexpected input environment')
    domain = z.And(jobs > 0, opt >= 0, opt < 6, arch >= 0, arch < 4, os >= 0, os < 8, links >= -1, ar >= -1)

    def violation(swap=False):
        env = {k: z.If(optional.get(k, True), inputs[v], -1) for k, v in SOURCE['env']}
        if swap:
            env['TARGET'], env['HOST'] = env['HOST'], env['TARGET']
        return z.Or(*[env[k] != value for k, value in expected.items()])

    check('cjpm.inputs', domain, z.And(cross, host != dest, win, ar == -1), violation(), violation(True))


def lifecycle():
    # A valid previous record and two paths allow changes to a non-first entry.
    record, env_watch, has_dir, removed, ok, error, invalid, saved = z.Bools(
        'record envWatch mkdirOK deleteOK exitOK error invalid saveOK')
    paths = z.Bools('watch0 watch1')
    old = z.Ints('old0 old1')
    now = z.Ints('new0 new1')
    env0, env1, pkg0, pkg1, script0, script1 = z.Ints('env0 env1 pkg0 pkg1 exe0 exe1')
    # Bit i means input i changed. NUM_JOBS is field 3 in toEnv; include a DEP field.
    fields = [k for k, _ in SOURCE['env']] + ['DEP']
    changes = z.BitVec('input_changes', len(fields))
    mask = sum(1 << i for i, key in enumerate(fields) if key != 'NUM_JOBS')
    dirty = z.Or(script0 != script1, changes & mask != 0)
    default = z.Not(z.Or(env_watch, *paths))
    file_stale = [z.And(w, z.Or(a == -1, a != b)) for w, a, b in zip(paths, old, now)]
    # -1 is a missing path or an unset env variable. Empty string is distinct.
    stale = [dirty, z.And(env_watch, env0 != env1), z.And(default, pkg0 != pkg1), *file_stale]
    fresh = z.And(record, changes & ~(1 << 3) == 0, script0 == script1,
                  z.Or(z.Not(env_watch), env0 == env1), z.Or(env_watch, *paths, pkg0 == pkg1),
                  *[z.Implies(w, z.And(a != -1, b == a)) for w, a, b in zip(paths, old, now)])
    hit = z.And(record, z.Not(z.Or(*stale)))
    for i, key in enumerate(('fingerprint', 'env', 'package', 'first_path', 'second_path')):
        skipped = z.And(record, z.Not(z.Or(*(stale[:i] + stale[i+1:]))))
        check('cjpm.rerun.'+key, record, z.And(stale[i], skipped), hit != fresh, skipped != fresh)

    # Lookup -> replay | prepare -> run -> parse -> persist -> publish | abort.
    LOOKUP, REPLAY, PREPARE, RUN, PARSE, SAVE, PUBLISH, ABORT = range(8)
    def trace(ignore_error=False):
        state = z.IntVal(LOOKUP)
        states = [state]
        for _ in range(6):
            edges = {LOOKUP: z.If(hit, REPLAY, PREPARE), REPLAY: PUBLISH,
                     PREPARE: z.If(z.And(has_dir, removed), RUN, ABORT), RUN: PARSE,
                     PARSE: z.If(z.And(ok, z.Or(ignore_error, z.Not(error)), z.Not(invalid)), SAVE, ABORT),
                     SAVE: z.If(saved, PUBLISH, ABORT)}
            nxt = state
            for src, dst in edges.items():
                nxt = z.If(state == src, dst, nxt)
            state = z.simplify(nxt)
            states.append(state)
        ran = z.Or(*[s == RUN for s in states])
        success = z.And(has_dir, removed, ok, z.Not(error), z.Not(invalid), saved)
        return z.Or(ran != z.And(z.Not(fresh), has_dir, removed),
                    (state == PUBLISH) != z.Or(fresh, success), z.And(state != PUBLISH, state != ABORT))

    check('cjpm.publish', True, z.And(z.Not(hit), has_dir, removed, ok, saved, error), trace(), trace(True))

    # Distinct small-file content tags stand for distinct digests. Large files
    # have only (size, seconds), so unrestricted content soundness is false.
    size, before, after = z.Ints('bytes content_before content_after')
    changed = z.And(size > 0, before != after)
    same_stamp = z.If(size <= SOURCE['hash_limit'], before == after, True)
    check('cjpm.same_size_same_second', changed, size == 1,
          z.And(size <= 1048576, same_stamp), same_stamp)


def metadata():
    c = z.Int('codepoint')
    lower = z.And(c >= 97, c <= 122)
    upper = z.And(c >= 65, c <= 90)
    digit = z.And(c >= 48, c <= 57)
    def bad(keep_dash):
        value = z.If(lower, c-32, z.If(z.Or(upper, digit, z.And(keep_dash, c == 45)), c, 95))
        return z.Or(z.And(lower, value != c-32), z.And(z.Or(upper, digit), value != c),
                    z.And(z.Not(z.Or(lower, upper, digit)), value != 95))
    check('cjpm.dep_identifier', z.And(c >= 0, c <= 0x10ffff), lower, bad(False), bad(True))

    # One normalized DEP_<LINKS>_<KEY> slot, potentially colliding across
    # producers. A -> B -> C and A -> C independently selectable.
    ab, bc, ac, link_b, link_c, same_key = z.Bools('ab bc ac linksB linksC collision')
    b, c1, c2 = z.Ints('B C Cprime')
    def read(value, closure):
        slot = z.If(z.And(ab, link_b), b, -1)
        edge = z.Or(ac, z.And(closure, ab, bc))
        return z.If(z.And(edge, link_c, same_key), value, slot)
    indirect = z.And(ab, bc, z.Not(ac), c1 != c2)
    check('cjpm.dep_isolation', indirect, z.And(link_b, link_c, same_key),
          read(c1, False) != read(c2, False), read(c1, True) != read(c2, True))
    check('cjpm.dep_forward', z.And(ac, link_c, same_key, c1 >= 0), ab,
          read(c1, False) != c1, z.If(z.And(ab, link_b), b, -1) != c1)


def lowering():
    ptr = z.BitVecSort(64)
    memory = z.Array('memory', ptr, ptr)
    tls = z.BitVec('tls', 64)
    thread = memory[tls+16]
    for arch, expected in [('X86', 336), ('WindowsX86', 536), ('AArch64', 456)]:
        scale = 8 if arch == 'AArch64' else 1
        offset = SOURCE['offsets'][arch] // scale * scale
        dst = memory[tls + (SOURCE['tls']//scale)*scale]
        spec = z.If(thread == 0, 0, memory[thread+expected])
        def bad(delta=0, skip_null=False):
            load = z.Or(skip_null, dst != 0)
            value = z.If(load, memory[dst+offset+delta], dst)
            return z.Or(value != spec, load != (thread != 0))
        check('llvm.tls.'+arch, tls != 0, thread != 0, bad(), bad(8))
        check('llvm.null.'+arch, z.And(tls != 0, thread == 0), dst == 0, bad(), bad(skip_null=True))

    # The producer only introduces the intrinsic on targets with a selector.
    arch = z.Int('arch')  # x86_64, AArch64, wasm32, other
    fast, large = z.Bools('eligible large_code_model')
    selector = z.Or(arch == 0, arch == 1)
    def emission(unguarded=False):
        intrinsic = z.And(fast, z.Or(unguarded, arch < 2))
        pseudo = z.And(intrinsic, selector)
        call = z.Not(pseudo)
        relocation = z.If(large, z.If(call, 2, 0), z.If(call, 1, 0))
        return z.Or(z.And(intrinsic, relocation != 0), (relocation == 0) != z.And(fast, selector))
    check('llvm.selector', z.And(arch >= 0, arch <= 3), z.And(fast, large, selector), emission(), emission(True))

    # One CGProfilePass edge, starting with no entry for this callee. Both
    # direct and resolved indirect calls pass through UpdateCounts.
    known, imported, has_profile = z.Bools('resolved dllimport entry_profile')
    first, second = z.BitVecs('first second', 64)
    def emitted(intrinsic, stack):
        lowered = z.Not(z.Or(intrinsic, stack))
        count = z.BitVecVal(0, 64)
        for weight in (first, second):
            add = z.And(has_profile, known, lowered, z.Not(imported), weight != 0)
            total = count + weight
            count = z.If(add, z.If(z.ULT(total, count), -1, total), count)
        return count != 0
    ordinary = z.And(has_profile, known, z.Not(imported), z.Or(first != 0, second != 0))
    check('llvm.profile.intrinsic', True, ordinary, emitted(True, False), emitted(False, False))
    check('llvm.profile.stack_check', True, ordinary, emitted(False, True), emitted(False, False))
    check('llvm.profile.runtime', True, z.And(ordinary, z.ULT(first+second, first)),
          emitted(False, False) != ordinary, emitted(True, False) != ordinary)


if __name__ == '__main__':
    compiler_scope()
    environment()
    lifecycle()
    metadata()
    lowering()
