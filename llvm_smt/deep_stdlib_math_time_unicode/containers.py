"""Local invariants for ordered search, circular storage and hash probing."""
from core import *
from itertools import permutations

A='collection/array_list'
Q='collection/array_deque'
H='collection/hash_map'
T='collection/tree_map'
S='sort/sort_util'

def search():
    l,r,x,y,z=Ints('left right query pivot neighbor')
    dom=(l>=0,l<r,r<=MAX)
    for file,line,name in [(S,323,'upper'),(S,339,'lower'),(S,716,'cmp_upper'),(S,731,'cmp_lower'),
                           (A,3563,'list_upper'),(A,3578,'list_lower'),(T,1565,'tree')]:
        b=Body(file,line)
        u,v,p={A:('leftBound','rightBound','middleIndex'),S:('l','r','m'),T:('begin','end','mid')}[file]
        shift,step=nums(b.need(f'while ({u} < {v})',f'{v} = {p}'),
            rf'{p} = {u} \+ \(\({v} - {u}\) >> (\d+)\).*?{u} = {p} \+ (\d+)')
        def mid_bad(mut):
            # Mutation reintroduces signed overflow in the numerator.
            mid=((l+r+2**63)%2**64-2**63)/(1<<shift) if mut else l+(r-l)/(1<<shift)
            return Or(mid<l,mid>=r,mid+step>r,r-mid-step>=r-l,mid-l>=r-l,mid!=(l+r)/2)
        b.pair('search_'+name+'_mid','Int64-safe midpoint and strictly shrinking half-open branches','use wrapping sum midpoint',mid_bad,*dom)
        if file==T:
            b.need('if (key == midKey)','if (key > midKey) { begin = mid + 1 } else { end = mid }')
            # Keys are represented by their ranks in a total order. A discarded
            # key z is at or beyond the pivot on the excluded side.
            def discard_bad(mut):
                advance=x<y if mut else x>y
                return And(x!=y,If(advance,And(z<=y,z>=x),And(z>=y,z<=x)))
            b.pair('tree_search_transitivity','with ordered keys, transitivity excludes every discarded neighbor','reverse key comparison',discard_bad)
        else:
            upper=name.endswith('upper')
            if line in (323,339):
                op=match(b.code,r'if \(point (<=?) unsafe').group(1)
                goes_left=x<y if op=='<' else x<=y
            else:
                tag,side=match(b.code,r'case (LT|GT) => (\w+) =').groups()
                test=x<y if tag=='LT' else x>y
                goes_left=test if side==v else Not(test)
            b.pair('search_'+name+'_partition','sorted neighbors stay on their side of the insertion boundary','reverse tie policy',
                   lambda m:If(Xor(goes_left,And(m,x==y)),And(z>=y,z<=x if upper else z<x),
                               And(z<=y,z>x if upper else z>=x)))
    for f,k in [('sort/unstable_sort',131),('sort/unstable_sort',285),(A,3107)]:
        b=Body(f,k)
        half,cut,quarter=nums(b.code,r'\(\w+ >> (\d+)\) \+ \w+ if \(\w+ >= (\d+)\) \{ let \w+: Int64 = \w+ >> (\d+)')
        b.need(' - start + 1' if f==A else ' - begin + 1','compareSwap3(')
        size=r-l+1
        mid=l+size/(1<<half)
        def pivot_bad(mut):
            off=size/(1<<(quarter-int(mut)))
            return Or(mid<l,mid>r,And(size>=cut,Or(l+off>=mid,mid+off>r)))
        b.pair('sort_pivot_'+str(k),'middle and quarter samples remain in inclusive subarray','double sample stride',pivot_bad,*dom,r<MAX)

def sort_samples():
    # Compare values by rank in a total order. Read the three output
    # permutations from the actual stores, including the comparator overloads.
    x,y,z=Ints('sample1 sample2 sample3')
    for file,line,name in [(S,103,'natural'),(S,484,'comparator'),(A,3293,'list')]:
        b=Body(file,line)
        a,u,v=re.findall(r'var (\w+): T = this\[i[123]\]',b.code)
        tmp=match(b.code,rf'var (\w+) = {a} {a} = {u} {u} = \1').group(1)
        def test(left,right,tag):
            if name=='natural':
                return f"{left} {'>' if tag=='GT' else '<'} {right}"
            cmp='compare' if file==A else 'comparator'
            return f'{cmp}({left}, {right}) == {tag}'
        b.need(f'if ({test(a,u,"GT")}) {{ var {tmp} = {a}',
               f'if ({test(v,a,"LT")})',f'else if ({test(v,u,"LT")})')
        front,middle,back=re.findall(r'this\[i1\] = (\w+) this\[i2\] = (\w+) this\[i3\] = (\w+)',b.code)
        def sort_bad(mut):
            swap=x<y if mut else x>y
            vals={a:If(swap,y,x),u:If(swap,x,y),v:z}
            out=[If(z<vals[a],vals[f],If(z<vals[u],vals[m],vals[t]))
                 for f,m,t in zip(front,middle,back)]
            preserved=Or(*[And(*[p==q for p,q in zip(out,perm)]) for perm in permutations((x,y,z))])
            return Or(out[0]>out[1],out[1]>out[2],Not(preserved))
        b.pair('sort_three_'+name,'three distinct slots get an ordered permutation including ties',
               'reverse first comparison',sort_bad)

def lists():
    n,i,s=Ints('size index start')
    for line,insert in [(21,False),(29,True)]:
        b=Body(A,line)
        guard=match(b.code,r'if \((.*?)\) \{').group(1)
        b.pair('arraylist_'+b.row['name'],'signed guard recognizes exact index interval','remove lower bound',
               lambda m:expr(guard.split(' ||')[0] if m else guard,index=i,size=n)==between(i,0,n-1+int(insert)),n>=0)
    j,size=BitVecs('index size',64)
    for line in (485,1961,1993):
        b=Body(A,line)
        op=match(b.code,r'UInt64\(index\) (>=?) UInt64\(mySize\)').group(1)
        b.pair('arraylist_unsigned_'+b.row['name'],'unsigned comparison rejects negative indices and enforces endpoint',
               'use signed comparison alone',
               lambda m:((j>=size if m else UGE(j,size)) if op=='>=' else (j>size if m else UGT(j,size)))==
                         And(j>=0,j<=size if line==1993 else j<size),size>=0)
    old,need=Ints('old minimum')
    b=Body(A,'ArrayList.reserve')
    b.need('if (myData.size - mySize >= additional) { return }',
           'if (additional > Int64.Max - mySize) { throw OverflowException','grow(mySize + additional)')
    b.pair('arraylist_reserve','reject exactly the requests exceeding Int64 capacity',
           'allow one past capacity',
           lambda m:And(old-n<need,need>MAX-n+int(m))!=(n+need>MAX),
           between(n,0,old),between(old,0,MAX),between(need,0,MAX))
    for line in (2021,2037):
        b=Body(A,line)
        check,grow=nums(b.need('if (newCapacity < minCapacity) { newCapacity = minCapacity }',
                              'myData.copyTo(newArr, 0, startIndex, mySize)'),
                        r'oldCapacity > Int64.Max - \(oldCapacity >> (\d+)\).*?oldCapacity \+ \(oldCapacity >> (\d+)\)')
        def growth(mut):
            raw=old+old/(1<<grow)
            tentative=If(old>MAX-old/(1<<(check+int(mut))),MAX,raw)
            cap=If(tentative<need,need,tentative)
            return Or(cap<need,cap>MAX,s+n>cap,cap<old)
        b.pair('arraylist_grow_'+str(line),'saturating geometric growth covers shifted copy','weaken overflow guard',
               growth,between(n,0,old),between(old,0,MAX),s>=0,between(need,s+n,MAX))

def deque():
    h,t,c,n,i=Ints('head tail capacity additional index')
    dom=(c>=8,c<=MAX,h>=0,h<c,t>=0,t<c)
    b=Body(Q,'ArrayDeque.size')
    b.need('if (_head > _tail) { return _data.size - _head + _tail } return _tail - _head')
    def count(h,t): return If(h>t,c-h+t,t-h)
    size=count(h,t)
    def distance_bad(mut):
        distance=If(h>=t if mut else h>t,c-h+t,t-h)
        return Or(Not(between(distance,0,c-1)),(distance==0)!=(h==t))
    b.pair('deque_distance','circular size in range and zero iff empty','wrap equal indices',distance_bad,*dom)
    b=Body(Q,'ArrayDequeIterator.next')
    b.need('if (myData._version != lockVersion) { throw ConcurrentModificationException() }',
           'if (myIndex == myData._tail) { return None }','myData._data.getUnchecked(myIndex)',
           'myIndex = if (myIndex == myData._data.size - 1) { 0 } else { myIndex + 1 }')
    def iterator_bad(mut):
        nxt=If(i==c-1,int(mut),i+1)
        return Or(nxt<0,nxt>=c,count(nxt,t)!=count(i,t)-1)
    b.pair('deque_next','with unchanged version each successful read consumes one remaining slot',
           'wrap cursor to one',iterator_bad,*dom,between(i,0,c-1),i!=t)
    for name in ['addFirst','addLast','removeFirst','removeLast']:
        b=Body(Q,'ArrayDeque.'+name)
        first=name.endswith('First')
        add=name.startswith('add')
        var='_head' if first else ('tail' if add else '_tail')
        cap='capacity' if name=='addLast' else '_data.size'
        pos=h if first else t
        dec=first==add
        if dec:
            b.need(f'if ({var} == 0) {{ {cap} - 1 }} else {{ {var} - 1 }}')
        else:
            b.need(f'if ({var} == {cap} - 1) {{ 0 }} else {{ {var} + 1 }}')
        if add: b.need('full: true','_head == _tail' if first else 'newTail == _head')
        else: b.need('if (_head == _tail) { return None }')
        def step_bad(mut):
            nxt=If(pos==0,c-1-int(mut),pos-1) if dec else If(pos==c-1,int(mut),pos+1)
            a,z=(nxt,t) if first else (h,nxt)
            after=If(And(add,a==z),c,count(a,z))
            return Or(nxt<0,nxt>=c,after!=size+(1 if add else -1))
        b.pair('deque_'+name,'index stays in bounds and logical size changes by one including full state',
               'skip one position on wrap',step_bad,*dom,True if add else h!=t)
    b=Body(Q,'ArrayDeque.grow')
    b.need('if (full) { _data.size } else { size }','_data.copyTo(newArr, _head, 0, _tail - _head)',
           'count = _data.size - _head','_data.copyTo(newArr, _head, 0, count)',
           '_data.copyTo(newArr, 0, count, _tail)','_head = 0 _tail = newSize')
    full=Bool('full')
    length=If(full,c,size)
    def copy_bad(mut):
        first=c-h
        src=If(Or(h<t,i<first),h+i,i-first-int(mut))
        return Or(src<0,src>=c,src!=If(h+i>=c,h+i-c,h+i),length>c)
    b.pair('deque_copy','two copy spans preserve logical order for every live index','shift destination of second span',
           copy_bad,*dom,Implies(full,h==t),i>=0,i<length)
    b=Body(Q,'ArrayDeque.reserve')
    k,inc=nums(b.need('additional <= free'),r'free = _data.size - size - (\d+).*?grow\(size \+ additional \+ (\d+)')
    b.pair('deque_reserve','reserve always leaves a sentinel slot for representable requests','omit sentinel in grow request',
           lambda m:If(n<=c-size-k,c,size+n+inc-int(m))<=size+n,*dom,n>=0,size+n<MAX)

def hashes():
    def const(key):
        return nums(source(H),rf'const {key}: \w+ = (0x[\dA-Fa-f_]+|\d+)')[0]
    lo,hi=const('HASHMAP_MIN_CAPACITY'),const('HASHMAP_MAX_CAPACITY')
    cap,req=Ints('capacity required')
    b=Body(H,'maxLoadForCap')
    k,=nums(b.code,r'cap - \(cap >> (\d+)')
    b.pair('hash_load','three-quarter load leaves empty slots','halve slack',
           lambda m:4*(cap-cap/(1<<(k+int(m))))!=3*cap,between(cap,lo,hi),cap%8==0)
    b=Body(H,'tableSizeForCapacity')
    bias,div,dec=nums(b.need('required <= 6','required >= HASHMAP_MAX_LOAD_LIMIT','return n + 1'),
                     r'required \+ \(\(required \+ (\d+)\) / (\d+)\)\) - (\d+)')
    def load_bad(mut):
        raw=req+(req+bias-int(mut))/div-dec+1
        return Or(3*raw<4*req,3*(raw-1)>=4*req,raw>hi)
    b.pair('hash_ceil','minimum integer slots for three-quarter load and no signed overflow','round down one residue class',
           load_bad,req>6,req<const('HASHMAP_MAX_LOAD_LIMIT'))
    shifts=list(map(int,re.findall(r'n \|= n >> (\d+)',b.code)))
    x=BitVec('n',64)
    def round_bad(mut):
        out=x
        for step in shifts[:-1] if mut else shifts: out=out|LShR(out,step)
        out=out+1
        return Or(out&(out-1)!=0,ULE(out,x),UGT(LShR(out,1),x),UGT(out,hi))
    b.pair('hash_power_round','bit spreading yields smallest covering power of two','omit final spread',
           round_bad,UGE(x,lo),ULT(x,hi))
    b=Body(H,184)
    shift,sub=nums(b.need('g2Mask = if (cap == HASHMAP_MIN_CAPACITY) { 0 }'),
                   r'else \{ cap >> (\d+) \}.*?else \{ nw - (\d+)')
    words=LShR(x,shift)
    probe=BitVec('probe',64)
    def mask_bad(mut):
        idx=probe&(words-sub+int(mut))
        return Or(idx&1!=0,UGE(idx+1,words),UGE((idx<<3)+15,x))
    powers=(UGE(x,16),ULT(x,hi),x&(x-1)==0)
    b.pair('hash_group_mask','two control words and all sixteen slots fit and align','use last word as mask',
           mask_bad,*powers)
    b=Body(H,'HashMap.getOverflow')
    delta,=nums(b.need('g2 = (g2 + step2) & g2Mask','getUnchecked(g2 + 1)'),r'step2 \+= (\d+)')
    step=BitVec('stride',64)
    def probe_bad(mut):
        nxt=(probe+step+delta)&(-1 if mut else words-sub)
        return Or(nxt&1!=0,UGE(nxt+1,words))
    b.pair('hash_probe','even probe stride and mask preserve pair alignment and bounds','remove pair mask',
           probe_bad,*powers,
           ULT(probe,words),ULE(step,words),probe&1==0,step&1==0)
    b=Body(H,'mixHash')
    k,factor,odd=nums(b.code,r'x >> (\d+)\)\) \* (0x\w+?)u64\) \| (\d+)u64')
    b.pair('hash_live','mixed hashes retain the live marker','clear forced marker',
           lambda m:(((x^LShR(x,k))*factor)|(odd-int(m)))&1==0)
    b=Body(H,'h2Tag')
    k,mask=nums(b.code,r'>> (\d+)\) & (0x\w+?)u64')
    b.pair('hash_tag','fingerprint excludes live bit and control markers','include live bit',
           lambda m:(LShR(x,k-int(m))&mask)!=ZeroExt(57,Extract(7,1,x)))
    high=const('SWAR_HIGH')
    empty,deleted=const('CTRL_EMPTY'),const('CTRL_DELETED')
    def valid_lane(lane):
        return Or(ULT(lane,128),lane==empty,lane==deleted)
    b=Body(H,'swarMatchEmpty')
    k,=nums(b.code,r'word & !\(word << (\d+)\) & SWAR_HIGH')
    lanes=[Extract(j+7,j,x) for j in range(0,64,8)]
    def empty_bad(mut):
        # Bits 1 through 6 agree within each marker. Only bit 0 makes
        # 0xFE indistinguishable from 0x80 in this test.
        bits=x&~(x<<(7 if mut else k))&high
        return Or(*[(Extract(i*8+7,i*8+7,bits)==1)!=(lane==empty) for i,lane in enumerate(lanes)])
    b.pair('hash_empty','exact empty recognition for occupied, deleted and empty lanes','test low bit instead of bit six',
           empty_bad,*map(valid_lane,lanes))
    b=Body(H,'swarHasEmpty2')
    s0,s1=nums(b.code,r'w0 & !\(w0 << (\d+)\)\) \| \(w1 & !\(w1 << (\d+)\)\)\) & SWAR_HIGH\) != 0u64')
    y=BitVec('second_word',64)
    group=lanes+[Extract(j+7,j,y) for j in range(0,64,8)]
    def group_bad(mut):
        left=x&~(x<<s0)
        right=y&~(y<<s1)
        combined=left&right if mut else left|right
        return (combined&high!=0)!=Or(*[lane==empty for lane in group])
    b.pair('hash_stop','probe stops iff either word contains an empty lane','intersect word masks',
           group_bad,*map(valid_lane,group))
    b=Body(H,'swarMatchEmptyOrDeleted')
    b.need('return word & SWAR_HIGH')
    b.pair('hash_reuse','free mask identifies both empty and deleted slots','clear last lane marker',
           lambda m:Or(*[(Extract(8*j+7,8*j+7,x&(high>>(8*int(m))))==1)!=Or(l==empty,l==deleted)
                         for j,l in enumerate(lanes)]),*map(valid_lane,lanes))
    b=Body(H,'swarMatchH2')
    b.need('let x = word ^ splat return (x - SWAR_ONES) & !x & SWAR_HIGH')
    tag=BitVec('fingerprint',8)
    def tag_bad(mut):
        diff=x^RepeatBitVec(8,tag)
        mask=(diff-const('SWAR_ONES')) & (~diff if not mut else -1) & high
        errors=[]
        for j,lane in enumerate(lanes):
            hit=Extract(8*j+7,8*j+7,mask)==1
            # A borrow can mark an extra occupied slot. The lookup checks
            # its full hash before comparing keys.
            errors.extend([And(lane==tag,Not(hit)),And(hit,UGE(lane,128))])
        return Or(*errors)
    b.pair('hash_candidates','every true fingerprint matches and no marker matches',
           'omit complemented XOR mask',tag_bad,ULT(tag,128),*map(valid_lane,lanes))
    b=Body(H,'swarFirstLane')
    k,h=nums(b.code,r'mask & \(0u64 - mask\)\) >> (\d+)\) \* SWAR_LANE_MUL\) >> (\d+)')
    first=IntVal(8)
    for j in reversed(range(8)): first=If(lanes[j]!=0,j,first)
    b.pair('hash_first','isolated marker maps to first matching lane','drop another product bit',
           lambda m:BV2Int(LShR(LShR(x&(-x),k)*const('SWAR_LANE_MUL'),h+int(m)))!=first,
           x!=0,x&~high==0)

def containers():
    search()
    sort_samples()
    lists()
    deque()
    hashes()
