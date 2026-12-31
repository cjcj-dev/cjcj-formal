"""ArgParser transitions. Strings are abstracted by their tested prefix and length."""
from engine import *
A='argopt/arg_opt'
n,i,k,c,d,m=Ints('argc index length first second mode')
dash=ord('-')
islong,only,available,known,short=Bools('long_hit long_only available known short_hit')
b=Body(A,751)
b.need('if (cur == "--") { state = ParseState.End','state = ParseState.Option _index -= 1',
       'state = ParseState.NonOption _index -= 1','case ParseState.End => _nonOptions.add(cur)')
marker=And(k==2,c==dash,d==dash)
flag=b.e("cur.size > 1 && cur[0] == b'-'",('>','>='),**{'cur.size':k,'cur[0]':c})
state=If(marker,3,If(flag,1,2))
b.prove('dispatch','double dash terminates and lone dash stays positional','classify lone dash as option',
        k>=0,And((state==1)==And(k>=2,c==dash,Not(marker)),(state==3)==marker))
step=b.num(r'_index \+= (\d+)')
rewind=b.num(r'_index -= (\d+)')
new=i+step-If(marker,0,changed(rewind,0))
b.prove('start_replay','Start consumes separator and replays every other argument exactly once','omit replay decrement',
        And(span(i,n),k>=0),And(i<=new,new<=n,(new==i)==Not(marker)))
b.need('if (cur.startsWith("--"))','else if (cur.startsWith("-"))')
a,z=map(int,re.findall(r'parseOption\(cur\[(\d+)\.\.',b.text))
drop=If(d==dash,changed(a,a+1),z)
b.prove('strip','Option branch removes one or two ASCII bytes and leaves a nonempty argument',
        'strip three bytes on long form',And(k>=2,c==dash,Not(marker)),And(drop>0,drop<k,drop==If(d==dash,2,1)))
# Lexicographic rank encoded as 2*remaining plus one in Start.
extra=Int('consumed_value')
b.need('state = ParseState.Start case ParseState.NonOption')
b.prove('parser_rank','successful option processing returns to Start with smaller rank','omit unconditional increment',
        And(span(i,n),extra>=0,extra<=1,i+extra<n),2*(n-i-changed(step,0)-extra)+1<2*(n-i))
b=Body(A,728).need('if (!parseLongOption(arg, next)) { if (longOptionOnly) { throw','parseShortOption(arg, next)')
fallback=And(Not(islong),Not(b.branch('if (longOptionOnly)',only,Not(only))))
b.prove('long_only','single dash falls back only after a long miss and double dash never falls back',
        'reverse long-only test',k>0,And(Implies(Or(only,islong),Not(fallback)),Implies(And(Not(only),Not(islong)),fallback)))
b=Body(A,628)
b.need('arg.split("=", 2)','case (NoValue, false) => throw','case (RequiredValue, true) =>','next ?? throw','_index += 1')
# Enumerate the six source arms. Mode order is local to this encoding.
modes=['NoValue','OptionalValue','RequiredValue']
bare=b.e('splited.size == 1',('==','!='),**{'splited.size':k})
arms=re.findall(r'case \((\w+), (true|false)\) => (.*?)(?= case | \} true)',b.text)
assert len(arms)==6
def selected(mode,test):
    return And(m==modes.index(mode),bare if test=='true' else Not(bare))
reject=Or(*[And(selected(mode,test),BoolVal(body.startswith('throw')) if 'next ??' not in body else Not(available))
            for mode,test,body in arms])
b.prove('long_values','only unexpected inline or absent required values fail for a known long option',
        'reverse no-equals discriminator',And(span(m,3),Or(k==1,k==2)),
        reject==Or(And(m==0,k==2),And(m==2,k==1,Not(available))))
inc=Sum([If(And(m==modes.index(mode),k==(1 if test=='true' else 2)),changed(1,0),0)
         for mode,test,body in arms if '_index += 1' in body])
b.prove('long_consume','only detached required value consumes second argv slot','forget value increment',
        And(available,span(m,3),Or(k==1,k==2)),(inc==1)==And(m==2,k==1))
b=Body(A,697).need('String(runeArray[1..])','_index += 1 next ?? throw')
detached=b.e('runeSize == 1',('==','>='),runeSize=k)
b.prove('required_short','required short uses next argument only without attached runes','consume attached as detached',
        k>0,If(detached,0,k-1)==k-1)
b=Body(A,650).need('spec.mode == NoValue) { arr.add(spec) } else { break }')
take=And(known,b.e('spec.mode == NoValue',('==','!='),NoValue=0,**{'spec.mode':m}))
b.prove('cluster_prefix','known valueless flags alone extend a short cluster','continue on value-bearing flags',
        And(span(m,3),span(i,n)),If(take,i+1,i)==If(Or(Not(known),m>0),i,i+1))
b=Body(A,661)
tail=b.e('noValueSpecs.size + 1',('1','2'),**{'noValueSpecs.size':i})
b.prove('cluster_tail','first value-taking flag leaves at least one attached rune in non-final branch',
        'skip first value rune',And(i>=0,b.e('runeArray.size - 1 > noValueSpecs.size',**{'runeArray.size':n,'noValueSpecs.size':i})),
        And(span(i,n),span(tail,n),tail>i))
b=Body(A,577)
dup=b.e('_longOptionSpecs.contains(s) || (runes.size == 1 && _shortOptionSpecs.contains(runes[0]))',('== 1','>= 1'),
        **{'_longOptionSpecs.contains(s)':islong,'runes.size':k,'_shortOptionSpecs.contains(runes[0])':short})
b.prove('duplicate','short key collisions require a single rune long name','reject noncolliding long prefixes',
        k>=0,Not(dup)==And(Not(islong),Or(k!=1,Not(short))))
b=Body(A,612).need('_options.add(key, val)','_options.add(longKey, val)','_options.add(String(shortKey), val)')
table=Array('options',IntSort(),IntSort())
updated=Store(Store(table,c,m),If(c==k,d,changed(k,d)),m)
b.prove('aliases','a Full option publishes the same value under both key spellings','write long alias twice',
        And(k!=d,Or(c==k,c==d)),And(updated[d]==m,updated[k]==m))
b=Body(A,330)
reject=b.e('unParse || (!hasArg && split != -1)',('&&','||'),unParse=Not(known),hasArg=available,split=i)
b.prove('legacy_inline','known legacy flags allow equals only with a value spec','disjoin value checks',i>=-1,
        Not(reject)==And(known,Or(available,i==-1)))
b=Body(A,300).need('this.argsList[i + j] = 1','i = i + long')
inbound=b.e('j + i < size',('<','<='),j=k,i=i,size=n)
b.prove('legacy_mark','marking consumed slots cannot exceed argument bitmap even for truncated input',
        'allow one-past argv',And(span(i,n),span(k,m),m<=2,inbound),span(i+k,n))
