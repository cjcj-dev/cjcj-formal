from core import *

def cov():
    path='cjcov/core/parsecov'
    f=Body(path,'saturatingAdd')
    a,b,c,d=Ints('a b c digit')
    low=-MAX-1
    def add(x,y):
        atoms={'a':x,'b':y,'Int64.Max':IntVal(MAX),'Int64.Min':IntVal(low)}
        hi=f.expr(r'if \((b > .+?)\)',atoms)
        lo=f.expr(r'if \((b < .+?)\)',atoms)
        return If(hi,MAX,If(lo,low,f.expr(r'return (a . b)',atoms)))
    signed=And(a>=low,a<=MAX,b>=low,b<=MAX)
    total=add(a,b)
    f.check('signed_saturation_range',signed,total,If(a+b>MAX,MAX,a+b),
            lambda v:And(v>=low,v<=MAX),'remove negative saturation')
    f.check('branch_accumulation_monotone',nonneg(a,b),total,a+b-If(a+b>MAX,2**64,0),
            lambda v:And(v>=a,v>=b),'wrap positive overflow')
    f.check('saturation_exact_when_representable',And(signed,a+b>=low,a+b<=MAX),total,If(a>MAX-b-1,MAX-1,total),
            lambda v:v==a+b,'saturate at Max minus one')
    f.check('nonnegative_merge_associativity',nonneg(a,b,c),add(total,c),total+c,
            lambda v:v==add(a,add(b,c)),'omit outer saturation')
    g=Body(path,'mergeBranchData')
    g.need('data1.clone()','if (!newData.contains(key))','newData[key] = value',
           'newData[key] = saturatingAdd(newData[key], value)')
    present=Bool('present')
    g.check('branch_merge_no_lost_hits',nonneg(a,b),If(present,total,b),b,
            lambda v:(v>0)==Or(b>0,And(present,a>0)),'overwrite shared key')
    g=Body(path,'processGcovBranch')
    env={'count':a,'digit':d,'Int64.Max':IntVal(MAX)}
    guard=g.expr(r'count = if \((.+?)\) \{',env)
    advance=g.expr(r'else \{ (count .+? digit) \}',env)
    decimal=If(guard,MAX,advance)
    pre=And(nonneg(a,d),d<=9)
    g.check('decimal_overflow_guard_exact',pre,guard,a>MAX/IntVal(10),
            lambda v:v==(a*10+d>MAX),'omit digit from guard')
    g.check('decimal_count_absorbing_saturation',pre,decimal,If(guard,0,advance),
            lambda v:And(v>=a,v<=MAX,Implies(a==MAX,v==MAX)),'reset on overflow')
    g.check('decimal_digit_recoverable',And(pre,Not(guard)),decimal,10*a,
            lambda v:And(v/10==a,v%10==d),'lose last digit')
    g=Body(path,'mergeGcovData')
    no,miss,hit=Bools('noncode uncovered covered')
    g.need('newNonCode.remove(noncode)','if (allCovered.contains(uncovered))','newUncovered.remove(uncovered)')
    remove=g.expr(r'if \((allCovered.contains\(noncode\).*?)\) \{',{'allCovered.contains(noncode)':hit,
                  'allUncovered.contains(noncode)':miss})
    N,M=And(no,Not(remove)),And(miss,Not(hit))
    tally=lambda x,y:Sum([If(t,1,0) for t in (x,y,hit)])
    g.check('line_classes_form_partition',[],tally(N,M),tally(no,M),
            lambda v:v==If(Or(no,miss,hit),1,0),'retain overlapping noncode')
    g.check('hits_override_uncovered',[],M,miss,lambda v:And(Implies(hit,Not(v)),Or(hit,v)==Or(hit,miss)),
            'leave missed lines after hit')
    g=Body(path,'CoverageData.coverage')
    inc=g.num(r'total \+= (\d+)')
    hitcount=g.num(r'cover \+= (\d+)')
    take=g.expr(r'if \((this.branches.+?)\)',{'this.branches[line][branch]':c})
    new=a+If(take,hitcount,0)
    valid=And(nonneg(a,b,c),a<=b,b<MAX)
    g.check('branch_coverage_count_induction',valid,new,a+If(take,2,0),lambda v:And(a<=v,v<=b+inc),'double increment')
    g.check('missed_branches_conservation',valid,new,a+If(c>=0,1,0),
            lambda v:b+inc-v==b-a+If(c==0,1,0),'count zero as hit')
    report='cjcov/core/genreports'
    g=Body(report,'setRootPageLineData')
    g.need('lineTotal += total','lineCovered += covered','calculateCoverage(lineCovered, lineTotal)')
    valid=And(nonneg(a,b,c,d),a<=b,c<=d,b+d<=MAX)
    g.check('aggregate_line_ratio_domain',valid,(a+c,b+d),(a+c,b),
            lambda v:And(v[0]<=v[1],v[0]>=a,v[1]<=MAX),'omit file total')
    g=Body(report,'setRootPageBranchData')
    g.need('if (this.options.branches)','branchTotal += total','branchCovered += covered')
    enabled=Bool('enabled')
    g.check('branch_report_option_isolation',valid,If(enabled,b+d-a-c,0),b+d-If(enabled,a+c,0),
            lambda v:v==If(enabled,(b-a)+(d-c),0),'unconditional denominator update')
    g=Body(path,'calculateCoverage')
    g.need('if (total == 0) { return defaultValue }','if (cover == 0) { return defaultValue }')
    scale,divisor=map(int,g.match(r'round\(Float64\((\d+)\).*?\) / Float64\((\d+)\)').groups())
    zeroTotal=g.expr(r'if \((total == \d+)\)',{'total':b})
    zeroHits=g.expr(r'if \((cover == \d+)\)',{'cover':a})
    g.check('coverage_zero_denominator_short_circuit',nonneg(a,b),
            Not(Or(zeroTotal,zeroHits)),Not(And(zeroTotal,zeroHits)),
            lambda v:Implies(v,b>0),'combine early returns with conjunction')
    # Conservative error envelope for a positive binary64 ratio in thousandths.
    # No tie rule assumed. Half-unit rounding error includes ties in either direction.
    ratio,measured=Reals('ratio measured')
    rounded=Int('rounded')
    def roundrel(mult):
        return And(ratio>=0,ratio<=1,Abs(measured-ratio*mult)<=RealVal('0.000001'),
                   Abs(rounded-measured)<=RealVal('0.5'))
    g.check('coverage_percentage_range',[],roundrel(scale),roundrel(scale+1),
            lambda v:Implies(v,And(rounded>=0,rounded<=100*divisor)),'raise numerator scale')
    g.check('coverage_rounding_error',roundrel(scale),ToReal(rounded)/divisor,ToReal(rounded)/(divisor+1),
            lambda v:Abs(v-100*ratio)<=RealVal('0.050001'),'change output divisor')

def profile():
    report='cjprof/report'
    b=Body(report,'percent')
    t,r,a,q=Ints('total remainder fraction quotient')
    scale=b.num(r'\(\((\d+)u64 >>')
    bit=b.num(r'var bit: Int64 = (\d+)')
    b.need('if (total == 0) { return "0.00" }','let q = part / total','let r = part % total',
           'quot <<= 1','rem -= total - rem','quot += 1','rem += rem','rem -= total - r','quot += 1','rem += r','bit--')
    valid=And(t>0,t<=U64,r>=0,r<t,a>=0,a<t)
    double=b.expr(r'if \((rem >= total - rem)\)',{'rem':r,'total':t})
    carry=b.expr(r'if \((rem >= total - r)\)',{'rem':r,'total':t,'r':a})
    twice=If(double,r-(t-r),r+r)
    plus=If(carry,r-(t-a),r+a)
    b.check('double_remainder_normal_form',valid,twice,If(r>t-r,r-(t-r),r+r),
            lambda v:And(v>=0,v<t),'omit exact carry')
    b.check('double_step_value_conservation',And(valid,q>=0,q<scale),2*q+If(double,1,0),2*q,
            lambda v:v*t+twice==2*(q*t+r),'drop quotient carry')
    b.check('fraction_add_normal_form',valid,plus,If(r>t-a,r-(t-a),r+a),
            lambda v:And(v>=0,v<t),'strict carry')
    b.check('fraction_step_value_conservation',valid,plus,If(carry,r-t,r+a),
            lambda v:v+If(carry,t,0)==r+a,'forget addend after carry')
    # Evaluate the bit loop's coefficient recurrence independently of the remainder.
    def coeff(start,base):
        for i in range(start,-1,-1):
            base=2*base+((scale>>i)&1)
        return base
    z=Int('initialQuotient')
    b.check('percentage_multiplier_bit_schedule',z==0,coeff(bit,z),coeff(bit-1,z),
            lambda v:v==10000,'skip most significant bit')
    rnd=b.expr(r'if \((rem >= total - total / 2)\)',{'rem':r,'total':t})
    b.check('percentage_half_up_threshold',valid,rnd,r>=t/2,lambda v:v==(r*2>=t),'round odd denominators early')
    # At loop exit the partial product is scale * (part mod total).
    # For 0 <= part <= total, either the integer quotient is one with zero
    # residual, or the fractional quotient is strictly below scale.
    b.check('fractional_quotient_bound',And(valid,q>=0,q*t+r==a*scale),q,q+1,
            lambda v:v<scale,'increment before rounding')
    whole=Int('whole')
    pre=And(valid,q>=0,q<scale,Or(whole==0,And(whole==1,q==0,r==0)))
    basis=whole*scale+q+If(rnd,1,0)
    b.check('valid_sample_percent_in_range',pre,basis,basis+If(rnd,1,0),
            lambda v:And(v>=0,v<=100*100),'round twice')
    env={'q':q,'UInt64.Max':IntVal(U64)}
    over=b.expr(r'let base = if \((.+?)\)',env)
    base=If(over,U64,q*scale)
    b.check('percent_whole_saturation',And(q>=0,q<=U64),base,q*scale,
            lambda v:v==If(q*10000>U64,U64,q*10000),'remove multiplication guard')
    adj=b.expr(r'let p = if \((.+?)\)',{'base':base,'UInt64.Max':IntVal(U64),'quot':r})
    b.check('percent_final_add_saturation',And(q>=0,q<=U64,r>=0,r<=scale),If(adj,U64,base+r),base+r,
            lambda v:And(v>=base,v<=U64),'drop final overflow check')
    b=Body(report,'flatCounts')
    leaf,caller=Bools('leaf caller')
    b.need('HashSet<String>(stack.names)','count.children += stack.count','funcs[stack.names[0]].self += stack.count')
    pre=And(q>=0,r>=0,a>=0,q<=r,r<=t,t+a<=U64)
    inclusive=r+If(Or(leaf,caller),a,0)
    b.check('recursive_frame_deduplicated',pre,inclusive,r+If(leaf,a,0)+If(caller,a,0),
            lambda v:And(v>=r,v<=t+a),'count each recursion frame')
    b.check('self_count_within_inclusive',pre,q+If(leaf,a,0),q+a,
            lambda v:And(v<=inclusive,v>=q),'charge every leaf to this symbol')
    path='cjprof/sample_writer'
    f=Body(path,'ProfileWriter.sample')
    f.need('if(names.isEmpty()){return}','traces.get(key) ?? UInt64(stacks.size)','stacks.add(names);counts.add(0)','counts[Int64(index)]++')
    exists=Bool('exists')
    f.check('interned_stack_index_valid_after_append',And(nonneg(q,t),Implies(exists,q<t),t<MAX),
            If(exists,q,t),If(exists,q,t+1),lambda v:And(v>=0,v<t+If(exists,0,1)),'index after append')
    f=Body(path,'ProfileWriter.write')
    maximum=2**32-1
    f.need('out.big(1000000/frequency,4)','counts[i] > UInt64(UInt32.Max)','out.big(wireCount,4)')
    def wire(x): return If(x>maximum,maximum,x)
    f.check('wire_sample_count_monotone',And(q>=0,q<=t,t<=U64),wire(t),t%(maximum+1),
            lambda v:And(v>=wire(q),v<=maximum),'truncate to low word')
    micros=f.num(r'out.big\((\d+)/frequency')
    interval=lambda x:micros/x
    f.check('sampling_interval_positive_below_limit',And(q>=1,q<=micros),interval(q),interval(q+1),
            lambda v:And(v>=1,v<=maximum),'increment frequency')
    f.check('sample_period_antitone',And(q>=1,q<=t,t<=U64),interval(t),t,
            lambda v:v<=interval(q),'write frequency as interval')
    b=Body('cjprof/record','record')
    b.need('if(limit>0){maximum=limit}','let f=cliPositive(value);let limit=maximum ?? f;cfg.frequency=if(f>limit)',';limit}else{f}')
    b.check('record_frequency_throttle',And(q>0,t>0,q<=U64,t<=U64),If(q>t,t,q),q,
            lambda v:And(v>0,v<=t,v<=q,Or(v==q,v==t)),'ignore kernel limit')
    f=Body('cjprof/record','PerfRing.drain')
    size=f.num(r'let size:UInt64=(\d+)')
    f.need('c.little(4);c.little(2);let length=c.little(2)','let end=start+Int64(length)','c.pos=end','tail=head')
    guard=f.expr(r'if\((head<tail.+?)\)',{'head':t,'tail':q,'size':IntVal(size)})
    domain=And(t>=0,t<=U64,q>=0,q<=U64)
    f.check('perf_snapshot_window',domain,guard,t-q>size,lambda v:Not(v)==And(t-q>=0,t-q<=size),'drop reversed head check')
    f.check('perf_wrap_index_within_mapping',And(domain,Not(guard),a>=0,a<t-q),
            (q+a)%size,q%size+a,lambda v:And(v>=0,v<size),'apply modulo before offset')
    length=Int('length')
    reject=f.expr(r'if\((length<.+?)\)\{',{'length':length,'UInt64(c.limit-start)':t-q})
    data=And(nonneg(q,t,length),q+8<=t,t<=size,length<=65535)
    f.check('perf_record_progress_and_containment',data,reject,length<8,
            lambda v:Implies(Not(v),And(q+length>=q+8,q+length<=t)),'ignore record upper bound')
    f.check('perf_adjacent_records_disjoint',And(data,Not(reject),a>=0,a<length),q+length,q+length-1,
            lambda v:q+a<v,'rewind record cursor one byte')
    stride=f.num(r'count>UInt64\(end-c.pos\)/(\d+)')
    f.check('perf_callchain_payload_fits',And(data,Not(reject),length>=16,a>=0,a<=U64),
            a<=(length-16)/stride,a<=(length-8)/stride,
            lambda v:Implies(v,16+8*a<=length),'forget count word')

def prove():
    cov()
    profile()
    encoding()

def encoding():
    path='cjprof/hprof'
    parser=Body(path,'Profile.parse')
    writer=Body('cjprof/sample_writer','ProfileWriter.write')
    parser.need('c.limit = end','case 13 =>','let period = c.number(4); let count = c.count()',
                'let n = c.number(4); let trace = c.number(4)','if (c.pos != end)','c.limit = outerLimit')
    prefix,stride=map(int,writer.match(r'out.big\(UInt64\((\d+)\+stacks.size\*(\d+)\)').groups())
    n,remaining=Ints('entries remaining')
    stop=parser.expr(r'if \((count > \(c.limit-c.pos\)/8)\)',{'count':n,'c.limit-c.pos':remaining})
    dom=And(n>=0,n<2**32,nonneg(remaining))
    parser.check('sample_count_guard_exact_capacity',dom,Not(stop),n<=remaining/4,
                 lambda v:v==(n*stride<=remaining),'check one word per pair')
    parser.check('sample_record_exact_payload_consumption',dom,And(Not(stop),8*n==remaining),
                 Not(stop),lambda v:v==(prefix+stride*n==8+remaining),'allow trailing bytes')
    prev=BitVec('prev',64)
    amount=ZeroExt(32,BitVec('amount',32))
    bound=BitVecVal(U64,64)
    parser.need('entries[trace] = if (prev > UInt64.Max - n) { UInt64.Max } else { prev + n }')
    def add(x,y):
        return If(UGT(x,bound-y),bound,x+y)
    result=add(prev,amount)
    exact=ZeroExt(1,prev)+ZeroExt(1,amount)
    parser.check('sample_unsigned_saturation',[],result,prev+amount,
                 lambda v:ZeroExt(1,v)==If(UGT(exact,U64),BitVecVal(U64,65),exact),'wrap at 64 bits')
    parser.check('sample_unsigned_monotonicity',[],result,If(prev>bound-amount,bound,prev+amount),
                 lambda v:And(UGE(v,prev),ULE(v-prev,amount)),'use signed comparison')
    rd=Body(path,'Cursor.number')
    wr=Body('cjprof/sample_writer','big')
    shift=rd.num(r'value << (\d+)')
    width=wr.num(r'i\*(\d+)')
    mask=wr.num(r'& (\d+)')
    rd.need('for (b in take(n))','| UInt64(b)')
    wr.need('var i=n;while(i>0){i--;bytes.add(UInt8(')
    def codec(value,indices):
        result=BitVecVal(0,64)
        for i in indices:
            byte=Extract(7,0,LShR(value,i*width)&mask)
            result=(result<<shift)|ZeroExt(56,byte)
        return result
    wr.check('wire_big_endian_timestamp_roundtrip',[],codec(prev,reversed(range(8))),codec(prev,range(8)),
             lambda v:v==prev,'emit low byte first')
    rd.check('wire_sample_counter_roundtrip',[],codec(amount,reversed(range(4))),codec(amount,reversed(range(3))),
             lambda v:v==amount,'read three bytes')
    f=Body(path,'Cursor.take')
    p,t=Ints('pos limit')
    deny=f.expr(r'if \((n < .+?)\)',{'n':n,'limit':t,'pos':p})
    f.need('bytes[pos..pos+n]','pos += n')
    f.check('profile_read_cursor_no_overflow',And(nonneg(p,t),p<=t),deny,Or(n<0,n>t),
            lambda v:Implies(Not(v),And(p+n>=p,p+n<=t,p+n<=MAX)),'use absolute limit')
    f=Body(path,'Cursor.recordEnd')
    deny=f.expr(r'if \((length .+?)\) \{',{'length':n,'UInt64(limit - pos)':t-p})
    f.need('return pos + Int64(length)')
    f.check('profile_record_length_narrowing',And(nonneg(p,t),p<=t,n>=0,n<=U64),deny,n%(2**63)>t-p,
            lambda v:Implies(Not(v),And(n<=MAX,p+n<=t)),'narrow length before comparison')
