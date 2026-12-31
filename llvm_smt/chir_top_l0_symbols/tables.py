"""Compile straight-line Cangjie match arms into finite relations with exact string atoms."""
import re
from core import *


def enum(file, name):
    body = (SRC / (file + '.cj')).read_text().split('enum '+name+' {')[1].split('\n}')[0]
    items = re.findall(r'\|\s*(\w+)', body)
    require(items and len(items) == len(set(items)), name)
    return items


def table(file, name):
    body = (SRC / (file + '.cj')).read_text().split('func '+name+'(')[1].split('\n}')[0]
    arms = re.findall(r'^\s*case (\S+) => (.+)$', body, re.M)
    def atom(a):
        if a.startswith('throw '):
            return 'THROW'
        if a.isdecimal():
            return int(a)
        return a.split('.')[-1].strip('"')
    rows = {atom(k):atom(v) for k,v in arms}
    require(len(rows) == len(arms) == body.count('case '), name)
    return rows


def lookup(d, key):
    return d.get(key, d.get('_'))


def finite(label, domain, transform, expected, mutant):
    # Partial evaluation on each concrete key. Z3 selects an arbitrary row
    # and an output atom. The atom encoding is shared across both relations.
    i, out = Ints('row output')
    keys = list(domain)
    actual = list(map(transform, keys))
    spec = list(map(expected, keys))
    bad = list(map(mutant, keys))
    atoms = {x:j for j,x in enumerate(dict.fromkeys(actual + spec + bad))}
    def relation(seq):
        return Or([And(i == j, out == atoms[x]) for j,x in enumerate(seq)])
    domain = And(i >= 0, i < len(keys))
    correct = relation(spec)
    prove(label, domain, relation(actual) == correct)
    reject(label+' corrupt arm', domain, relation(bad) == correct, i, out)
    print('checked', label, len(keys), 'rows')


def models():
    kinds = enum('IntrinsicKind','IntrinsicKind')
    names = table('IntrinsicKind','IntrinsicKindName')
    read = table('CHIRSerializationFormat','CHIRIntrinsicKindFromName')
    display = table('ToStringUtils','IntrinsicKindToString')
    reflect = table('IntrinsicKind','LookupReflectIntrinsicKind')
    same = lambda x:x
    require(len(kinds) == 387 and names.keys() == set(kinds) and
            read.keys() == set(kinds) | {'_'} and read['_'] == 'NOT_INTRINSIC', 'wire domain')

    def wire_names():
        finite('encoder', kinds, names.get, same, lambda k:names[kinds[0]] if k=='ARRAY_GET' else names[k])
        finite('parse(name(k))', kinds, lambda k:read[names[k]], same,
               lambda k:read['NOT_INTRINSIC'] if k=='ARRAY_SET' else read[names[k]])
        finite('name(parse(s))', kinds, lambda s:names[read[s]], same,
               lambda s:names[read[kinds[-1]]] if s==kinds[0] else names[read[s]])
        i = Int('wire_atom')
        prove('unknown wire sentinel', i >= len(kinds), read['_']=='NOT_INTRINSIC')

    def display_names():
        holes = [k for k in kinds if k not in display]
        expected = (kinds[kinds.index('FFI_CJ_AST_LEX'):kinds.index('FFI_CJ_CHECK_ADD_SPACE')+1] +
                    kinds[kinds.index('STRLEN'):kinds.index('ATOMIC_OPTIONREFERENCE_CAS')+1])
        require(holes == expected and len(holes)==106 and display['_']=='THROW', 'display hole set')
        covered = [k for k in kinds if k in display]
        inv = {display[k]:k for k in covered}
        finite('partial display inverse', covered, lambda k:inv[display[k]], same,
               lambda k:inv[display[covered[0]]] if k==covered[1] else inv[display[k]])
        i = Int('kind_ordinal')
        throws = Or([i==kinds.index(k) for k in holes])
        wrong = [k for k in covered if lookup(read,display[k]) != k]
        require(len(wrong)==280, 'wire/display differences')
        finding('O1 missing display STRLEN', i==kinds.index('STRLEN'), Not(throws), i)
        finding('by design: parse(display(ARRAY_GET))', i==kinds.index('ARRAY_GET'),
                Not(Or([i==kinds.index(k) for k in wrong])), i)
        print('display', len(covered), 'defined,',len(holes),'throw,',len(wrong),'wire mismatches')

    def reflection():
        keys = kinds[kinds.index('REFLECTION_INTRINSIC_START_FLAG')+1:kinds.index('REFLECTION_INTRINSIC_END_FLAG')]
        require(len(keys)==87 and reflect.keys()=={display[k] for k in keys}|{'_'} and reflect['_']=='None','reflection domain')
        finite('reflect(display(k))',keys,lambda k:reflect[display[k]],same,
               lambda k:reflect[display[keys[0]]] if k==keys[-1] else reflect[display[k]])
        finite('display(reflect(s))',list(map(display.get,keys)),lambda s:display[reflect[s]],same,
               lambda s:display[keys[-1]] if s==display[keys[0]] else display[reflect[s]])
        i = Int('reflect_atom')
        prove('reflect unknown', i<0, reflect['_']=='None')

    def opcodes():
        ops = enum('OpCodes','OpCode')
        enc = table('OpCodes','OpCodeIndex')
        dec = table('OpCodes','OpCodeFromIndex')
        require(len(ops)==111 and enc.keys()==set(ops) and dec.keys()==set(range(110))|{'_'},'opcode domain')
        finite('opcode ordinal', ops,enc.get,ops.index,lambda k:0 if k=='INVALID' else enc[k])
        finite('decode(encode(op))',ops,lambda k:lookup(dec,enc[k]),same,
               lambda k:lookup(dec,enc[k]+1))
        finite('encode(decode(i))',range(len(ops)),lambda i:enc[lookup(dec,i)],same,
               lambda i:enc[lookup(dec,i-1)])
        x = Int('index')
        fallback = IntVal(ops.index(dec['_']))
        for idx in range(110):
            fallback = If(x==idx,ops.index(dec[idx]),fallback)
        prove('all out-of-domain codes',Or(x<0,x>=111),fallback==ops.index('INVALID'))

    def expressions():
        keys = enum('Enums','ExprKind')
        d = table('Enums','ExprKindName')
        inv = {v:k for k,v in d.items()}
        require(len(keys)==87 and d.keys()==set(keys) and all(d.values()),'expression domain')
        finite('expression inverse', keys,lambda k:inv[d[k]],same,
               lambda k:inv[d['INVOKE']] if k=='TRY_INVOKE' else inv[d[k]])
        finite('expression spelling', keys,lambda k:d[k].upper(),
               lambda k:'DEBUG' if k=='DEBUGEXPR' else k.replace('_',''),
               lambda k:'DEBUGEXPR' if k=='DEBUGEXPR' else d[k].upper())

    return [('wire_names',wire_names),('display',display_names),('reflection',reflection),
            ('opcodes',opcodes),('expressions',expressions)]
