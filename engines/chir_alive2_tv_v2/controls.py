"""Single-site target mutations. This module has no solver/SDK dependencies."""
from dataclasses import asdict

# (function, opcode, attribute, old, new). Branch changes use successor order.
CHIR = {
    'loop_limit': ('steps', 'Constant', 'extra', 5, 4),
    'reverse_init': ('reverseSum', 'Constant', 'extra', 6, 5),
    'loop_stride': ('strideMix', 'Constant', 'extra', 2, 3),
    'switch_map': ('phaseScore', 'MultiBranch', 'extra', (0,1,2,3), (1,0,2,3)),
    'inline_choice': ('cellSelect', 'Branch', 'swap', None, None),
    'inline_min': ('duoMin', 'LT', 'op', 'LT', 'GT'),
    'catch_fallback': ('tryQuot', 'Constant', 'extra', 5, 6),
    'skip_handler': ('tryUnsigned', 'Branch', 'swap', None, None),
    'finally_fold': ('tryReturn', 'Constant', 'extra', 5, 4),
    'lost_check': ('checkedMix', 'Add', 'mode', 2, 1),
    'div_overflow': ('checkedQuot', 'Div', 'mode', 2, 1),
    'mask_fold': ('leftMask', 'Constant', 'extra', 7, 15),
    'tuple_choice': ('tupleSwap', 'Branch', 'swap', None, None),
    'option_arithmetic': ('optTest', 'Add', 'op', 'Add', 'Sub'),
}

# Each replacement is local to a single function body in the whole module.
LLVM = {
    'iv_inclusive': ('strideMix', 'icmp sle i32', 'icmp slt i32'),
    'accumulate': ('steps', 'mul i32 %2, 3', 'mul i32 %2, 2'),
    'niche_null': ('nicheFlip', '%0 = icmp eq ptr addrspace(1)', '%0 = icmp ne ptr addrspace(1)'),
    'option_offset': ('optMask', 'ptr %x, i32 0, i32 1', 'ptr %x, i32 0, i32 0'),
    'union_offset': ('sigValue', '%enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 4',
                     '%enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 3'),
    'generic_field': ('duoMask', 'ptr %x, i32 0, i32 1', 'ptr %x, i32 0, i32 0'),
    'object_header': ('cellRead', 'ptr addrspace(1) %x, i32 1', 'ptr addrspace(1) %x, i32 0'),
    'catch_value': ('tryLeft', 'store i32 -8,', 'store i32 -9,'),
    'finally_update': ('tryTwice', 'add i8 %8, 3', 'add i8 %8, 0'),
    'handler_branch': ('tryQuot', 'label %bb10, label %bb9', 'label %bb9, label %bb10'),
    'sign_shift': ('floorBits', 'ashr i16 %x, %trunc', 'lshr i16 %x, %trunc'),
    'shift_guard': ('rightMask', 'icmp uge i16 %n, 64', 'icmp ugt i16 %n, 64'),
    'div_signedness': ('divBias', 'sdiv i16', 'udiv i16'),
    'min_divisor': ('divTest', 'store i8 -128,', 'store i8 127,'),
    'remainder_sign': ('remBias', 'srem i32', 'urem i32'),
    'struct_offset': ('bundleSum', 'ptr %field, i32 0, i32 1', 'ptr %field, i32 0, i32 0'),
    'tuple_offset': ('tupleMix', 'ptr %field1, i32 0, i32 1', 'ptr %field1, i32 0, i32 0'),
}


def change(fn, rule):
    _, op, attr, old, new = rule
    used = {v for i in fn.instructions() if i.op != "Debug" for v in i.args}
    matches = [i for i in fn.instructions() if i.op == op
               and (op != "Constant" or i.out in used)
               and (attr == 'swap' or getattr(i, attr) == old)]
    if len(matches) != 1:
        raise ValueError((rule, matches))
    i, = matches
    before = asdict(i)
    if attr == 'swap':
        test, yes, no = i.args
        i.args = (test, no, yes)
    else:
        setattr(i, attr, new)
    return dict(before=before, after=asdict(i))


LOOPS = frozenset('steps reverseSum strideMix triangular downTo byteFold coupled '
                  'stopBit innerCount divLoop unsignedSteps'.split())
SSA = {
    'phi_start': ('steps', 'phi i32 [ 0, %bb0 ]', 'phi i32 [ 1, %bb0 ]'),
    'phi_backedge': ('coupled', '[ %b.0, %bb4 ]', '[ %a.0, %bb4 ]'),
}
