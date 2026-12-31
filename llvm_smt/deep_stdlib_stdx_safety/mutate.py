"""Real AST mutations: dropped release, duplicated release, removed guard, relaxed comparison, changed operator."""
import re
from sx import FREE

FLIP = {'<': '<=', '<=': '<', '>': '>=', '>=': '>', '==': '!=', '!=': '==', '&&': '||', '||': '&&'}


def name(e):
    if e[0] == 'call':
        f = e[1]
        return re.sub('^DYN_', '', f[1] if f[0] == 'id' else f[2] if f[0] in ('mem', 'arrow') else '')
    return ''


def leaves(b):
    """True when a guarded block ends the function (return, throw, goto) or the iteration."""
    if not b or b[0] != 'block' or not b[1]:
        return False
    x = b[1][-1]
    x = x[1] if x[0] == 'expr' else x
    return x[0] in ('return', 'throw', 'goto', 'break', 'continue')


def sites(t, at=()):
    if isinstance(t, tuple) and t:
        if t[0] == 'expr' and isinstance(t[1], tuple) and t[1][0] == 'call':
            n = name(t[1])
            if FREE.search(n):
                yield at, 'drop', 'remove ' + n
                yield at, 'twice', 'repeat ' + n
            elif n in ('unlock', 'lock', 'releaseArrayRawData', 'free'):
                yield at, 'drop', 'remove ' + n
        if t[0] == 'if':
            yield at + (1,), 'false', 'remove guard'
        if t[0] == 'bin' and t[1] in FLIP:
            yield at, 'flip', f'{t[1]} -> {FLIP[t[1]]}'
        if t[0] == 'while':
            yield at + (1,), 'true', 'remove loop bound'
        if t[0] == 'block':
            for i, x in enumerate(t[1]):
                if x[0] == 'expr' and x[1][0] == 'if' and leaves(x[1][2]):
                    yield at + (1, i), 'drop', 'remove guarded exit'
    if isinstance(t, (tuple, list)):
        for i, x in enumerate(t):
            if isinstance(x, (tuple, list)):
                yield from sites(x, at + (i,))


def apply(t, at, op):
    if at:
        i = at[0]
        c = list(t)
        c[i] = apply(t[i], at[1:], op)
        return tuple(c) if isinstance(t, tuple) else c
    if op == 'drop':
        return ('block', [])
    if op == 'twice':
        return ('scope', [t, t])
    if op == 'false':
        return ('bin', '&&', t, ('bin', '==', ('num', '0'), ('num', '1')))
    if op == 'true':
        return ('bin', '||', t, ('bin', '==', ('num', '1'), ('num', '1')))
    return (t[0], FLIP[t[1]], *t[2:])
