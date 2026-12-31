"""Typed intrinsic boundaries and source-defined overshift policies."""
from core import *

CONFIG='overflow/checked_op'

def limits(w,signed):
    return (-(1<<(w-1)), (1<<(w-1))-1) if signed else (0,(1<<w)-1)

def arithmetic(body,typ,widths,policy,op):
    m=match(body.code,r'^(checked|throwing|saturating|wrapping)(Add|Sub|Mul)<(U?Int\w+)>\(this, y\)$')
    mode,call,target=m.groups()
    require(source(body.file),f'@Intrinsic\nfunc {mode}{call}<T>(x: T, y: T)')
    if target!=typ or mode!=policy:
        raise ValueError(body.code)
    # The compiler implementation is opaque. Interpret the selected intrinsic
    # in mathematical integers, including signed two's-complement narrowing.
    x,y=Ints('x y')
    def bad(mut):
        selected={'Add':'Sub','Sub':'Add','Mul':'Add'}[call] if mut else call
        raw={'Add':x+y,'Sub':x-y,'Mul':x*y}[selected]
        failures=[]
        for w in widths:
            lo,hi=limits(w,typ.startswith('Int'))
            fits=between(raw,lo,hi)
            # Independent inverse and headroom specifications. For products,
            # use sign and magnitude, avoiding division by a variable operand.
            if op=='Add':
                required=between(y,lo-x,hi-x)
                residual=lambda r:r-y-x
            elif op=='Sub':
                required=between(y,x-hi,x-lo)
                residual=lambda r:r+y-x
            else:
                negative=Xor(x<0,y<0)
                required=If(negative,-(x*y)<=-lo,x*y<=hi)
                residual=lambda r:r-(x+1)*y+y
            if mode=='wrapping':
                value=lo+(raw-lo)%(1<<w)
                error=Or(Not(between(value,lo,hi)),residual(value)%(1<<w)!=0)
            elif mode=='saturating':
                value=If(raw<lo,lo,If(raw>hi,hi,raw))
                # Closest representable result: either exact or an endpoint
                # with the mathematical answer strictly beyond that endpoint.
                diff=residual(value)
                error=Or(Not(between(value,lo,hi)), And(diff>0,value!=lo),And(diff<0,value!=hi))
            else:
                error=Or(fits!=required,And(fits,residual(raw)!=0))
            failures.append(And(between(x,lo,hi),between(y,lo,hi),error))
        return Or(*failures)
    summary={'checked':'Some iff representable and inverse exact','throwing':'exception iff unrepresentable and normal result exact',
             'saturating':'nearest representable result','wrapping':'unique in-range modular result'}[policy]
    body.pair(f'overflow_{typ}_{policy}{op}',summary,'replace delegated '+call+' with '+{'Add':'Sub','Sub':'Add','Mul':'Add'}[call],bad)

def shift(body,typ,widths,policy,op):
    code=body.code
    sign=typ.startswith('Int')
    native='Native' in typ
    if native:
        c=constants(CONFIG)
        for helper in ('nativeBitWidth','nativeShiftConfig','nativeMaxShift'):
            Body(CONFIG,helper).need('if (isNative64) {','NATIVE_64_', 'else {','NATIVE_32_')
        if policy=='throwing':
            n64,n32=nums(code,r'isNative64 && y >= (\d+)\) \|\| \(!isNative64 && y >= (\d+)')
        elif policy=='checked': body.need('bitWidth = nativeBitWidth()', 'y >= bitWidth')
        elif policy=='saturating': body.need('maxShift = nativeMaxShift()', 'y > maxShift')
        else: body.need('nativeShiftConfig()', 'y & shiftMask')
    else:
        limit,=nums(code,r'y >= (\d+)')
        if policy=='wrapping': mask,=nums(code,r'y & (0b[01]+)')
        if policy=='saturating': cap,=nums(code,r'this (?:<<|>>) (\d+)')
    if policy=='checked': body.need('None } else { Some(x ')
    if policy=='throwing': body.need('throw OvershiftException(')
    ops=re.findall(r'(?:this|x) (<<|>>) ',code)
    if not ops or len(set(ops))!=1: raise ValueError(code)
    y=BitVec('count',64)
    def bad(mut):
        errors=[]
        for w in widths:
            x=BitVec('bits'+str(w),w)
            prefix=f'NATIVE_{w}_'
            if native:
                threshold=c[prefix+'BIT_WIDTH']
                if policy=='throwing': threshold=n64 if w==64 else n32
                if policy=='saturating': threshold=c[prefix+'MAX_SHIFT']+1
            else: threshold=limit
            rejected=UGE(y,threshold+int(mut and policy in ('throwing','checked')))
            if policy=='wrapping':
                m=c[prefix+'SHIFT_MASK'] if native else mask
                masked=y & (m>>int(mut))
                count=If(rejected,masked,y) if 'if (' in code else masked
                spec=URem(y,w)
            elif policy=='saturating':
                h=c[prefix+'MAX_SHIFT'] if native else cap
                count=If(rejected,h-int(mut),y)
                spec=If(UGT(y,w-1),BitVecVal(w-1,64),y)
            else:
                count=spec=y
                errors.append(rejected != Not(ULE(y,w-1)))
            def apply(k,left):
                return x<<k if left else (x>>k if sign else LShR(x,k))
            actual=apply(Extract(w-1,0,count),ops[0]=='<<')
            reference=apply(Extract(w-1,0,count),op=='Shl')
            observable=Not(rejected) if policy in ('checked','throwing') else True
            errors.append(And(observable,Or(UGE(count,w),count!=spec,actual!=reference)))
        return Or(*errors)
    body.pair(f'overflow_{typ}_{policy}{op}',policy+' count domain and shifted bits',
              {'saturating':'lower shift cap','wrapping':'drop high mask bit'}.get(policy,'accept shift by width'),bad)

def overflow():
    for policy in ('checked','saturating','wrapping','throwing'):
        for prefix in ('Int','UInt'):
            for width in (8,16,32,64,'Native'):
                typ=prefix+str(width)
                widths=(32,64) if width=='Native' else (width,)
                file='overflow/'+policy+'_op'
                for op in ('Shl','Shr','Add','Sub','Mul'):
                    if op.startswith('Sh'):
                        body=Body(file,policy+op,'x: '+typ+',') if policy=='checked' else Body(file,typ+'.'+policy+op)
                        shift(body,typ,widths,policy,op)
                    else:
                        body=Body(file+('_cjnative' if policy=='checked' else ''),typ+'.'+policy+op)
                        arithmetic(body,typ,widths,policy,op)
