"""Precedence climbing, recovery ranks and contextual token splitting."""
from engine import *
K="lex/Tokens"
P="parse/Parser"
U="parse/ParserUtils"
E="parse/ParseExpr"
index=body(K,"TokenKindIndex")
ids={k:int(v) for k,v in re.findall(r'TokenKind\.(\w+) => (\d+)',index)}
arr=list(map(int,re.findall(r'(\d+)u8',group(r'TOKEN_TO_OPERATOR_PRECEDENCE: Array<UInt8> = \[([^]]+)',source(K)))))
prec=body(K,"TokenPrecedence").need("TOKEN_TO_OPERATOR_PRECEDENCE[TokenKindIndex(kind)]")
body(E,"Precedence").need("return TokenPrecedence(kind)")
expr=body(E,"ParseExpr","preT:").need("preP > curP","preP == curP","CheckLeftExpression(preT, base, tok)",
   "!(preT.Begin().IsZero() && Precedence(tok.kind) == INVALID_PRECEDENCE)","ParseExprWithRightExprOrType(base, tok, ek)")
body(E,"ParseExprWithRightExprOrType").need("SkipExprOperator()","ParseExpr(tok, ek: ek)")
right=re.findall(r'tok.kind != TokenKind\.(\w+)',expr.split("CheckLeftExpression")[1])
non=body("parse/ParserDiag","IsNoneAssociative")
nonRanks=[arr[ids[x]] for x in re.findall(r'prec == Precedence\(TokenKind\.(\w+)\)',non)]
body(E,"CheckLeftExpression").need("IsNoneAssociative(tok.kind) && !base.hasBroken","DiagNoneAssociativeOp")
# Grammar ordering specification is separate from the numeric precedence table.
assignments=re.findall(r"TokenKind\.(\w+)",body(E,"IsAssignment"))
require(len(assignments)==14,assignments)
groups=[" ".join(assignments),"PIPELINE COMPOSITION","COALESCING","OR","AND","BITOR","BITXOR",
        "BITAND","EQUAL NOTEQ","LT LE GT GE IS AS","RANGEOP CLOSEDRANGEOP","LSHIFT RSHIFT","ADD SUB","MUL DIV MOD","EXP"]
ranks={op:r for r,g in enumerate(groups) for op in g.split()}
prev=B("priorToken",8)
prior=table(prev,[(ids[k],arr[ids[k]]) for k in ranks],-1)
rank=table(prev,[(ids[k],v) for k,v in ranks.items()],-1)
active=choice(prev,[ids[k] for k in ranks])
# Outcomes: 0 reduce, 1 bind to right, 2 reduce and diagnose a nonassociative chain.
for k,r in ranks.items():
    cur=arr[ids[k]]
    def action(value):
        equal=1 if k in right else 2 if value in nonRanks else 0
        return If(prior>value,0,If(prior==value,equal,1))
    spec=If(rank<r,1,If(rank>r,0,1 if k in ("EXP","COALESCING") else 2 if r in (0,8,9,10) else 0))
    alt=arr[ids[groups[0 if r else -1].split()[0]]]
    vc(expr,"precedence_"+k,active,action(cur)!=spec,action(alt)!=spec,
       k+" binding and diagnostic against every prior operator","replace current table rank with "+str(alt))
tok=I("enumVariant")
values=list(ids.values())
lookup=table(tok,enumerate(values),-1)
vc(prec,"precedence_index",And(tok>=0,tok<len(ids)),Or(lookup<0,lookup>=len(arr)),
   Or(lookup<0,lookup>=len(ids)-1),"every declared kind indexes precedence table","truncate table before final kind")
# Equal-rank right nesting is included in the full symbolic grammar matrix.
# Rank = remaining logical non-END tokens. A held lookahead counts as one.
# Peek consumes through first nontrivia token. Next discards that slot and
# possibly more trivia. A paired skip can land on END but cannot move backwards.
nextfn=body(P,"Next").need("PeekView()","lexer.NextView()","lookView.kind = TokenKind.SENTINEL")
peek=body(P,"PeekView").need("case TokenKind.SENTINEL => ()","case _ => return lookView","lookView = lexer.NextView()")
body("lex/Lexer","NextView").need("lookAheadCache.remove(at: 0)")
common=body(U,"ConsumeCommon").need("if (Seeing(TokenKind.END)) { return (false, resultFlag) }",
                                  "SkipPairedBrackets() skipNL = false Next() return (true, resultFlag)")
i,e,t,j=Ints("index eof trivia afterPair")
held,sync=Bools("held synchronized")
dom=And(i>=0,i<e,t>=0,i+1+t<=e)
def rank_bad(n): return Or(e-n<0,e-n>=e-i)
clears=nextfn.count("lookView.kind = TokenKind.SENTINEL")
vc(nextfn,"next_rank",dom,rank_bad(i+If(held,clears,1)+t),rank_bad(i+If(held,0,1)+t),
   "consuming held or fresh lookahead decreases remaining tokens","retain held lookahead")
vc(peek,"trivia_rank",dom,rank_bad(i+peek.count("lookView = lexer.NextView()")),rank_bad(i),
   "comment and newline scan consumes a lexer slot per iteration","read same slot twice")
scan=And(i>=0,i<=j,j<=e,Not(sync))
step=If(j==e,j,j+common.count("Next()"))
vc(common,"panic_progress",And(scan,i<e),rank_bad(step),rank_bad(j),
   "strict progress including nested skip to EOF","delete unconditional Next")
for name,signature,tag in [("ConsumeUntil","","token"),("ConsumeUntilAny","kinds:","set"),
                           ("ConsumeUntilAny","functor:","predicate"),("ConsumeUntilDeclOrNL","","decl_nl")]:
    b=body(U,name,signature).need("let consumeResult = ConsumeCommon(flag)","if (!consumeResult[0]) { break }")
    # continue bit is the first projection, second is newline history.
    history=Bool("newlineHistory")
    idx=int(b.get(r'if \(!consumeResult\[(\d)\]\)'))
    branches=[i!=e,history]
    vc(b,"panic_"+tag,scan,And(branches[idx],rank_bad(step)),And(branches[1-idx],rank_bad(step)),
       "unsynchronized "+tag+" back edge decreases nonnegative token rank","branch on newline history instead of progress")
decl=body(U,"ConsumeUntilDecl","kind:").need("Seeing(TokenKind.END)) { break } SkipPairedBrackets() Next()")
vc(decl,"panic_decl",scan,And(i<e,rank_bad(If(j==e,j,j+decl.count("Next()")))),And(i<e,rank_bad(j)),
   "declaration recovery consumes or exits","omit Next after bracket skip")
paired=body(U,"SkipPairedBrackets")
pairs=re.findall(r'Seeing\(TokenKind\.(\w+)\)\) \{ (Next\(\) )?ConsumeUntil\(TokenKind\.(\w+), targetTokenConsumed: false',paired)
require(len(pairs)==3,pairs)
inverse=body(U,"LookupMatchingOpenBracket")
for opening,advance,ending in pairs:
    back=inverse.get(r'kind == TokenKind\.'+ending+r'\) \{ return TokenKind\.(\w+)')
    vc(paired,"panic_"+opening,dom,Or(rank_bad(i+int(bool(advance))),ids[back]!=ids[opening]),
       rank_bad(i),"recursive "+ending+" recovery has matching opener and smaller rank","recurse before consuming opener")
attempt=body(U,"TryConsumeUntilAny").need("while (location > 0) { Next() PeekView() location--")
vc(attempt,"panic_nearby",And(dom,t>0),Or(t-1<0,t-1>=t,i+1>e),Or(t+1<0,t+1>=t,i+1>e),
   "nearby recovery advances with decreasing distance","increment distance")
br=body(U,"CanMatchBracketInStack").need("while (bracketsStack.size > bracketIndex)","remove(at: bracketIndex)")
vc(br,"panic_unwind",And(i>=0,e>=0),And(e>i,Or(e-1<i,e-1>=e)),And(e>=i,e-1<i),
   "stack unwind stops at matched depth","include exhausted stack")

split=body("lex/Lexer","ScanFromTokens").need("splitTokenOffset++","splitTokenOffset == fragmentCount",
    "curToken = TokenId(curToken.raw + 1)","splitTokenOffset == fragmentCount - 1","begin + 1")
long,n,m=split.get(r'fragmentCount: Int64 = if \(token.kind == TokenKind\.(\w+)\) \{ (\d+) \} else \{ (\d+)')
assign=re.findall(r'token.kind == TokenKind\.(\w+)',split.split("let isAssign =")[1].split("&&")[0])
comb=body(U,"CombinedKind")
rules=[(re.findall(r'TokenKind\.(\w+)',seq),out) for seq,out in re.findall(
    r'SeeingCombinator\(\[([^]]+)\]\)\) \{ return TokenKind\.(\w+)',comb)]
require(len(rules)==4,rules)
skip=body(U,"SkipAmbiguousToken").need("while (index < consumed) { Next() index++")
special,x,y=skip.get(r'case TokenKind\.(\w+) => (\d+) case _ => (\d+)')
tokens=re.findall(r'"([^"]*)"',source(K).split("let TOKENS: Array<String> = [")[1].split("\n]")[0])
body(K,"Len").need("TOKENS[TokenKindIndex(tokenKind)].size")
body(E,"SkipExprOperator").need("var skipCount = Len(combined)","while (skipCount > 0) { Next() skipCount--")
def emit(out,count,index):
    return If(out=="COALESCING",ids["QUEST"],If(And(out in assign,index==count-1),ids["ASSIGN"],ids["GT"]))
for seq,out in rules:
    count=int(n if long==out else m)
    actual=emit(out,count,i)
    expected=table(i,enumerate([ids[a] for a in seq]),-1)
    # Composition also preserves absolute positions and token cursor.
    def fragment_bad(reset):
        advanced=If(i+1==reset,1,0)
        return Or(actual!=expected,advanced!=If(i==len(seq)-1,1,0),j+i+1>e)
    vc(split,"fragment_"+out,And(i>=0,i<len(seq),j>=0,j+len(seq)<=e),
       fragment_bad(count),fragment_bad(count-1),"component kind and logical cursor agree with parser","reset one fragment early")
    consumed=int(x if out==special else y)
    specLen=len(tokens[ids[out]])
    # Compare both skip loop invariants at an arbitrary intermediate cursor.
    vc(skip,"consume_"+out,And(i>=0,i+len(seq)<=e,t>=0,t<specLen),
       Or(t>=consumed,i+t+1>e,i+consumed!=i+specLen),
       Or(t>=consumed-1,i+t+1>e,i+consumed-1!=i+specLen),
       "both skip loops consume exactly the split spelling","leave trailing fragment")
def combine(rules):
    result=-1
    for seq,out in reversed(rules):
        result=If(And(*[a==ids[b] for a,b in zip(look,seq)]),ids[out],result)
    return result
look=Ints("first second third")
vc(comb,"shift_longest",And(look[0]==ids["GT"],look[1]==ids["GT"],look[2]==ids["ASSIGN"]),
   combine(rules)!=ids["RSHIFT_ASSIGN"],combine(rules[::-1])!=ids["RSHIFT_ASSIGN"],
   "prefer shift-assignment over shift prefix","reverse combination priority")
ad=body(U,"SeeingCombinator").need("token.Begin().line != previous.Begin().line ||",
   "token.Begin().column != previous.Begin().column + 1","ahead[index - 1]")
adj=[i==j,e==t+int(ad.get(r'previous.Begin\(\).column \+ (\d+)'))]
for a,f in enumerate(["line","column"]):
    bad=Or(i!=j,e-t!=1)
    vc(ad,"combine_"+f,And(i>0,j>0,t>0,e>0),And(*adj,bad),And(*drop(adj,a),bad),
       "only adjacent single-line pieces combine","ignore "+f)
gt=body("lex/Lexer","ScanSymbolGreaterThan").need("if (splitAmbiguousToken) { return } ReadUTF8Char()")
args=body("parse/ParseAtom","ParseTypeArguments","ek:").need("if (!Skip(TokenKind.GT) && !out.isEmpty())")
one=body(P,"Skip").need("if (Seeing(kind)) { Next() return true")
# For a nonempty nested type argument list, consume exactly one GT per
# enclosing frame. A third '=' token, if present, belongs to the caller.
shiftAssign=Bool("hasAssign")
fragmentCount=If(shiftAssign,int(n),int(m))
def piece(k):
    return If(k>=fragmentCount,ids["END"],If(shiftAssign,emit("RSHIFT_ASSIGN",int(n),k),emit("RSHIFT",int(m),k)))
def generic_error(inner):
    j=If(piece(IntVal(0))==ids["GT"],inner,0)
    last=j+If(piece(j)==ids["GT"],one.count("Next()"),0)
    return Or(piece(j)!=ids["GT"],last!=2,If(shiftAssign,piece(last)!=ids["ASSIGN"],piece(last)!=ids["END"]))
vc(args,"generic_double_close",T,generic_error(one.count("Next()")),generic_error(2),
   "two generic frames leave assignment or END intact","combine shift at inner close")
second,third=Ints("secondByte thirdByte")
gt.need("currentChar == Int64(b'>')","currentChar == Int64(b'=')","Back()")
extra=If(second==62,If(third==61,2,1),If(second==61,1,0))
enabled=Bool("splitEnabled")
vc(gt,"generic_lex",And(enabled,second==62,third>=0,third<128),
   i+1+If(enabled,gt.split("return")[0].count("ReadUTF8Char()"),extra)>i+1,
   i+1+extra>i+1,"split mode leaves second angle bracket unread","fall through to greedy scan")
