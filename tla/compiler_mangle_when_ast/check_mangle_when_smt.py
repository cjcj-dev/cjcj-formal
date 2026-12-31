#!/usr/bin/env python3
"""SMT-LIB local induction obligations. Every premise must also be satisfiable."""
import ctypes
import json
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
from compiler_model import Sources, arguments, TARGETS, require

TIMEOUT = 15000


def z3_run(script):
    if shutil.which('z3'):
        return subprocess.run(['z3', '-in', '-smt2'], input=script, text=True,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ImportError:
        for name in ('libz3.so.4', 'libz3.so', 'libz3.dylib', 'libz3.dll'):
            try:
                lib = ctypes.CDLL(name)
                break
            except OSError:
                continue
        else:
            raise RuntimeError('Z3 is required (CLI, Python bindings or shared library)')
        ptr, string = ctypes.c_void_p, ctypes.c_char_p
        for fn, args, ret in (
                (lib.Z3_mk_config, [], ptr), (lib.Z3_del_config, [ptr], None),
                (lib.Z3_mk_context, [ptr], ptr), (lib.Z3_del_context, [ptr], None),
                (lib.Z3_eval_smtlib2_string, [ptr, string], string)):
            fn.argtypes, fn.restype = args, ret
        config = lib.Z3_mk_config()
        ctx = lib.Z3_mk_context(config)
        lib.Z3_del_config(config)
        try:
            return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
        finally:
            lib.Z3_del_context(ctx)
    ctx = z3.Context()
    return z3.Z3_eval_smtlib2_string(ctx.ref(), script)


def conj(terms):
    return '(and ' + ' '.join(terms) + ')'


def decl(names, sort='Int'):
    return '\n'.join(f'(declare-const {x} {sort})' for x in names.split())


class Proofs:
    def __init__(self):
        self.lines = [f'(set-option :timeout {TIMEOUT})']
        self.checks = []

    def prove(self, label, defs, premise, claim, mutant=None):
        self.lines += ['(push)', defs, f'(assert {premise})', '(check-sat)',
                       f'(push) (assert (not {claim})) (check-sat) (pop)']
        self.checks.extend([(label + ' feasible', 'sat'), (label, 'unsat')])
        if mutant:
            self.lines.append(f'(assert (not {mutant})) (check-sat)')
            self.checks.append((label + ' mutant', 'sat'))
        self.lines.append('(pop)')

    def run(self):
        answers = z3_run('\n'.join(self.lines)).split()
        require(len(answers) == len(self.checks), f'bad Z3 response {answers[:15]}')
        for answer, (label, expected) in zip(answers, self.checks):
            require(answer == expected, f'{label} expected {expected}, got {answer}')
        labels = [k for k, v in self.checks if v == 'unsat']
        print(f'[PASS] Z3 timeout={TIMEOUT} ms, {len(labels)} UNSAT proofs, '
              f'{len(self.checks)-2*len(labels)} SAT mutants, all premises SAT')
        print('       ' + ', '.join(labels))


def mangle(p, src):
    # Two successful parses starting at the same byte in an arbitrary common
    # stream. This includes one encoding followed by arbitrary trailing bytes.
    # Unroll the complete positive Stoi domain (1..Int32.Max, at most 10 digits).
    defs = [decl('w v n m i'), decl('stream', '(Array Int Int)'),
            '(define-fun digit ((x Int)) Bool (and (<= 48 x) (<= x 57)))',
            '(define-fun acc0 () Int 0)']
    for i in range(10):
        defs.append(f'(define-fun acc{i+1} () Int (+ (* 10 acc{i}) (- (select stream {i}) 48)))')
    def parse(w, n):
        return conj([f'(<= 1 {w} 10)', f'(<= 1 {n} 2147483647)',
                     '(not (= (select stream 0) 48))',
                     f'(not (digit (select stream {w})))'] +
                    [f'(=> (< {i} {w}) (digit (select stream {i})))' for i in range(10)] +
                    [f'(=> (= {w} {i}) (= {n} acc{i}))' for i in range(1, 11)])
    # A dropped non-digit guard must admit a second parse of the SAME bytes.
    guard = '(not (digit (select stream w)))'
    loose = parse('w','n').replace(guard, 'true')
    p.prove('non-digit boundary guard', '\n'.join(defs),
            conj([loose, parse('v','m'), '(<= w v)']),
            f'(=> {guard} (= w v))', '(= w v)')
    p.prove('decimal name prefix and payload', '\n'.join(defs),
            conj([parse('w','n'), parse('v','m'), '(<= 0 i)', '(< i n)']),
            '''(and (= w v) (= n m) (= (+ w n) (+ v m))
                    (= (select stream (+ w i)) (select stream (+ v i))))''')
    # Complement the parser uniqueness result with the decimal encoder step.
    p.prove('decimal print/scan', decl('x'), '(<= 1 x 2147483647)',
            '''(and (= x (+ (* 10 (div x 10)) (- (+ 48 (mod x 10)) 48)))
                    (< (div x 10) x) (<= 48 (+ 48 (mod x 10)) 57))''')
    p.prove('base62 ordinal and Y reference', decl('a b'), '(and (<= 0 a 2147483646) (<= 0 b 2147483646))',
            '''(and (= (+ (* 62 (div a 62)) (mod a 62)) a)
                (=> (and (= (mod a 62) (mod b 62)) (= (div a 62) (div b 62))) (= a b))
                (< (div a 916132832) 62) (=> (> a 0) (< (div a 62) a)))''',
            '(=> (= (mod a 62) (mod b 62)) (= a b))')
    # In file order, the earlier declaration counts every extension
    # from the later same-named file before adding its own local index.
    p.prove('same-file-name extension indices', decl('local later count tail gap'),
            '(and (<= 0 local) (<= 0 later) (< later count) (<= 0 tail) (<= 0 gap))',
            '(> (+ local count gap tail) (+ later tail))',
            '(distinct (+ local gap tail) (+ later tail))')
    # File end = first '$' in slots 0..12, or 13 alphanumeric bytes.
    # w is the number of bytes consumed after U, not the dollar index.
    p.prove('U file boundary', decl('a b') + '\n' + decl('data','(Array Int Int)'),
            conj([f'(<= 1 {w} 13)' for w in 'ab'] +
                 [f'(=> (< {w} 13) (= (select data (- {w} 1)) 36))' for w in 'ab'] +
                 [f'(=> (< {i} (- {w} 1)) (distinct (select data {i}) 36))'
                  for w in 'ab' for i in range(12)]), '(= a b)')
    # First occurrence extends a table, subsequent references point back.
    p.prove('back-reference dictionary step', decl('size slot old x') + '\n' +
            decl('table','(Array Int Int)'),
            '''(and (<= 0 old) (< old size) (<= 0 slot size) (< size 2147483647)
                (=> (< slot size) (= (select table slot) x)))''',
            '''(let ((new (ite (= slot size) (store table size x) table)))
                 (and (= (select new old) (select table old))
                      (= (select new slot) x) (< slot (ite (= slot size) (+ size 1) size))))''',
            '(= (select table (+ slot 1)) x)')
    # Free-monoid cancellation step. An arbitrary suffix includes the rest of
    # a generic list, an enclosing type or the remaining declaration path.
    p.prove('prefix-free sequence induction', decl('a b x y','String'),
            '''(and (= (str.++ a x) (str.++ b y))
                (=> (or (str.prefixof a b) (str.prefixof b a)) (= a b)))''',
            '(and (= a b) (= x y))', '(= (str.++ a y) (str.++ x b))')
    # Symbolic choice of constructor, compared by the first two bytes.
    # Each alternative either has a fixed width or recurses into smaller
    # children using the sequence lemma. The list terminators are alternatives.
    def disjoint(label, codes):
        def encoding(idx):
            return '(or ' + ' '.join(f'(and (= {idx} {i}) (= head {ord(t[0])})' +
                                     (f' (= second {ord(t[1])})' if len(t) == 2 else '') + ')'
                                     for i,t in enumerate(codes)) + ')'
        p.prove(label, decl('head second x y'), conj([encoding('x'), encoding('y')]), '(= x y)')
    disjoint('package/standard', list('123456789') + list(src.std.values()))
    disjoint('generic/type/list terminators', list(src.primitive.values()) +
             ['CN','RN','NN','F0','FC','T','G','P','A','V','k','E','H','v','Y'])
    disjoint('extension/declaration', list('123456789X'))
    disjoint('generic/ordinary suffix', list('IEH'))
    disjoint('closure/function EOF', ['E', '\x00'])
    # After peeling tagged fields, concatenate each constructor using
    # cancellation at EVERY cut. Equal field encodings imply equal children
    # by structural induction. paramsE and argsH include their stop tokens,
    # which cannot start another type. Top-level params use external EOF.
    for label, pattern in [('nominal package/name/generic', 'CN {pkg} {name} I {args} E'),
                           ('extension target/file/count', '_CN {pkg} X {ty} U {file} K {id} E'),
                           ('closure owner/ordinal', '_CN {pkg} {name} H {paramsE} L {id} E'),
                           ('function signature', '_CN {pkg} {name} I {argsH} {params}')]:
        fields = re.findall(r'{(\w+)}', pattern)
        parts = pattern.split()
        def word(side, start):
            tokens = [side+t[1:-1] if t.startswith('{') else json.dumps(t) for t in parts[start:]]
            return '(str.++ ' + ' '.join(tokens) + ')' if len(tokens)>1 else tokens[0]
        def same(start):
            return f'(= {word("a",start)} {word("b",start)})'
        premises = [same(0)]
        # Instantiate the tail equality conclusion of the sequence lemma
        # only at equal remaining streams. Z3 must recover each head by
        # string cancellation, including the last (possibly open) field.
        for f in fields[:-1]:
            pos = parts.index('{'+f+'}')
            premises.append(f'(=> {same(pos)} {same(pos+1)})')
        p.prove(label, decl(' '.join(side+f for side in 'ab' for f in fields), 'String'),
                conj(premises), conj(f'(= a{f} b{f})' for f in fields))


def positions(p, src):
    # Compact lanes, including arbitrary flags, and unbounded mathematical
    # coordinates for the fallback. Unsigned file IDs are a subset of Int.
    masks = [int(re.search(r'let POSITION_'+name+r'_MASK: UInt64 = (0x\w+?)u64', src['Position'])[1],16)
             for name in ('LINE_COL','FILE_LINE_COL')]
    defs = decl('fa fb','(_ BitVec 20)')+'\n'+decl('ra rb','(_ BitVec 22)')+'\n'+decl('ca cb','(_ BitVec 20)')+'\n'+decl('sa sb','(_ BitVec 2)')
    for x in 'ab':
        defs += f'\n(define-fun bits{x} () (_ BitVec 64) (concat s{x} f{x} r{x} c{x}))'
    for mask, key in zip(masks, ['rc','frc']):
        def lane(x):
            return f'(bvand bits{x} (_ bv{mask} 64))'
        def coord(x):
            return '(concat ' + ' '.join(k+x for k in key) + ')'
        p.prove('packed '+key,defs,'true',f'''(and
          (= (bvult {lane("a")} {lane("b")}) (bvult {coord("a")} {coord("b")}))
          (= (= {lane("a")} {lane("b")}) (= {coord("a")} {coord("b")})))''',
                f'(= (bvult bitsa bitsb) (bvult {coord("a")} {coord("b")}))')
    for label, keys in [('Position','rc'), ('CompareFileLineCol','frc'), ('range begin asc/end desc/kind','rcuvk')]:
        def lt(a,b):
            expr = 'false'
            for k in reversed(keys):
                op = '>' if k in 'uv' else '<'
                expr = f'(or ({op} {a}{k} {b}{k}) (and (= {a}{k} {b}{k}) {expr}))'
            return expr
        eq = conj(f'(= a{k} b{k})' for k in keys)
        ab,ba,bc,ac = lt('a','b'),lt('b','a'),lt('b','c'),lt('a','c')
        p.prove(label,decl(' '.join(x+k for x in 'abc' for k in keys)), 'true',
                f'''(and (not {lt('a','a')}) (= (not {ab}) (or {ba} {eq}))
                     (not (and {ab} {ba})) (=> (and {ab} {bc}) {ac})
                     (=> (and (or {ab} {eq}) (or {ba} {eq})) {eq})
                     (= {ba} (not (or {ab} {eq}))))''',
                f'(= {ab} (< ar br))')


def conditions(p, src):
    # Symbolic target, condition key, RHS and operator. Compile the source
    # cache to selectors. The independent oracle uses release keys directly.
    def literal(x):
        return json.dumps(x)

    def select(values, index):
        expr = values[-1]
        for i in reversed(range(len(values)-1)):
            expr = f'(ite (= {index} {i}) {values[i]} {expr})'
        return expr

    def member(x, values):
        return '(or ' + ' '.join(f'(= {x} {literal(v)})' for v in sorted(values)) + ')'

    keys = ['arch','os','env','backend']
    flags = ['wasm','wasm32_wasi','wasm32_wasip2','wasm32_wasip3','wasm32_js']
    defs = [decl('t key'), decl('debug test stack supplied neq','Bool'), decl('feature rhs','String')]
    for k in keys + flags:
        sort = 'String' if k in keys else 'Bool'
        body = select([literal(row[k]) for row in src.rows], 't')
        defs.append(f'(define-fun {k} () {sort} {body})')
    defs += [
        '(define-fun allowed () Bool ' + select([member('rhs',src.values[k]) for k in keys] +
                                                 ['supplied'],'key') + ')',
        '(define-fun equalValue () Bool ' + select([
            '(= arch rhs)',
            '(ite (= rhs "Android") (= env "android") (ite (= rhs "OHOS") (= env "ohos") (= os rhs)))',
            '(= env rhs)', '(= backend (ite (= rhs "cjcj") "cjnative" rhs))',
            '(= feature rhs)'], 'key') + ')',
        '(define-fun result () Bool (and allowed (ite neq (not equalValue) equalValue)))']
    supported = [['aarch64','x86_64','arm','wasm32'],
                 ['Linux','Windows','macOS','iOS','Android','OHOS','WASI','JS'],
                 ['','gnu','ohos','android','simulator'], ['cjcj','cjnative']]
    valid = select([member('rhs',v) for v in supported]+['supplied'],'key')
    defs.append(f'(define-fun valid () Bool {valid})')
    for i,(target, a, kernel, e) in enumerate(TARGETS):
        aliases = {kernel}
        if e in ('android','ohos'):
            aliases.add('Android' if e=='android' else 'OHOS')
        match = select([member('rhs',v) for v in ([a],aliases,[e],supported[3])] +
                       ['(= rhs feature)'], 'key')
        clauses = ['(= allowed valid)', f'(= result (and valid (xor neq {match})))']
        for flag,value in zip(flags,[i>=11,11<=i<=13,i==12,i==13,i==14]):
            clauses.append(f'(= {flag} {literal(value)})')
        for b in ('debug','test','stack'):
            clauses.append(f'(= (= (ite {b} "1" "0") "1") {b})')
        p.prove(target,'\n'.join(defs),f'(and (= t {i}) (<= 0 key 4))',conj(clauses),
                '(= result equalValue)' if i==0 else None)
    # Even without version or user settings the predicates distinguish all targets.
    # Encode each finite string domain bijectively as integers so Z3 decides
    # field-wise target separation in pure QF_LIA (< 1 ms across all Z3 versions).
    sep_eqs = []
    for k in keys:
        vals = [row[k] for row in src.rows]
        codes = {v: str(idx) for idx, v in enumerate(dict.fromkeys(vals))}
        enc = [codes[v] for v in vals]
        sep_eqs.append(f'(= {select(enc, "a")} {select(enc, "b")})')
    for k in flags:
        enc = ['true' if row[k] else 'false' for row in src.rows]
        sep_eqs.append(f'(= {select(enc, "a")} {select(enc, "b")})')
    p.prove('target separation', decl('a b'), '(and (<= 0 a 14) (<= 0 b 14))',
            f'(=> {conj(sep_eqs)} (= a b))')
    p.prove('De Morgan and complement',decl('a b','Bool'),'true',
            '''(and (= (not (and a b)) (or (not a) (not b)))
                    (= (not (or a b)) (and (not a) (not b))) (= (not (not a)) a))''',
            '(= (not (and a b)) (and (not a) (not b)))')
    p.prove('version order',decl('a b c d e f'),conj(f'(<= 0 {x} 99)' for x in 'abcdef'),
            '''(= (or (< a d) (and (= a d) (or (< b e) (and (= b e) (< c f)))))
                  (< (+ (* a 10000) (* b 100) c) (+ (* d 10000) (* e 100) f)))''')


def check(src):
    p = Proofs()
    mangle(p, src)
    positions(p, src)
    conditions(p, src)
    p.run()


if __name__ == '__main__':
    check(Sources(arguments()))
