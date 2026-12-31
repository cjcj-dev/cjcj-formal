from core import *

def prove():
    path='hle/tool/type_parser'
    r,pos,n,k,num,d=Ints('rune pos size consumed num d')
    a=Body(path,'isAlpha')
    b=Body(path,'isDigit')
    def classify(f):
        return f.expr(r'return (.+) \}$',{'c':r,**{f"r'{x}'":IntVal(ord(x)) for x in 'azAZ09'}})
    alpha,digit=classify(a),classify(b)
    a.check('ascii_identifier_case_symmetry',And(r>=65,r<=90),substitute(alpha,(r,r+32)),
            substitute(alpha,(r,r+33)),lambda v:v==alpha,'shift by 33')
    b.check('decimal_class_exact_digit_value',nonneg(r),digit,And(r>=48,r<57),
            lambda v:v==And(r-48>=0,r-48<10),'exclude last digit')
    f=Body(path,'Scanner.skipWhite')
    f.need('while (pos < s.size &&','pos++')
    white=[ord(bytes(x,'ascii').decode('unicode_escape')) for x in re.findall(r"s\[pos\] == r'(.+?)'",f.body)]
    skip=And(pos<n,Or([r==v for v in white]))
    f.check('whitespace_progress_within_input',And(nonneg(pos,n),pos<=n),If(skip,pos+1,pos),
            If(And(pos<=n,r==32),pos+1,pos),lambda v:And(v<=n,v>=pos),'advance at EOF')
    f.check('linebreaks_skipped_without_token_loss',And(nonneg(pos,n),pos<n),skip,And(skip,r!=13),
            lambda v:v==Or(r==32,r==9,r==10,r==13),'omit carriage return')
    f=Body(path,'Scanner.peek')
    f.need('skipWhite()','let save = pos','let result = nextToken()','pos = save','result')
    eos=f.expr(r'if \((pos .+? s.size)\)',{'pos':pos,'s.size':n})
    # pos is the cursor after leading whitespace, k the successful token length.
    # A following consume must have the same endpoint as a consume without peek.
    saved=pos
    after=If(eos,n,saved)
    f.check('lookahead_nonconsuming',And(nonneg(pos,k,n),pos+k<=n,Implies(pos<n,k>0)),
            If(eos,n,after+k),If(eos,n,pos+2*k),
            lambda v:And(v<=n,v-pos==k),'do not restore cursor')
    f=Body(path,'Scanner.nextToken')
    f.need('if (pos >= s.size) { return EOS }','let c = s[pos]','case isAlpha(c) || c == r\'_\'',
           'case isDigit(c)','num = num *','pos++','while (isDigit(s[pos]))')
    radix=f.num(r'num = num \* (\d+)')
    digitval=f.match(r"UInt32\(r'(.)'\)")[1]
    update=num*radix+r-ord(digitval)
    safe=And(nonneg(num),digit,num<=(MAX-(r-48))/10)
    f.check('numeric_literal_prefix_recovery',safe,update,num*radix+r-47,
            lambda v:And(v/10==num,v%10==r-48),'subtract wrong rune base')
    f.check('numeric_literal_safe_step',safe,update,num*(radix+1)+r-48,
            lambda v:And(v>=num,v<=MAX),'increase decimal multiplier')
    punct=re.findall(r"case c == r'(.)' => pos\+\+ (\w+)",f.body)
    delta=IntVal(0)
    for ch,tag in punct:
        delta=If(r==ord(ch),{'Open':1,'Close':-1,'DOT':0}[tag],delta)
    f.check('delimiter_depth_balance',Or(r==40,r==41),delta,Abs(delta),
            lambda v:v+substitute(delta,(r,81-r))==0,'classify close as open')
    f=Body(path,'TypeParser.parseTypeRef')
    isarray=Bool('arrayName')
    vector=f.expr(r'if \((nameStr .+?)\)',{'nameStr == "Array"':isarray,'args.size':n})
    f.need('TsArray(args[0])','else if (args.size > 0)','TsTypeRef(nameStr, args)')
    f.check('array_lowering_preserves_arity',nonneg(n),vector,And(isarray,n>0),
            lambda v:Implies(v,And(n>0,n-1==0)),'lower any nonempty array application')
    f=Body(path,'TypeParser.parseType')
    ua,ia=map(int,re.findall(r'if \(args.size > (\d+)\)',f.body))
    isunion=Bool('union')
    f.check('union_intersection_nonempty',nonneg(n),If(isunion,n>ua,n>ia),
            If(isunion,n>=ua,n>ia),lambda v:v==(n>=1),'accept empty union')
    types=re.findall(r'case Identifier\("(\w+)"\) => (Ts\w+) (?=case)',f.body)
    constructors={name:i for i,name in enumerate(sorted({t for _,t in types}))}
    def dispatch(idx):
        result=IntVal(-1)
        for i,(_,tag) in enumerate(types):
            result=If(idx==i,constructors[tag],result)
        return result
    domain=And(n>=0,k>=0,n<len(types),k<len(types))
    f.check('primitive_type_dispatch_injective',domain,dispatch(n),dispatch(If(n==0,1,n)),
            lambda v:(v==dispatch(k))==(n==k),'merge first two tags')
