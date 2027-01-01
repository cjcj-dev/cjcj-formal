"""CHIR initializer, SCCP and integer folding lemmas."""
from core import *

def ca(name): return opt('ConstAnalysis',name)
def ce(name): return opt('ConstEval',name)

def initializers():
    b = ce('EvaluateInitializers').need('code.PushOp(OpCode.EXIT)', 'ISuccess(value)',
        'value.kind == InterpreterValueKind.IBOOL','value.GetBool() && diag.GetErrorCount() == errors',
        '&& !interpreter.RequiresRuntimeFinalizerRegistration()')
    sentinel = b.num(r'code.PushCell\((\d+)\)')
    success,boolean,reached,final = z.Bools('success boolean reached final')
    before,after = z.Ints('before after')
    complete = z.And(success,boolean,reached,sentinel!=0,after==before)
    register(b,'eval_transaction','only a clean sentinel exit can commit scalars without finalizers',
        'ignore runtime registration',after>=before,
        z.Implies(z.And(complete,z.Not(final)),z.And(after<=before,z.Not(final),reached)),
        z.Implies(complete,z.And(after<=before,z.Not(final),reached)))
    b = ce('Scalar').need('if (val.kind != numericKind) { return None }',
                         'LiteralKind.INT, UInt64(val.GetInt())')
    kinds = ['INT8','INT16','INT32','INT64','UINT8','UINT16','UINT32','UINT64']
    tag = z.Int('tag')
    for kind in ('INT32','UINT32','INT64','UINT64'):
        expected = kinds.index(kind)
        index = kinds.index(capture(r'InterpreterValueKind.I(\w+)',b.case('TYPE_'+kind)))
        bits = int(kind[-2:])
        raw = z.BitVec('raw',bits)
        cell = resize(raw,64,kind.startswith('I'))
        post = lambda accept: z.And(accept==(tag==expected),z.Implies(accept,low(cell,bits)==raw))
        register(b,'initializer_'+kind.lower(),'exact bytecode tag and scalar payload round trip',
            'accept opposite signedness of same width',inside(tag,0,7),post(tag==index),post(tag%4==index%4))
    b = ce('StringValue').need('fields.size < 3','fields[1].GetInt() != 0','for (i in 0..size)')
    off=b.num(r'data\[i \+ (\d+)\]')
    guard=CMP[b.get(r'size ([><=]+) data.size')]
    i,n,d=z.Ints('i size data')
    post=lambda reject:z.Implies(z.Not(reject),z.And(i+off>0,i+off<d))
    register(b,'initializer_string_header','payload iteration leaves room for interpreter header',
        'accept size equal to storage',z.And(0<=i,i<n,d>=0),post(guard(n,d)),post(n>d))
    b=ce('EnumValue').need('index < 0 || index >= Int64(def.constructors.len)')
    header=b.num(r'items.size != payload.size \+ (\d+)')
    delta=b.num(r'items\[i \+ (\d+)\]')
    post=lambda k:z.Implies(d==n+k,z.And(i+delta>0,i+delta<d))
    register(b,'initializer_enum_payload','all converted payload words exclude selector and fit',
        'omit selector in arity test',z.And(0<=i,i<n),post(header),post(0))
    b=ce('CollectInitializerUses').need('kind == ExprKind.APPLY || kind == ExprKind.TRY_APPLY',
        'row.result == ARENA_INVALID_ID || body.ReadValue(row.result).userLen == 0')
    ix=b.num(r'call && i == (\d+)')
    call,res=z.Bools('direct has_result')
    safe=z.And(call,z.Or(z.Not(res),n==0))
    post=lambda j:z.Implies(z.And(safe,i==j),z.Not(z.Or(i>0,z.And(res,n>0),z.Not(call))))
    register(b,'initializer_callee_uses','drop eligibility excludes escapes and consumed returns',
             'classify first argument as callee',z.And(i>=0,n>=0),post(ix),post(1))

def widths(kind):
    b=ca('IntegerWidth')
    try: arm=b.case('TYPE_'+kind)
    except ValueError: arm=b.case('_')
    return int(capture(r'(\d+)u64',arm))

def arithmetic(fold,w,signed):
    """Evaluate the actual overflow helper thresholds and wrapping branches."""
    k=('i' if signed else 'u')+str(w)
    x,y=z.BitVecs('x y',w)
    X,Y=[resize(t,w+2,signed) for t in (x,y)]
    lo,hi=(-(1<<(w-1)),(1<<(w-1))-1) if signed else (0,(1<<w)-1)
    prefix='Signed' if signed else 'Unsigned'
    dispatch=helper('OverflowChecker.IsIntOverflow' if signed else 'OverflowChecker.IsUIntOverflow')
    fold.need('if (checked && result.isOverflow) { return unknown }',
              'OverflowChecker.'+dispatch.anchor['symbol'].split('.')[-1]+'(ty, kind,',
              'IntegerBits(SignExtend64(bits, width))','CutOffHighBits(bits, ty,')
    for op,sign in [('Add','+'),('Sub','-')]:
        target=capture(r'Is(\w+)Overflow\(lhs, rhs, width, strategy\)',dispatch.case(op.upper()))
        src=helper('Is'+target+'Overflow')
        fn=src.get(r'(Wrapping\w+UInt64)\(')
        wrap=helper(fn)
        if fn=='WrappingAddUInt64':
            wrap.need('return (lhs + rhs) & mask','if (remaining < rhs)')
            one=wrap.num(r'return rhs - remaining - (\d+)u64')
            space=bv(-1,w)-x
            raw=z.If(z.ULT(space,y),y-space-one,x+y) if w==64 else low(resize(x,64)+resize(y,64),w)
        else:
            wrap.need('if (lhs >= rhs)','let difference = rhs - lhs','Pow2UInt(width) - difference')
            one=wrap.num(r'UInt64.Max - difference \+ (\d+)u64')
            raw=z.If(z.UGE(x,y),x-y,bv(-1,w)-(y-x)+one if w==64 else low((1<<w)-resize(y-x,64),w))
        exact=OP[sign](X,Y)
        if signed:
            a,c,t,d,e,u=src.get(r'let overflow = \(y ([<>]) 0 && x ([<>]) maxValue ([+-]) y\) \|\| \(y ([<>]) 0 && x ([<>]) minValue ([+-]) y\)')
            ov=z.Or(z.And(CMP[a](y,0),CMP[c](x,OP[t](bv(hi,w),y))),
                    z.And(CMP[d](y,0),CMP[e](x,OP[u](bv(lo,w),y))))
        else:
            test=src.get(r'let overflow = x ([<>]) ')
            ov=UCMP[test](x,bv(hi,w)-y if 'maxValue - y' in src else y)
        satcmp=src.get(r'if \(wrapped ([><]) x\)')
        lower=(CMP if signed else UCMP)[satcmp](raw,x)
        sat=z.If(ov,z.If(lower,bv(lo,w),bv(hi,w)),raw)
        spec=z.And(raw==low(exact,w),ov==z.Not(inside(exact,lo,hi)),sat==low(clamp(exact,lo,hi),w))
        register(fold,'fold_'+op.lower()+'_'+k,'wrap bits, checked rejection and saturation agree with widened arithmetic',
            'reverse saturation endpoint',True,spec,
            z.If(ov,z.If(lower,bv(hi,w),bv(lo,w)),raw)==low(clamp(exact,lo,hi),w))
    # Nonzero canonical divisors, including the signed minimum exception. The normal
    # path uses truncating machine division (an explicit external arithmetic contract).
    for op in ['Div','Mod']:
        fn=capture(r'(Is\w+Overflow)\(',dispatch.case(op.upper()))
        src=helper(fn)
        token=src.get(r'false, (?:NormalizeUnsigned\()?x ([/%]) y')
        fnmap={'/':operator.truediv if signed else z.UDiv,'%':z.SRem if signed else z.URem}
        normal=fnmap[token](x,y)
        spec=fnmap['/' if op=='Div' else '%'](x,y)
        zero=fold.num(r'kind == ExprKind.MOD\) && y == (\d+)')
        edge=z.And(x==lo,y==-1) if signed else z.BoolVal(False)
        if signed:
            neg=src.num(r'x == minValue && y == (-?\d+)')
            special=z.And(x==lo,y==neg)
            if op=='Div':
                src.need('OverflowStrategy.WRAPPING) { return IntOverflowResult(true, minValue)',
                         'OverflowStrategy.SATURATING) { return IntOverflowResult(true, maxValue)')
                sat,throw=z.Bools('saturate throwing')
                value=z.If(special,z.If(sat,bv(hi,w),bv(lo,w)),normal)
                spec=z.If(z.And(edge,sat),bv(hi,w),spec)
                reject=z.And(special,throw)
                expected=z.And(edge,throw)
            else:
                val=src.num(r'IntOverflowResult\(false, (\d+)\)')
                value=z.If(special,bv(val,w),normal)
                reject=expected=z.BoolVal(False)
        else:
            value=normal
            reject=expected=z.BoolVal(False)
        def post(bound):
            defined=z.And(y!=bound,z.Not(reject))
            return z.And(defined==z.And(y!=0,z.Not(expected)),z.Implies(defined,value==spec))
        register(fold,'fold_'+op.lower()+'_'+k,'definedness and truncating result across non-NA strategies',
            'move zero guard to one',True,post(zero),post(1),y==0)

def build():
    initializers()
    fold=ca('FoldInteger').need('if (y >= width) { return unknown }','x << y',
        'IntegerBits(SignExtend64(x) >> y)','else { x >> y }','strategy != OverflowStrategy.WRAPPING && strategy != OverflowStrategy.SATURATING')
    for bits in (32,64):
        for signed in (True,False):
            kind=('INT' if signed else 'UINT')+str(bits)
            w=widths(kind)
            k=('i' if signed else 'u')+str(bits)
            arithmetic(fold,w,signed)
            x,y=z.BitVecs('x y',bits)
            n=z.BitVec('n',64)
            left,right=[resize(v,64,signed) for v in (x,y)]
            for code in ('BITAND','BITOR','BITXOR','BITNOT'):
                tok=capture(r'bits = x ([&|^]) ',fold.case(code))
                arg=bv(-1,64) if 'UInt64.Max' in fold.case(code) else right
                spec={'BITAND':x&y,'BITOR':x|y,'BITXOR':x^y,'BITNOT':~x}[code]
                def post(op):
                    cell=resize(low(OP[op](left,arg),w),64,signed)
                    return cell==resize(spec,64,signed)
                register(fold,'fold_'+code.lower()+'_'+k,'canonical 64-bit cell equals extended native-width bit operation',
                    'replace bit operator',True,post(tok),post('|' if tok!='|' else '&'))
            for direction in ('left','right'):
                op=operator.lshift if direction=='left' else (operator.rshift if signed else z.LShR)
                amount=low(n,bits)&(bits-1)
                spec=op(x,amount)
                guard=UCMP[fold.get(r'if \(y ([>=]+) width\)')]
                def post(bound):
                    valid=z.Not(guard(n,bound))
                    return z.And(valid==z.ULE(n,bits-1),z.Implies(valid,low(op(left,n),bits)==spec))
                register(fold,'fold_shift_'+direction+'_'+k,'reject oversized count and preserve masked native shift on valid path',
                    'admit shift by width',True,post(w),post(w+1))
        # Expose the multiply loop invariant as a ring identity in both widths.
        mul=helper('WrappingMulUInt64').need('WrappingAddUInt64(result, multiplicand, width)',
            'WrappingAddUInt64(multiplicand, multiplicand, width)')
        shift=mul.num(r'multiplier >>= (\d+)u64')
        a,r,h=z.BitVecs('a r h',bits)
        odd=z.Bool('odd')
        def post(step):
            rest=h*(1<<step)
            return z.If(odd,r+a,r)+(a+a)*h==r+a*(rest+z.If(odd,bv(1,bits),bv(0,bits)))
        register(fold,f'fold_mul_step_{bits}','shift-add accumulator plus remaining product is invariant modulo word size',
            'consume two bits per double',True,post(shift),post(2),z.And(a==1,h==1))
        b=ca('IntegerBits')
        base=b.num(r'return (0x\w+?)u64 \+')
        v=z.BitVec('v',64)
        if bits==64:
            register(b,'negative_cell_encoding','split signed conversion preserves every two-complement bit',
                'lower bias by one',True,z.If(v>=0,v,(v-(-2**63))+base)==v,
                z.If(v>=0,v,(v-(-2**63))+base-1)==v)
        b=ca('KnownIntegerTrap')
        cmp=UCMP[b.get(r'rhs.value ([>=]+) IntegerWidth')]
        register(b,f'trap_shift_{bits}','signed negative and high counts all select exceptional successor',
            'use signed comparison',True,cmp(v,bits)==z.Or(v<0,v>=bits),(v>=bits)==z.Or(v<0,v>=bits))
    b=ca('ArenaConstFacts.Identity')
    a,t=z.BitVecs('a t',64)
    for code,op in [('ADD',operator.add),('SUB',operator.sub),('MUL',operator.mul),('LSHIFT',operator.lshift),
                    ('RSHIFT',operator.rshift),('DIV',operator.truediv)]:
        n=int(capture(r'rhs.value == (\d+)\) { row.op0 }',b.case(code)))
        register(b,'identity_'+code.lower(),'propagated right identity preserves unknown left operand',
            'return literal operand',t==n,op(a,t)==a,op(a,t)==t)
    b=ca('BranchOperand')
    f,t=map(int,b.get(r'condition.value == 0\) { (\d+)u32 } else { (\d+)u32'))
    cond=z.Bool('cond')
    blocks=z.Array('blocks',z.IntSort(),z.IntSort())
    spec=z.If(cond,blocks[1],blocks[2])
    register(b,'sccp_branch_target','resolved goto preserves selected block even with coincident edges',
             'swap branch indices',True,blocks[z.If(cond,t,f)]==spec,blocks[z.If(cond,f,t)]==spec)
