#!/usr/bin/env python3
"""Relational obligations for the collection algorithms, Z3 4.13.3+.

For each legal input domain D, ask about a candidate result (or decision)
accepted by only one side. Check both relations are inhabited. Also demand
SAT for an actual fault in *each* family. No unknown is considered a proof.
"""
import z3 as z

TIMEOUT = 15000
MAX = 2**63 - 1
And, Or, If, Not = z.And, z.Or, z.If, z.Not
I = z.IntSort()
N = z.IntVal
count = 0


def check(name, domain, impl, spec, mutant):
    global count
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(domain)
    for label, goal, expect in (
        ('inhabited', And(impl,spec), z.sat),
        ('Soundness', And(impl,Not(spec)),z.unsat),
        ('Completeness', And(spec,Not(impl)),z.unsat),
        ('negative control',z.Xor(mutant,spec),z.sat)):
        solver.push()
        solver.add(goal)
        result = solver.check()
        if result != expect:
            detail = solver.model() if result == z.sat else solver.reason_unknown()
            raise RuntimeError(f'{name} {label} expected {expect}, got {result} {detail}')
        solver.pop()
    count += 1
    print(f'  {name}  UNSAT/UNSAT  mutant SAT')


def trees():
    # Model a full node's in-order key slots and child slots as unique ranks.
    i,k,j,n,out = z.Ints('i pivot j n out')
    right = z.Bool('right')
    for children in (0,1):
        length = 5+children
        domain = And(i>=0,i<11+children)
        # Promotion uses a separate (-1) destination for key 5.
        dest = If(i<length,0,If(i>=6,1,-1))
        offset = If(dest==0,i,If(dest==1,i-6,0))
        impl = And(j==dest,out==offset)
        spec = Or(And(j==0,out==i,out<length),
                  And(j==1,out==i-6,out>=0,out<length),
                  And(children==0,j == -1,i==5,out==0))
        check('B-tree split '+('children' if children else 'keys'), domain,impl,spec,
              And(j==dest,out==If(i>=6,i-5,offset)))
    # After a deletion the receiver has four keys. The projected post-state
    # lists the flattened rank in a chosen slot. Merge retains the separator.
    left = If(right,4,n)
    newleft = If(right,5,n-1)
    total = n+5
    domain = And(n>=6,n<=11,i>=0,i<total)
    from_right = If(i<left,i,If(i==left,left,If(i==left+1,left+1,
                  (left+1)+1+(i-newleft-1))))
    from_left = If(i<left-1,i,If(i==left-1,left-1,If(i==left,left,
                 (left+1)+(i-newleft-2))))
    shape = If(i<newleft,0,If(i==newleft,1,2))
    output = If(right,from_right,from_left)
    # Independent oracle assigns the separator to the unique position where
    # the receiver is minimally occupied, protecting both siblings' bounds.
    legal = And(out==i, k>=5,k<=11,total-k-1>=5,total-k-1<=11,
                If(right,k==5,total-k-1==5),
                Or(And(j==0,i<k),And(j==1,i==k),And(j==2,i>k)))
    check('B-tree borrow left/right',domain,
          And(k==newleft,j==shape,out==output),legal,
          And(k==left,j==shape,out==output))
    check('B-tree merge + root shrink',And(n==5,i>=0,i<total),
          And(k==left+1+(total-left-1),out==If(i<=left,i,left+1+(i-left-1))),
          And(k==10,out==i),And(k==total-1,out==i))
    # A descent through sorted gaps yields the insertion rank r. Hit consumes
    # the exact rank on an exclusive forward search or inclusive reverse one.
    r = z.Int('rank')
    inc,hit,forward = z.Bools('inclusive hit forward')
    dom = And(n>=0,r>=0,r<=n,z.Implies(hit,r<n),i>=0,i<n)
    start = If(forward,r+If(And(hit,Not(inc)),1,0),r-If(And(hit,inc),0,1))
    want = Or(And(hit,i==r,inc),If(forward,Or(i>r,And(i==r,Not(hit))),i<r))
    check('TreeMap/TreeSet marked range',dom,If(forward,i>=start,i<=start),want,
          If(forward,i>=r,i<r))
    # Local index j in a leaf with base k. At its edge the ancestor separator
    # is the first rank outside the leaf. End sentinels are -1 and n.
    dom = And(n>0,k>=0,r>=1,r<=11,k+r<=n,j>=0,j<r)
    step = If(forward,If(j+1<r,k+(j+1),k+r),If(j>0,k+(j-1),k-1))
    check('predecessor/successor',dom,out==step,
          And(out>=-1,out<=n,If(forward,out-1==k+j,out+1==k+j)),out==step+1)
    v,w = z.Ints('snapshot live')
    check('iterator + entry view CME',And(v>=0,w>=v,w<=MAX),v==w,w-v==0,w>=v)
    # Independent red-black reference: repair a black parent above a red-red
    # path with equal black-height fringes. Rotate inner kink first if needed.
    a,b,c,h,l,m,u,bh = z.Ints('a b c h lo mid hi bh')
    redL,redM,redR = z.Bools('redL redM redR')
    dom = And(h>=0,z.Distinct(a,b,c),If(a<b,c>a,c<a))
    straight = (a<b)==(b<c)
    center = If(straight,b,c)
    side = If(straight,c,b)
    rotated = And(l==If(a<b,a,side),m==center,u==If(a<b,side,a))
    order = And(l<m,m<u,*(Or(e==a,e==b,e==c) for e in (l,m,u)))
    # Black center and equal path black heights, unchanged relative to input.
    rb = And(order,Not(redM),bh==h+1,
             bh==h+If(redM,0,1)+If(redL,0,1),bh==h+If(redM,0,1)+If(redR,0,1))
    check('reference RB LL/LR/RL/RR rotations + black height',dom,
          And(rotated,redL,Not(redM),redR,bh==h+1),rb,
          And(rotated,redL,redM,redR,bh==h+1))


def arrays():
    c,n,m,i,j,k,out = z.Ints('cap size minimum i j k out')
    growth = If(c>MAX-c/2,MAX,c+c/2)
    check('ArrayList saturated 3/2 growth',And(c>=0,c<m,m<=MAX),
          out==If(growth<m,m,growth),
          And(out>=m,out<=MAX,Or(out==m,2*out<=3*c),Or(out==MAX,2*out+1>=3*c)),
          out==c+c/2)
    hasL,hasR,closed = z.Bools('lower upper closed')
    start = If(hasL,i,0)
    end = If(hasR,j+If(closed,1,0),n)
    step = z.Int('step')
    # Normalized contract; the source's omitted-start counterexample is
    # replayed separately. Compare accepted ranges, including empty slices.
    dom = And(n>=0,n<=MAX,i>=-MAX-1,i<=MAX,j>=-MAX-1,j<=MAX,step!=0)
    guard = And(step==1,start>=0,start<=n,
                Or(Not(hasR),If(closed,j<n,j<=n)),start<=end)
    check('ArrayList normalized slice bounds',dom,guard,
          And(step==1,0<=start,start<=end,end<=n),And(guard,i>=0))
    check('ArrayList slice indices',And(dom,guard),
          And(k>=0,k<end-start,out==start+k),
          And(out>=start,out<end,k==out-start),And(k>=0,k<=end-start,out==start+k))
    local = z.Bool('localClone')
    check('ArrayList clone live extent + capacity',And(n>=0,n<=c,c<=MAX),
          And(out==If(local,c,n),i>=0,i<n),
          And(i>=0,i<n,Or(And(local,out==c),And(Not(local),out==n))),
          And(out==c,i>=0,i<c))
    # Symbolic predicate outcomes; compare stable compaction by write cursor
    # against rank in the survivors. Position identities distinguish duplicates.
    drop = z.Bools('d0 d1 d2 d3 d4 d5')
    storage = z.K(I,N(-1))
    w = N(0)
    spec = []
    for p,d in enumerate(drop):
        keep = And(p<n,Not(d))
        storage = If(keep,z.Store(storage,w,p),storage)
        w = If(keep,w+1,w)
        rank = z.Sum([If(Not(t),1,0) for t in drop[:p]]) if p else 0
        spec.append(And(keep,k==rank,out==p))
    check('ArrayList removeIf stable compaction',And(n>=0,n<=6,k>=0,k<6),
          And(k<w,out==storage[k]),Or(*spec),
          And(k<=w,out==storage[k]))
    # Fixed-width capacities eliminate nonlinear variable modulo arithmetic.
    h,t = z.Ints('head tail')
    for cap in (8,9,12):
        dom = And(h>=0,h<cap,t>=0,t<cap)
        length = If(h>t,cap-h+t,t-h)
        check(f'ArrayDeque size/front/back c={cap}',dom,
              And(out==length, i==If(h==0,cap-1,h-1),j==If(t==cap-1,0,t+1)),
              And(out==(t-h)%cap,i==(h-1)%cap,j==(t+1)%cap),
              And(out==t-h,i==(h-1)%cap,j==(t+1)%cap))
        full = z.Bool('full')
        size = If(full,cap,length)
        dom = And(dom,z.Implies(full,h==t),k>=0,k<size)
        copier = If(h<t,h+k,If(k<cap-h,h+k,k-(cap-h)))
        check(f'ArrayDeque wrap + full transfer c={cap}',dom,
              And(out==copier,i==size),
              And(out==(h+k)%cap,0<=out,out<cap,i==If(full,cap,(t-h)%cap)),
              And(out==copier,i==length))


def linked():
    # Fresh v spliced into gap (l,r), with 0 denoting head/tail sentinel.
    f,b = z.Arrays('next prev',I,I) if hasattr(z,'Arrays') else (z.Array('next',I,I),z.Array('prev',I,I))
    l,v,r,k,a,c = z.Ints('left node right address nextAt prevAt')
    dom = And(v>0,l>=0,r>=0,v!=l,v!=r,Or(l!=r,l==0),f[l]==r,b[r]==l)
    nf = z.Store(z.Store(f,v,r),l,v)
    nb = z.Store(z.Store(b,v,l),r,v)
    check('LinkedList insertAfter/Before links',dom,
          And(a==nf[k],c==nb[k]),
          And(a==If(k==l,v,If(k==v,r,f[k])),c==If(k==r,v,If(k==v,l,b[k]))),
          And(a==nf[k],c==b[k]))
    # Restoring non-v slots must be exact even in a singleton list.
    check('LinkedList unlink inverse',And(dom,k!=v),
          And(a==z.Store(nf,nb[v],nf[v])[k],c==z.Store(nb,nf[v],nb[v])[k]),
          And(a==f[k],c==b[k]),And(a==nf[k],c==b[k]))
    n,i = z.Ints('n split')
    check('LinkedList splitOff membership/size',And(n>0,i>=0,i<n,k>=0,k<n),
          And(a==n-i,c==If(k-i>=0,2,1)),And(n==a+i,c==If(k<i,1,2)),
          And(a==n-i,c==If(k>i,2,1)))


def concurrent():
    # One doubling. Bit-vector masks also cover negative signed hash codes.
    h,old,new,stripe = z.BitVecs('hash old new stripe',64)
    shift = z.BitVec('shift',64)
    cap = z.BitVecVal(1,64) << shift
    dom = And(z.UGE(shift,4),z.ULE(shift,61),old==(h & (cap-1)))
    check('ConcurrentHashMap split transfer',dom,new==(h & (2*cap-1)),
          new==If((h&cap)==0,old,old+cap),new==old)
    check('ConcurrentHashMap stripe selection',dom,stripe==(old & 15),
          stripe==z.Extract(63,0,h & 15),stripe==(old & 7))
    owner,tid,depth = z.Ints('owner tid depth')
    dom = And(owner>=0,tid>0,depth>=0,(depth==0)==(owner==0))
    check('mutex exclusive + reentrant admission',dom,
          Or(owner==0,owner==tid),Not(And(depth>0,owner!=tid)),owner==0)
    done,level,delta = z.Ints('done level delta')
    failed,won = z.Bools('failed won')
    dom = And(level>=16,level<=2**62,done>=0,done<=level)
    check('migration publish and failure sentinel',dom,
          And(If(failed,-2**63+done,done)>=level,won),
          And(Not(failed),done==level,won),And(done>=level,won))
    prev,current,setter,result,frozen,other = z.Bools('prev current setter result frozen other')
    calls,size = z.Ints('calls size')
    committed,sibling = z.Bools('committed sibling')
    final = If(setter,result,prev)
    # hit/miss before callback may differ from occupancy at rebase.
    inc = If(final,If(current,0,1),If(current,-1,0))
    fast = And(Not(frozen),current==prev)
    impl = And(committed==If(And(fast,Not(setter)),current,final),
               sibling==other,delta==inc,calls==1)
    spec = And(calls==1,committed==final,sibling==other,
               size+delta==If(committed,1,0)+If(sibling,1,0))
    dom = size==If(current,1,0)+If(other,1,0)
    check('entryView rebase + count delta',dom,impl,spec,
          And(committed==final,sibling==other,delta==If(final,1,0)-If(prev,1,0),calls==1))
    visited = z.Bool('visited')
    attempts = z.Int('attempts')
    check('entryView frozen retry once',And(attempts>=1,visited==(attempts>1)),
          calls==If(visited,1,0)+If(visited,0,1),calls==1,calls==attempts)


def main():
    global count
    count = 0
    print(f'Z3 {z.get_version_string()}  timeout={TIMEOUT} ms  Soundness/Completeness')
    for family in (trees,arrays,linked,concurrent):
        family()
    print(f'[PASS] SMT {count} inhabited relations, {2*count} proofs, {count} negative controls')


if __name__ == '__main__':
    main()
