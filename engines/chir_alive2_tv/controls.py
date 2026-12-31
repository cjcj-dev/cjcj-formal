"""Mutate a fresh decoded post body for each control, leaving the real dumps intact."""
from wire import Ins

CASES = {
    'elide_bounds': ('rawRead', 'Replace the inlined bounds branch with a jump to the unchecked load'),
    'unsigned_order': ('order', 'Use unsigned comparison for signed minimum'),
    'hoist_division': ('safeDiv', 'Move division above the zero guard'),
    'drop_exception': ('liveTrap', 'Delete unused throwing addition'),
    'fold_branch': ('clamp', 'Always select the low clamp arm'),
    'false_range': ('incMax', 'Attach a false NeverOverflow annotation'),
    'wrapping_to_throwing': ('roll', 'Treat wrapping increment as checked'),
    'shift_mask': ('shiftLeft', 'Mask overshifts instead of raising'),
    'wrong_remainder': ('rest', 'Replace signed remainder with signed division'),
    'constant_fold': ('constFold', 'Fold 3 + 4 to 6'),
    'enum_switch': ('colorId', 'Swap two switch destinations'),
    'option_fallback': ('choose', 'Change the None result from 0 to 1'),
    'short_circuit': ('shortAnd', 'Take the short-circuit path on every input'),
    'reverse_index': ('reverseBce', 'Use the pre-decrement loop index for the read'),
    'xor_to_or': ('xorTwice', 'Replace the first exclusive-or with inclusive-or'),
    'min_div_neg': ('divNeg', 'Wrap signed MIN / -1 instead of throwing')
}


def mutate(pkg, symbol, case):
    f = pkg.function(symbol)

    def first(op):
        return next(i for i in f.instructions() if i.op == op)

    def block(i):
        return next(b for b in f.blocks.values() if i in b)

    def insert(i, op, ty, args, mode=0, extra=None):
        # Synthetic IDs are negative and confined to this copy of the function.
        k = min(0, *f.types)-1
        new = Ins(k, op, k, ty, args, mode, extra, {}, i.loc)
        b = block(i)
        b.insert(b.index(i), new)
        f.types[k] = ty
        return k

    if case in ('elide_bounds', 'fold_branch', 'short_circuit'):
        i = first('Branch')
        i.op = 'Goto'
        i.args = (i.args[1 if case == 'fold_branch' else 2],)
    elif case == 'unsigned_order':
        i = first('LT')
        i.args = tuple(insert(i, 'NumericCast', 'UInt32', (v,), 1) for v in i.args)
    elif case == 'hoist_division':
        div, br = first('Div'), first('Branch')
        block(div).remove(div)
        block(br).insert(block(br).index(br), div)
    elif case == 'drop_exception':
        i = first('Add')
        b = block(i)
        b[:] = [j for j in b if j != i and not (j.op == 'Debug' and i.out in j.args)]
    elif case == 'false_range':
        first('Add').annotations[9] = 1
    elif case == 'wrapping_to_throwing':
        first('Add').mode = 2
    elif case == 'shift_mask':
        i = first('LShift')
        mask = insert(i, 'Constant', 'Int8', (), extra=7)
        i.args = (i.args[0], insert(i, 'BitAnd', 'Int8', (i.args[1], mask), 1))
    elif case == 'wrong_remainder':
        first('Mod').op = 'Div'
    elif case == 'constant_fold':
        next(i for i in f.instructions() if i.op == 'Constant' and i.extra == 7).extra = 6
    elif case == 'enum_switch':
        i = first('MultiBranch')
        v, default, a, b, c = i.args
        i.args = (v, default, b, a, c)
    elif case == 'option_fallback':
        next(i for i in f.instructions() if i.op == 'Constant' and i.ty == 'Int64').extra = 1
    elif case == 'reverse_index':
        i, dec = first('Add'), first('Sub')
        if dec.out not in i.args:
            raise ValueError('unexpected loop shape')
        i.args = tuple(dec.args[0] if v == dec.out else v for v in i.args)
    elif case == 'xor_to_or':
        first('BitXor').op = 'BitOr'
    elif case == 'min_div_neg':
        first('Div').mode = 1
    else:
        raise KeyError(case)
    return f
