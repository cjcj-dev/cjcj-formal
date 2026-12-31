"""Structural extraction of local CFGs, indexed loops and value transfers."""
import re
from syntax import Skip, var, val, relation, TYPE, CMP


def entry(s,i,b):
    # The event is the actual first instruction at the successor, not a
    # synthetic 'true'/'false' result. Identify exits and calls by value/site.
    if i>=b or s.w[i]=='}':
        return 'join'
    j=s.stop(i,b)
    if s.w[i] in ('if','while','for','match','switch') and s.w[i+1]=='(':
        j=min(j,s.p.get(i+1,i+1)+1)
    text=' '.join(s.w[i:j])
    if not text:
        raise Skip()
    return text


def cases(s,i):
    w=s.w
    a,b,l,r,n=s.block(i)
    if a>=b or l>=r:
        raise Skip()
    if w[i]=='match':
        starts=[j for j in s.top(l,r) if w[j]=='case']+[r]
        if len(starts)<3:
            raise Skip()
        arms=[]
        for k,j in enumerate(starts[:-1][:8]):
            end=starts[k+1]
            q=next((h for h in s.top(j+1,end) if w[h]=='=>'),None)
            if not q or q+1>=end:
                raise Skip()
            event=entry(s,q+1,end)
            if w[j+1]=='_':
                return arms,event
            pat=None
            for u,v in s.split(j+1,q,'|'):
                if u>=v or 'where' in w[u:v]:
                    raise Skip()
                if '(' in w[u:v] or w[u]=='None':
                    g=var('pattern('+s.text(a,b)+','+s.text(u,v)+')','b')
                else:
                    t=s.hint(a,b) or s.hint(u,v) or ('i64' if w[u][0].isdigit() else 'ref')
                    g=relation('==',s.expr(a,b,t),s.expr(u,v,t))
                pat=g if pat is None else relation('||',pat,g)
            arms.append([pat,event])
        # A non-exhaustive slice dispatches to the remaining alternatives.
        if len(arms)==len(starts)-1:
            tail=arms.pop()[1]
        else:
            tail='remaining cases'
        return arms,tail

    arms=[]
    while True:
        a,b,l,r,n=s.block(i)
        if a>=b or l>=r:
            raise Skip()
        if w[i]=='for':
            semi=list(s.split(a,b,';'))
            if len(semi)==3 and semi[1][0]<semi[1][1]:
                guard=s.guard(*semi[1])
            else:
                sep=':' if s.native else 'in'
                j=next((j for j in s.top(a,b) if w[j]==sep),None)
                if j is None or 'where' in w[j:b] or '..=' in w[j:b] or '..' in w[j:b]:
                    raise Skip()
                it=s.text(j+1,b)
                # One iteration at an arbitrary iterator state.
                guard=relation('!=',var('cursor('+it+')','ref'),var('end('+it+')','ref')) if s.native else var('next('+it+').Some','b')
        else:
            guard=s.guard(a,b)
        arms.append([guard,entry(s,l,r)])
        if w[i]!='if':
            return arms,entry(s,n,s.end)
        if w[n]=='else':
            if w[n+1]=='if' and len(arms)<4:
                i=n+1
                continue
            if w[n+1]=='{':
                return arms,entry(s,n+2,s.p[n+1])
            return arms,entry(s,n+1,s.end)
        # An unconditional exit in this arm makes the next test conditional
        # on failure of every guard collected so far.
        if w[l] in ('return','throw','continue','break') and w[n]=='if' and len(arms)<4:
            i=n
            continue
        return arms,entry(s,n,s.end)


def range_loop(s,i):
    a,b,l,r,n=s.block(i)
    w=s.w
    if w[a+1]!='in' or w[a+2]!='0' or w[a+3]!='..' or ':' in w[a:b] or 'where' in w[a:b]:
        raise Skip()
    it=w[a]
    end=s.text(a+4,b)
    if not re.fullmatch(r'[\w.]+(?:\(\))?',end):
        raise Skip()
    t=s.hint(a+4,b) or 'i64'
    if t[0] not in 'ui':
        t='i64'
    access=None
    for j in range(l,r):
        if w[j:j+3]==['[',it,']'] and w[j-1]+'.size'==end:
            access=w[j-1]+'['+it+']'
            break
        if w[j]=='DeclarationIdAt' and end.endswith('.len') and s.text(j+1,s.p.get(j+1,j)+1)=='('+end[:-4]+','+it+')':
            access=s.text(j,s.p[j+1]+1)
            break
    if it=='_' or l==r:
        raise Skip()
    return ['range',i,it,var(end,t),access or '',entry(s,l,r)]


def option(s,i):
    w=s.w
    a,b,l,r,n=s.block(i)
    if w[i]!='if' or l==r:
        raise Skip()
    # Discharge an actual Option precondition on a short-circuit RHS,
    # within a Some arm or immediately after an early None exit.
    obj=w[a]
    if not re.fullmatch(r'\w+',obj) or w[a+1]!='.' or w[a+3:a+5]!=['(',')']:
        raise Skip()
    method=w[a+2]
    if method not in ('isSome','isNone'):
        raise Skip()
    positive=method=='isSome'
    unwrap=[obj,'.','getOrThrow','(',')']
    if a+5<b and w[a+5]==('&&' if positive else '||') and w[a+6:a+11]==unwrap:
        edge='rhs'
    elif a+5==b and positive and w[l:l+5]==unwrap:
        edge='then'
    elif a+5==b and not positive and w[l] in ('return','throw','continue','break') and w[n:n+5]==unwrap:
        edge='after exit'
    else:
        raise Skip()
    return ['option',i,obj,s.guard(a,a+5),edge]


def coalesce(s,i):
    w=s.w
    j=i-1
    if w[j] in (')',']'):
        j=s.p[j]-1
    while j>=3 and w[j-1]=='.':
        j-=2
        if w[j] in (')',']'):
            j=s.p[j]-1
    if j<1 or not re.fullmatch(r'\w+',w[j]) or i+1>=s.end:
        raise Skip()
    if w[j-1] not in ('=','return','{','(',':','[',',','=>'):
        raise Skip()
    end=next((k for k in s.top(i+1,s.end) if w[k] in (')',']','}',',',';')),s.end)
    if end<=i+1:
        raise Skip()
    return ['coalesce',i,s.text(j,i),entry(s,i+1,end)]


def transfer(s):
    w=s.w
    a,b=1,s.end
    if s.row['kind']=='prop' and w[1:5]==['get','(',')','{']:
        a,b=5,s.p[4]
    if a>=b:
        raise Skip()
    writes=[]
    if s.row['kind']=='init':
        j=a
        while j<b and w[j:j+2]==['this','.'] and w[j+3]=='=':
            k=s.stop(j+4,b)
            if k<=j+4 or w[j+4:k]!=[w[j+2]]:
                break
            writes.append([w[j+2],s.expr(j+4,k)])
            j=k+int(w[k]==';')
        if writes:
            return ['fields',a,'this',writes]
    # Simple returns and argument passing. Only use complete expressions.
    if w[b-1]==';':
        b-=1
    if w[a]=='return':
        a+=1
    if a>=b or w[a] in ('let','var','throw','if','match','for','while','try','do','switch','func'):
        raise Skip()
    b=min(b,s.stop(a,b))
    if a>=b or any(w[i] in ('=','++','--','?','??','{','+=','-=') for i in s.top(a,b)):
        raise Skip()
    if w[a]=='unsafe' or ('{' in w[a:b] and '=>' in w[a:b]):
        raise Skip()
    if w[b-1]==')' and (j:=s.p[b-1])>a and not TYPE.fullmatch(w[a]):
        callee=s.text(a,j)
        if re.fullmatch(r'[\w.`]+(?:<[\w.,]+>)?',callee) and j+1<b-1:
            slots=[]
            for k,(u,v) in enumerate(s.split(j+1,b-1,',')):
                name=str(k)
                if u+1<v and w[u+1]==':':
                    name=w[u]
                    u+=2
                if u>=v or ('<' in w[u:v])!=('>' in w[u:v]):
                    raise Skip()
                slots.append([name,s.expr(u,v)])
            return ['args',a,callee,slots]
    # Ignore fully opaque return expressions. A field projection, literal,
    # typed predicate, arithmetic expression or cast must be present.
    if s.native and w[a-1]!='return':
        raise Skip()
    if not s.native and w[a-1]!='return' and (s.ret=='ref' and s.row['signature'].endswith(': Unit') or b<s.end and w[b]!='}'):
        raise Skip()
    root=s.expr(a,b,s.ret)
    if root[0]=='input' and not re.fullmatch(r'\w+(?:\.\w+)*',root[2]):
        raise Skip()
    return ['result',a,s.ret,[['return',root]]]


def extract(s):
    w=s.w
    candidates=[(i,x) for i,x in enumerate(w[:-1]) if x in ('if','while','for','match') and w[i+1]=='(']
    for i,x in candidates:
        try:
            if x=='for' and not s.native:
                return range_loop(s,i)
            if x=='if' and 'getOrThrow' in w:
                return option(s,i)
        except Skip:
            pass
    for i,x in candidates:
        try:
            arms,tail=cases(s,i)
            if not arms or arms[0][0][0]=='const' or all(e==tail for g,e in arms):
                continue
            if any(len(e)>350 for g,e in arms) or len(tail)>350:
                continue
            return [x,i,arms,tail]
        except Skip:
            pass
    for i,x in enumerate(w):
        if x=='??':
            try:
                return coalesce(s,i)
            except Skip:
                pass
    return transfer(s)
