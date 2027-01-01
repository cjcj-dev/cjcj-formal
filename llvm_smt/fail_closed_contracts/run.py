"""Fail-closed contracts for Wasm handlers, signal chains, page size and address waits.

Runs offline on snapshot.json. snapshot.py checks it against the feature sources.
"""
import json
from pathlib import Path

import z3 as z

SOURCE = json.loads(Path(__file__).with_name('snapshot.json').read_text())
ERRNO = SOURCE['errno']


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
        print(f'[PASS] {name}/{side}: z3 {str(got).upper()} {witness}'.rstrip())
        solver.pop()


def wasm_handlers():
    # A terminator has a handler edge if it is a TRY_* kind or a raise whose
    # operands extend past firstSucc. The backend has no catch lowering.
    kinds = SOURCE['expr_kinds']
    kind, operands, first_succ = z.Ints('kind operandCount firstSucc')
    raised = kind == kinds.index('RAISE_EXCEPTION')
    tries = [kinds.index(name) for name in kinds if name.startswith('TRY_')]
    is_try = z.Or([kind == k for k in tries])
    listed = z.Or([kind == kinds.index(name) for name in SOURCE['rejected_kinds']])
    edge = z.Or(is_try, z.And(raised, operands > first_succ))
    domain = z.And(z.Or(raised, is_try), first_succ >= 0, operands >= first_succ)

    def rejected(raise_arm=operands > first_succ, try_arm=True, default_arm=True):
        """Whether the arm chosen by emitTerminator records a compile error."""
        return z.If(raised, raise_arm, z.If(listed, z.BoolVal(try_arm), z.BoolVal(default_arm)))

    def missed(**arms):
        return z.And(edge, z.Not(rejected(**arms)))

    # Before the fix a raise always panicked and TRY_* kept only its normal edge.
    check('wasm.raise_edge_rejected', domain, z.And(edge, raised), missed(), missed(raise_arm=z.BoolVal(False)))
    check('wasm.try_edge_rejected', domain, z.And(edge, listed), missed(), missed(try_arm=False))
    # TRY_SPAWN is absent from the reject arm, so only `case _` stops it.
    check('wasm.unlisted_try_rejected', domain, z.And(is_try, z.Not(listed)), missed(), missed(default_arm=False))
    plain = z.And(raised, z.Not(edge))
    check('wasm.plain_raise_accepted', domain, plain, z.And(plain, rejected()),
          z.And(plain, rejected(raise_arm=operands >= first_succ)))


def signal_symbols():
    # In a static link the archive is searched before libc, so a definition in
    # the archive captures every caller of that libc function.
    libc = ['signal', 'sigprocmask']
    name = z.Int('symbol')
    domain = z.And(name >= 0, name < len(libc))

    def captured(defined):
        return z.Or([name == i for i, symbol in enumerate(libc) if symbol in defined])

    owned = SOURCE['bridge_symbols'] + SOURCE['libc_exports']
    check('signal.libc_symbols_free', domain, z.Not(captured(owned)), captured(owned), captured(owned + libc))


def signal_registration():
    nsig, limit = SOURCE['signal']['nsig'], SOURCE['signal']['max_handlers']
    sig, count, handler = z.Ints('sig count saPtr')
    slots, marked, spawned, installed = z.Bools('slots marked spawned installed')
    domain = z.And(count >= 0, count <= limit, handler >= 0)
    valid = z.And(sig > 0, sig < nsig, handler != 0, slots)
    os_ready = z.Or(marked, z.And(spawned, installed))

    def register(connected=True, bounded=True, needs_os=True):
        ok = z.And(valid, z.BoolVal(connected), z.Or(count < limit, z.BoolVal(not bounded)),
                   z.Or(os_ready, z.BoolVal(not needs_os)))
        status = z.If(ok, 0, 1) if connected else z.IntVal(0)
        return status, z.If(ok, count + 1, count)

    def wrong(result):
        status, after = result
        return z.Or((status == 0) != (after == count + 1), after > limit,
                    z.And(status == 0, z.Not(os_ready)),
                    z.And(valid, os_ready, count < limit, status != 0))

    live = z.And(register()[0] == 0, count == limit - 1)
    # Before the fix no implementation was installed behind the API hook.
    check('signal.handler_registered', domain, live, wrong(register()), wrong(register(connected=False)))
    check('signal.handler_bound', domain, live, wrong(register()), wrong(register(bounded=False)))
    check('signal.os_action_first', domain, z.And(valid, z.Not(os_ready)),
          wrong(register()), wrong(register(needs_os=False)))


def page_size():
    host, size = z.BitVecs('hostPage size', 64)
    domain = z.ULT(size, 1 << 48)

    def power_of_two(low, high):
        return z.And(z.UGE(host, low), z.ULE(host, high), host & (host - 1) == 0)

    # Supported hosts use 4 KiB to 64 KiB pages. The guard has its own bounds.
    real = power_of_two(4096, 65536)
    accepted = power_of_two(SOURCE['page']['min'], SOURCE['page']['max'])

    def align(page):
        return (size + (page - 1)) & ~(page - 1)

    def wrong(page):
        # mprotect needs a multiple of the host page, and the stack must not shrink.
        return z.And(real, z.Or(z.URem(align(page), host) != 0, z.ULT(align(page), size)))

    for fallback in SOURCE['page']['fallbacks']:
        page = z.If(accepted, host, z.BitVecVal(fallback, 64))
        check(f'page.host_aligned_{fallback}', domain, z.And(real, host != fallback),
              wrong(page), wrong(z.BitVecVal(fallback, 64)))
        # An absent or malformed report must still give a usable alignment.
        check(f'page.bad_report_{fallback}', domain, z.Not(real),
              z.And(z.Not(real), page != fallback), z.And(z.Not(real), host != fallback))


def normalized(code):
    """darwinNormalizeErrno."""
    return z.If(code == ERRNO['DARWIN_EAGAIN'], ERRNO['EAGAIN'],
                z.If(code == ERRNO['DARWIN_ETIMEDOUT'], ERRNO['ETIMEDOUT'],
                     z.If(code == ERRNO['DARWIN_ENOSYS'], ERRNO['ENOSYS'],
                          z.If(z.And(code > 0, code <= 4095), code, ERRNO['EIO']))))


def address_wait():
    raw, last = z.Ints('result lastError')
    int32 = z.And(raw > -2**31, raw < 2**31, last >= 0, last < 2**32)

    # Windows: WaitOnAddress returns a BOOL and the reason is in GetLastError.
    mapped = z.If(z.And(last > 0, last <= 4095), -last, -ERRNO['EIO'])
    fixed = z.If(raw != 0, 0, z.If(mapped == -ERRNO['WIN_TIMEOUT'], -ERRNO['ETIMEDOUT'], mapped))
    old = z.If(raw != 0, 0, z.If(last == ERRNO['WIN_TIMEOUT'], -ERRNO['ETIMEDOUT'], 0))

    def lost(status):
        return z.Or((status == 0) != (raw != 0), status > 0,
                    z.And(raw == 0, last == ERRNO['WIN_TIMEOUT'], status != -ERRNO['ETIMEDOUT']))

    check('wait.windows_error', int32, z.And(raw == 0, last != ERRNO['WIN_TIMEOUT']), lost(fixed), lost(old))

    # macOS wake: a negative result is an errno. No waiter (ENOENT) is success.
    wake = z.If(raw >= 0, raw, z.If(raw == -ERRNO['ENOENT'], 0, -normalized(-raw)))
    failed = z.And(raw < 0, raw != -ERRNO['ENOENT'])
    check('wait.macos_wake_error', int32, failed, failed != (wake < 0), failed != (z.If(raw >= 0, raw, 0) < 0))

    # iOS wait: the futex table and its mutex can fail before the thread sleeps.
    table = z.Bool('table')
    lock_failed = z.And(table, raw != 0)
    status = z.If(z.Not(table), -ERRNO['ENOMEM'], z.If(raw != 0, -normalized(raw), 0))
    setup_failed = z.Or(z.Not(table), lock_failed)
    check('wait.ios_setup_error', int32, z.Not(table), setup_failed != (status < 0),
          setup_failed != (z.If(z.Not(table), 0, status) < 0))


if __name__ == '__main__':
    wasm_handlers()
    signal_symbols()
    signal_registration()
    page_size()
    address_wait()
