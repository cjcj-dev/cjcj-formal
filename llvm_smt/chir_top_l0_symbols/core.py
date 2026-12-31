"""Shared fail-closed proof runner. Every proof checks reachability separately."""
from pathlib import Path
from collections import Counter, deque
from z3 import *

HERE = Path(__file__).resolve().parent
import os
ROOT = Path(os.environ.get('CJCJ_ROOT', '/root/cj_build/wt_010_cjcj'))
SRC = ROOT / 'packages/chir/src'
counts = Counter()
labels = set()


def require(test, msg):
    if not test:
        raise AssertionError(msg)


def solve(label, premise, violation=None, *, witness=(), finding=False):
    require(label not in labels, 'duplicate ' + label)
    labels.add(label)
    s = Solver()
    s.set(timeout=12000, random_seed=30)
    s.add(premise)
    if violation is not None:
        require(s.check() == sat, 'empty or unknown domain ' + label)
        s.add(violation)
    result = s.check()
    if violation is not None:
        require(result == unsat, f'{label}: {result} ' +
                (str(s.model()) if result == sat else s.reason_unknown()))
        counts['proof'] += 1
    else:
        require(result == sat, f'{label}: expected SAT, got {result}')
        detail = ', '.join(f'{v}={s.model().eval(v, model_completion=True)}' for v in witness)
        print(('[FIND] ' if finding else 'REJECT ') + label + ' SAT ' + detail)
        counts['finding' if finding else 'negative'] += 1


def prove(label, premise, claim):
    solve(label, premise, Not(claim))


def reject(label, premise, mutant_claim, *vs):
    solve(label, And(premise, Not(mutant_claim)), witness=vs)


def finding(label, premise, claim, *vs):
    solve(label, And(premise, Not(claim)), witness=vs, finding=True)


def bfs(label, start, successors, invariant):
    seen, queue = {start}, deque([start])
    edges = 0
    while queue:
        state = queue.popleft()
        require(invariant(state), f'{label} unsafe {state}')
        for new in successors(state):
            edges += 1
            if new not in seen:
                queue.append(new)
                seen.add(new)
    require(edges > 0 and len(seen) > 1, label)
    print(f'BFS {label} {len(seen)} states {edges} transitions')
    counts['states'] += len(seen)
    return seen


def check_model(name, fn):
    print('MODEL ' + name, flush=True)
    before = counts.copy()
    fn()
    delta = counts - before
    require(delta['proof'] and delta['negative'], name + ' lacks evidence')
    print(f"{delta['proof']} nonvacuous Z3 UNSAT proofs, {delta['negative']} negative controls rejected", flush=True)
