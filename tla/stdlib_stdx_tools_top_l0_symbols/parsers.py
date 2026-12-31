from core import *
from itertools import product

@model
def fmt_options(c):
    # Abstract argv tokens after byte-length and leading dash checks.
    stop,bare,help_,version,file,folder,output,config,region,unknown=range(10)
    opt,i,n,first,last,parts=Ints('option index argc first last parts')
    attached,exists,nonempty,digits,invalid,have_dir,have_file,path_ok,value=Bools(
        'attached exists bothNonempty allDigits invalid directory file validPath nonemptyValue')
    takes=between(opt,file,region)
    available=Or(attached,i+1<n)
    pre=And(between(i,0,n-1),between(opt,0,9))
    next_i=i+If(And(takes,Not(attached)),2,1)
    region_err=choose((Or(parts!=2,Not(nonempty),Not(digits)),1),
                      (Or(first>2**63-1,last>2**63-1),2),
                      (Or(first>2**31-1,last>2**31-1),3),(first>last,4),0)
    c.proof('colon split, decimal parsing, range and ordering',And(first>=0,last>=0),
            (region_err==0)==And(parts==2,nonempty,digits,first<=last,last<2**31),
            ('permit descending region',Implies(And(parts==2,nonempty,digits,first<2**31,last<2**31),region_err==0)))
    # Dispatch: 0 final validation, 1 next, 2 help, 3 version, 4 error.
    action=choose((opt==stop,0),(opt==bare,1),(opt==help_,2),(opt==version,3),
                  (Or(Not(takes),Not(available)),4),(And(opt==folder,Not(exists)),4),
                  (And(opt==region,region_err!=0),4),1)
    # Dispatch on first two bytes, after the exact terminator and positional checks.
    length,b0,b1=Ints('length firstByte optionByte')
    code=choose((And(length==2,b0==45,b1==45),stop),(Or(length<2,b0!=45),bare),
                lookup(b1,[(ord(ch),idx) for idx,ch in enumerate('hvfdocl',help_)],unknown))
    c.cover('argv token classes',And(length>=0,between(b0,0,127),between(b1,0,127)),
            {j:code==j for j in range(10)})
    c.proof('attached value begins after the option prefix',And(length>=0,opt==code),
            Implies(takes,And(length>=2,b0==45,one(b1,102,100,111,99,108))))
    c.proof('argument consumption, help/version short circuit, missing operand',pre,
            And(Implies(action==1,between(next_i,i+1,n)),Implies(And(takes,Not(available)),action==4),
                (action==2)==(opt==help_),(action==3)==(opt==version),
                Implies(And(action==1,opt==folder),exists)),
            ('consume missing operand',Implies(takes,next_i<=n)))
    pending=Or(invalid,opt==bare,And(opt==stop,i+1<n))
    directory=If(opt==folder,value,have_dir)
    input_file=If(opt==file,value,have_file)
    finish=And(Not(pending),If(directory,path_ok,input_file))
    c.proof('directory priority, deferred invalid argument, terminator',And(pre,one(action,0,1)),
            And(Implies(finish,Or(input_file,directory)),Implies(And(finish,directory),path_ok),
                Implies(And(opt==stop,i+1<n),Not(finish)),Implies(opt==bare,Not(finish))),
            ('ignore positional token',Implies(And(directory,path_ok),finish)))
    # Independent storage slots, including attached and separate -o/-c.
    prior=Ints('oldFile oldDirectory oldOutput oldConfig')
    val=Int('value')
    updated=[If(opt==file+j,val,x) for j,x in enumerate(prior)]
    c.proof('only the requested slot changes',And(pre,action==1),
            And(*[Implies(opt!=file+j,x==prior[j]) for j,x in enumerate(updated)]))

def number_fsm():
    # Columns zero, nonzero, minus, plus, dot, exponent, invalid.
    # States start, minus, zero, integer, dot, fraction, exponent, sign, exponent digits, fail.
    rows=[[2,3,1,9,9,9,9],[2,3,9,9,9,9,9],[9,9,9,9,4,6,9],[3,3,9,9,4,6,9],
          [5,5,9,9,9,9,9],[5,5,9,9,9,6,9],[8,8,7,7,9,9,9],[8,8,9,9,9,9,9],
          [8,8,9,9,9,9,9],[9]*7]
    grammar=re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')
    for n in range(7):
        for word in product(range(7),repeat=n):
            state=0
            for b in word: state=rows[state][b]
            text=''.join('01-+.Ex'[b] for b in word)
            require((state in (2,3,5,8))==bool(grammar.fullmatch(text)),text)
    return rows

@model
def json_value(c):
    rows=number_fsm()
    phase,b,depth=Ints('phase byte depth')
    digit=between(b,48,57)
    col=choose((b==48,0),(digit,1),(b==45,2),(b==43,3),(b==46,4),(one(b,69,101),5),6)
    step=lookup(phase,[(i,lookup(col,list(enumerate(row)))) for i,row in enumerate(rows)])
    c.proof('number completion, leading zero and mandatory exponent digits',
            And(between(phase,0,9),between(b,0,255)),
            And(Implies(one(phase,1,4,7),(step!=9)==digit),Implies(And(phase==2,digit),step==9),
                Implies(phase==9,step==9),Implies(phase==6,(step!=9)==Or(digit,one(b,43,45)))),
            ('allow digit after zero',Implies(And(phase==2,digit),step==3)))
    # Byte after spaces. Strings and nested values are atomic subcalls.
    route=choose((depth>128,-1),(b==34,0),(b==123,1),(b==91,2),(b==116,3),(b==102,4),(b==110,5),6)
    c.proof('depth guard before all seven token routes',depth>=0,
            And((route==-1)==(depth>128),Implies(And(depth==128,one(b,91,123)),one(route,1,2))),
            ('reject scalar at depth 128',(route==-1)==(depth>=128)))
    for literal in ['true','false','null']:
        chars=Ints(' '.join('b%d'%i for i in range(len(literal))))
        ok=BoolVal(True)
        for i,x in enumerate(literal.encode()): ok=And(ok,chars[i]==x)
        c.proof('match every byte of '+literal,chars[0]==ord(literal[0]),
                ok==(Sum([If(v==ord(ch),0,1) for v,ch in zip(chars,literal)])==0),
                ('accept truncated '+literal,Implies(chars[-1]!=ord(literal[-1]),ok)))
    obj,key,colon,seen,child,close,comma,initial=Bools(
        'object key colon duplicate nestedOK closer comma initial')
    empty=And(initial,close)
    read=And(Not(close),Or(Not(obj),And(key,colon,Not(seen))))
    # Next delimiter is distinct from the lookahead at item entry.
    end=Bool('endAfterItem')
    action=choose((empty,1),(Not(And(read,child)),0),(end,1),(comma,2),0)
    c.cover('JSON routes',And(depth>=0,between(b,0,255)),{i:route==i for i in range(-1,7)})
    c.cover('container states',True,dict(empty=empty,duplicate=And(obj,key,colon,seen,Not(close)),
            nextItem=action==2,last=And(action==1,Not(empty)),missingComma=And(read,child,Not(end),Not(comma))))
    c.proof('empty containers, duplicate keys, colon and comma loops',True,
            And(Implies(And(close,Not(initial)),action==0),
                Implies(And(obj,seen,Not(empty)),action==0),
                Implies(action==2,And(child,comma,Not(end))),
                Implies(And(obj,action!=0,Not(empty)),And(key,colon,Not(seen)))),
            ('close directly after comma',Implies(close,action==1)))

