"""Finite dispatch machines extracted from Cangjie match arms."""
from core import *

def tokens():
    return re.findall(r'^\s*\| (\w+)',SRC['token_equal'].split('public operator')[0],re.M)

@model
def token_equal(c):
    arms=re.findall(r'case (\w+) => match \(right\) \{\s*case (\w+) => true\s*case _ => false\s*\}',c.s)
    names=tokens()
    require(len(names)==len(arms)==168 and set(dict(arms))==set(names) and 'case _ => false' in c.s,'enum')
    x,y=Ints('left right')
    actions=[(names.index(k),names.index(v)) for k,v in arms]
    expect=And(x==y,between(x,0,167))
    def accepts(a):
        return And(y>=0,lookup(x,a)==y)
    c.proof('nested match is identity on all declared pairs and rejects unknowns',True,
            accepts(actions)==expect,('alias DOT to COMMA',accepts([(0,1),*actions[1:]])==expect))

@model
def token_display(c):
    a=re.findall(r'case (\w+) => "(\w+)"',c.s)
    require(a.pop()==('_','INVALID_TOKENKIND'),'display default')
    c.table(a,{k:'AT_EXCLAMATION' if k=='AT_EXCL' else k for k in tokens()},168,
            'INVALID_TOKENKIND','INVALID_TOKENKIND')

@model
def wire_kind(c):
    nums={int(i):k.replace('_','') for k,i in re.findall(r'case TokenKind\.(\w+) => return (\d+)',SRC['token_equal'])}
    ids=[*range(8,28),*range(30,44),*range(53,57),59,60,93,*range(118,133)]
    a=[(int(k),v.upper()) for k,v in re.findall(r'case (\d+) .*?=> SyntaxNodeKind\.(\w+)Token',c.s)]
    require('case _ => SyntaxNodeKind.Invalid' in c.s,'wire fallback')
    c.table(a,{i:nums[i] for i in ids},56,keys={i:i for i in ids},pre=between(Int('tag'),0,65535))

@model
def severity(c):
    mandatory=set('G_CHK_01 G_CHK_02 G_CHK_03 G_CHK_04 G_CLS_01 G_CON_01 G_CON_02 G_CON_03 G_DCL_02 G_ENU_01 G_ERR_02 G_ERR_04 G_EXP_03 G_FIO_01 G_FMT_01 G_FUN_02 G_OTH_01 G_OTH_02 G_OTH_03 G_SEC_01 G_SER_01 G_SER_02 G_SER_03 G_SYN_01 G_TYP_03 P_01 P_02 P_03'.split())
    msgs=re.findall(r'case "(\w+)" => tr',SRC[c.name].split('func diagnosticLevel')[0])
    exceptions={'G_CHK_04_untrusted_regular_expressions_dynamical_regex',
                'G_CLS_01_increase_the_accessibility_of_the_function_01',
                'G_CLS_01_increase_the_accessibility_of_the_function_02'}
    expected={k:'MANDATORY' for k in msgs if k not in exceptions and
              '_'.join(k.split('_')[:2 if k.startswith('P_') else 3]) in mandatory}
    require('case _ => "SUGGESTIONS"' in c.s,'severity')
    c.table(re.findall(r'case "(\w+)" => "(\w+)"',c.s),expected,53,'SUGGESTIONS','SUGGESTIONS')

@model
def lex_state(c):
    names=re.findall(r'\| (LEX\w+)',SRC[c.name].split('public func value')[0])
    # PARTIALTIME was assigned the last code despite its position near DATETIME.
    names.append(names.pop(names.index('LEXPARTIALTIME')))
    c.table([(k,int(v)) for k,v in re.findall(r'case (\w+) => (\d+)',c.s)],dict(zip(names,range(43))),43)

def attrs():
    return re.findall(r'^\s*(\w+)\s*(?:\||$)',SRC['attr_next'].split('internal enum Attribute')[1].split('/**')[0],re.M)

@model
def attr_next(c):
    names=attrs()
    a=re.findall(r'case (\w+)\s*=> (\w+)',c.s)
    c.table(a,dict(zip(names,names[1:]+names[-1:])),46)
    state=names[0]
    visited=[]
    for _ in range(46):
        visited.append(state)
        state=dict(a)[state]
    require(visited==names and state=='AttrEnd','successor walk')
    print('  46 states, end absorbing')

@model
def attr_index(c):
    size=int(re.search(r'ATTR_SIZE: UInt64 = (\d+)',SRC[c.name])[1])
    a=[(k,int(v)) for k,v in re.findall(r'case (\w+)\s*=> (\d+)',c.s.replace('ATTR_SIZE',str(size)))]
    c.table(a,dict(zip(attrs(),[0,*range(44),64])),46)
    i,j=Ints('i j')
    c.proof('real bit positions distinct and bounded',And(between(i,1,44),between(j,1,44),i!=j),
            And(i-1!=j-1,between(i-1,0,size-1)))

@model
def attr_display(c):
    a=[(k.strip(),v) for ks,v in re.findall(r'case ([\w |]+)=> "(\w+)"',c.s) for k in ks.split('|')]
    special=dict(AttrBegin='UNKNOWN',AttrEnd='UNKNOWN',Const='compileTimeVal',
                 GenericInstantiated='generic_instantiated',SkipAnalysis='skip_analysis')
    c.table(a,{k:special.get(k,k[:1].lower()+k[1:]) for k in attrs()},46)

@model
def visitor(c):
    arms=re.findall(r'case (\w+): (\w+) => (return|visit\w+)(?:\(\s*(\w+)\))?',c.s)
    names=[k for _,k,_,_ in arms]
    require('case _ => throw' in c.s and all(v==w or k=='Comment' for v,k,_,w in arms),'visitor arguments')
    c.table([(k,h) for _,k,h,_ in arms],{k:'return' if k=='Comment' else 'visit'+k for k in names},100)
    parents={}
    for f in ('package','expr'):
        src=(ROOT/REPOS['stdx']/f'src/stdx/syntax/{f}.cj').read_text()
        parents.update(re.findall(r'class (\w+) <: (\w+)',src))
    # Runtime type tests use the first matching supertype in source order.
    x,comments,done,children=Ints('kind comments done children')
    order=[(Or(x==i,*[x==names.index(k) for k,b in parents.items() if b==t and k in names]),i)
           for i,t in enumerate(names)]
    chosen=choose(*order,-1)
    hidden=['ImportMulti','ImportSingle','LitConstRuneExpr','LitConstStrExpr']
    fallback=[(names.index(k),names.index(parents[k])) for k in hidden]
    spec=lookup(x,fallback,x)
    c.proof('first applicable type including four shadowed arms',between(x,0,99),chosen==spec)
    c.proof('comments walked before dispatch',And(comments>=0,between(done,0,comments)),
            If(done<comments,done+1,done)<=comments,('walk past last comment',done+1<=comments))
    # Test a prospective order with all four specific arms before their base types.
    specific=[pair for pair in order if names[pair[1]] in hidden]
    reordered=choose(*specific,*order,-1)
    c.proof('subclass-first order reaches the specific visitor',between(x,0,99),reordered==x)
    for k in ('ImportMulti','LitConstStrExpr'):
        index=names.index(k)
        seen=If(chosen==index,children,0)
        c.finding(k+' selected '+parents[k],And(x==index,children==1,seen!=children),
                  tag=x,handler=chosen,required=children,visited=seen)

@model
def nonterminal(c):
    alias=dict(PrimitiveType='AtomicType',ValuedLiteral='ValuedLitConstExpr',PackageSpec='PackageHeader',
               ImportSpec='ImportList',RuneLiteral='LitConstRuneExpr',UnitLiteral='UnitLitConstExpr',
               TryExpr='TryCatch',QualifiedType='CompositeType',RefType='CompositeType',OptionType='PrefixType',
               ArrayLiteral='ArrayLiteralExpr',TupleLiteral='TupleLiteralExpr',RefExpr='SymbolRef')
    for k in 'LineStringLiteral MultiLineStringLiteral MultiLineRawStringLiteral'.split():
        alias[k]='StringLitConstExpr'
    a=[(k,h) for ks,h in re.findall(r'case ((?:SyntaxNodeKind\.\w+[\s|]*)+)=> trans(\w+)\(\s*node, startPos, parent\)',c.s)
       for k in re.findall(r'SyntaxNodeKind\.(\w+)',ks)]
    require('case _ =>' in c.s and 'fail(' in c.s and 'None' in c.s,'unsupported')
    c.table(a,{k:alias.get(k,k) for k,_ in a},103)

@model
def flat_expr(c):
    alias=dict(LIT_CONST_EXPR='LitConst',LAMBDA_EXPR='Lambda',TOKEN_PART='QuoteTokenExpr',
               LET_PATTERN_DESTRUCTOR='LetPattern')
    a=[]
    for tag,fn,wrapper,extra in re.findall(r'case SyntaxFormat_AnyExpr.AnyExpr_(\w+) => trans(\w+)\(\s*SyntaxFormat_(\w+)\(table.bytes, off\)([^)]*)\)',c.s):
        a.append((tag,(fn,wrapper,''.join(extra.split()))))
    def target(k):
        name=''.join(s.title() for s in k.split('_'))
        return (alias.get(k,name),name,'' if k=='PRIMITIVE_TYPE_EXPR' else
                ',preChildren'+(',isInterpol:isInterpol' if k=='LIT_CONST_EXPR' else ''))
    require('case _ => throw UnsupportedException' in c.s,'expr default')
    c.table(a,{k:target(k) for k,_ in a},40)
    p,o=Ints('position offset')
    c.proof('UInt32 addition in valid table bounds',And(between(o,0,65535),p>=0,p+o<2**32),
            And(p+o>=p,(p+o)%2**32==p+o))

@model
def const_type(c):
    groups={
        'Types.BoolType':'IsExpr','asExpr.shiftType':'AsExpr','constExprType':'ParenExpr',
        'literalType':'LitConstExpr','blockType':'Block SynchronizedExpr','ifType':'IfExpr',
        'matchType':'MatchExpr','conv.targetType':'TypeConvExpr','typeByKeyword':'PrimitiveTypeExpr',
        'arrayType':'ArrayLiteral','tupleType':'TupleLiteral','rangeType':'RangeExpr',
        'subscriptExpr':'SubscriptExpr','Types.TokensType':'QuoteExpr QuoteToken','v.vArrayType':'VArrayExpr',
        'callType':'CallExpr','memberAccess':'MemberAccess RefExpr','Types.NothingType':'ThrowExpr JumpExpr',
        'Types.UnitType':'ForInExpr WhileExpr DoWhileExpr IncOrDecExpr','spawnType':'SpawnExpr',
        'binaryType':'BinaryExpr','unaryType':'UnaryExpr','lambdaType':'LambdaExpr',
        'visitReturn+Types.NothingType':'ReturnExpr','assign+Types.UnitType':'AssignExpr',
        'blockType/Types.UnitType':'TryExpr'}
    a=[]
    for k,v in re.findall(r'case \w+: (\w+) =>\s*(.*?)(?=\s*case )',c.s,re.S):
        calls=re.findall(r'\b(?:Types\.\w+|blockType|visitReturn|assign)\b',v)
        a.append((k,'/'.join(calls) if k=='TryExpr' else '+'.join(calls) if len(calls)>1 else v.split('(')[0]))
    require('case _ => None' in c.s,'unknown expr')
    c.table(a,{k:fn for fn,ks in groups.items() for k in ks.split()},33)
    resources,block=Ints('resources blockType')
    c.proof('try with resources yields Unit even for unresolved block',resources>=0,
            If(resources==0,block,0)==If(resources>0,0,block),
            ('always propagate block',block==If(resources>0,0,block)))

