"""Bounded samplers use mathematical integers within the extracted type domains."""
from engine import *

FILE = 'random/random'

def sampler(line):
    b = Body(FILE, line, 'throw IllegalArgumentException', 'threshold)', ' % upper')
    typ, sign, width = capture(b.text, r'upper: ((U?)Int(\d+))')
    width = int(width)
    hi = (1 << (width - (not sign))) - 1
    lo = 0 if sign else -hi-1
    x = 'r' if sign else 'next'
    need(b.text, f'var {x} = next{typ}()', f'{{ {x} = next{typ}() }}',
         f'let threshold = {typ}.Max - ({typ}.Max % upper + 1) % upper')
    name = 'random_' + typ.lower() + '_'
    u, r, rem = Ints('upper draw remainder')
    guard = capture(b.text, r'if \((.*?)\) { throw')
    b.test(name+'reject_zero', guard, 'upper < 0', bounds(u,lo,hi),
           lambda reject: And(Implies(Not(reject), u > 0), Implies(u>0,Not(reject))), upper=u)
    if not sign:
        b.test(name+'reject_negative', guard, 'upper == 0', bounds(u,lo,-1),
               lambda reject: Implies(Not(reject),u>0), upper=u)
    valid = And(bounds(u,1,hi),bounds(r,lo,hi))
    # Euclidean decomposition M = q*u + rem. Abstract rem ranges over ALL legal
    # residues. The carry is 0 or 1, so no nonlinear quotient search is needed.
    residues = And(valid, bounds(rem,0,u-1), rem<=hi)
    b.test(name+'increment_fits', f'{typ}.Max % upper + 1', f'{typ}.Max % upper + 2',
           valid, lambda inc: bounds(inc,1,u), upper=u, **{typ+'_Max':IntVal(hi)})
    def tail(t):
        jump = int(capture(t, r'Max % upper \+ (\d+)\) % upper'))
        v = rem + jump
        return If(v>=u,v-u,v)
    b.pair(name+'whole_buckets', 'upper + 1)', 'upper + 0)', residues,
           lambda t: And(bounds(hi-tail(t),0,hi),
                         # accepted count minus q*u = rem + 1 - discarded tail
                         rem+1-tail(t) == If(rem==u-1,u,0)))
    # Prove the implementation's second modulo implements the carry reduction.
    b.test(name+'tail_reduction', f'({typ}.Max % upper + 1) % upper',
           f'({typ}.Max % upper + 1) % (upper + 1)', valid,
           lambda v: v == If(hi%u==u-1,0,hi%u+1), upper=u, **{typ+'_Max':IntVal(hi)})
    threshold = hi-tail(b.text)
    loop = capture(b.text,r'while \((.*?)\) {')
    b.test(name+'inclusive_cutoff', loop,loop.replace('>','>='), residues,
           lambda retry: Not(retry)==bounds(r,0,threshold),threshold=threshold,**{x:r})
    if not sign:
        b.test(name+'discard_sign_bit',loop, 'next > threshold',residues,
               lambda retry: Implies(Not(retry),r>=0), next=r,threshold=threshold)
    accepted = And(residues,Not(scalar(loop,threshold=threshold,**{x:r})))
    b.test(name+'half_open_result',x+' % upper',x+' + upper',accepted,
           lambda result: bounds(result,0,u-1),upper=u,**{x:r})
    b.test(name+'first_block_identity',x+' % upper',x+' % (upper + 1) + 1',
           And(valid,r>=0,r<u),lambda v: v==r,upper=u,**{x:r})
    # Every complete block maps bijectively onto the residues. Translate
    # r=k*u+j by shifting to the origin of the block via Euclidean periodicity.
    b.test(name+'residue_period',x+' % upper',x+' % (upper + 1)',
           And(accepted,r+u<=threshold),lambda v: v==(r+u)%u,upper=u,**{x:r})

def verify():
    for line in (305,328,351,374,397,420,443,466):
        sampler(line)
    word = BitVec('word',64)
    for line in (194,207,220,251,264,277,290):
        b = Body(FILE,line)
        typ, sign, w = capture(b.text,r'\): ((U?)Int(\d+)) {')
        w = int(w)
        def low(t):
            k = int(capture(t,r'return U?Int(\d+)\(nextUInt64\(\)'))
            bits = Extract(k-1,0,LShR(word,1) if ">> 1" in t else word)
            widened = (ZeroExt if sign else SignExt)(64-k,bits)
            return And((widened ^ word) & ((1<<w)-1)==0,
                       LShR(widened,w-1) == If(Extract(w-1,w-1,word)==1,
                            BitVecVal(1 if sign else (1<<(65-w))-1,64),BitVecVal(0,64)))
        b.pair('random_'+typ.lower()+'_wrapping_projection', 'nextUInt64()', 'nextUInt64() >> 1',True,low)
    for line,precision,emin in [(520,11,-14),(532,24,-126),(544,53,-1022)]:
        b = Body(FILE,line)
        def grid(t):
            mask, shift = capture(t,r'nextUInt64\(\) & (0x[\dA-F_]+)u64\) / Float64\(1 << (\d+)\)')
            return word & int(mask,0),int(shift)
        def exact(t):
            v, shift = grid(t)
            # A dyadic with at most p significant bits and exponent >= emin
            # is exact in both the Float64 intermediate and the target format.
            return And(ULT(v,1<<shift),ULT(v,1<<precision),-shift>=emin)
        key = 'random_'+b.symbol.split('.')[1].lower()
        b.pair(key+'_exact_unit_interval',f'<< {precision}',f'<< {precision-1}',True,exact)
        mask = capture(b.text,r'& [(]?(0x[\dA-F_]+)u64')
        b.pair(key+'_grid_surjective',mask,hex(int(mask,0)-1).upper().replace('0X','0x'),
               ULT(word,1<<precision),lambda t: grid(t)[0]==word)
    b = Body(FILE,163)
    bits = BitVec('bits',64)
    n = Int('n')
    b.test('bits_nonzero','bits == 0','bits < 0',bounds(n,0,64),lambda g: Not(g)==(n>0),bits=n)
    b.test('bits_shift_bound','bits > 64','bits > 65',bounds(n,1,U64),
           lambda g: Implies(Not(g),bounds(64-n,0,63)),bits=n)
    def mask(t):
        base, top = capture(t,r'& [(]?(0x\w+)u64 >> \((\d+) - bits\)')
        v = word & LShR(BitVecVal(int(base,0),64),int(top)-bits)
        return And(LShR(v,bits)==0, v << (64-bits)==word << (64-bits))
    b.pair('bits_exact_prefix','64 - bits','65 - bits',And(UGE(bits,1),ULE(bits,64)),mask)
    Body(FILE,181).pair('random_bool_parity','1u64','2u64',True,lambda t:
        ((word & int(capture(t,r'& (\d+)u64'))) != 0)==(Extract(0,0,word)==1))
    Body(FILE,505,'Int64(length)').test('random_byte_length','length <= 0','length < 0',
        bounds(n,-MAX32-1,MAX32),lambda g: Implies(Not(g),bounds(n,1,MAX32)),length=n)
    N,M = const(FILE,'N'),const(FILE,'M')
    b = Body(FILE,233,'twist()', 'return mt[idx]')
    twist = Body(FILE,112,'mti = 0','let nMinusM = N - M','let s = N + kk')
    b.test('random_buffer_refresh','mti >= 0x138','mti > 0x138',bounds(n,0,N),
           lambda g: bounds(If(g,0,n),0,N-1),mti=n)
    b.test('random_buffer_advance','idx + 1','idx + 2',bounds(n,0,N-1),
           lambda i: bounds(i,1,N),idx=n)
    for label,expr,mutant,lo,hi in [('first','s + M','s + M + 1',0,N-M-1),
                                  ('second','s - nMinusM','s - nMinusM - 1',N-M,N-2)]:
        twist.test('random_twist_'+label,expr,mutant,bounds(n,lo,hi),
                   lambda idx: bounds(idx,N,2*N-1),s=N+n,M=M,nMinusM=N-M)
    twist.test('random_twist_successor','s + 1','s + 2',bounds(n,0,N-2),
               lambda idx: bounds(idx,N,2*N-1),s=N+n)
    Body(FILE,610,'mti: Int64 = 1','mt.setUnchecked(offset + mti').test(
        'random_seed_initialization','mti < count','mti <= count',bounds(n,1,N),
        lambda g: Implies(g,bounds(N+n,N+1,2*N-1)),mti=n,count=N)
