"""Token cursors, ropes, literal encodings and precedence."""
from engine import *
from core import rune,canonical,encode,decode
T='ast/tokens'
C='ast/common'
K='ast/token_kind'
V='ast/totokens'
i,j,k,l,r,n,p,q,h=Ints('i j k left right n p q hashes')
b=Body(T,28)
bad=b.e('position >= data.size || position < 0',('>=','>'),position=i,**{'data.size':n})
b.prove('peek','peek succeeds exactly at readable positions including neither sentinel','admit past end',
        And(n>=0,i>=-1,i<=n),Not(bad)==span(i,n))
b=Body(T,44)
nextpos=If(b.e('position < data.size',position=i,**{'data.size':n}),b.e('position + 1',('1','2'),position=i),i)
b.prove('next','cursor advances from initial -1 through all tokens and saturates at EOF','skip alternate tokens',
        And(n>=0,i>=-1,i<=n),And(window(0,nextpos,n),(nextpos<n)==(i+1<n),Or(i==n,nextpos==i+1)))
b=Body(T,569)
total=b.e('leftChild.size + rightChild.size',('+','-'),**{'leftChild.size':l,'rightChild.size':r})
rope=And(l>=0,r>=0,n==l+r,n<=I64)
b.prove('concat_size','cached length gives exactly the disjoint union of child domains','subtract right size',
        rope,span(i,total)==Or(span(i,l),span(i-l,r)))
b=Body(T,589)
left=b.e('index < leftChildSize',('<','<='),index=i,leftChildSize=l)
local=b.e('index - leftChildSize',index=i,leftChildSize=l)
b.prove('concat_lookup','selection chooses a readable child even at the seam','include seam on left',
        And(rope,span(i,n)),If(left,span(i,l),And(span(local,r),local+l==i)))
b=Body(T,605)
ok=Not(b.e('start < 0 || end < start || end > size',('end <','end <='),start=i,end=j,size=n))
b.prove('slice_domain','normalized endpoints iff contained half-open interval','ban empty slice',rope,ok==window(i,j,n))
sliced=And(rope,window(i,j,n))
leftOnly=b.e('end <= leftChildSize',('<=','<= 1 +'),end=j,leftChildSize=l)
b.prove('slice_left','left-only branch fits in left buffer','include first right element',
        And(sliced,leftOnly),window(i,j,l))
lo=b.e('start - leftChildSize',('-','+'),start=i,leftChildSize=l)
hi=b.e('end - leftChildSize',end=j,leftChildSize=l)
b.prove('slice_right','rebased right interval has unchanged length','add seam to start',
        And(sliced,j>l,i>=l),And(window(lo,hi,r),hi-lo==j-i))
hi=b.e('end - leftChildSize',('end','end + 1'),end=j,leftChildSize=l)
b.need('leftChild[start..leftChildSize] + rightChild[0..(end - leftChildSize)]')
b.prove('slice_join','straddling split conserves length with two nonempty parts','include an extra right token',
        And(sliced,i<l,j>l),And(l-i+hi==j-i,hi>0,hi<=r))
b=Body(T,211).need('this[..index] + this[(index + 1)..]')
cut=b.e('index + 1',('1','0'),index=i)
b.prove('concat_remove','remove skips exactly target and preserves every other index','repeat removed token',
        And(span(i,n),span(p,n-1)),If(p<i,p,cut+p-i)==If(p>=i,p+1,p))
b=Body(T,643).need('rightChild = rightChild + tks','cachedSize += tks.size')
b.prove('concat_append','nonaliasing append restores cached sum','charge old right size instead of appended size',
        And(rope,p>=0,n+p<=I64),n+changed(p,r)==l+(r+p))
b=Body('ast/to_bytes',16)
v=BitVec('byte_length',32)
shift=b.num(r'n >> (\d+)')
parts=[]
u=v
for _ in range(b.num(r'i in 0\.\.(\d+)')):
    parts.append(Extract(7,0,u))
    u=changed(LShR(u,shift),LShR(u,shift-1))
b.prove('length_wire','little endian length round trips every UInt32','shift by seven between bytes',
        BoolVal(True),Concat(*reversed(parts))==v)
b=Body(T,89)
raw=Bool('raw')
# Skip token count, sum the fixed strides in one record. Last is conditional.
strides=list(map(int,re.findall(r'off = off \+ (\d+)',b.text)))[1:]
b.need('off = off + value.size','token.delimiterNum = getUInt16')
writer=Body('ast/token',179)
fields={a:int(z) for a,z in re.findall(r'let size_(\w+) = (\d+)',writer.text)}
expected=fields['kind']+fields['len']+n+12+fields['is_single']+If(raw,fields['delimiterNum'],0)
b.prove('record_cursor','record decoder advances by serialized token size including optional delimiter',
        'omit delimiter width',And(n>=0,n<=U32),sum(strides[:-1])+n+If(raw,changed(strides[-1],0),0)==expected)
b=Body(V,171)
for name,opening,closing in [('quoted',1,1),('multiline',4,3)]:
    a,z=map(int,b.get(r'charArray\[(\d+)\.\.\(charArray.size - (\d+)\)\]',0 if opening==4 else 1))
    bodylen=n-opening-closing
    b.prove(name+'_trim','rune-indexed '+name+' trim preserves arbitrary interior position','strip extra closing rune',
            And(bodylen>=0,span(i,bodylen)),And(span(a+i,n-changed(z,z+1)),a+i==opening+i))
b.need('let charArray = this.toRuneArray()','String(charArray[1..(charArray.size - 1)])')
# Incoming source is an ASCII quote, one arbitrary non-ASCII scalar, quote.
# Mutate the extracted end calculation to subtract one from the byte count.
for w in (2,3,4):
    end=b.e('charArray.size - 1',('charArray.size','byte_count'),byte_count=w+2,**{'charArray.size':3})
    b.prove(f'quoted_utf{w}','quoted non-ASCII scalar survives rune slicing and UTF-8 re-encoding',
            'substitute byte length for rune count',canonical(w,rune),
            And(end==2,decode(w,encode(w,rune))==rune))
b=Body(T,367)
b.need('out.append(runes[start]) out.append(runes[start + 1]) return start + 2')
code=Int('escape_code')
escapes=Body(C,315)
allowed=[ord(ast.literal_eval(a)) for a in re.findall(r"r('(?:\\.|[^'\\])*')",escapes.text)]
# Symbolic byte selected from a two-rune escape. The lexer consumes both.
read=If(i==0,92,code)
emitted=If(i==0,92,b.branch('out.append(runes[start + 1])',code,92))
b.prove('escape_verbatim','legal simple escapes retain both bytes across rendering','repeat slash instead of code',
        And(Or(*[code==a for a in allowed]),code!=117,span(i,2)),And(read==emitted,b.e('start + 2',start=p)==p+2))
slashes=b.text.count(r"out.append(r'\\')")
b.prove('trailing_slash','a trailing slash becomes one decoded slash with unescaped closer','emit only one slash',
        i>=0,And((2*i+changed(slashes,1))%2==0,(2*i+changed(slashes,1))/2==i+1))
b=Body(T,408)
b.need(r"else if (c == quoteMark) { out.append(r'\\') out.append(c)",r"out.append(if (c == r'\n') { r'n' } else { r'r' })")
out=If(code==10,changed(110,114),If(code==13,114,code))
decoded=If(out==110,10,If(out==114,13,out))
b.prove('escape_fallback','escape fallback round trips CR LF and delimiter quotes','emit r for newline',
        Or(code==10,code==13,code==34,code==39),decoded==code)
b=Body(C,328)
room=b.e('hexNum < 8',('<','<='),hexNum=h)
b.prove('unicode_digits','hex scan cannot exceed eight digits','allow ninth digit',
        And(h>=0,room),And(h+1>=1,h+1<=8))
rejected=b.e('hexNum == 0 || i >= runes.size',('>=','>'),hexNum=h,i=i,**{'runes.size':n})
b.prove('unicode_close','accepted closing brace follows nonempty digits and returns in bounds',
        'inspect at EOF',And(h>=0,i==p+1+h,p>=0,Not(rejected)),And(h>0,i+1<=n))
b=Body(C,210)
up=b.num(r'depth \+= (\d+)')
down=b.num(r'depth -= (\d+)')
depth=1+p-q
b.prove('hole_balance','one matching closing brace cancels one nested opening','consume two levels at close',
        And(p>=q,q>=0),And(depth+up-changed(down,2)==depth,depth-down>=0))
stop=b.e('depth == 0',('==','!='),depth=depth)
b.prove('hole_exit','successful interpolation exit closes exactly the initial and nested braces',
        'accept unfinished hole',And(p>=0,q>=0,q<=p+1),stop==(q==p+1))
b=Body(T,482)
need=b.num(r'maxRawStringRun\(tk.value, quoteRune\) \+ (\d+)')
delim=If(h>p+changed(need,0),h,p+changed(need,0))
b.need('if (Int64(tk.delimiterNum) > need) { Int64(tk.delimiterNum) } else { need }')
b.prove('raw_fence','chosen delimiter exceeds every internal quote-hash run','drop safety increment',
        And(p>=0,h>=0,h<=65535,i>=0,i<=p),And(delim>i,delim>=h))
b=Body(K,1041)
prec={name:int(z) for group,z in re.findall(r'case ([A-Z_ |]+) => (\d+)',b.text) for name in group.split(' | ')}
levels='PIPELINE COALESCING OR AND BITOR BITXOR BITAND EQUAL LT RANGEOP LSHIFT ADD MUL EXP NOT INCR DOT AT'.split()
rank=[If(i==u,changed(prec[a],prec['EXP']) if a=='MUL' else prec[a],0) for u,a in enumerate(levels)]
b.prove('precedence','every adjacent binding tier is strictly ordered','merge multiplicative and exponent tiers',
        span(i,len(levels)-1),Sum(rank)<Sum([If(i==u,prec[a],0) for u,a in enumerate(levels[1:])]))
b=Body('ast/exprs',4370)
tie=Bool('tie')
wrap=If(tie,b.e('innerExpr.precedence() <= thisExpr.precedence()',('<=','<'),**{'innerExpr.precedence()':i,'thisExpr.precedence()':j}),i<j)
b.prove('parenthesize','weaker operators always wrap and equal operators obey tie policy','ignore equal binding',
        And(span(i,19),span(j,19)),wrap==Or(i<j,And(tie,i==j)))
b.need('ret.append(Token(TokenKind.LPAREN)) ret.append(innerExpr.toTokens()) ret.append(Token(TokenKind.RPAREN))')
b.prove('paren_balance','wrapping balanced expression preserves surrounding depth','drop closing token',
        And(p>=0,q>=0),And(p+1+q>p,p+1-changed(1,0)==p))
b=Body('ast/exprs',184)
nonassoc=Body(K,1065).get(r'case (.*?) => true').split(' | ')
ops=list(prec)
op=Int('op')
env={'op_.kind':op,'EXP':ops.index('EXP'),'COALESCING':ops.index('COALESCING'),
     'op_.kind.isNonAssociative()':Or(*[op==ops.index(a) for a in nonassoc])}
lhs=b.e('op_.kind == EXP || op_.kind == COALESCING || op_.kind.isNonAssociative()',('||','&&'),**env)
rhs=Not(b.e('op_.kind == EXP || op_.kind == COALESCING',**env))
b.prove('binary_ties','equal precedence groups both comparison children and one associative child',
        'conjoin right-associative kinds',span(op,len(ops)),
        And(Or(lhs,rhs),And(lhs,rhs)==env['op_.kind.isNonAssociative()']))
b=Body(C,321)
hexchar=b.e(b.get(r'return (.*) }'),("r'F'","r'G'"),c=i)
# Case-folding a single ASCII nibble must yield a decimal or a..f.
fold=If(And(i>=65,i<=90),i+32,i)
b.prove('hex_ranges','Unicode escape accepts exactly the three ordered ASCII digit ranges','accept G as hexadecimal',
        And(i>=0,i<=0x10ffff),hexchar==Or(And(i>=48,i<58),And(fold>=97,fold<103)))
b=Body(V,154).need('delimiterNum++','prefix = "#" + prefix','suffix = suffix + "#"')
width=b.num(r'delimiterNum: UInt(\d+)')
counter=BitVec('counter',width)
b.prove('raw_count','within representable runs both fences grow with the unsigned delimiter field',
        'increment counter twice per hash',ULT(counter,2**width-1),
        ZeroExt(1,counter+changed(BitVecVal(1,width),BitVecVal(2,width)))+1==ZeroExt(1,counter)+2)
