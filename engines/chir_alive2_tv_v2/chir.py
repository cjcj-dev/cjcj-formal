"""Path-sensitive CR01 execution, extending chir_alive2_tv for CHIR translation."""
import operator
import z3 as z
from abi import Variant
from llvm_ir import LIMIT, Trace, End, width, resize, bit, require

SIGNED = dict(LT=operator.lt, LE=operator.le, GT=operator.gt, GE=operator.ge)
UNSIGNED = dict(LT=z.ULT, LE=z.ULE, GT=z.UGT, GE=z.UGE)
SIMPLE = dict(Not=operator.invert, BitNot=operator.invert, BitAnd=operator.and_,
              BitOr=operator.or_, BitXor=operator.xor)
ARITH = dict(Add=operator.add, Sub=operator.sub, Neg=operator.neg, Mul=operator.mul)


def evaluate(ins, args, source):
    op = ins.op.removeprefix('Try')
    x = args[0]
    signed = source.startswith('Int')
    if op in SIMPLE:
        return SIMPLE[op](*args), []
    if op in ('Equal', 'NotEqual'):
        return bit(x == args[1] if op == 'Equal' else x != args[1]), []
    if op in SIGNED:
        return bit((SIGNED if signed else UNSIGNED)[op](*args)), []
    require(ins.mode in (1, 2), ins)
    w = x.size()
    if op == 'NumericCast':
        require(ins.mode == 1, ins)
        return resize(x, width(ins.ty), signed), []
    if op in ARITH:
        f = ARITH[op]
        low = f(*args)
        if ins.mode == 1:
            return low, []
        wide = f(*(resize(v, w*2, signed) for v in args))
        kind = 'unsafe' if ins.annotations.get(9) else 'Overflow'
        return low, [(kind, wide != resize(low, w*2, signed))]
    y = args[1]
    if op in ('Div', 'Mod'):
        faults = [('Arithmetic', y == 0)]
        if op == 'Mod':
            return (z.SRem if signed else z.URem)(x, y), faults
        if signed and ins.mode == 2:
            faults.append(('Overflow', z.And(x == 1 << (w-1), y == -1)))
        return (x/y if signed else z.UDiv(x, y)), faults
    require(op in ('LShift', 'RShift'), ins)
    count = resize(y, w, False)
    value = x << count if op == 'LShift' else (x >> count if signed else z.LShR(x, count))
    return value, [('Arithmetic', z.UGE(y, w))]


def execute(pkg, fn, args, callers=()):
    """A continuation stores an instruction index for resuming after a call."""
    require(fn.name not in callers, 'recursive call')
    trace = Trace()
    work = [(fn.entry, 0, z.BoolVal(True), dict(zip(fn.params, args, strict=True)), {}, ())]
    while work:
        b, index, pc, env, mem, path = work.pop()
        pc = z.simplify(pc)
        if z.is_false(pc):
            continue
        if index == 0:
            if path.count(b) >= LIMIT:
                trace.fail_if(pc, True, 'CHIR visit cutoff')
                continue
            path += (b,)
            trace.seen.add(b)

        def jump(dest, cond):
            work.append((dest, 0, cond, env.copy(), mem.copy(), path))

        def end(kind, cond, value=None):
            trace.ends.append(End(cond, kind, value, [], path))

        for pos, ins in enumerate(fn.blocks[b][index:], index):
            op, a, out = ins.op, ins.args, ins.out
            if op == 'Debug':
                continue
            if op == 'Goto':
                jump(a[0], pc)
                break
            if op == 'Branch':
                for dest, cond in zip(a[1:], trace.guard(b, *a[1:], pc, env[a[0]] == 1), strict=True):
                    jump(dest, cond)
                break
            if op == 'MultiBranch':
                require(len(set(ins.extra)) == len(ins.extra), ins)
                cases = zip(ins.extra, a[2:], strict=True)
                for dest, cond in trace.dispatch(b, pc, env[a[0]], cases, a[1]):
                    jump(dest, cond)
                break
            if op == 'Exit':
                if fn.ret not in mem:
                    trace.fail_if(pc, True, 'uninitialized CHIR return')
                else:
                    end('return', pc, mem[fn.ret])
                break
            if op == 'Allocate':
                mem.pop(out, None)
                val = out
            elif op == 'Load':
                ref = env[a[0]]
                if isinstance(ref, tuple):
                    val, = ref
                elif ref in mem:
                    val = mem[ref]
                else:
                    trace.fail_if(pc, True, 'uninitialized CHIR load')
                    break
            elif op == 'Store':
                ref = env[a[1]]
                require(type(ref) is int, ins)
                mem[ref] = env[a[0]]
                continue
            elif op == 'Constant':
                if ins.ty == 'Unit':
                    continue
                val = z.BitVecVal(ins.extra, width(ins.ty))
            elif op == 'Apply':
                callee = pkg.function(ins.extra)
                sub = execute(pkg, callee, [env[k] for k in a[1:]], callers+(fn.name,))
                for bad, why in sub.errors:
                    trace.fail_if(pc, bad, why)
                for result in sub.ends:
                    cond = z.And(pc, result.pc)
                    if result.kind != 'return':
                        end(result.kind, cond)
                    else:
                        work.append((b, pos+1, cond, {**env, out:result.value}, mem.copy(), path))
                break
            elif op in ('Field', 'GetElementRef'):
                val = env[a[0]]
                for k in ins.extra:
                    if isinstance(val, Variant):
                        if k == 0:
                            val = val.tag
                        else:
                            require(k == 1, ins)
                            tag = val.tag
                            case, val = val.cases[ins.ty]
                            trace.fail_if(pc, tag != case, 'inactive payload')
                    else:
                        require(isinstance(val, tuple), ins)
                        val = val[k]
                if op == 'GetElementRef':
                    val = (val,)
            elif op == 'StaticCast':
                val = env[a[0]]
                require((isinstance(val, Variant) and ins.ty.startswith('Tuple<')) or
                        (ins.ty == 'UInt32' and fn.types[a[0]] in pkg.enums), ins)
            elif op == 'GetException':
                val = env.pop('pending')
            elif op == 'Intrinsic' and ins.extra == 338:
                val = env[a[0]]
            elif op == 'InstanceOf':
                require(ins.extra == 'Ref<@_CNat19ArithmeticExceptionE>', ins)
                val = z.BitVecVal(int(env[a[0]] == 'Arithmetic'), 1)
            elif op == 'RaiseException':
                if len(a) == 2:
                    env['pending'] = env[a[0]]
                    jump(a[1], pc)
                else:
                    end(env[a[0]], pc)
                break
            else:
                guarded = op.startswith('Try')
                operands = a[:-2] if guarded else a
                val, faults = evaluate(ins, [env[k] for k in operands], fn.types[a[0]])
                for reason, bad in faults:
                    if reason == 'unsafe':
                        trace.fail_if(pc, bad, 'invalid NeverOverflow')
                    elif guarded:
                        env['pending'] = reason
                        jump(a[-1], z.And(pc, bad))
                        del env['pending']
                    else:
                        end(reason, z.And(pc, bad))
                    pc = z.And(pc, z.Not(bad))
                if guarded:
                    env[out] = val
                    jump(a[-2], pc)
                    break
            env[out] = val
        else:
            raise ValueError(f'unterminated block {b}')
    return trace
