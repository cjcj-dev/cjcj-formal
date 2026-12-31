"""Verification regions of one symbol, strongest kind first.

Not emitted: iterator loops (no source predicate) and forwarding of one opaque
value. Their only available condition would be x == x.
"""
import re
from syntax import Skip, var, val, relation
from slices import cases, entry, range_loop, coalesce, transfer


def structured(n):
    return n[0]!='input'


def switch(s,i):
    w=s.w
    q=s.p[i+1]
    if w[q+1]!='{':
        raise Skip()
    a,b,l,r=i+2,q,q+2,s.p[q+1]
    marks=[]
    for j in s.top(l,r):
        if w[j] in ('case','default'):
            c=next((k for k in s.top(j+1,r) if w[k]==':'),None)
            if c is None:
                raise Skip()
            marks.append((j,c))
    arms=[]
    tail=None
    pending=None
    fall=False
    for n,(j,c) in enumerate(marks[:16]):
        t=s.hint(a,b) or 'ref'
        g=None
        if w[j]=='case':
            if w[j+1][0].isdigit() and t=='ref':
                t='i64'
            g=relation('==',s.expr(a,b,t),s.expr(j+1,c,t))
        if g is None:
            fall=True
        else:
            pending=g if pending is None else relation('||',pending,g)
        end=marks[n+1][0] if n+1<len(marks) else r
        if c+1>=end:
            continue
        e=entry(s,c+1,end)
        if fall:
            tail=e
        elif pending is not None:
            arms.append([pending,e])
        if not fall:
            pending=None
        elif n+1<len(marks):
            # A default in the middle does not change label dispatch.
            pending,fall=None,False
    if tail is None:
        tail='no matching label' if len(marks)<=16 else 'remaining labels'
    return arms,tail


def returns(s):
    w=s.w
    for i,x in enumerate(w):
        if x=='return' and i+1<s.end:
            b=s.stop(i+1,s.p[s.up[i][-1]] if s.up.get(i) else s.end)
            yield i+1,b
    if not s.native and s.ret!='ref':
        a=1
        while a<s.end:
            b=s.stop(a,s.end)
            if b>=s.end-1 or b<=a:
                break
            a=b+(w[b]==';')
        if a<s.end and w[a] not in ('return','if','match','while','for','throw','let','var','try'):
            yield a,s.end


def builder(s):
    """Consecutive receiver.setter(value) statements: the setter names the slot."""
    w=s.w
    slots=[]
    for i in s.top(1,s.end):
        if w[i] in ('.','->') and w[i+2:i+3]==['('] and w[i-2] not in ('.','->') and re.match(r'add_|set|Set|add[A-Z]',w[i+1]):
            q=s.p[i+2]
            if q>i+3 and not any(w[k]==',' for k in s.top(i+3,q)):
                slots.append([w[i-1]+'.'+w[i+1]+'#%d'%len(slots),s.expr(i+3,q)])
    if len(slots)<2 or len({str(v) for n,v in slots})<2:
        raise Skip()
    return slots[:12]


def regions(s):
    w=s.w
    weak=[]
    for i,x in enumerate(w[:-1]):
        if w[i+1]!='(' or i+1 not in s.p:
            continue
        try:
            if x=='for' and not s.native:
                _,_,it,end,access,event=range_loop(s,i)
                i64=end[1]
                g=['&&','b',relation('<=',val(0,i64),var(it,i64)),relation('<',var(it,i64),end)]
                yield 'loop',i,[[[g,event]],'after loop']
                continue
            if x=='switch':
                arms,tail=switch(s,i)
            elif x in ('if','while','for','match'):
                arms,tail=cases(s,i)
            else:
                continue
            if not arms or arms[0][0][0]=='const' or all(e==tail for g,e in arms) or re.search(r"'(cursor|next)\(",str(arms)):
                continue
            if max(map(len,[tail]+[e for g,e in arms]))>400:
                continue
            item='branch' if x not in ('match','switch') else 'dispatch',i,[arms,tail]
            if any(structured(g) for g,e in arms):
                yield item
            else:
                weak.append(item)
        except (Skip,KeyError,IndexError):
            pass
    for a,b in returns(s):
        try:
            n=s.expr(a,b,s.ret)
            if structured(n) and n[0] not in ('literal',):
                yield 'return',a,[['result',n]]
        except (Skip,KeyError,IndexError):
            pass
    yield from weak
    for i,x in enumerate(w):
        if x=='??':
            try:
                _,_,obj,fall=coalesce(s,i)
                yield 'coalesce',i,[[[var('Some('+obj+')','b'),'payload of '+obj]],fall]
            except (Skip,KeyError,IndexError):
                pass
    try:
        yield 'setters',1,builder(s)
    except (Skip,KeyError,IndexError):
        pass
    try:
        k,a,_,slots=transfer(s)
        if len({str(v) for n,v in slots})>1 or any(structured(v) for n,v in slots):
            yield {'args':'arguments','fields':'fields','result':'return'}[k],a,slots
    except (Skip,KeyError,IndexError):
        pass
