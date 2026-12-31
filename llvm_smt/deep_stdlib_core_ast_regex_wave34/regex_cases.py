"""BytePattern automaton and PCRE2 interface. Engine-returned pairs are a contract."""
from engine import *

R='regex/regex'
T='regex/matcher'
D='regex/match_data'
C='regex/native/regex_match.c'
cfg={k:int(v) for k,v in re.findall(r'#define CJ_REGEX_(\w+) \((\d+)\)','\n'.join(read(C)[0]))}
i,n,k,s,e,p,q,h,t=Ints('i n k start end prefix q h t')
x=BitVec('ch',8)
b=Body(R,63)
isword=b.e(b.get('return (.*?) }'),('25','26'),b=x)
def interval(l,r):
    return And(UGE(x,ord(l)),ULE(x,ord(r)))
b.prove('word_class','wrapping folded intervals equal ordered ASCII letter digit underscore ranges',
        'extend alphabet through bracket',BoolVal(True),isword==Or(interval('a','z'),interval('A','Z'),interval('0','9'),x==95))
b=Body(R,75).need('if (dot)','length--','length -= 2','repeatByte = pattern[length]')
star=b.e('length >= 2',('2','1'),length=n)
b.prove('star_atom','postfix star can only read a preceding byte','accept standalone star',
        And(n>=1,star),span(n-b.num(r'length -= (\d+)'),n))
bad=b.e('length == 0 || length > 16',('>','>='),length=p)
b.prove('scanner_states','literal scanner has one through sixteen consuming states','reject maximum prefix',p>=0,
        Not(bad)==And(p>=1,p<=16))
b=Body(R,123)
state=And(p>=1,p<=16,span(s,n),i>=1,i<=p,e==s+i,e<=n)
advance=b.e('i < prefix.size && end < input.size',('i <','i <='),i=i,end=e,**{'prefix.size':p,'input.size':n})
b.prove('dfa_step','prefix transition bounds both reads and preserves consumed distance','allow accepting state to read',
        And(state,advance),And(span(i,p),span(e,n),i+1<=p,(e+1)-s==i+1))
retry=b.e('start + 1',('+','-'),start=s)
b.need('cursor = start + 1 continue')
b.prove('nfa_restart','failed candidate makes progress without skipping an overlapping start','retreat on mismatch',
        And(state,q>=0,q<=s),And(retry>q,retry<=e,retry<=n,retry==s+1))
b.need('var end = start + 1','while (end < input.size && wordByte(input[end])) { end++ }')
end0=s+b.branch('var end = start + 1',1,0)
b.prove('word_plus','first word byte establishes positive lower bound and in-range end','initialize empty word',
        span(s,n),And(end0>s,end0<=n))
b.need('while (end < input.size && input[end] == repeatByte) { end++ }')
step=b.e('end < input.size',('<','<='),end=e,**{'input.size':n})
b.prove('repeat_star','greedy star maintains zero-to-remaining repetition bound','iterate at EOF',
        And(state,i==p,step),And(e+1-s-p>0,e+1-s-p<=n-s-p))
lf=Bool('is_lf')
dotbad=Or(b.e('end == input.size',('==','>'),end=e,**{'input.size':n}),lf)
b.need('if (dot) { end++ }')
b.prove('dot_extent','successful dot consumes exactly one available non-LF byte','accept end of input',
        And(state,i==p,Not(dotbad)),And(e+1<=n,e+1-s==p+1,Not(lf)))
accept=b.e('i != prefix.size',('!=','>'),i=i,**{'prefix.size':p})
b.prove('literal_accept','successful literal ends exactly after all prefix states','allow incomplete prefix',
        And(state,Not(accept)),And(window(s,e,n),e-s==p))
b=Body(R,164).need('cursor = pos.end')
stop=b.e('pos.end > end',('>','>='),end=t,**{'pos.end':e})
b.prove('count_region','successful count consumes a positive contained match including exact limit','stop one match early',
        And(window(q,s,n),s<e,e<=n,span(q,t+1),t<=n),Not(stop)==And(e>q,e<=t))
b=Body(R,190)
slots=b.num(r'VArray<Position, \$(\d+)>')
push=b.e('used < spans.size',('<','<='),used=i,**{'spans.size':slots})
b.prove('find_stack','sparse span writes stay inside inline buffer','overfill inline buffer',And(i>=0,push),span(i,slots))
b=Body(R,709).need('return end','let next = end + 1')
nxt=If(b.e('position.start != end',('!=','=='),end=e,**{'position.start':s}),e,e+1)
b.prove('empty_progress','byte mode always advances beyond previous cursor up to EOF sentinel','invert zero-width test',
        And(window(s,e,n),q>=0,q<=s),And(nxt>q,nxt<=n+1,(nxt>n)==And(e==n,s==e)))
b=Body(R,732)
skip=b.e('(input[next] & 0xC0) == 0x80',('0xC0','0x80'),**{'input[next]':x})
b.prove('utf_next','UTF advancement skips exactly continuation bytes','skip every non-ASCII byte',
        span(i,n),skip==interval(chr(128),chr(191)))
b=Body(T,262)
reject=Or(*[b.e(g,('>','>=') if j==2 else None,beginIndex=s,endIndex=e,**{'input.size':n})
            for j,g in enumerate(re.findall(r'if \((.*?)\) \{ throw',b.text))])
b.prove('set_region','region validation includes empty intervals and excludes reversed ones','reject empty regions',
        n>=0,Not(reject)==window(s,e,n))
b=Body(T,68)
within=b.e('this.begin <= position.start && this.end >= position.end',('&&','||'),
           **{'this.begin':p,'this.end':q,'position.start':s,'position.end':e})
b.prove('match_region','ordered accepted spans are contained by both region limits','require only one boundary',
        And(window(p,q,n),s<=e,within),And(window(s,e,n),e-s<=q-p))
b=Body(D,83).need('if (group == 0) { return whole }','positions.getOrThrow()[group]')
bad=b.e('group < 0 || group >= pairCount',('>=','>'),group=i,pairCount=k)
b.prove('group_index','nonzero capture lookup with positions present is strictly inside table','admit pairCount',
        And(k>0,i!=0),Not(bad)==And(i>=1,i<=k-1))
b=Body(D,48)
uncaptured=b.e('position.start == UNCAPTURED_GROUP_INDEX || position.end == UNCAPTURED_GROUP_INDEX',
               ('||','&&'),UNCAPTURED_GROUP_INDEX=-1,**{'position.start':s,'position.end':e})
b.prove('absent_group','either sentinel suppresses slicing even for partially missing pair','test both sentinels together',
        And(s>=-1,e>=-1),Not(uncaptured)==And(s>=0,e>=0))
b=Body(D,21).need('this.start = Int64(start)','this.end = Int64(end)')
a,z=BitVecs('native_start native_end',64)
end64=changed(z,SignExt(32,Extract(31,0,z)))
b.prove('capture_conversion','ordered native offsets through maximum String length stay ordered signed Int64',
        'narrow end through signed Int32',And(ULE(a,z),ULE(z,U32)),And(a>=0,a<=end64,end64<=U32))
b=Body(R,420)
cap=b.num(r'VArray<UIntNative, \$(\d+)>')
small=b.e('rc <= 64',('64','65'),rc=k)
b.prove('capture_stack','inline pair reads fit both words and position slot','use stack for 65 pairs',
        And(small,span(i,k),k<=t),And(span(2*i,cap),span(2*i+1,cap),span(i,t)))
length=b.e('2 * rc',('2','1'),rc=k)
b.need('for (i in 0..rc2)','heapOvec[2 * i + 1]')
b.prove('capture_retry','deterministic heap retry fits when second count does not exceed requested pairs',
        'allocate only one word per pair',And(k>64,k<=t,h<=k,span(i,h)),And(span(2*i+1,length),span(i,t)))
# A symbolic selected pair from an arbitrary, ordered PCRE2 ovector.
vec=Array('ovec',IntSort(),IntSort())
a0=b.e('2 * i',i=i)
a1=b.e('2 * i + 1',('+ 1','- 1'),i=i)
b.prove('capture_order','copy preserves 0 <= start <= end <= len for participating PCRE2 groups','take previous end',
        And(span(i,k),k<=64,k<=t,window(vec[2*i],vec[2*i+1],n)),window(vec[a0],vec[a1],n))
b=Body(R,327)
hi,lo=BitVecs('hi lo',8)
index=b.e('(high << 8) | low',('8','7'),high=ZeroExt(8,hi),low=ZeroExt(8,lo))
b.prove('named_group','name-table index decodes two big-endian bytes','shift high byte by seven',
        BoolVal(True),index==Concat(hi,lo))
b=Body(C,748).need('(uint32_t)rc <= outPairs ? (uint32_t)rc : outPairs','copyPairs * 2u')
pairs=If(k<=t,k,changed(t,k))
b.prove('native_copy','successful ovector copy bounded by source and caller capacities','ignore caller capacity',
        And(k>0,k<2**31,t>0,t<=U32),And(pairs>0,2*pairs<=2*t,2*pairs<=2*k))
b=Body(C,818)
limit=cfg['BATCH_SIZE']
capacity=If(b.e('limit > 0 && limit < CJ_REGEX_BATCH_SIZE',('&&','||'),limit=k,CJ_REGEX_BATCH_SIZE=limit),k,limit)
b.prove('batch_index','all batched writes fit static span array','weaken clamp conjunction',
        And(i>=0,b.e('count < capacity',count=i,capacity=capacity)),span(i,limit))
b=Body(C,798).need('if (offset == length) { return PCRE2_UNSET; }','++offset;')
sentinel=2**64-1
advance=If(e==n,changed(sentinel,e),e+1)
b.prove('native_eof','empty native match terminates or advances without wrapping','return unchanged cursor at EOF',
        And(e>=0,e<=n,n<=U32),Or(advance==sentinel,And(advance>e,advance<=n)))
b=Body(T,160)
delta=b.e('replacement.size - (position.end - position.start)',('- (','+ ('),
          **{'replacement.size':k,'position.end':e,'position.start':s})
b.prove('replacement','rebased prefix plus replacement plus suffix equals new allocation size',
        'add consumed match instead of subtracting it',And(window(s,e,n),k>=0,s+q>=0),
        n+q+delta==(s+q)+k+(n-e))
b=Body(C,370)
b.need('if (needed == 0) { needed = 1; }','needed < CJ_REGEX_TLS_OVEC_INIT ? CJ_REGEX_TLS_OVEC_INIT : needed')
init=cfg['TLS_OVEC_INIT']
upper=cfg['TLS_OVEC_MAX']
cap=If(k<init,init,changed(k,init))
b.prove('tls_capacity','fresh cached ovector holds requested pairs without exceeding TLS ceiling',
        'allocate initial capacity for larger requests',And(k>=1,k<=upper),And(cap>=k,cap<=upper))
