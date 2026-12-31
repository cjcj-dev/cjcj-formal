"""Selected source dispatch regions. Only well-formed patterns are accepted."""
from extract import Region, expr, num, var, Unsupported
from syntax import words, render, split

TAGS={"BuildScriptStep.==":["Pre","Post"],"MockSupport.==":["On","Off","RuntimeError"],
      "TaskResult.+":["Cached","Rebuild","Fatal"]}


def method(body):
    # A loop-head step, with the initial reject before the half-open range.
    if words(body)!=["if","()","{}","for","()","{}","return","true"]:
        raise Unsupported("method skeleton")
    loop=body[4].parts
    inner=body[5].parts
    if (words(loop)[:2]!=["i","in"] or ".." not in words(loop) or
        words(inner)!=["if","()","{}"] or
        any(words(n.parts)!=["return","false"] for n in (body[2],inner[2]))):
        raise Unsupported("method exits")
    k=words(loop).index("..")
    lo,hi=expr(loop[2:k]),expr(loop[k+1:])
    reg=Region("range-step")
    fail=reg.emit("reject",expr(body[1].parts),body[0].line)
    index=var("i")
    enter=reg.emit("compare",["&&",["!",fail],["&&",[">=",index,lo],["<",index,hi]]],loop[0].line)
    reg.emit("mismatch",["&&",enter,expr(inner[1].parts)],inner[0].line)
    return reg


def decision(key,body):
    if key=="MethodType.==":
        return method(body)
    if body[0].word=="return":
        body=body[1:]
    if words(body)!=["match","()","{}"]:
        raise Unsupported("match skeleton")
    reg=Region("match")
    subject=expr(body[1].parts)
    rules=[]
    tags=TAGS.get(key)
    for part in list(split(body[2].parts,"case"))[1:]:
        k=words(part).index("=>")
        pattern,action=part[:k],part[k+1:]
        value=expr(action)
        pat=render(pattern)
        if pat=="_":
            guard=num(1)
        elif tags:
            if subject[0]!="tuple" or len(subject)!=3:
                raise Unsupported("enum tuple")
            tests=[]
            for col,tag in zip(subject[1:],pat[1:-1].split(","),strict=True):
                if tag!="_":
                    tests.append(["==",col,num(tags.index(tag))])
            guard=tests[0] if len(tests)==1 else ["&&",*tests]
            if key=="TaskResult.+":
                value=num(tags.index(render(action)))
        elif pat.startswith('"'):
            guard=["==",subject,expr(pattern)]
        elif pat=="None":
            guard=["!",["present",subject]]
        elif pat=="Some(v)" and value==var("v"):
            guard=["present",subject]
            value=["payload",subject]
        else:
            raise Unsupported("pattern "+pat)
        rules.append((guard,value,part[0].line))
    # Chain SSA muxes back to front. The last case is the default only
    # for an explicit wildcard. The sentinel must be unreachable otherwise.
    result=num(255)
    for guard,value,line in reversed(rules):
        result=reg.emit("arm",value if guard==num(1) else ["choose",guard,value,result],line,False)
    reg.emit("return",result,body[0].line)
    return reg
