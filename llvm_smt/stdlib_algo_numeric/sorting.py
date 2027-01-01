from vc import *

def ordering():
    a,b,c,l,r,k,n=Ints('a b c l r k n')
    p=group('sort/sort_util',dict(a=a,b=b,c=c,l=l,r=r,point=a,**{'unsafe { this.getUnchecked(m) }':b}))
    def median(e):
        ab=e(107)
        env=dict(a=If(ab,e(109),a),b=If(ab,e(110,temp=e(108)),b))
        out=[If(e(112,**env),e(113+j,**env),If(e(116,**env),e(117+j,**env),e(121+j,**env))) for j in range(3)]
        return And(out[0]<=out[1],out[1]<=out[2],*[z.Sum([If(v==x,1,0) for v in out])==
                   z.Sum([If(v==x,1,0) for v in (a,b,c)]) for x in (a,b,c)])
    p('median_network_sorted_permutation',(116,'<','>'),True,median)
    for kind,i in [('upper',327),('lower',343)]:
        # For a monotone input, m lies before the cut iff its element
        # satisfies the prefix predicate. k is the cut in the original run.
        def step(e):
            m=e(i)
            prefix=b<=a if kind=='upper' else b<a
            left=e(i+1)
            lo,hi=If(left,l,e(i+4,m=m)),If(left,e(i+2,m=m),r)
            return And(between(m,l,r-1),Implies((m<k)==prefix,And(between(k,lo,hi),hi-lo<r-l)))
        p('binary_'+kind+'_bound_rank',(i+1,' < ',' <= ') if kind=='upper' else (i+1,' <= ',' < '),
          And(0<=l,l<r,r<=MAX,between(k,l,r)),step)
    p('insertion_stable_shift',(159,'>','>='),True,
      lambda e:And(If(e(159,temp=b),a,b)<=If(e(159,temp=b),b,a),Implies(a==b,Not(e(159,temp=b)))))
    p('insert_block_translation',(83,'+ 1','+ 2'),And(l>=0,r-l>2,between(k,l,r-1)),
      lambda e:And(e(83,r'to, (.*), moveN',to=l)+k-l==k+1,l+e(76,**{'from':r,'to':l})==r))
    p('heap_child_interval',(175,'+ 1','+ 2'),between(k,0,(MAX-2)//2),
      lambda e:And((e(175,fi=k)-1)/2==k,e(175,fi=k)/2==k,e(175,fi=k)>k))
    def sift(e):
        big=If(e(181,s1=b,s2=c),c,b)
        top=If(e(191,f=a,s=big),big,a)
        return And(top>=a,top>=b,top>=c,Or(top==a,top==b,top==c))
    p('heap_restore_max',(181,'<','>'),True,sift)
    def minrun(e):
        # Last halving. r records whether lower discarded bits were nonzero.
        q=e(514,n=n)
        low=e(513,n=n,r=k)
        run=e(516,n=q,r=low)
        return And(ub(run,32,64),run==LShR(n+k+1,1))
    n,k=BitVecs('size sticky',64)
    p('timsort_minrun_sticky',(513,'|','&'),And(ub(n,64,127),ULE(k,1)),minrun)
    p=group('sort/unstable_sort',dict(begin=l,end=r,b=l,e=r,tb=a,te=b,pivot=c))
    def pivot(e):
        length=e(132)
        m=e(133,len=length)
        off=e(135,len=length)
        return And(l<m,m<r,Implies(e(134,len=length),And(l<l+off,l+off<m,m<m+off,m+off<r)))
    p('pivot_sample_strict_order',(135,'>> 2','>> 1'),And(l>=0,r-l>=16,r<MAX),pivot)
    p('intro_smaller_recursion',(120,'<','>'),And(l<=a,a<b,b<=r),
      lambda e:2*If(e(120,lo=a,hi=b),a-l+1,r-b+1)<=r-l+1)
    def swap(e):
        # Paths reaching 227 have exhausted both inner scan guards.
        left=e(227,r'b, (\w+)\)')
        right=e(228,r'e, (\w+)\)')
        return Implies(And(Not(e(202)),Not(e(204)),Not(e(215))),
                       And(left<=c,right>c,left+right==a+b,e(230)-e(229)<r-l))
    p('partition_swap_progress',(227,', te',', tb'),l<r,swap)
    p('partition_equal_count',(204,'==','!='),True,
      lambda e:If(e(202),-1,If(e(204),1,0))==If(a<c,-1,If(a>c,0,1)))
    p('partition_excludes_pivot',(239,'+ 1','+ 2'),And(l<=a,a<=r),
      lambda e:And(e(239,b=a)[0]+1==a,e(239,b=a)[1]-1==a))
    p('partition_compact_equals',(259,'!=','=='),And(a<=c, b<c),
      lambda e:And(Implies(e(259,leftPivotCandidate=a),a<c),Implies(Not(e(259,leftPivotCandidate=a)),a==c)))
    n,k=Ints('len count')
    head=Bool('head')
    p=group('sort/stable_sort',{'nanAtHead':head,'data.size':n,'nanCount':k,'t1':a,'t2':b,
       'leftTailValue':a,'rightTailValue':b,'masks[left]':a==1,'masks[right]':b==1})
    def stable(e):
        x,y=e.branch(199),e.branch(200)
        # Two arbitrary class ranks, distinct across classes and ordered within each class.
        return And(Implies(head,And(x==0,x+k==y,y+n-k==n)),
                   Implies(Not(head),And(y==0,y+n-k==x,x+k==n)),
                   Implies(And(between(a,0,k-1),between(b,0,n-k-1)),x+a!=y+b),
                   e(204,nanPos=x+a)==x+a+1,e(207,nonNanPos=y+b)==y+b+1)
    p('nan_stable_partition_ranks',(199,'- nanCount','+ nanCount'),between(k,0,n),stable)
    p('nan_two_pointer_exchange',(221,'!=','=='),True,
      lambda e:And(Not(e(219)),Not(e(221)))==And((a==1)!=head,(b==1)==head))
    for i,side in [(530,'forward'),(639,'backward')]:
        def merge(e):
            choose_left=Not(e(i)) if side=='forward' else e(i)
            key=If(choose_left,a,b)
            return And(key<=a,key<=b,Implies(a==b,choose_left)) if side=='forward' else And(key>=a,key>=b,Implies(a==b,Not(choose_left)))
        p('merge_stable_'+side,(i,'>','>='),True,merge)
    p('merge_trim_contiguous',(481,'- (gt','+ (gt'),And(l>=0,l<=a,a<r),
      lambda e:e(481,l1=r-l,gt=a,s1=l)+e(482,gt=a)==r)
    p('merge_buffer_minimum',(494,'<=','>'),And(a>1,b>1),
      lambda e:If(e(494,l1=a,l2=b),a,b)*2<=a+b)
    p('run_stack_collapse',(410,'l <=','l <'),And(a>0,b>0,c>0,k>0),
      lambda e:And(Not(e(410,l=b,ln=c,ln1=k,n=2,**{'lengthArr[n - 2]':a,'lengthArr[n - 1]':b})),Not(e(420,ln=c,ln1=k)))==And(a>b+c,b>c+k,c>k))
    p('gallop_left_conservation',(570,'+ c1','- c1'),And(l>=0,a>=k,k>=0,b>0),
      lambda e:e(570,ti=l,c1=k)+e(572,l1=a,c1=k)+e(574,l2=b)==l+a+b)
    p('finish_right_suffix',(1319,'+ 1','+ 0'),And(k>0,n>=k),
      lambda e:e(1319,r'0, (.*), rightRest',target=n-1,rightRest=k)+k==n)
