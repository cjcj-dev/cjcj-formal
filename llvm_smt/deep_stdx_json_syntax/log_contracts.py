from core import *
from stream_contracts import writer
L='log/log_level.cj'
G='log/logger.cj'
H='log/logger_holder.cj'
C='logger/common_logger.cj'
T='logger/text_logger.cj'

def build():
    writer(T,'text_writer')
    threshold,level,other=BitVecs('threshold level other',32)
    levels={name:int(val,0) for name,val in re.findall(r'LogLevel\("(\w+)", (.*?)\)',source(L)[0])}
    fn=Fn(G,'enabled','this.level <= level')
    Fn(L,'LogLevel.<=','this.value <= rhs.value')
    fn.prove('log_threshold',True,(threshold<=level)==(SignExt(1,level)-SignExt(1,threshold)>=0),
             (threshold<level)==(SignExt(1,level)-SignExt(1,threshold)>=0),
             'signed threshold inclusive even at Int32 extrema','make threshold exclusive')
    fn=Fn(L,'compare','this.value.compare(rhs.value)')
    order=If(level<other,-1,If(level==other,0,1))
    fn.prove('log_order',And(level<=threshold,threshold<=other),order<=0,level-other<=0,
             'comparison transitive over signed levels','compare by overflow-prone subtraction')
    for place,severity in enumerate(['TRACE','DEBUG','INFO','WARN','ERROR','FATAL']):
        fn=Fn(G,severity.lower(),which=1)
        value=levels[rx(r'this.log\(LogLevel\.(\w+)',fn)]
        Fn(G,'Logger.log','if (this.enabled(level))','message(), attrs',which=1)
        cutoffs=[levels[k] for k in ['ALL','TRACE','DEBUG','INFO','WARN','ERROR','FATAL','OFF']]
        selected=Int('cutoffIndex')
        bound=Sum(*[If(selected==j,v,0) for j,v in enumerate(cutoffs)])
        fn.prove('log_lazy_'+severity.lower(),And(selected>=0,selected<len(cutoffs)),
                 (bound<=value)==(selected<=place+1),(bound<value)==(selected<=place+1),
                 'lazy callback evaluated exactly at enabled severity ranks','exclude same threshold')
    first,second=Bools('closedAtEntry closedInLock')
    fn=Fn(C,'CommonLogger.log','if (isClosed()) { return }','synchronized(_state.ioLock) { if (_state.closed.load()) { return }')
    fn.prove('logger_close_race',Implies(first,second),And(Not(first),Not(second))==Not(second),
             Not(first)==Not(second),'under monotone close, locked recheck excludes post-close dispatch','remove inner closed check')
    fn=Fn(C,'CommonLogger.close','synchronized(_state.ioLock)','compareAndSwap(false, true)','_state.output.flush()')
    # Two callers passing the fast check, ordered by lock acquisition.
    race=Bool('anotherCloseWon')
    win1=Not(race)
    win2=Not(Or(race,win1))
    fn.prove('logger_once_flush',True,If(win1,1,0)+If(win2,1,0)==If(race,0,1),
             If(win1,1,0)+1==If(race,0,1),'two close calls add at most one flush after CAS','second caller flushes unconditionally')
    fn=Fn(H,'withAttrs','synchronized(globalMtx) { match (holderRef.load())','loggerHolderList.add(nh)')
    attrs=Int('attributes')
    fn.prove('logger_register_race',And(attrs>0,Implies(first,second)),And(Not(first),Not(second))==Not(second),
             Not(first)==Not(second),'new holder registered only if still unbound under mutex','omit synchronized reload')
    fn=Fn('log/log_record.cj','clone','message, attrs.clone()')
    old=Array('values',IntSort(),IntSort())
    i,j,v=Ints('slot probe newValue')
    cloned=Array('snapshot',IntSort(),IntSort())
    fn.prove('log_snapshot',cloned==old,cloned[j]==old[j],Store(old,i,v)[j]==old[j],
             'shallow snapshot slots independent of later caller writes','alias caller attribute array')
    fn=Fn(C,'withAttrs','let nl = this.clone() nl._attrs.add(all: attrs)')
    Fn(C,'clone','_attrs.toArray()')
    p,q,r=Ints('parent child record')
    fn.prove('logger_field_order',And(p>=0,q>=0,r>=0,j>=0,j<r),p+(q+j)==(p+q)+j,
             q+j==(p+q)+j,'chained attributes preserve incoming record suffix index','discard inherited prefix')
    fn=Fn(T,'matches','second == sec && offset == zone && !prefix.isEmpty()','prefix = ""')
    ready,zone,sec=Bools('cached sameZone sameSecond')
    hit=And(sec,zone,ready)
    fn.prove('logger_timestamp_cache',True,Not(hit)==Or(Not(ready),Not(zone),Not(sec)),
             Not(And(sec,ready))==Or(Not(ready),Not(zone),Not(sec)),'rebuild timestamp on zone change or missing prefix','ignore zone')
    fn=Fn(T,'writeText','while (nanos != 0)','nanos %= divisor','divisor /= 10')
    base=num(r'var divisor = (\d+)',fn)
    # Unroll all nine decimal places with trailing-zero suppression.
    nanos=Int('nanos')
    left=nanos
    valid=[]
    for exp in range(9):
        div=base//10**exp
        valid.append(Implies(left!=0,And(left/div>=0,left/div<=9)))
        left=left%div
    fn.prove('logger_fraction_digits',And(nanos>=0,nanos<10**9),And(*valid,left==0),nanos/(base//10)<=9,
             'each digit is decimal and loop stops before zero divisor','skip first divisor')
    fn=Fn('logger/str_ext.cj','quotedReplace','raw[start..i]','start = i + 1','raw[start..]')
    fn.prove('logger_escape_partition',And(p>=0,i>=p,i<q),i-p+1+q-(i+1)==q-p,i-p+1+q-i==q-p,
             'clean prefix, escaped octet and suffix partition remaining input','copy escaped byte again')
    fn=Fn(T,'writeKey','if (stack.size > 1)',"bo.writeByte(b':')","bo.writeByte(b'=')")
    split=num(r'stack.size > (\d+)',fn)
    fn.prove('logger_key_separator',p>=1,If(p>split,58,61)==If(p==1,61,58),If(p>=split,58,61)==If(p==1,61,58),
             'outer attributes use equal and nested keys use colon','format root as nested object')
    fn=Fn('log/log_value.cj','writeLogObject','w.startObject()','w.writeKey(k) w.writeValue(v)','w.endObject()')
    keyCount=fn.count('w.writeKey(')
    valueCount=fn.count('w.writeValue(')
    fn.prove('log_object_balance',And(i>=0,p==q),p+i*keyCount==q+i*valueCount,p+i*keyCount==q,
             'arbitrary entry loop leaves no unmatched key','drop value emission')
