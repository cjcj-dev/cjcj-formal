"""Translate Cangjie expressions and straight-line regions into register transfers.

An instruction is (destination, expression, source line, observable). References
are register numbers, independent of Cangjie spelling and shadowing. Quoted
tokens and closures are data. A selected lambda region starts at callback entry.
"""
import re
from syntax import (Node, tokens, split, render, words, statements, walk,
                    TOKEN, ESC, literal_end, comment_end)


class Unsupported(Exception):
    pass


LEAVES = {"in", "num", "text", "quote", "closure", "ref"}
NAME = re.compile(r"(?:[\w`]+)(?:<.*>)?$")
NUM = re.compile(r"(0x[\da-fA-F_]+|[\d_]+)(?:[iu](?:8|16|32|64))?$")
PRECEDENCE = ("|>", "??", "||", "&&", ("==", "!=", ">", ">=", "<", "<="),
              "|", "^", "&", ("+", "-"), ("*", "/", "%"), "as")


def var(x):
    return ["in",x]


def num(x):
    return ["num", x]


def generics(ns):
    """Fold type arguments before splitting argument commas or parsing '<'."""
    out = []
    i = 0
    while i < len(ns):
        n = ns[i]
        if n.word == "<" and out and NAME.fullmatch(out[-1].word):
            depth = 1
            for j in range(i + 1,len(ns)):
                w = ns[j].word
                depth += int(w == "<") - (len(w) if w in (">",">>") else 0)
                if depth <= 0:
                    if depth == 0 and (j+1==len(ns) or ns[j+1].word in ("()",".",",","{}","?")):
                        prev = out.pop()
                        n = Node(prev.word + render(ns[i:j+1]),prev.line,ns[j].end)
                        i = j
                    break
        out.append(n)
        i += 1
    return out


def interpolate(s):
    """Parse holes with nested strings. Return literal spans and token groups."""
    i = last = 0
    while m := ESC.search(s,i):
        i=m.end()
        if m[0]=="\\":
            i+=1
        elif m[0]=="${":
            if last<m.start():
                yield s[last:m.start()]
            start=i
            depth=1
            while depth:
                t=TOKEN.search(s,i)
                i=t.end()
                if t[0][0] in "'\"" or t[0].startswith("#") and len(t[0])>1:
                    i=literal_end(s,i,t[0])
                elif t[0]=="/*":
                    i=comment_end(s,i)
                else:
                    depth+=int(t[0]=="{")-int(t[0]=="}")
            yield tokens(s[start:i-1],1)
            last=i
    if last<len(s):
        yield s[last:]


def args(group):
    return [x for x in split(generics(group.parts),",") if x]


def expr(nodes):
    ns=generics(nodes)
    w=words(ns)
    if not w:
        raise Unsupported("empty expression")
    if w[0] == "if" and w[1:]==["()","{}","else","{}"]:
        test=ns[1].parts
        yes=expr(ns[2].parts)
        if words(test)[:4]==["let","Some","()","<-"]:
            name=render(test[2].parts)
            for node in tree(yes):
                if node==var(name):
                    node[:]=["payload",expr(test[4:])]
        return ["choose",expr(test),yes,expr(ns[4].parts)]
    if w[0]=="let" and w[1:4]==["Some","()","<-"]:
        return ["present",expr(ns[4:])]
    if w[0] in ("return","throw"):
        return ["exit:"+w[0],expr(ns[1:])] if len(w)>1 else ["exit:"+w[0]]
    if w==["unsafe","{}"]:
        return expr(ns[1].parts)
    if w==["quote","()"]:
        return ["quote",ns[1].quoted]
    if w[0] in ("match","for","while","if","try"):
        raise Unsupported("control region")
    if ".." in w:
        k=w.index("..")
        return ["slice",expr(ns[:k]) if k else num(0),expr(ns[k+1:]) if k+1<len(ns) else ["end"]]
    for ops in PRECEDENCE:
        choices=(ops,) if isinstance(ops,str) else ops
        for k in range(len(ns)-2,0,-1):
            if w[k] not in choices:
                continue
            op=w[k]
            if op=="as":
                return ["as:"+render(ns[k+1:]),expr(ns[:k])]
            if op=="+":  # string, token or pointer operator in this complement
                op="add" if w[k+1].isdigit() else ("pointer-offset" if w[k+1]=="index" else "concat")
            if op=="*":
                op="repeat"
            a,b=expr(ns[:k]),expr(ns[k+1:])
            if op=="??":
                return ["choose",["present",a],["payload",a],b]
            return [op,a,b]
    if w[0]=="!":
        return ["!",expr(ns[1:])]
    if w[0]=="-":
        return ["-",num(0),expr(ns[1:])]
    if w[-1]=="{}":
        if len(w)==1:
            return ["closure",render(ns)]
        # Trailing lambda syntax supplies the last argument.
        if w[-2]=="()":
            e=expr(ns[:-1])
            return ["apply",e,expr(ns[-1:])] if not e[0].startswith(("call:","send:")) else [*e,expr(ns[-1:])]
        return expr(ns[:-1]+[Node("()",ns[-1].line,ns[-1].end,[ns[-1]])])
    if w[-1]=="[]":
        vals=[expr(x) for x in args(ns[-1])]
        return ["array",*vals] if len(ns)==1 else ["index",expr(ns[:-1]),*vals]
    if w[-1]=="()":
        parts=args(ns[-1])
        if len(ns)==1:
            return expr(parts[0]) if len(parts)==1 else ["tuple",*[expr(p) for p in parts]]
        actual=[]
        for p in parts:
            if len(p)>2 and p[1].word==":":
                actual.append(["named:"+p[0].word,expr(p[2:])])
            else:
                actual.append(expr(p))
        if len(ns)==2 and NAME.fullmatch(w[0]):
            return ["call:"+w[0],*actual]
        if len(w)>=4 and w[-3]==".":
            optional=w[-4]=="?"
            rec=expr(ns[:-4] if optional else ns[:-3])
            if not actual and w[-2] in ("isNone","isSome"):
                p=["present",rec]
                return ["!",p] if w[-2]=="isNone" else p
            if not actual and w[-2]=="isEmpty":
                return ["==",["get:size",rec],num(0)]
            return [("optional:" if optional else "send:")+w[-2],rec,*actual]
        return ["invoke",expr(ns[:-1]),*actual]
    if len(w)>=3 and w[-2]==".":
        optional=w[-3]=="?"
        return [("optional-field:" if optional else "get:")+w[-1],expr(ns[:-3] if optional else ns[:-2])]
    if len(w)!=1:
        raise Unsupported("syntax "+render(ns)[:55])
    a=w[0]
    if a in ("true","false"):
        return num(int(a=="true"))
    if a[0].isdigit() and (m:=NUM.fullmatch(a)):
        return num(int(m[1].replace("_",""),0))
    if a.startswith(('"',"'","#","r'","b'")):
        if "${" not in a or a.startswith("#"):
            return ["text",a]
        q = 3 if a.startswith(('"""',"'''")) else 1
        parts=[["text",p] if isinstance(p,str) else ["format",expr(p)] for p in interpolate(a[q:-q])]
        return ["template",*parts]
    if NAME.fullmatch(a):
        return var(a)
    raise Unsupported("atom "+a)


def tree(e):
    yield e
    if e[0] not in LEAVES:
        for x in e[1:]:
            yield from tree(x)


class Region:
    def __init__(self,kind="transfer"):
        self.kind=kind
        self.code=[]
        self.names={}
        self.locals=set()
        self.done=False

    def bind(self,e):
        if e[0]=="in":
            return self.names.get(e[1],e)
        if e[0] in LEAVES:
            return e
        if e[0].startswith("get:") and e[1]==var("this"):
            key="this."+e[0][4:]
            if key in self.names:
                return self.names[key]
        return [e[0],*[self.bind(child) for child in e[1:]]]

    def emit(self,dst,e,line,visible=True):
        v=["ref",len(self.code)]
        self.code.append((dst,self.bind(e),line,visible))
        if dst.startswith(("local ","write ")):
            self.names[dst.split(" ",1)[1]]=v
        return v

    def block(self,body,value=True):
        seq=list(statements(body))
        for i,ns in enumerate(seq):
            if self.done:
                break
            w=words(ns)
            line=ns[0].line
            tail=value and i==len(seq)-1
            if w[0]=="func":
                continue
            if w[0] in ("try","unsafe","synchronized","get") and "{}" in w:
                k=w.index("{}")
                if w[0]=="try":
                    self.kind="try-normal"
                    if k==2:
                        self.locals.add(ns[1].parts[0].word)
                        self.block(ns[1].parts,False)
                self.block(ns[k].parts,tail)
                if "finally" in w:
                    self.kind="normal-cleanup"
                    returned=self.done
                    self.done=False
                    self.block(ns[-1].parts,False)
                    self.done=returned
                continue
            if w[0] in ("return","throw"):
                if len(w)>1:
                    self.emit(w[0],expr(ns[1:]),line)
                self.done=True
                continue
            decl=w[0] in ("let","var")
            if decl and "=" not in w:
                self.locals.add(w[1])
                continue
            if "=" in w or w[-1] in ("++","--") or "+=" in w:
                k=next(j for j,x in enumerate(w) if x in ("=","+=","++","--"))
                lhs=ns[1:k] if decl else ns[:k]
                if decl and ":" in words(lhs):
                    lhs=lhs[:words(lhs).index(":")]
                name=render(lhs)
                rhs=num(1) if w[k] in ("++","--") else expr(ns[k+1:])
                if w[k]!="=":
                    rhs=["-" if w[k]=="--" else "add",expr(lhs),rhs]
                if decl and lhs[0].word=="()":
                    v=self.emit("unpack",rhs,line,False)
                    for j,p in enumerate(args(lhs[0])):
                        key=render(p)
                        if key!="_":
                            self.locals.add(key)
                            self.emit("local "+key,["project:"+str(j),v],line,False)
                    continue
                if name=="_":
                    if rhs[0] != "in":
                        self.emit("effect",rhs,line)
                    continue
                if decl:
                    self.locals.add(name)
                if lhs[-1].word=="[]":
                    rhs=["store",expr(lhs[:-1]),*[expr(x) for x in args(lhs[-1])],rhs]
                    name=render(lhs[:-1])
                    self.emit("write "+name,rhs,line)
                else:
                    local=name in self.locals
                    self.emit(("local " if local else "write ")+name,rhs,line,not local)
                continue
            self.emit("return" if tail else "effect",expr(ns),line)


def extract(row,body):
    if not body or row["kind"]=="primary init":
        raise Unsupported("empty body or synthetic constructor selector")
    key=row["qualified"]
    if key in ("MethodType.==","TaskResult.+","BuildScriptStep.==","MockSupport.==",
               "TomlObject.[]","TomlArray.[]","diagnosticMessage") and any(n.word in ("match","for") for n in body):
        from decisions import decision
        return decision(key,body)
    if key=="getOSPageSize" and "4" in words(body):
        raise Unsupported("float")
    # The body of jniObject and filter callbacks is evaluated only on invocation.
    reg=Region()
    if key.startswith("Java_com_cjprof_") or key in ("PackageSource.files","PackageList.makeProductSuffixes",
                                                     "Task.map","TransMethod.paramListToCJ"):
        target=next((p for p in walk(body) if "=>" in words(p)),None)
        if not target:
            raise Unsupported("callback")
        body=target[words(target).index("=>")+1:]
        reg.kind="callback"
    if key in ("TransMethod.processOffEvent","DepAnalysisEngine.resetState","PackageList.makeProductSuffixes","Task.map"):
        for p in walk(body):
            if key=="TransMethod.processOffEvent":
                if "if" in words(p):
                    k=words(p).index("if")
                    reg.emit("template",expr(p[k:k+5]),p[k].line)
                    return reg
            elif "??" in words(p):
                for stmt in statements(p):
                    if "??" in words(stmt):
                        first=words(stmt).index("=")+1 if "=" in words(stmt) else 0
                        reg.emit("coalesce",expr(stmt[first:]),stmt[first].line)
                        return reg
    value=row["kind"]!="init" and not re.search(r"\)\s*:\s*Unit\b(?:\s+where.*)?$",row["signature"])
    reg.block(body,value or reg.kind=="callback")
    if key=="RuleCatalog":
        # Observe all insertions. Avoid materializing a quadratic chain of maps.
        code=[]
        for dst,e,line,visible in reg.code[1:-1]:
            if e[0]!="store" or e[1]!=["ref",len(code)] or e[2][0]!="text":
                raise Unsupported("catalog insertion")
            code.append(("insert",["entry",e[2],e[3]],line,True))
        if reg.code[-1][:2]!=("return",["ref",len(code)]):
            raise Unsupported("catalog result")
        reg.code=[]
        for _,pair,line,_ in code:
            k=reg.emit("key",pair[1],line)
            reg.emit("insert",["entry",k,pair[2]],line)
        reg.kind="catalog"
    if key=="CompileTask.copy":
        call=reg.code[-1][1]
        if call[0]!="call:CompileTask":
            raise Unsupported("copy constructor")
        groups=args(body[-1])
        reg.code=[("argument "+p[0][6:],p[1],g[0].line,True) for p,g in zip(call[1:],groups,strict=True)]
        reg.kind="copy"

    if not any(visible for _,_,_,visible in reg.code):
        raise Unsupported("no observable transfer")
    return reg
