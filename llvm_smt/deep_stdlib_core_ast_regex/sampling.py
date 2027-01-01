"""Uniformity here is conditional on independent uniform fixed-width draws."""
from engine import *
R='random/random'
bound,rem,blocks,draw,residue,row=Ints('bound rem blocks draw residue row')
# Euclidean decomposition of Max. Only the residual modulo needs reducing:
# 1 <= rem+1 <= bound, so the second remainder is zero or rem+1.
for line in (305,328,351,374,397,420,443,466):
    b=Body(R,line)
    ty,w=b.get(r'upper: ((?:U)?Int(\d+))')
    signed=ty[0]=='I'
    maximum=2**(int(w)-int(signed))-1
    invalid=b.e(b.get(r'if \((.*?)\)'),upper=bound)
    domain=And(bound>=(-maximum-1 if signed else 0),bound<=maximum,Not(invalid))
    formula=b.get(r'let threshold = (.*?) var ')
    env={ty+'.Max':IntVal(maximum),'upper':bound}
    threshold=lift(formula,env)
    check=IntVal(maximum)%bound
    # Introduce names for quotient and remainder, preserving their exact
    # defining relation. This avoids large symbolic 64-bit division circuits.
    pre=And(domain,blocks>=0,maximum==blocks*bound+rem,span(rem,bound))
    th=substitute(threshold,(check,rem))
    th=substitute(th,((rem+1)%bound,If(rem+1==bound,0,rem+1)))
    reject=b.e(b.get(r'while \((.*?)\)'),('>','>='),threshold=th,r=draw,next=draw)
    count=If(rem+1==bound,blocks+1,blocks)
    b.prove(ty.lower()+'_uniform','accepted draws form complete equal-sized residue blocks',
            'reject the inclusive threshold',And(pre,draw>=(-maximum-1 if signed else 0),draw<=maximum),
            And(count>=1,rem+1<=maximum,Not(reject)==And(draw>=0,draw<count*bound)))
    # r % upper is exact on nonnegative inputs, including signed variants.
    output=b.e(b.get(r'return (.*?) \}'),('%','+'),r=draw,next=draw,upper=bound)
    guard=b.e(b.get(r'while \((.*?)\)'),threshold=threshold,r=draw,next=draw)
    b.prove(ty.lower()+'_range','every accepted draw maps into the half-open result interval',
            'replace remainder by addition',And(domain,draw>=(-maximum-1 if signed else 0),draw<=maximum,Not(guard)),span(output,bound))

# Complete the counting argument for arbitrary bounds independently of width:
# each block contains exactly one preimage of each residue.
b=Body(R,374)
candidate=row*bound+residue
b.prove('residue_bijection','block index and residue recover exactly one accepted draw',
        'change modulus to bound plus one',And(bound>0,row>=0,span(residue,bound)),
        And(b.e('r % upper',('upper','(upper + 1)'),r=candidate,upper=bound)==residue,
            candidate/bound==row))
cfg=constants(R,r'const ([NM]): Int64 = (0x[0-9A-F]+)')
N,L=cfg['N'],cfg['M']
i=Int('kk')
b=Body(R,112)
s=b.e('N + kk',N=N,kk=i)
forward=b.e('s + M',('M','M + 1'),s=s,M=L)
b.prove('twist_front','forward recurrence reads within second half of double buffer','increment lookahead',
        span(i,N-L),And(span(s+1,2*N),forward>=N,forward<2*N))
back=b.e('s - nMinusM',('-','+'),s=s,nMinusM=N-L)
b.prove('twist_back','wrapped recurrence reads a previously refreshed state slot','advance instead of wrapping',
        And(i>=N-L,i<N-1),And(back>=N,back<s,s+1<2*N))
b=Body(R,233).need('twist()','let idx = mti','return mt[idx]')
idx=If(b.e('mti >= 0x138',('>=','>'),mti=i),0,i)
b.prove('twist_cursor','twist precedes exhaustion and all draws use tempered half','delay twist',
        And(i>=0,i<=N),And(span(idx,N),b.e('idx + 1',idx=idx)<=N))
b=Body(R,163)
w,x=BitVecs('bits source',64)
result=b.e(b.get(r'return (.*?) }'),('64 - bits','63 - bits'),bits=w,**{'nextUInt64()':x})
b.prove('bits_mask','mask retains exactly the requested low bits even at full width','subtract from 63',
        Not(Or(b.e('bits > 64',bits=w),b.e('bits == 0',bits=w))),result==(x&((BitVecVal(1,64)<<w)-1)))
