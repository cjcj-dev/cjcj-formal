"""SQL payload, option and connection reservation transitions."""
from engine import *

SQL='database/sql/'
T=SQL+'sql_data_type'
P=SQL+'resource_pool'
D=SQL+'pooled_datasource'

def values():
    # Reference-like payloads are opaque identity tokens. IEEE payloads use
    # their full bit patterns, so signed zero and NaN payloads remain distinct.
    widths={'Bool':1,'Int8':8,'Int16':16,'Int32':32,'Int64':64,'Float32':32,'Float64':64}
    present,prior=Bools('some wasSome')
    for row in source(T)[2]:
        if row['name']!='value':
            continue
        name=row['qualified'].split('.')[0]
        prop=Body(T,row['line'],'get() { return _value }','set(value) { _value = value }')
        optional,typ=capture(prop.text,r'prop value: (\??)([\w<>]+) {')
        nullable=name.startswith('SqlNullable')
        init=Body(T,row['line']-3,'init(v: '+optional+typ+')','_value = v')
        if nullable!=bool(optional):
            raise ValueError(name)
        w=widths.get(typ,64)
        old,v=BitVecs('old input',w)
        if nullable:
            def readback(t):
                arg=capture(t,r'set\(value\) { _value = (\w+)')
                tag,payload={'value':(present,v),'_value':(prior,old)}[arg]
                # Canonical Option key reserves zero for None and uses bit
                # w as a presence bit. Payload zero is still a valid Some.
                key=If(tag,Concat(BitVecVal(1,1),payload),BitVecVal(0,w+1))
                return And((key==0)==Not(present),Implies(present,Extract(w-1,0,key)==v))
            prop.pair(name.lower()+'_option_write','_value = value','_value = _value',True,readback)
        elif typ.startswith('Int'):
            n=BitVec('sql_integer',64)
            def constructor(t):
                width=int(capture(t,r'init\(v: Int(\d+)'))
                received=Extract(width-1,0,n)
                if 'v &' in t:
                    received=received & int(capture(t,r'v & (\d+)'))
                return SignExt(64-width,received)==n
            init.pair(name.lower()+'_signed_range','_value = v',f'_value = v & {(1<<(w-1))-1}',
                      bounds(n,-(1<<(w-1)),(1<<(w-1))-1),constructor)

def pool():
    n,m,i,limit,age=Ints('count maximum idle idleLimit age')
    closed,valid,discarded=Bools('closed valid discarded')
    for f,line,var,key in [(SQL+'pool_option',19,'maxIdleSize','idle_init'),
                           (SQL+'pool_option',19,'maxSize','max_init'),
                           (P,37,'value','max_set'),(P,72,'value','idle_set')]:
        b=Body(f,line,'Int32.Max')
        b.test('pool_'+key,var+' <= 0',var+' < 0',bounds(m,-MAX32-1,MAX32),
               lambda zero:And(bounds(If(zero,MAX32,m),1,MAX32),Implies(m>0,Not(zero))),**{var:m})
    domain=And(bounds(n,0,MAX32),bounds(m,1,MAX32),bounds(i,0,n))
    b=Body(P,37,'while (excess > 0)','excess--')
    b.test('pool_resize_excess','entryCount - newValue','entryCount + newValue',domain,
           lambda excess:Implies(excess>0,And(excess<=n,n-excess==m)),entryCount=n,newValue=m)
    b=Body(P,216,'entryCount++','return createEntry()')
    b.test('pool_acquire_reservation','idleEntry.size == 0 && entryCount < options.maxSize',
           'idleEntry.size == 0 && entryCount <= options.maxSize',domain,
           lambda create:Implies(create,And(n+1<=m,i==0)),idleEntry_size=i,entryCount=n,options_maxSize=m)
    b=Body(P,167,'entryCount++','if (valid) { return v }')
    b.test('pool_replace_invalid','entryCount >= options.maxSize','entryCount > options.maxSize',domain,
           lambda reject:Implies(Not(reject),n+1<=m),entryCount=n,options_maxSize=m)
    b.test('pool_reuse_live_only','v.isValid && !v.discarded','v.isValid || !v.discarded',True,
           lambda ok:Implies(ok,Not(Or(Not(valid),discarded))),v_isValid=valid,v_discarded=discarded)
    for line in (167,216,242,320):
        b=Body(P,line,'entryCount--')
        b.test('pool_decrement_floor_'+str(line),'entryCount > 0','entryCount >= 0',domain,
               lambda dec:bounds(If(dec,n-1,n),0,n),entryCount=n)
    b=Body(P,283,'idleEntry.tryAdd(entry)','entry.isIdle = true')
    b.test('pool_release_live_only','isclosed.load() || !entry.isValid || entry.discarded',
           'isclosed.load() || !entry.isValid',True,
           lambda drop:Implies(Not(drop),And(valid,Not(closed),Not(discarded))),
           isclosed=closed,entry_isValid=valid,entry_discarded=discarded)
    b.pair('pool_requeue_ceiling','idleEntry.size >=','idleEntry.size >',domain,
           lambda t:Implies(Not(scalar(capture(t,r'if \((entryCount > options.maxSize .*?)\) {').replace('Int64(options.maxSize)','options.maxSize'),
                entryCount=n,options_maxSize=m,idleEntry_size=i)),i+1<=m))
    sweep=Body(P,382,'Int32(list.size) >= maxIdleLimit')
    sweep.test('pool_idle_effective_limit','options.maxIdleSize < options.maxSize','options.maxIdleSize > options.maxSize',
               And(domain,bounds(limit,1,MAX32)),lambda lower:And(If(lower,limit,m)<=limit,If(lower,limit,m)<=m),
               options_maxIdleSize=limit,options_maxSize=m)
    sweep.test('pool_idle_expiry','idle > options.idleTimeout','idle < options.idleTimeout',And(age>=0,limit>0),
               lambda drop:Implies(Not(drop),age<=limit),idle=age,options_idleTimeout=limit)
    for f,line,label in [(P,357,'resource'),(D,191,'datasource')]:
        b=Body(f,line,'isclosed.compareAndSwap(false, true)')
        def close_once(t):
            old,new=capture(t,r'compareAndSwap\((\w+), (\w+)\)')
            first=closed==(old=='true')
            after=If(first,new=='true',closed)
            return And(after,Implies(closed,Not(first)),after!=(old=='true'))
        b.pair('pool_'+label+'_close_once','false, true','false, false',True,close_once)
    Body(D,159,'throw SqlException','pool.acquire(_connTimeout)').test('pool_closed_connect',
        'isclosed.load()','!isclosed.load()',True,lambda fail:Implies(Not(fail),Not(closed)),isclosed=closed)
    # Exceptional path across the callee's finally and both callers' catch.
    create=Body(P,242,'options.destructor(entry.value) } finally','entryCount--')
    def cleanup(fn,count):
        guard=capture(fn.text,r'if \((entryCount > 0)\) { entryCount--')
        return If(scalar(guard,entryCount=count),count-1,count)
    after=cleanup(create,n)
    caller=cleanup(Body(P,216,'catch (e: Exception)'),after)
    witness('pool_double_rollback',And(closed,n==2,caller<n-1),reserved=n,afterFinally=after,afterCatch=caller)
    close=Body(P,357,'idleEntry.tryRemove()','this.discard(v)')
    need(Body(D,191).text,'pool.close() datasource.close()')
    witness('pool_close_in_use',And(domain,n==1,i==0,m==2,n-i>0),live=n,idle=i,outstanding=n-i)
    witness('pool_idle_deferred',And(domain,n==2,m==2,limit==1,i==1,n<=m,i<m,i+1>limit),
            live=n,idle=i,maxSize=m,maxIdle=limit,afterRelease=i+1)

def verify():
    values()
    pool()
