from core import *
from itertools import product

def partition(values, division, sampled=False):
    # Entries have identity so exchanging equal keys still checks permutation.
    a=list(zip(values,range(len(values))))
    n=len(a)
    def swap(i,j):
        a[i],a[j]=a[j],a[i]
    def order(i,j,k):
        for l,r in [(i,j),(j,k),(i,j)]:
            if a[l][0]>a[r][0]: swap(l,r)
    if sampled:
        if n>=64:
            order(0,n//4,n//2)
            order(n//2,n//2+n//4,n-1)
        order(0,n//2,n-1)
        swap(n//2,n-1)
    pivot=a[-1][0]
    left,right,first,count=0,n-2,0,0
    pc='seek'
    states=set()
    for _ in range(10*n+10):
        states.add(pc)
        if pc=='seek':
            if left>=right: pc='place'
            elif a[left][0]<pivot: left+=1
            elif a[left][0]==pivot:
                first=left; count+=1; left+=1; pc='scan'
            else: pc='seekRight'
        elif pc=='seekRight':
            if left>=right: pc='place'
            elif a[right][0]>pivot: right-=1
            else:
                if a[right][0]==pivot:
                    count+=1; first=left; pc='scan'
                else: pc='seek'
                swap(left,right); left+=1; right-=1
        elif pc=='scan':
            if left>=right: pc='place'
            elif a[left][0]>pivot: pc='scanRight'
            else:
                count+=int(a[left][0]==pivot); left+=1
        elif pc=='scanRight':
            if left>=right: pc='place'
            elif a[right][0]>pivot: right-=1
            else:
                count+=int(a[right][0]==pivot)
                swap(left,right); left+=1; right-=1; pc='scan'
        elif pc=='place':
            left+=int(a[left][0]<=pivot)
            swap(left,n-1)
            upper=left
            if (count==0 or (left-first)//count>=count) if division else left-first>=count*count:
                left-=1
                break
            left,right,pc=first,upper-1,'compactRight'
        elif pc=='compactRight':
            if left>=right: pc='finish'
            elif a[right][0]==pivot: right-=1
            else: pc='compactLeft'
        elif pc=='compactLeft':
            if left>=right: pc='finish'
            elif a[left][0]!=pivot: left+=1
            else:
                swap(left,right); left+=1; right-=1; pc='compactRight'
        else:
            left-=int(a[left][0]==pivot)
            break
    else: raise AssertionError('nonterminating partition')
    require(-1<=left<upper<n and sorted(i for _,i in a)==list(range(n)) and
            all((k<=pivot if i<=left else k==pivot if i<=upper else k>=pivot)
                for i,(k,_) in enumerate(a)),(values,a,left,upper))
    return states

def check_partition(c,division):
    seen=set()
    runs=0
    for n in range(2,11):
        for a in product((-1,0,1),repeat=n-1):
            seen.update(partition(a+(0,),division))
            runs+=1
    for n in (3,4,12,63,64,65,127,128):
        for a in [list(range(n)),list(reversed(range(n))),[0]*n,[i%5 for i in range(n)]]:
            partition(a,division,True)
            runs+=1
    require(len(seen)==8,'missing partition phase')
    print(' ',runs,'FSM runs across',len(seen),'phases')
    l,r,n,x,y,p=Ints('left right span leftValue rightValue pivot')
    pre=And(l>=0,l<r,r<=n-2)
    # One scan iteration, including the nested right-search cases.
    for first in (True,False):
        advance=x<=p
        retreat=And(x>p,y>p)
        exchange=And(x>p,y<=p)
        nl=If(retreat,l,l+1)
        nr=If(advance,r,r-1)
        hit=Or(x==p,And(exchange,y==p))
        c.proof('seek/scan progress and ownership '+str(first),pre,
                And(nl<=n-1,nr>=0,nr-nl<r-l,
                    Implies(nl>l,If(exchange,y,x)<=p),Implies(nr<r,If(exchange,x,y)>p),
                    Implies(hit,If(exchange,y,x)==p),
                    Implies(And(first,Not(hit),nl>l),If(exchange,y,x)<p)),
                ('do not swap on GT/LT',Implies(nl>l,x<=p)) if first else None)
    c.proof('compaction moves equals right',And(pre,x<=p,y<=p),
            Implies(And(y!=p,x==p),And(y<p,x==p,r-1-(l+1)<r-l)),
            ('reverse equality test',Implies(And(y!=p,x!=p),x==p)))
    k,d=Ints('equalCount distance')
    # After a crossing exchange the new left can already be in the GT zone.
    # Placement must leave that element to the right of the equal region.
    cut=If(x>p,l,l+1)
    c.proof('final pivot stays in range and leaves no greater element on the left',
            And(l>=0,l<=n-2),And(between(cut,0,n-1),Implies(l<cut,x<=p),Implies(l==cut,x>p)),
            ('advance on GT',Implies(l<l+1,x<=p)))
    if division:
        q,rem=Ints('quotient remainder')
        c.proof('division threshold agrees with square without overflow',
                And(k>0,rem>=0,rem<k,d==q*k+rem,d>=0), (q>=k)==(d>=k*k),
                ('strict comparison', (q>k)==(d>=k*k)))
        c.proof('zero short-circuit',And(k==0,d>=0),Or(k==0,d/k>=k))
    else:
        c.proof('square fits up through floor sqrt of max Int64',between(k,0,3037000499),k*k<2**63)
        # All equal: left reaches n-2, final placement advances to n-1.
        wrapped=(k*k+2**63)%2**64-2**63
        c.finding('wrapped threshold disables compaction',
                  And(n==3037000502,k==n-2,d==n-1,d>=wrapped,d<k*k),span=n,count=k,square=wrapped)

@model
def list_partition(c):
    check_partition(c,False)

@model
def sort_partition(c):
    check_partition(c,True)

@model
def float_format(c):
    # States: start, flag, width, dot, precision, specifier, slow fallback.
    flag,nonzero,zero,dot,exp,other=range(6)
    trans=[[1,2,1,3,5,6],[6,2,6,3,5,6],[6,2,2,3,5,6],
           [6,4,4,6,6,6],[6,4,4,6,5,6],[6]*6,[6]*6]
    alphabet='-10.gx'
    for n in range(6):
        for word in product(range(6),repeat=n):
            state=0
            for b in word: state=trans[state][b]
            text=''.join(alphabet[b] for b in word)
            require((state in (0,1,2,4,5))==bool(re.fullmatch(r'[-+#0]?(?:[1-9]\d*)?(?:\.\d+)?[eEgG]?',text)),text)
    b,acc,d=Ints('byte accumulator digit')
    limit=2**63-1
    c.proof('Int64 width and precision accumulation',And(between(acc,0,limit),between(d,0,9)),
            (acc>(limit-d)/10)==(10*acc+d>limit),
            ('ignore last digit overflow',(acc>limit/10)==(10*acc+d>limit)))
    phase=Int('phase')
    digit=between(b,48,57)
    kind=choose((one(b,45,43,35),flag),(between(b,49,57),nonzero),(b==48,zero),
                (b==46,dot),(one(b,101,69,103,71),exp),other)
    nxt=lookup(phase,[(i,lookup(kind,list(enumerate(row)))) for i,row in enumerate(trans)])
    c.proof('dot needs a digit and terminal states consume no suffix',And(between(b,0,255),between(phase,0,6)),
            And(Implies(phase==3,(nxt==4)==digit),Implies(phase>=5,nxt==6),
                Implies(And(phase==1,b==48),nxt==6),between(nxt,0,6)))
    w,p=Ints('width precision')
    nan,plus= Bools('nan plus')
    fixed=phase!=5
    prec=If(p==-1,6,p)
    result=choose((one(phase,3,6),0),(w>100000,1),(p>350,2),
                  (And(fixed,prec==6,Not(nan),w<=0,Not(plus)),3),4)
    domain=And(between(phase,0,6),Or(w==-1,w>0),p>=-1)
    c.cover('format routes',And(domain,Implies(phase==0,And(w==-1,p==-1)),Implies(phase==4,p>=0)),
            dict(slow=result==0,width=result==1,precision=result==2,plain=result==3,fast=result==4))
    c.proof('slow, error, plain and fast routes',domain,
            And((result==0)==one(phase,3,6), (result>=3)==And(Not(one(phase,3,6)),w<=100000,p<=350),
                (result==3)==And(one(phase,0,1,2,4),one(p,-1,6),w==-1,Not(Or(plus,nan)))),
            ('bypass explicit sign',Implies(And(result==4,plus),Not(And(fixed,prec==6,Not(nan),w<=0)))))

@model
def win_rename(c):
    src,dst,attr,moved,exists,sd,dd,mem=Bools('src dst attr moved exists srcDir dstDir alloc')
    err=Int('moveError')
    entry=choose((Not(src),0),(Not(dst),1),(Not(attr),2),(moved,3),
                 (Or(Not(one(err,5,183,80)),Not(exists),And(Not(sd),Not(dd))),4),(Not(mem),5),6)
    eligible=And(src,dst,attr,Not(moved),one(err,5,183,80),exists,Or(sd,dd),mem)
    c.proof('backup reachable only after eligible move failure',True,(entry==6)==eligible,
            ('allow both regular files',(entry==6)==And(src,dst,attr,Not(moved),one(err,5,183,80),exists,mem)))
    length,i=Ints('pathLength cursor')
    slash,drive=Bools('slash drive')
    trim=And(i>1,slash,Not(And(i==3,drive)))
    prefix=If(i>0,i,If(And(length>=2,drive),2,0))
    c.proof('trim protects drive roots and reverse search fits backup buffer',
            And(length>=1,between(i,0,length)),And(Implies(trim,And(i-1>=1,Or(Not(drive),i!=3))),
            prefix<=length,prefix+len('.cj_rbak_')+10+1+10+1+2+1<=prefix+64))
    # Abstract Win32 results. Running state 0, moved 1, error 2. Retry at most 64 times.
    state=0
    for attempt in range(64):
        op=Int('backup%d'%attempt) # format failure, occupied, moved, two collisions, fatal
        state=If(state!=0,state,choose((op==0,2),(op==1,0),(op==2,1),(one(op,3,4),0),2))
    retry,restore,reparse,readonly,deleted,clear=Bools('retry restore reparse readonly deleted clear')
    backed=And(entry==6,state==1)
    commit=And(backed,retry)
    cleanup=If(commit,If(dd,If(reparse,1,2),If(readonly,3,4)),0)
    ok=Or(entry==3,And(commit,deleted))
    c.proof('bounded retry, rollback and reparse cleanup isolation',True,
            And(Implies(And(dd,reparse),cleanup!=2),Implies(And(backed,Not(retry)),Not(ok)),
                Implies(And(entry==6,ok),And(state==1,retry,deleted)),
                Implies(And(commit,Not(dd),readonly,Not(clear)),cleanup==3)),
            ('traverse reparse directory',Implies(And(commit,dd),Not(reparse))))
    c.cover('move outcomes',True,{**{'entry'+str(i):entry==i for i in range(7)},
        'exhausted':And(entry==6,state==0),'backup failed':And(entry==6,state==2),
        'rollback':And(backed,Not(retry),restore),
        **{'cleanup'+str(i):cleanup==i for i in range(1,5)}})
    # Error precedence after a failed retry and the independently fallible restore.
    retry_code,restore_code,delete_code=Ints('retryError restoreError deleteError')
    returned=If(retry,If(deleted,0,delete_code),retry_code)
    c.proof('retry error survives restore and delete error survives commit',
            And(backed,retry_code>0,restore_code>0,delete_code>0),
            And((returned==0)==ok,Implies(Not(retry),returned==retry_code)),
            ('lose retry error on rollback',Implies(And(Not(retry),Not(restore)),returned==restore_code)))
    # Restore result ignored: original destination remains at the backup name.
    c.finding('failed rollback',And(backed,Int('backup0')==2,Not(retry),Not(restore),Not(ok),
               err==5,dd,sd),first=err,backup=state,retry=retry,restored=restore,success=ok)

