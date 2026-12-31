"""Safety obligations discharged by facts that dominate the use site.

Obligations come from language semantics (Option unwrap, index range, non-zero
divisor, shift width, non-null dyn_cast result). Facts come from enclosing
conditions, earlier exiting branches, short-circuit operands and let bindings.

Assumptions: intervening calls do not change a guarded value unless the call is
a known mutator on it; two occurrences of the same expression text agree.
"""
import re
from syntax import Skip, var, val, relation

EXIT={'return','throw','continue','break'}
ASSIGN={'=','+=','-=','*=','/=','%=','<<=','>>=','&=','|=','++','--'}
MUTATE={'add','addAll','append','clear','remove','removeIf','push_back','emplace_back','pop_back','pop_back_val','erase','insert','resize','reset','popBack','pop','swap'}
BOUND={';',',','return','=','??','=>','case'}


def neg(x):
    return ['!','b',x]


class Safety:
    def __init__(self,s):
        self.s=s
        self.up={}
        st=[]
        for i,x in enumerate(s.w):
            if st and i==s.p.get(st[-1]):
                st.pop()
            self.up[i]=tuple(st)
            if s.p.get(i,-1)>i:
                st.append(i)

    def cond(self,a,b):
        s=self.s
        w=s.w
        if s.native:
            for j in s.top(a,b):
                if w[j]=='=' and re.fullmatch(r'\w+',w[j-1]):
                    return var(w[j-1],'b')
        return s.guard(a,b)

    def changed(self,names,a,b):
        w=self.s.w
        for k in range(a,b):
            if w[k] not in names:
                continue
            j=k+1
            while j+1<b and w[j] in ('.','->') and w[j+1] not in MUTATE:
                j+=2
            if w[j] in ASSIGN or (w[j]+w[min(j+1,b)] in ('++','--','+=','-=')):
                return True
            if j+1<b and w[j] in ('.','->') and w[j+1] in MUTATE:
                return True
            if w[k-1] in ('++','--') or (self.s.native and w[k-1]=='&' and w[k-2] in ('(',',')):
                return True
        return False

    def facts(self,i,names):
        s=self.s
        w=s.w
        out=[]
        loops=[]
        chain=self.up[i]
        # Closures run at another time, so begin at the innermost one.
        for n,o in enumerate(chain):
            if w[o]=='{' and n and any(w[k]=='=>' for k in s.top(o+1,min(o+40,s.p[o]))) and not (w[o-1]==')' and w[s.p[o-1]-1] in ('match','switch')):
                chain=chain[n:]
            elif s.native and w[o]=='{' and n and (w[o-1]==']' or w[o-1]==')' and w[s.p[o-1]-1]==']'):
                chain=chain[n:]
        def keep(x,at):
            end=max([i]+[e for st,e in loops if st>at])
            if not self.changed(names,at,end):
                out.append(x)
        for n,o in enumerate(chain):
            if w[o]=='{' and w[o-1]==')' and w[s.p[o-1]-1] in ('while','for'):
                loops.append((o,s.p[o]))
        for n,o in enumerate(chain):
            cur=chain[n+1] if n+1<len(chain) else i
            try:
                if w[o]=='{' and w[o-1]==')':
                    q=s.p[o-1]
                    if w[q-1] in ('if','while'):
                        keep(self.cond(q+1,o-1),o)
                    elif w[q-1]=='for' and w[q+2]=='in' and '..' in w[q:o] and ':' not in w[q:o]:
                        k=w.index('..',q,o)
                        v=var(w[q+1],'i64')
                        keep(relation('<=',s.expr(q+3,k,'i64'),v),o)
                        keep(relation('<',v,s.expr(k+1,o-1,'i64')),o)
                    elif w[q-1]=='for' and s.native:
                        z=list(s.split(q+1,o-1,';'))
                        if len(z)==3 and z[1][0]<z[1][1]:
                            keep(self.cond(*z[1]),o)
                elif w[o]=='{' and w[o-1]=='else' and w[o-2]=='}':
                    m=s.p[o-2]
                    if w[m-1]==')' and w[s.p[m-1]-1]=='if':
                        keep(neg(self.cond(s.p[m-1]+1,m-1)),o)
            except Skip:
                pass
            if w[o]=='{':
                for j in s.top(o+1,cur+1):
                    try:
                        if w[j]=='if' and j<cur:
                            a,b,l,r,nx=s.block(j)
                            if l<=cur<r and w[l-1]!='{':
                                keep(self.cond(a,b),l)
                            elif nx<=cur and w[nx]!='else' and w[j-1]!='else' and any(w[k] in EXIT for k in s.top(l,r)):
                                keep(neg(self.cond(a,b)),nx)
                        elif w[j]=='let' and w[j+2]=='=' and j<cur:
                            e=s.stop(j+3,s.p[o])
                            if e<=cur:
                                t=s.hint(j+3,e) or 'i64'
                                if t[0] in 'iu':
                                    keep(relation('==',var(w[j+1],t),s.expr(j+3,e,t)),e)
                    except (Skip,IndexError):
                        pass
            # Evaluation reaches the RHS only on the enabling short-circuit side.
            a=o+1
            q=None
            for k in s.top(o+1,cur):
                nl=not s.native and w[o]=='{' and k>o+1 and '\n' in s.code[s.off[k-1]:s.off[k]] and w[k] not in ('&&','||','.') and w[k-1] not in ('&&','||')
                if w[k] in BOUND or nl:
                    a=k if nl else k+1
                    q=None
                elif w[k]=='?' and s.native:
                    q=(a,k)
                    a=k+1
                elif w[k]==':' and s.native:
                    if q and q[0]<q[1]:
                        try: keep(neg(self.cond(*q)),k)
                        except Skip: pass
                        q=None
                    a=k+1
            if q and q[0]<q[1]:
                try: keep(self.cond(*q),q[1])
                except Skip: pass
            ors=[k for k in s.top(a,cur) if w[k]=='||']
            for k in ors:
                try: keep(neg(self.cond(a,k)),k)
                except Skip: pass
                a=k+1
            for k in s.top(a,cur):
                if w[k]=='&&':
                    try: keep(self.cond(a,k),k)
                    except Skip: pass
                    a=k+1
        return out

    def back(self,j):
        """First token of the postfix expression ending at j."""
        s=self.s
        w=s.w
        while True:
            if w[j] in (')',']'):
                j=s.p[j]-1
                if not re.fullmatch(r'[\w`]+',w[j]) and w[j] not in (')',']'):
                    raise Skip()
                if w[j] in (')',']'):
                    continue
            if w[j-1] in ('.','->','::'):
                j-=2
            else:
                break
        if not re.fullmatch(r'[\w`]+',w[j]) or w[j] in ('if','return','in','case'):
            raise Skip()
        return j

    def forward(self,j):
        s=self.s
        w=s.w
        if w[j]=='(':
            return s.p[j]+1
        if not re.match(r'[A-Za-z_]',w[j]):
            raise Skip()
        j+=1
        while j<s.end:
            if w[j] in ('.','->','::'):
                j+=2
            elif w[j] in ('(','['):
                j=s.p[j]+1
            else:
                break
        return j

    def sites(self):
        """Yield (kind, token, obligation, relevant names)."""
        s=self.s
        w=s.w
        ident=lambda a,b:{x for x in w[a:b] if re.fullmatch(r'[A-Za-z_`]\w*`?',x)}-{'this','size'}
        maybe={w[k-2] for k in range(2,s.end) if w[k] in ('dyn_cast','dyn_cast_or_null') and w[k-1]=='='}
        for k in range(1,s.end):
            try:
                x=w[k]
                if x=='getOrThrow' and w[k-1]=='.':
                    a=self.back(k-2)
                    if '(' in w[a:k-1]:
                        continue
                    yield 'option',k,var('Some('+s.text(a,k-1)+')','b'),ident(a,k-1)
                elif x in ('/','%') and not (w[k-1] in ('(',',','=')):
                    b=self.forward(k+1)
                    yield 'divisor',k,relation('!=',s.expr(k+1,b,'i64'),val(0,'i64')),ident(k+1,b)
                elif x in ('<<','>>') and (not s.native):
                    if w[k-1]=='>' or w[k+1] in ('(',')','.','{',',','>'):
                        continue
                    b=self.forward(k+1)
                    e=s.expr(k+1,b,'i64')
                    t=s.hint(self.back(k-1),k) or 'i64'
                    bits=int(t[1:]) if t[0] in 'iu' else 64
                    yield 'shift',k,['&&','b',relation('<=',val(0,'i64'),e),relation('<',e,val(bits,'i64'))],ident(k+1,b)
                elif x=='[' and k in s.p and s.p[k]>k+1 and re.fullmatch(r'[\w`]+|\)|\]',w[k-1]) and s.off[k]==s.off[k-1]+len(w[k-1]):
                    a=self.back(k-1)
                    b=s.p[k]
                    if any(z in w[k+1:b] for z in ('..','..=',':','{','=>',',')) or w[k+1][0] in '"\'`' or w[k+1][:2]=='r"':
                        continue
                    e=s.expr(k+1,b,'i64')
                    size=var(s.text(a,k)+'.size','i64')
                    yield 'index',k,['&&','b',relation('<=',val(0,'i64'),e),relation('<',e,size)],ident(a,b)
                elif s.native and x=='->' and w[k-1] in maybe and w[k-2] not in ('.','->','::'):
                    yield 'nonnull',k-1,var(w[k-1],'b'),{w[k-1]}
            except (Skip,KeyError,IndexError):
                pass

    def obligations(self):
        for kind,k,ob,names in self.sites():
            yield kind,k,ob,self.facts(k,names)
