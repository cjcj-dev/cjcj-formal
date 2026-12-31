from vc import *

def swiss():
    file='collection/hash_map'
    w,v,h,mask,idx,cap,tag=BitVecs('word other hash mask idx cap tag',64)
    p=group(file,locals(),True)
    p('mixed_hash_live_bit',(40,'| 1','| 0'),True,lambda e: e(40,x=h)&1==1)
    p('fingerprint_payload',(49,'>> 1','>> 2'),True,
      lambda e:e(49)==ZeroExt(57,Extract(7,1,h)))
    # Binary logarithm for every admissible capacity.
    def shift(e):
        s,c=BitVecVal(e(56),64),cap
        for i in range(58,64):
            test=e(i,r'if \((.*?)\) \{',c=c)
            s=If(test,s-e(i,r's -= (\w+)'),s)
            if i<63: c=If(test,LShR(c,e(i,r'c >>= (\d+)')),c)
        return And(ub(s,2,61),LShR(BitVecVal(-1,64),s)==cap-1)
    power=And(cap&(cap-1)==0,ub(cap,8,2**62))
    p('capacity_log_mask',(59,'s -= 16','s -= 15'),power,shift)
    p('load_quarter_slack',(70,'>> 2','>> 3'),power,
      lambda e:And(ULT(e(70),cap),ZeroExt(2,e(70))*4==ZeroExt(2,cap)*3))
    # Separate rational load calculation from the full-width bit-smearing lemma.
    n=Int('required')
    p('capacity_load_inverse',(87,'+ 2','+ 1'),between(n,7,3*2**60-1),
      lambda e:And(e(87,required=n)*3<4*n,(e(87,required=n)+1)*3>=4*n,e(87,required=n)<2**62))
    def smear(e):
        a=h
        for i in range(88,94): a=e(i,n=a)
        b=e(94,n=a)
        return And(b&(b-1)==0,UGT(b,h),ULE(LShR(b,1),h))
    p('capacity_minimal_power',(93,'32','29'),ub(h,8,2**62-1),smear)
    def lanes(x): return [Extract(i+7,i,x) for i in range(0,64,8)]
    def bitmap(cond):
        return Concat(*[If(b,BitVecVal(128,8),BitVecVal(0,8)) for b in reversed(cond)])
    bs=lanes(w)
    valid=And(*[Or(ULT(b,128),b==128,b==254) for b in bs])
    p('empty_lane_bitmap',(113,'<< 1','<< 7'),valid,
      lambda e:e(113,word=w)==bitmap([b==128 for b in bs]))
    p('vacant_lane_bitmap',(127,'&','^'),valid,
      lambda e:e(127,word=w)==bitmap([Or(b==128,b==254) for b in bs]))
    p('probe_group_stop',(120,' | ',' & '),True,
      lambda e:e(120,w0=w,w1=v)==Or(*[(b&192)==128 for b in bs+lanes(v)]))
    def hits(e):
        x=e(104,word=w,splat=tag*0x0101010101010101)
        return e(105,x=x)
    exact=bitmap([b==Extract(7,0,tag) for b in bs])
    p('swar_no_false_negative',(105,'- SWAR_ONES','+ SWAR_ONES'),ULT(tag,128),
      lambda e:hits(e)&exact==exact)
    p('swar_first_match_exact',(105,'& !x','& x'),And(ULT(tag,128),exact!=0),
      lambda e:(hits(e)&-hits(e))==(exact&-exact))
    def first(e):
        i=e(134)
        return And(ULT(i,8),BitVecVal(128,64)<<(8*i)==(mask&-mask))
    p('lane_debruijn_index',(134,'>> 56','>> 55'),And(mask!=0,mask&0x7f7f7f7f7f7f7f7f==0),first)
    def update(e):
        sh=e(269)
        new=e(271,r'wi, (.*)\) \}',old=w,sh=sh)
        return And(*[b==If(idx&7==i,Extract(7,0,tag),bs[i]) for i,b in enumerate(lanes(new))])
    p('control_write_frame',(271,'0xFF','0x7F'),ULE(tag,255),update)
    p('group_mask_alignment',(199,'nw - 2','nw - 1'),And(power,UGE(cap,16)),
      lambda e:And((h&e.branch(199,nw=e.branch(197)))&1==0,
                   ULT((h&e.branch(199,nw=e.branch(197)))+1,LShR(cap,3))))
    def probe(e):
        # Unroll triangular probes through a 256-slot table.
        a,step=w,BitVecVal(e(1152),64)
        order=[a]
        for _ in range(15):
            step=e(1155,step2=step)
            a=e(1156,g2=a,step2=step,g2Mask=30)
            order.append(a)
        return And(z.Distinct(*order),*[And(ULE(x,30),x&1==0) for x in order])
    p('triangular_probe_permutation_16',(1155,'+= 2','+= 4'),And(ULE(w,30),w&1==0),probe)
    p('probe_clear_one_candidate',(1167,'- 1','- 2'),w!=0,
      lambda e:e(1167,m0=w)==w^(w&-w))
    p('grow_doubles_power',(1652,'<< 1','<< 2'),And(power,ULT(cap,2**62)),
      lambda e:ZeroExt(1,e(1652,r'rehash\((.*)\)',oldCap=cap))==2*ZeroExt(1,cap))
    for i,line in enumerate((4392,4401)):
        p(['rehash_first_word_slot','rehash_second_word_slot'][i],(line,'<< 3','<< 2'),
          And(power,UGE(cap,16),ULE(w,LShR(cap,3)-2),w&1==0,ULT(idx,8)),
          lambda e:And(ULT(e(line,g2=w,lane=idx),cap),e(line,g2=w,lane=idx)==8*w+8*i+idx))
    p('rehash_restores_load_credit',(4416,'- count','+ count'),And(power,ULE(v,cap-LShR(cap,2))),
      lambda e:And(ULE(e(4416,newCap=cap,count=v,maxLoadForCap=lambda c:e(70,cap=c)),cap),
                   e(4416,newCap=cap,count=v,maxLoadForCap=lambda c:e(70,cap=c))+v==cap-LShR(cap,2)))

def sequences():
    h,t,n,k,a,b=Ints('head tail capacity additional start end')
    valid=And(n>=1,between(h,0,n-1),between(t,0,n-1))
    dist=lambda x,y:If(y>=x,y-x,n-x+y)
    size=dist(h,t)
    env={'_data.size':n,'_head':h,'_tail':t,'tail':t,'capacity':n,'size':size,'additional':k}
    p=group('collection/array_deque',env)
    p('deque_distance',(46,'>','>='),valid,
      lambda e:And(If(e(46),e(47),e(49))==(t-h)%n,If(e(46),e(47),e(49))<n))
    for name,i,front,add in [('push_front',87,1,1),('push_back',105,0,1),('pop_front',126,1,0),('pop_back',142,0,0)]:
        def transition(e):
            x=If(e(i),e(i+1),e(i+3))
            d=dist(x,t) if front else dist(h,x)
            full=e(93,_head=x) if front and add else e(112,newTail=x) if add else False
            return And(between(x,0,n-1),If(full,n,d)==size+(1 if add else -1))
        p('deque_'+name,(i+3,'1','2'),And(valid,Or(bool(add),h!=t)),transition)
    p('deque_last_predecessor',(68,'- 1','- 2'),And(valid,h!=t),
      lambda e:If(e(67),e(68,r'Unchecked\((.*)\)'),e(70,r'Unchecked\((.*)\)'))==(h+size-1)%n)
    p('deque_reserve_sentinel',(222,'- 1','- 0'),And(valid,k>=0),
      lambda e:And(e(223,free=e(222))==(size+k<n),e(226,r'grow\((.*)\)')-1==size+k))
    p('deque_full_growth',(157,'>> 1','>> 2'),And(valid,n<2**62),
      lambda e:If(e(158,newCapacity=e(157,oldCapacity=n),minCapacity=n+1),n+1,e(157,oldCapacity=n))==If(n==1,2,(3*n)/2))
    p('deque_wrapped_copy',(174,'- _head','- _tail'),And(valid,h>=t),
      lambda e:And(e(174)+t==If(h==t,n,size),h+e(174)==n))
    p('deque_linearize_order',(189,'- _head','- _tail'),And(valid,h>t,between(k,0,size-1)),
      lambda e:If(k<e(189),h+k,k-e(189))==(h+k)%n)
    p=group('collection/array_list',dict(mySize=n,start=a,end=b,at=a,oldCapacity=n,minCapacity=k,**{'this.mySize':n,'data.size':k}))
    def grow(e):
        c=If(e(2023),e(2024),e(2026))
        return And(c<=MAX,If(e(2028,newCapacity=c),e(2029),c)==If(3*n/2>MAX,MAX,If(3*n/2<k,k,3*n/2)))
    p('list_saturating_growth',(2023,'>','<'),And(between(n,0,MAX),between(k,0,MAX)),grow)
    p('list_append_room',(562,'==','>'),And(between(n,0,k),k<MAX),
      lambda e:And(e(568,index=n)<=If(e(562,index=n),e(563,r'grow\((.*)\)',index=n),k),e(568,index=n)>n))
    p('list_remove_tail_copy',(794,'at + 1','at + 2'),between(a,0,n-2),
      lambda e:e(794,r'data, (.*), at,')+e(794,r', at, (.*)\)',lastIndex=e(790))==n)
    p('list_range_compaction',(847,'- start','+ start'),And(between(a,0,b-1),b<=n),
      lambda e:And(e(851,removeLen=e(847))==a+e(846),e(846)>=0))
    p('list_closed_end_room',(836,'end ==','end >'),And(n>=0,between(a,0,n),a<=b),
      lambda e:Not(e(836,closed=True))==(b+1<=n))

def trees():
    d=constants('collection/tree_map')
    m,M=d['MIN_ENTRY_SIZE'],d['MAX_ENTRY_SIZE']
    i,n,k,x,y=Ints('index count key left right')
    p=group('collection/tree_map',{'index':i,'leftSibling.entrySize':n,'rightSibling.entrySize':n,'parent.childrenSize':k})
    def split(e):
        mid=e(804,r'entries\[(.*)\]')
        first,end=(e(801,r'in (.*?)\.\.'),e(801,r'\.\.(\w+)'))
        stop=e(805,r'\.\.(.*) :')
        return And(stop+1==mid,mid==m,end-first==m,first==mid+1,
                   (i<mid)==(i<=stop),(i>mid)==(i>=first),end==M)
    p('btree_split_separator',(804,'- 1','- 2'),between(i,0,M-1),split)
    p('btree_split_child_arity',(815,'DEGREE - 1','DEGREE - 2'),between(i,0,M-1),
      lambda e:And(e(815,r'\.\.(.*) :')+1==m+1,e(810,r'\.\.(\w+)')-e(810,r'in (\w+)')==m+1,
                   e(821,r'Child\((.*?),')==i+1))
    for side,guard,borrow,child in [('left',897,901,900),('right',918,922,921)]:
        left=side=='left'
        def can(e): return And(Not(e(guard)),Not(e(borrow)))
        pre=And(between(k,2,M+1),between(i,0,k-1),between(n,m,M))
        p('btree_'+side+'_borrow_occupancy',(borrow,'<=','<'),pre,
          lambda e:can(e)==And(i>0 if left else i+1<k,n-1>=m))
        p('btree_'+side+'_sibling',(child,'1','2'),pre,
          lambda e:Implies(can(e),And(between(e(child,r'Child\((.*?)\)'),0,k-1),e(child,r'Child\((.*?)\)')==i+(-1 if left else 1))))
    p('btree_merge_left_separator',(959,'- 1','- 2'),between(i,1,M),
      lambda e:And(e(959,r'Entry\((.*)\)')==e(948,r'getEntry\((.*?)\)'),e(960,r'Child\((.*)\)')==e(959,r'Entry\((.*)\)')+1))
    p('btree_merge_right_child',(982,'+ 1','+ 0'),between(i,0,M-1),
      lambda e:And(e(982,r'Child\((.*)\)')==e(981,r'Entry\((.*)\)')+1,e(966,r'Child\((.*?)\)')==e(982,r'Child\((.*)\)')))
    def search(e):
        mid=e(1569,begin=x,end=y)
        # i is the lower-bound rank, k the key, n the middle key.
        go=e(1574,key=k,midKey=n)
        l,r=If(go,e(1575,mid=mid),x),If(go,y,e(1577,mid=mid))
        return Implies((k>n)==(i>mid),And(between(i,l,r),r-l<y-x))
    p('btree_search_rank',(1575,'+ 1','+ 2'),And(x>=0,x<y,y<=M,between(i,x,y),k!=n),search)
    # Set operations return the change in membership. Map result is the old Option.
    old=Bool('present')
    p=group('collection/tree_set',{'this.myMap.add(element, ())':'old','myMap.remove(element)':'old'})
    for line,mode in [(145,'add'),(168,'remove')]:
        def changed(e):
            test=e.raw(line).split('.')[-1]
            result={'isNone()':Not(old),'isSome()':old}[test]
            new=mode=='add'
            return And(result==(old!=new),If(result,1,0)==If(old,0,1) if new else result==old)
        p('treeset_'+mode+'_membership',(line,'isNone','isSome') if mode=='add' else (line,'isSome','isNone'),True,changed)

def links():
    # Zero is None. The fragment includes the adjacent links and list endpoints.
    a,b,c,d=Ints('prev current next fresh')
    env={'_prev':a,'_next':c,'this':b,'node':d,'None':0,'Some':lambda x:x}
    p=group('collection/linked_list',env)
    for before,line in [(True,54),(False,66)]:
        def splice(e):
            l,r=e(line,r'element, (.*), _list')
            neighbor=If((a if before else c)!=0,e(line+2),e(line+4))
            center=e(line+6)
            return And(l==(a if before else b),r==(b if before else c),neighbor==center,center==d)
        p('splice_'+('before' if before else 'after'),(line+2,'= node','= this'),z.Distinct(a,b,c,d),splice)
    p('unlink_reciprocal',(80,'= _next','= _prev'),And(b!=0,a!=c),
      lambda e:And(If(a!=0,e(80),e(82))==c,If(c!=0,e(85),e(87))==a,e(90)==0))
    def rev(e,x,y):
        t=e(95,_prev=x)
        l=e(96,_next=y)
        return l,e(97,tmp=t,_prev=l)
    def involution(e):
        r,s=rev(e,*rev(e,a,c))
        return And(r==a,s==c)
    p('link_reverse_involution',(97,'tmp','_prev'),a!=c,involution)
    p('split_suffix_accounting',(663,'++','--'),And(a>=1,c>=1,b>=a+c),
      lambda e:e(675,**{'this._size':b,'subList._size':e.calc(e.raw(663).replace('++',' + 1').replace('--',' - 1'),**{'subList._size':a})})==b-a-1)
    p=group('collection/tree_map',{'leftSibling.entrySize':b,'rightSibling.entrySize':b})
    # Strictly increasing symbolic node. Rotation promotes the extremal sibling key.
    for left,i in [(True,905),(False,926)]:
        def rotate(e):
            j=e(i,r'= \w+.entries\[(.*)\]')
            f=z.Function('key',z.IntSort(),z.IntSort())
            return Implies(And(f(a)<c if left else f(a)>c,
                               Implies(a<j,f(a)<f(j)),Implies(a>j,f(a)>f(j))),
                           And(between(j,0,b-1),Implies(a!=j,f(a)<f(j) if left else f(a)>f(j))))
        p('btree_rotate_'+('maximum' if left else 'minimum'),(i,'entries[0]','entries[1]') if not left else (i,'entrySize - 1','entrySize - 2'),
          And(between(b,6,11),between(a,0,b-1)),rotate)
