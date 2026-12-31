"""Reference predicates and local abstractions of the pinned Cangjie branches."""
import re
import z3 as z


class Suite:
    def __init__(self):
        self.proofs = self.mutations = 0
        self.gaps = set()
        self.ffi_cases = []

    @staticmethod
    def query(name, constraint, expected):
        s = z.Solver()
        s.set(timeout=10000)
        s.add(constraint)
        result = s.check()
        if result != expected:
            detail = s.model() if result == z.sat else s.reason_unknown()
            raise RuntimeError(f'{name}: expected {expected}, got {result} {detail}')
        return s.model() if result == z.sat else None

    def prove(self, name, domain, invariant):
        # A contradiction in the premises is a failed test.
        self.query(name + ' premises', domain, z.sat)
        self.query(name, z.And(domain, z.Not(invariant)), z.unsat)
        self.proofs += 1
        print('  UNSAT counterexample |', name)

    def violation(self, name, domain, invariant, *fields, gap=None):
        m = self.query(name, z.And(domain, z.Not(invariant)), z.sat)
        if gap:
            self.gaps.add(gap)
        else:
            self.mutations += 1
        print('  SAT', gap or 'MUTANT', name, '|',
              ', '.join(f'{v}={m.eval(v, model_completion=True)}' for v in fields))


def between(n, lo, hi):
    return z.And(lo <= n, n <= hi)


def visibility(s, src, rules):
    # Scope distance 0=file, 1=other file, 2=descendant, 3=other package
    # in module, 4=external. Already resolved/imported, ordinary user files.
    level, distance = z.Ints('access distance')
    domain = z.And(between(level, 0, 3), between(distance, 0, 4))
    names = [re.search(r'`(\w+)`', rules['visibility'][n])[1].upper()
             for n in (219, 223, 227, 231)]
    reference = z.Or(*[z.And(level == i, distance <= radius)
                       for i, radius in enumerate((0, 2, 3, 4))])
    # Parse both return expressions in their small && / || / parentheses grammar.
    def parse(symbol):
        expr = src[symbol].split('return ', 1)[1].split('}')[0]
        expr = re.sub(r'(node|decl)\.TestAttr\(Attribute\.(\w+)\)', r'\2', expr)
        expr = re.sub(r'relation (==|!=) (?:Modules)?PackageRelation\.(\w+)',
                      lambda m: ('NOT_' if m[1] == '!=' else '') + m[2], expr)
        atoms = dict(zip(names, [level == i for i in range(4)]))
        atoms.update(SAME_PACKAGE=distance <= 1, NOT_NONE=distance < 4, CHILD=distance == 2)
        def read(x):
            x = x.strip()
            for op, fn in [('||', z.Or), ('&&', z.And)]:
                depth = 0
                for i, c in enumerate(x):
                    depth += (c == '(') - (c == ')')
                    if depth == 0 and x.startswith(op, i):
                        return fn(read(x[:i]), read(x[i+2:]))
            return read(x[1:-1]) if x.startswith('(') and x.endswith(')') else atoms[x]
        return read(expr)

    sema, imports = parse('AccessIsVisible'), parse('IsVisibleFromPackage')
    effective = z.If(level == names.index('PRIVATE'), distance == 0, sema)
    s.prove('11 visibility / global lookup', domain, effective == reference)
    s.prove('11 visibility / cross-package imports', z.And(domain, distance >= 2),
            imports == reference)
    s.violation('skip private file check', domain, sema == reference, level, distance)


def foreign(s):
    # CheckCFuncParam, CheckCFuncSignature, CheckUnsafeInvoke. Native,
    # well-resolved single-parameter functions, fixed-size nonempty VArray.
    scalar, unit, array, varray = range(4)
    arg, ret = z.Ints('arg_type ret_type')
    named, unsafe = z.Bools('named unsafe_context')
    dom = z.And(between(arg, 0, 3), between(ret, 0, 3))
    spec = z.And(z.Or(arg == scalar, arg == varray), z.Or(ret == unit, ret == scalar),
                 z.Not(named), unsafe)
    ctype = lambda ty: ty != array
    bad_arg = z.Or(named, arg == unit, z.Not(ctype(arg)))
    bad_ret = z.Or(z.Not(ctype(ret)), ret == varray)
    signature = z.Not(z.Or(bad_arg, bad_ret))
    s.prove('13 foreign signature + unsafe call', dom, z.And(signature, unsafe) == spec)
    s.violation('omit unsafe gate', z.And(dom, signature), spec, arg, ret, unsafe)
    s.violation('omit VArray result ban',
                z.And(dom, unsafe, z.Not(bad_arg), ctype(ret)), spec, arg, ret)
    s.violation('allow named parameter',
                z.And(dom, unsafe, arg == scalar, ret == unit), spec, named)


    # Project the reference predicate onto actual typed Cangjie declarations.
    # Enumerate all unnamed signatures, leaving invocation and naming to
    # dedicated probes. Ill-typed pairs can have two independent diagnostics.
    types = ('Int32', 'Unit', 'Array<Int32>', 'VArray<Int32, $2>')
    for i, x in enumerate(types):
        for j, y in enumerate(types):
            program = f'foreign func case{i}{j}(x:{x}):{y}'
            point = z.And(dom, arg == i, ret == j, z.Not(named), unsafe)
            solver = z.Solver()
            solver.add(point, spec)
            verdict = solver.check()
            if verdict not in (z.sat, z.unsat):
                raise RuntimeError('unknown FFI projection')
            s.ffi_cases.append((program, verdict == z.sat, i, j))


def macros(s, src):
    n = z.Int('arity')
    public, pkg, typed, result = z.Bools('public macro_package tokens_in tokens_out')
    dom = n >= 0
    ref = z.And(public, pkg, z.Or(n == 1, n == 2), typed, result)
    maximum = int(re.search(r'params.size > (\d+)', src['ParseMacroParameterList'])[1])
    errors = z.Or(z.Not(public), z.Not(pkg), n == 0, n > maximum,
                  z.Not(typed), z.Not(result))
    s.prove('14 macro declaration / ordinary positional form', dom, z.Not(errors) == ref)
    s.violation('omit macro arity ceiling', z.And(n > 0, public, pkg, typed, result), ref, n)


def conditions(s, src, rules):
    # Extract the built-in set and operator matrix, including the custom fallback.
    constants = dict(re.findall(r'let (\w+_STR): String = "(\w+)"', src['BACKEND_STR']))
    builtin = {constants[k] for k in re.findall(r'\b\w+_STR\b', src['TARGET_CONDITION'])}
    spec = set(re.findall(r'`(\w+)`', rules['builtin'][1278].split(', which')[0]))
    extra = builtin - spec
    if not spec <= builtin or len(spec) != 7 or extra != {
        'wasm', 'wasm_stack_switching', 'wasm32_wasi', 'wasm32_wasip2', 'wasm32_wasip3', 'wasm32_js'
    }:
        raise RuntimeError(f'changed condition names: {spec} vs {builtin}')
    print('  EXT-1 additional built-ins:', ', '.join(sorted(extra)))
    matrix = {constants[key]: re.findall(r'TokenKind\.(\w+)', ops)
              for key, ops in re.findall(r'\((\w+_STR), \[([^\]]*)\]\)', src['CONDITION_OP'])}
    if not re.search(r'return IsJudgeBinaryExpr\(op\)\s*\}$', src['ConditionSupportsOp']):
        raise RuntimeError('changed custom comparison fallback')
    ops = ['EQUAL', 'NOTEQ', 'GT', 'LT', 'GE', 'LE']
    op = z.Int('comparison')
    string = z.Bool('string_literal')
    dom = between(op, 0, 5)
    def supports(key):
        if key not in matrix:
            return op < 2  # IsJudgeBinaryExpr: == and !=
        return z.Or(*[op == ops.index(tok) for tok in matrix[key]])
    s.prove('14 debug/test have no comparison operators', dom,
            z.Not(z.Or(supports('debug'), supports('test'))))
    impl = z.And(string, supports('feature'))
    ref = z.And(string, op < 2)
    s.prove('14 custom comparisons / equality only', dom, impl == ref)
    s.violation('custom ordering accepted', z.And(dom, string), ref, op, string)
    return extra


def constants(s):
    # Two-argument call with one level of arithmetic in each argument.
    # A leaf in this fragment is a constant or a runtime reference.
    leaves = z.Bools('a_const b_const c_const d_const')
    callee, local_var, in_const = z.Bools('const_func local_var const_context')
    body_ok = z.Not(z.And(callee, local_var))
    must_fold = z.And(in_const, callee, *leaves)
    spec = z.And(body_ok, z.Or(z.Not(in_const), must_fold))
    # ChkCallExpr checks base then every arg. ChkVarDeclAbstract diagnoses var.
    failed = z.Or(z.And(callee, local_var),
                  z.And(in_const, z.Or(z.Not(callee),
                                      z.Not(z.And(*leaves[:2])),
                                      z.Not(z.And(*leaves[2:])))))
    s.prove('16 const calls / tree closure and ordinary call contexts', True,
            z.Not(failed) == spec)
    s.violation('skip second argument', z.And(callee, in_const, body_ok, *leaves[:2]),
                spec, *leaves)
    s.violation('allow mutable local in const function', z.And(callee, in_const, *leaves),
                spec, local_var)
    # Stack interpreter for (a+b)+(c+d) with a return value. Bound leaves
    # to signed 32-bit values so every intermediate fits signed Int64.
    a, b, c, d = values = z.Ints('a b c d')
    stack = []
    for token in [a, b, '+', c, d, '+', '+']:
        if isinstance(token, str):
            rhs, lhs = stack.pop(), stack.pop()
            stack.append(lhs + rhs)
        else:
            stack.append(token)
    s.prove('16 pure arithmetic / Int64 fold preserves value',
            z.And(*[between(x, -2**31, 2**31-1) for x in values]),
            z.And(stack[0] == z.Sum(values), between(stack[0], -2**63, 2**63-1)))


def annotations(s, src, rules):
    # 10 declaration kinds. The de-duplicated target set is a bit vector.
    tags = re.findall(r'case "(\w+)" =>', src['Check']) + ['Parameter']
    width = len([n for n in rules['annotation'] if 229 <= n <= 265])
    if len(set(tags)) != width or width != 10:
        raise RuntimeError('annotation target vocabulary drift')
    site = z.Int('target_kind')
    mask = z.BitVec('target_mask', width)
    specified, ctor, args = z.Bools('specified has_const_init const_arguments')
    dom = z.And(between(site, 0, width-1), z.Implies(z.Not(specified), mask == 0))
    member = z.Or(*[z.And(site == i, z.Extract(i, i, mask) == 1) for i in range(width)])
    ref = z.And(ctor, args, z.Or(z.Not(specified), member))
    bit = z.BitVecVal(1, width) << z.Int2BV(site, width)
    impl = z.And(ctor, args, z.Or(mask == 0, (mask & bit) != 0))
    s.prove('17 target checking / omitted or nonempty', z.And(dom, specified == (mask != 0)),
            ref == impl)
    s.prove('17 characterize exact empty-list difference', dom,
            z.Xor(impl, ref) == z.And(specified, mask == 0, ctor, args))
    s.violation('explicit empty target', z.And(dom, impl), ref,
                specified, mask, site, gap='GAP-2')
    s.violation('drop constructor check', z.And(dom, args, member), ref, ctor, site)


def check_rules(s, src, rules):
    visibility(s, src, rules)
    foreign(s)
    macros(s, src)
    extra = conditions(s, src, rules)
    constants(s)
    annotations(s, src, rules)
    return extra
