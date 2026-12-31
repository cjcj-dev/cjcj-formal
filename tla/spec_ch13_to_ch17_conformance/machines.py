"""Small transition systems for phase order, macro readiness and concurrency."""
import re
import z3 as z
from models import between


def phases(s, src):
    text = src['RunPipeline'].split('let pipeline = [')[1].split(']')[0]
    order = re.findall(r'CompileStage\.(\w+)', text)
    when, imports, macros = 'CONDITION_COMPILE', 'IMPORT_PACKAGE', 'MACRO_EXPAND'
    order = [stage for stage in order if stage in (when, imports, macros)]
    if sorted(order) != sorted([when, imports, macros]):
        raise RuntimeError(f'bad pipeline {order}')
    keep, exists, generated = z.Bools('condition package_exists generated_when')

    def run(stages):
        present, failed = True, False
        for stage in stages:
            if stage == when:
                present = z.And(present, keep)
            if stage == imports:
                failed = z.Or(failed, z.And(present, z.Not(exists)))
            if stage == macros:
                # Generated directive in an independent unconditional declaration.
                failed = z.Or(failed, generated)
        return z.Not(failed)
    expected = z.And(z.Implies(keep, exists), z.Not(generated))
    s.prove('14 filter before imports / no generated @When', True, run(order) == expected)
    s.violation('resolve imports too soon', expected, run([imports, when, macros]), keep, exists)


def nesting(s):
    # One parent, fixed number of children. Each event retires a fresh
    # successful child, records a failure, or polls the parent for evaluation.
    n, done, after, event = z.Ints('children done done_next event')
    failed, emitted, failed2, emitted2 = z.Bools('failed emitted failed_next emitted_next')

    def inv(k, bad, ran):
        return z.And(between(k, 0, n), z.Implies(ran, z.And(k == n, z.Not(bad))))

    def step(check_all):
        active = z.Not(z.Or(failed, emitted))
        pending = z.And(active, done < n)
        ready = z.And(active, event == 2, done == n if check_all else True)
        return z.And(between(event, 0, 2),
                     after == done + z.If(z.And(pending, event == 0), 1, 0),
                     failed2 == z.Or(failed, z.And(pending, event == 1)),
                     emitted2 == z.Or(emitted, ready))

    init = z.And(n >= 0, done == 0, z.Not(failed), z.Not(emitted))
    valid, post = inv(done, failed, emitted), inv(after, failed2, emitted2)
    s.prove('14 child-first / base', init, valid)
    s.prove('14 child-first / inductive step', z.And(valid, step(True)), post)
    s.prove('14 ready poll emits', z.And(valid, step(True), event == 2, done == n,
                                         z.Not(failed), z.Not(emitted)), emitted2)
    s.violation('poll before all children succeed', z.And(init, step(False)), post, n, done, event)


def future(s, src):
    # The CHIR visit constructs, submits, then returns the identical future.
    body = src['Visit']
    pattern = r'let (\w+) = Translator.TranslateASTNode\(futureInit, this\)'
    allocated = re.search(pattern, body)
    submitted = re.search(r'CreateSpawnMaybeWithException\(TranslateType\(expr\), (\w+),', body)
    returned = re.search(r'return (\w+)', body)
    if not (allocated.start() < submitted.start() < returned.start()
            and allocated[1] == submitted[1] == returned[1]):
        raise RuntimeError('CHIR spawn identity or order changed')

    # Successful, untimed get. Parent can poll before or after completion.
    # 0=created, 1=submitted, 2=finished. An early get stutters.
    def trace(early=False):
        phase = z.IntVector('phase', 5)
        got = [z.Bool(f'got{i}') for i in range(5)]
        event = z.IntVector('event', 4)
        value = z.IntVector('result', 5)
        payload = z.Int('task_result')
        edges = [phase[0] == 0, z.Not(got[0])]
        obligations = []
        for i, e in enumerate(event):
            p = phase[i]
            submit, finish, get = e == 0, e == 1, e == 2
            returns = z.And(get, p >= (1 if early else 2))
            edges.extend([between(e, 0, 2), z.Implies(submit, p == 0),
                          z.Implies(finish, p == 1), z.Implies(get, p >= 1),
                          phase[i+1] == z.If(get, p, p+1),
                          got[i+1] == z.Or(got[i], returns),
                          value[i+1] == z.If(finish, payload, value[i])])
            obligations.append(z.Implies(got[i+1],
                                         z.And(phase[i+1] == 2, value[i+1] == payload)))
        return z.And(edges), z.And(obligations), event, got[-1]

    path, safe, event, gets = trace()
    s.prove('15 Future / no early or wrong return in four events', path, safe)
    s.prove('15 Future / get before and after finish', z.And(path, *[
        e == op for e, op in zip(event, (0, 2, 1, 2))]), gets)
    bad_path, safe, event, _ = trace(True)
    s.violation('get returns at submit', bad_path, safe, *event)

    # Least transitive closure on [spawn, child write, successful get, parent read].
    # The latter two are ordered in the parent. No edges implied by wall-clock time.
    same, writes, joined = z.Bools("same_location at_least_one_write joined")
    def race(join):
        hb = [[z.BoolVal((i, j) in {(0, 1), (0, 2), (2, 3)}) for j in range(4)]
              for i in range(4)]
        hb[1][2] = join
        for k in range(4):
            hb = [[z.Or(hb[i][j], z.And(hb[i][k], hb[k][j])) for j in range(4)]
                  for i in range(4)]
        return z.And(same, writes, z.Not(hb[1][3]), z.Not(hb[3][1]))
    s.prove('15 happens-before / joined write and read', joined, z.Not(race(joined)))
    s.violation('omit termination edge', z.Not(joined), z.Not(race(joined)), same, writes, joined)


def lock(s, src):
    body = src['DesugarSynchronizedExpr']
    lock_at = body.index('CreateMemberAccess(mtxRef, "lock")')
    try_at = body.index('tryExpr.tryBlock = body')
    release_at = body.index('CreateMemberAccess(mtxRef2, "unlock")')
    finally_at = body.index('tryExpr.finallyBlock = CreateBlock(finallyNodes)')
    count = body.count('finallyNodes.add(CreateCallExpr(unlockAccess,')
    if not lock_at < try_at < release_at < finally_at or count != 1:
        raise RuntimeError('unexpected synchronized lowering')

    # Two interchangeable threads, depth per thread. Select one by
    # symmetry. A blocked acquisition or invalid release stutters.
    me, other, ev = z.Ints('depth competitor exit_kind')
    def inv(a, b):
        return z.And(a >= 0, b >= 0, z.Or(a == 0, b == 0))
    # 0=enter, 1=normal, 2=return, 3=break, 4=continue, 5=throw
    valid = z.And(inv(me, other), between(ev, 0, 5))
    acquire, release = z.And(ev == 0, other == 0), z.And(ev != 0, me > 0)
    post = me + z.If(acquire, 1, z.If(release, -count, 0))
    s.prove('15 lock / initial state', z.And(me == 0, other == 0), inv(me, other))
    s.prove('15 lock / mutual exclusion inductive step', valid, inv(post, other))
    s.prove('15 lock / contention blocks', z.And(valid, other > 0, ev == 0), post == me)
    s.prove('15 lock / all exits pop one acquisition', z.And(valid, release), post == me-1)
    s.violation('let contender enter', z.And(valid, ev == 0), inv(me+1, other), me, other)
    s.violation('skip finally on throw', z.And(valid, release),
                z.If(ev == 5, me, post) == me-1, ev, me)


    # One return e where e reads a protected cell. A competing writer
    # acquires the lock immediately when available at the outermost exit.
    initial, written = z.Ints('initial written')
    def run_return(steps):
        held, cell, saved = me, initial, None
        for step in steps:
            if step == 'eval':
                saved = cell
            elif step == 'finally':
                held -= count
            elif step == 'writer':
                cell = z.If(held == 0, written, cell)
        return z.And(held == me-1, saved == initial)
    ret = z.And(valid, release, ev == 2)
    s.prove('15 return value survives unlock', ret, run_return(['eval', 'finally', 'writer']))
    s.violation('evaluate return after unlock', ret, run_return(['finally', 'writer', 'eval']),
                me, initial, written)


def check_machines(s, src):
    phases(s, src)
    nesting(s)
    future(s, src)
    lock(s, src)
