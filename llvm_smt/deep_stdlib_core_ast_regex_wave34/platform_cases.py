"""Environment representation and subprocess boundary invariants."""
from engine import *
E='env/env'
P='process/process'
S='process/sub_process'
n,k,i,v,r,t=Ints('n keylen i v rune t')
eq,nul,vnul,fail,empty=Bools('equals nul vnul fail empty')
b=Body(E,113)
valid=b.e('!key.isEmpty() && !key.contains("=")',('&&','||'),**{'key.isEmpty()':k==0,"key.contains('=')":eq})
b.prove('key','environment key has a nonempty unambiguous name','accept either name condition',
        And(k>=0,Implies(eq,k>0)),valid==And(k>0,Not(eq)))
b=Body(E,117).need('if (!isValidEnvKey(key)) { Int32(-1) } else { nativeSetEnv')
reject=b.e('key.contains(NULL_BYTE) || value.contains(NULL_BYTE)',('||','&&'),
           **{'key.contains(NULL_BYTE)':nul,'value.contains(NULL_BYTE)':vnul})
b.prove('set_cstring','both native inputs are untruncated on set','reject only two embedded NULs',
        And(k>0,Not(eq),Not(reject)),And(Not(nul),Not(vnul)))
b=Body(E,138).need('Int32(-1)','nativeRemoveEnv(ck.value)')
errno=If(b.e('!isValidEnvKey(key)',('!',''),**{'isValidEnvKey(key)':And(k>0,Not(eq))}),-1,v)
b.prove('remove','successful removal requires valid key and native success','reverse validity branch',
        And(k>=0,Not(nul)),Not(b.e('errno != 0',errno=errno))==And(k>0,Not(eq),v==0))
b=Body(E,251).need('envItem.indexOf("=")','envItem[..spiltIndex]')
start=b.e('spiltIndex + 1',('1','2'),spiltIndex=i)
b.prove('entry_split','first equals separates two complete fields including empty value','discard another byte',
        span(i,n),And(start<=n,i+1+(n-start)==n))
b=Body(E,235).need('while (!val.isNull()) { arrList.add(val.toString()) index++ val = unsafe { cpointer.read(index) }')
b.prove('sentinel','a non-null element advances no further than terminating null slot','skip next slot',
        span(i,n),And(i+changed(1,2)<=n,i+changed(1,2)>i))
b=Body(P,1169)
invalid=b.e(b.get(r'if \((.*?)\) \{'),('||','&&'),
            **{"envEntry[0].contains('\\x00')":nul,"envEntry[0].contains('=')":eq,"envEntry[1].contains('\\x00')":vnul})
b.prove('snapshot','accepted process entries preserve key delimiter and NUL-free fields','allow key with only one invalid character',
        Not(invalid),Not(Or(eq,nul,vnul)))
b=Body(P,574)
cut,wide,narrow=b.get(r"r >= r'\\u\{(\w+)\}'\) \{ (\d+) \} else \{ (\d+) \}")
units=If(r>=int(cut,16),changed(int(wide),1),int(narrow))
scalar=And(r>=0,r<=0x10ffff,Or(r<0xd800,r>0xdfff))
b.prove('utf16','supplementary runes add one surrogate pair','count one unit per rune',scalar,units==1+If(r/65536>0,1,0))
b=Body(P,609)
limit=2**15-1
assert 'CMD_LINE_MAX_UNITS: Int64 = Int64(Int16.Max)' in '\n'.join(read(P+'.cj')[0])
bad=b.e('length >= CMD_LINE_MAX_UNITS',('>=','>'),length=n,CMD_LINE_MAX_UNITS=limit)
b.prove('command_limit','successful escaped length leaves one UTF-16 terminator','allow full buffer without NUL',
        n>=0,Not(bad)==(n+1<=limit))
b=Body(P,752)
runs=re.findall(r'while \(i < (.*?)\) \{',b.text)
quote=b.e(runs[0],('2','1'),slashCount=k)+1
tail=b.e(runs[-1],('2','1'),slashCount=k)
b.prove('quote','odd backslash run decodes to original run plus literal quote','skip slash doubling',
        And(k>=0,k<=U32),And(quote%2==1,quote/2==k))
b.prove('trailing','even trailing backslashes preserve final quote as delimiter','leave trailing slashes undoubled',
        And(k>=0,k<=U32),And(tail%2==0,tail/2==k))
b=Body(S,383).need('return UInt32.Max - 1','return UInt32(millis)')
cut=U32-b.num(r'Int64\(UInt32.Max\) - (\d+)')
ms=If(t>=cut,changed(cut,U32),t)
b.prove('timeout','finite nonnegative wait never becomes INFINITE','saturate to reserved sentinel',
        And(t>=0,t<=I64),And(span(ms,U32),ms<=t,Or(ms==t,ms==U32-1)))
b=Body(S,214).need('if (process._waitReaped) { return }','process.terminate(force: true)')
stop=Or(empty,b.e('probeResult == 1',('==','!='),probeResult=i),b.e('probeResult < 0',probeResult=i))
b.prove('reap','only an unreaped live probe reaches forced termination','invert exited probe',
        And(i>=-1,i<=1),Not(stop)==And(Not(empty),i==0))
b=Body('process/process_utils',204)
size=b.num(r'tempSize: Int64 = (\d+)')
written=If(b.e('readLen <= 0',readLen=i),0,If(b.e('readLen == tempSize',('==','<='),readLen=i,tempSize=size),size,i))
b.prove('partial_read','partial read appends only initialized prefix and EOF appends nothing','write stale buffer tail',
        i<=size,written==If(i>0,i,0))
