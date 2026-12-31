"""Algorithmic models for AST-owned edges, source coordinates and spelling."""
from dataclasses import dataclass
from itertools import product
import json
import re
from compiler_model import require, section


def positions():
    # Exercise both directions of the compact/wide fallback, negative line
    # sentinels and spill boundaries. Status and current-file are independent.
    coords = list(product((0,1,2**20-1,2**20,2**64-1),
                          (-2**63,-1,0,1,2**22-1,2**22,2**63-1),
                          (-1,0,1,2**20-1,2**20,2**63-1)))
    def pack(p,flags):
        f,r,c = p
        if f<2**20 and 0<=r<2**22 and 0<=c<2**20:
            return (flags<<62)|(f<<42)|(r<<20)|c
        return None
    for a,b in product(coords,repeat=2):
        x,y = pack(a,3),pack(b,0)
        for width,start in [(42,1),(62,0)]:
            mask = (1<<width)-1
            l,r = (a[start:],b[start:]) if x is None or y is None else (x&mask,y&mask)
            require((l<r,l==r)==(a[start:]<b[start:],a[start:]==b[start:]), 'packed comparison')
        if a[0]!=b[0] and a[2]==2**63-1:
            continue  # begin+1 must be representable
        end = b if a[0]==b[0] else (a[0],a[1],a[2]+1)
        require(end[0]==a[0] and (a[0]==b[0] or a<end), 'MakeRange')
    print(f'[PASS] Position and MakeRange, {len(coords)**2} ordered coordinate pairs')


def identifiers(src):
    tokens = src['Tokens']
    index = {k:int(i) for k,i in re.findall(r'case TokenKind\.(\w+) => (\d+)',tokens)}
    kinds = re.findall(r'TokenKind\.(\w+)',section(tokens,'let ALL_TOKEN_KINDS:',']'))
    literals = json.loads('['+section(tokens,'let TOKENS: Array<String> = [','\n]')+']')
    require(len(literals)==len(kinds)==len(index) and
            all(index[k]==i for i,k in enumerate(kinds)), 'token index inversion')
    contextual = re.findall(r'TokenKind\.(\w+)',section(tokens,'func GetContextualKeyword()',']'))
    require(len(contextual)==len(set(contextual))==12, 'contextual token table')
    # LookupKeyword dispatches on UTF-8 length, first byte, then spelling.
    lookup = section(src['Lexer'],'func LookupKeyword(', 'private func currentByte')
    entries = {}
    for width,body in re.findall(r'(?ms)^            case (\d+) =>(.*?)(?=^            case )',lookup):
        for head,tail in re.findall(r"(?ms)^                    case b'(.)'(.*?)(?=^                    case )",body):
            for word,kind in re.findall(r'"(\w+)"\s*=>\s*(?:if \(ehEnabled\) \{ )?TokenKind\.(\w+)',tail):
                require(len(word)==int(width) and word[0]==head and word not in entries, 'keyword dispatch '+word)
                entries[word]=kind
    experimental = set(re.findall(r'"(\w+)"',section(tokens,'func IsExperimental(', '}')))
    require(experimental==set(re.findall(r'"(\w+)"\s*=>\s*if \(ehEnabled\)',lookup)), 'experimental words')
    # These two modal modifiers are recognized by the parser from identifiers.
    expected = {v:k for k,v in zip(kinds,literals) if v and v[0].isalpha()}
    for w in ('exclave','demode'):
        del expected[w]
    expected.update({'true':'BOOL_LITERAL','false':'BOOL_LITERAL'})
    require(entries==expected, f'keyword difference {entries.items() ^ expected.items()}')
    require(all(entries[literals[index[k]]]==k for k in contextual), 'contextual literal')
    # One forced collision chain. Entries are compared by length and bytes.
    # Slot numbers start at 1. Even a cache hit must check spelling.
    chain = []
    def intern(raw):
        for i in range(len(chain)-1,-1,-1):
            if chain[i]==raw:
                return i+1
        chain.append(raw)
        return len(chain)
    words = ['', '<invalid>', 'λ', '变量', 'foo', 'Foo', *entries]
    for w in words+words[::-1]:
        data = w.encode()
        ident = intern(data)
        require(chain[ident-1]==data and ident==words.index(w)+1, 'interner')
        for raw in (False,True):
            shown = b'`'+data+b'`' if raw else data
            begin,end = 2,2+len(data)
            require(end+int(raw)-(begin-int(raw))==len(shown), 'raw positions')
    print(f'[PASS] {len(kinds)} tokens, {len(entries)} word spellings, '
          f'{len(contextual)} contextual, interning with forced collisions')


@dataclass(eq=False)
class Node:
    kind: str
    value: str
    span: tuple
    children: list


def clone_checks(src):
    # Recover the actual slot mapping from CloneX and compare it to the
    # independent Children order in ExprNodes. Lists use ordered append.
    rules = {}
    for kind in ('BinaryExpr','UnaryExpr','ParenExpr','RangeExpr','TupleLit','ArrayLit'):
        body = section(src['Clone'],'func Clone'+kind+'(', '\n    }')
        definition = section(src['ExprNodes'],'class '+kind+' ', '\n}')
        dispatch = re.search(r'super\(ASTKind\.(\w+)\)', definition)[1]
        require(f'case ASTKind.{dispatch} => Clone{kind}(' in src['Clone']
                and 'let target = '+kind+'()' in body, 'clone dispatch '+kind)
        if kind in ('BinaryExpr','UnaryExpr'):
            require('target.op = source.op' in body, 'clone operator')
        if kind.endswith('Lit'):
            require('for (child in children) { out.add(child) }' in definition
                    and 'for (expr in source.children)' in body
                    and 'target.children.add(CloneExpr(expr, visitFunc))' in body, 'clone list')
            rules[kind]=None
        else:
            slots = re.findall(r'<- (\w+)\) \{ out.add\(',definition.split('func Children()')[1])
            mapping = dict(re.findall(r'target\.(\w+) = CloneExpr\(source\.(\w+), visitFunc\)',body))
            require(slots and set(slots)==set(mapping),kind+' owned slots')
            rules[kind]=[slots.index(mapping[k]) for k in slots]
    def verify(root, fault=''):
        memo = {}
        def copy(n):
            if n is None or fault=='shallow':
                return n
            if n in memo and fault!='duplicate':
                return memo[n]
            order = rules.get(n.kind)
            children = n.children if order is None else [n.children[i] for i in order]
            if fault=='reorder':
                children = children[::-1]
            m = Node(n.kind,n.value,n.span,[copy(c) for c in children])
            memo[n]=m
            return m
        result = copy(root)
        pairing = {}
        def walk(a,b):
            if a is None or b is None:
                return a is b
            if a in pairing:
                return pairing[a] is b
            pairing[a]=b
            return ((a.kind,a.value,a.span)==(b.kind,b.value,b.span) and
                    len(a.children)==len(b.children) and
                    all(walk(x,y) for x,y in zip(a.children,b.children)))
        if not (walk(root,result) and set(pairing).isdisjoint(pairing.values())
                and len(set(pairing.values()))==len(pairing)):
            return False
        result.children.clear()
        return bool(root.children)
    ref = Node('RefExpr','a',(1,2),[])
    lit = Node('LitConstExpr','5',(3,4),[])
    shared = Node('BinaryExpr','+',(1,4),[ref,lit])
    count = 0
    for kind,rule in rules.items():
        for children in product((None,ref,lit,shared),repeat=3 if rule is None else len(rule)):
            require(verify(Node(kind,'op',(0,5),list(children))), 'clone '+kind)
            count += 1
    dag = Node('TupleLit','',(0,6),[shared,ref,shared])
    for mutant in ('shallow','duplicate','reorder'):
        require(not verify(dag,mutant),'clone mutant '+mutant)
    print(f'[PASS] {count} expression DAGs, slot order, node separation, sharing, 3 clone mutants')
