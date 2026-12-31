"""Observational equality ignores payloads of None. Functions are arbitrary and pure."""
from engine import *

O='core/option'
I=IntSort()
x,y=Ints('x y')
p,q=Bools('p q')
o=(p,x)
unit=lambda v:(BoolVal(True),v)
none=(BoolVal(False),IntVal(0))
def eq(a,b):
    return And(a[0]==b[0],Implies(a[0],a[1]==b[1]))
f,g=[Function(name,I,I) for name in ('f','g')]
pred,other=[Function(name,I,BoolSort()) for name in ('pred','other')]
F=lambda z:(pred(z),f(z))
G=lambda z:(other(z),g(z))
any_input=BoolVal(True)
b=Body(O,127).need('case Some(v) => transform(v) case None => None')
def bind(a,fn,mut=False):
    r=fn(a[1])
    return choose(a[0],choose(M,none,r) if mut else r,none)
b.prove('bind_left','Some is a left identity for flatMap','drop successful transform',any_input,eq(bind(unit(x),F,True),F(x)))
b.prove('bind_right','Some is a right identity for flatMap','return Some on absent arm',any_input,
        eq(choose(p,unit(x),choose(M,unit(x),none)),o))
b.prove('bind_associative','flatMap reassociation preserves both presence and value','bypass inner transform',
        any_input,eq(bind(choose(M,o,bind(o,F)),G),bind(o,lambda v:bind(F(v),G))))
b=Body(O,112).need('case Some(v) => Some(transform(v)) case None => None')
def fmap(a,fn):
    return choose(a[0],unit(fn(a[1])),none)
b.prove('map_identity','identity preserves arbitrary options','exchange match arms',any_input,
        eq(fmap((changed(p,Not(p)),x),lambda v:v),o))
b.prove('map_composition','mapping twice equals composed map','skip outer transform',any_input,
        eq(fmap(fmap(o,f),lambda z:changed(g(z),z)),fmap(o,lambda z:g(f(z)))))
b=Body(O,119).need('let v = this ?? return None','if (predicate(v)) { return v } return None')
def filt(a,fn):
    return choose(And(a[0],fn(a[1])),a,none)
b.prove('filter_fusion','chained filters equal conjunction','negate second predicate',any_input,
        eq(filt(filt(o,pred),lambda v:changed(other(v),Not(other(v)))),filt(o,lambda z:And(pred(z),other(z)))))
b=Body(O,197).need('case Some(o) => o case None => None')
b.prove('join_bind','flatten after mapping an option-valued function equals flatMap','force inner presence',any_input,
        eq(choose(p,(changed(pred(x),BoolVal(True)),f(x)),none),bind(o,F)))
b=Body(O,71).need('case Some(v) => v case None => other()')
b.prove('default_naturality','total pure maps commute with mapped default','use default on present arm',any_input,
        If(p,changed(f(x),f(y)),f(y))==f(If(p,x,y)))
b=Body(O,151).need('case (None, None) => true case _ => false')
b.prove('option_equality','pattern equality agrees with observational equality','compare unequal values as equal',
        any_input,If(And(p,q),b.e('v1 == v2',('==','!='),v1=x,v2=y),And(Not(p),Not(q)))==eq(o,(q,y)))

# Result is private. The derived bind below sequences the Val arm of the
# dispatcher *before* Ex is wrapped. There is no Result.flatMap declaration.
r=Body('core/exclusive_scope',44)
dispatch=Body('core/exclusive_scope',23)
tags=re.findall(r'result = (\w+)\(',r.text)
arms=re.findall(r'case (\w+)\(\w\) => (.*?)(?= case | \})',dispatch.text)
assert tags==['Val','Ex','Err'] and [a for a,_ in arms]==tags
val,ex,err=map(tags.index,tags)
tag=Int('tag')
result=(tag,x)
valid=And(tag>=0,tag<3)
r.need('catch (e: Exception) { result = Ex(e) }','catch (e: Error) { result = Err(e) }')
recorded=If(tag==val,val,If(tag==ex,changed(ex,err),err))
r.prove('result_catch','captured failures remain distinguishable from each other and success','map Exception to Err',
        valid,And((recorded==err)==(tag==err),(recorded==ex)==(tag==ex)))
dispatch.need('case Val(v) => v','case Ex(e) => throw ExclusiveScopeException(e)','case Err(e) => throw e')
wrapped=Function('wrap',I,I)
payload=If(tag==ex,changed(wrapped(x),x),x)
dispatch.prove('result_dispatch','only the exception case wraps its payload','rethrow exception unchanged',valid,
               And(Implies(tag!=ex,payload==x),Implies(tag==ex,payload==wrapped(x))))
def pure(v): return (IntVal(val),v)
def Kleisli(fn,t):
    return lambda v:(t(v)%3,fn(v))
rf,rg=Kleisli(f,Function('ft',I,I)),Kleisli(g,Function('gt',I,I))
def seq(a,fn): return choose(a[0]==val,fn(a[1]),a)
def same(a,b): return And(a[0]==b[0],a[1]==b[1])
dispatch.prove('derived_result_left','derived Val sequencing has left identity','route Val into Err',
               any_input,same(seq((changed(val,err),x),rf),rf(x)))
dispatch.prove('derived_result_right','derived Val sequencing has right identity','collapse Err into Ex',
               valid,same(seq((If(tag==err,changed(err,ex),tag),x),pure),result))
dispatch.prove('derived_result_associative','derived sequencing preserves first failure under reassociation',
               'continue on Ex in outer dispatch',valid,
               same(seq(choose(And(M,tag==ex),pure(x),seq(result,rf)),rg),seq(result,lambda v:seq(rf(v),rg))))
