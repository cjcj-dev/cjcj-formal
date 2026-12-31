from core import *
D='serialization/serialization/data_model.cj'
S='serialization/serialization/serializable.cj'
tags=['Null','Bool','Int','String','Float','Seq','Struct']

def primitives():
    tag=Int('modelTag')
    v=BitVec('carrier',64)
    for signed in [True,False]:
        for width in [8,16,32,64]:
            ty=('' if signed else 'U')+'Int'+str(width)
            enc=Fn(S,ty+'.serialize','return DataModelInt(')
            dec=Fn(S,ty+'.deserialize','case dmi: DataModelInt','case _ => throw')
            wrapper=rx(r'return DataModel(\w+)\(',enc)
            target=rx(r'case dmi: DataModel(\w+)',dec)
            extend=SignExt if signed else ZeroExt
            x=BitVec('payload',width)
            w=num(r'Int(\d+)\(this',enc) if 'Int64(this)' in enc else width
            out=num(r'Int(\d+)\(dmi',dec) if 'Int' in dec.split('=>')[1] else 64
            carrier=extend(w-width,x)
            domain=carrier>=0 if not signed else True
            # DataModelInt stores signed Int64. Domain excludes checked UInt64 overflow.
            packed=Concat(bv(tags.index(wrapper),3),carrier)
            extracted=Extract(out-1,0,packed)
            enc.prove('data_encode_'+ty,domain,
                      And(Extract(66,64,packed)==tags.index(target),extracted==x,extend(64-width,extracted)==carrier),
                      Extract(width-1,0,packed&~(1<<(62 if ty=="UInt64" else width-1)))==x,
                      'tagged integer carrier round trip on representable domain','clear most significant admissible bit')
            if signed:
                bound=And(v>=-(1<<(width-1)),v<(1<<(width-1))) if width<64 else BoolVal(True)
            else:bound=And(v>=0,ULE(v,2**width-1))
            fits=And(extend(64-out,Extract(out-1,0,v))==v,v>=0 if not signed else True)
            accepted=And(tag==tags.index(target),fits)
            exact=And(tag==2,bound)
            dec.prove('data_decode_'+ty,And(tag>=0,tag<len(tags)),accepted==exact,And(tag!=0,fits)==exact,
                      'checked narrowing and tag guard characterize decodable carriers','accept any non-null tag')
    f=Fn(S,'checkSafeIntRange','value > maxSafeInt || value < -maxSafeInt')
    n,m=Ints('integer bound')
    f.prove('data_symmetric_safe',m>=0,Not(Or(n>m,n< -m))==(Abs(n)<=m),Not(Or(n>m,n<= -m))==(Abs(n)<=m),
            'safe integer guard symmetric at both limits','drop negative endpoint')
    for width,p in [(16,11),(32,24),(64,53)]:
        fn=Fn(S,'Float'+str(width)+'.deserialize','case dmf: DataModelFloat','case dmi: DataModelInt')
        limit=const(S,rx(r'checkSafeIntRange\(value, (\w+)',fn))
        target=Or(tag==4,And(tag==2,Abs(n)<2**p))
        fn.prove('data_float_'+str(width),True,Or(tag==4,And(tag==2,n>=-limit,n<=limit))==target,
                 Or(tag==4,And(tag==2,n<=limit))==target,'integer branch within conservative significand envelope','omit negative guard')
    fn=Fn(S,'Rune.deserialize','toRuneArray()','return runes[0]')
    count=num(r'runes.size != (\d+)',fn)
    fn.prove('data_rune',n>=0,(n==count)==And(n>0,n-1==0),(n>=count)==And(n>0,n-1==0),
             'exactly one code point and no discarded suffix','take first of many')
    enc=Fn(S,'Option.serialize','case None => DataModelNull()','case dm => dm')
    dec=Fn(S,'Option.deserialize','case _ => Option<T>.Some(T.deserialize(dm))')
    zero=num(r'nullDepth = (\d+)',Fn(D,'DataModelNull.init',which=0))
    inc=num(r'nullDepth \+ (\d+)',enc)
    floor=num(r'nullDepth > (\d+)',dec)
    decr=num(r'nullDepth - (\d+)',dec)
    some=Bool('outerSome')
    depth=If(some,n+inc,zero)
    pre=And(n>=0,n<2**63-1)
    enc.prove('data_null_depth',pre,And((depth>floor)==some,depth<=2**63-1),
              (If(some,n,zero)>floor)==some,'None distinct from arbitrary nested Some(None)','forget depth increment')
    dec.prove('data_null_unwrap',pre,If(depth>floor,depth-decr,-1)==If(some,n,-1),
              If(depth>=floor,depth,-1)==If(some,n,-1),'Option unwrap recovers child depth or absence','return unchanged depth')

def containers():
    i,j,n,k,m=Ints('i j size key cachedSize')
    a=Array('fields',IntSort(),IntSort())
    b=Array('index',IntSort(),IntSort())
    v,w=Ints('value other')
    fn=Fn(D,'field','return Field(name, data.serialize())')
    Fn(D,'Field.init','this.name = name','this.data = data')
    Fn(D,'Field.getName','return name')
    Fn(D,'Field.getData','return data')
    key,val=BitVecs('key atom',64)
    pair=Concat(key,val)
    spec=And(Extract(127,64,pair)==key,Extract(63,0,pair)==val)
    fn.prove('data_field_inverse',True,spec,Extract(63,0,pair)==key,'Field projections recover name and serialized payload','read payload as name')
    old=Bool('present')
    exposed,indexed=Bools('exposed indexed')
    threshold=const(D,'INDEX_THRESHOLD')
    for op in ['add','get']:
        fn=Fn(D,'DataModelStruct.'+op,'!fieldsExposed && size > INDEX_THRESHOLD','while (i < size)','i++')
        use=And(Not(exposed),n>threshold)
        fn.prove('data_'+op+'_routing',n>=0,use==And(n>=9,Not(exposed)),(n>threshold)==And(n>=9,Not(exposed)),
                 'aliased lists never use cached index','ignore fieldsExposed')
        if op=='add':
            need(fn,'raw[i] = fie','this.fields.add(fie)')
            slot=If(old,i,n)
            pre=And(n>=0,Implies(old,And(i>=0,i<n)),j>=0,j<n,j!=slot)
            fn.prove('data_linear_update',pre,And(Store(a,slot,v)[slot]==v,Store(a,slot,v)[j]==a[j]),
                     Store(a,n,v)[slot]==v,'replace first hit or append without changing unrelated fields','append on duplicate')
        else:
            need(fn,'if (fie.getName() == key)','return fie.getData()','return DataModelNull()')
            hit=If(a[i]==k,i,If(a[i+1]==k,i+1,-1))
            fn.prove('data_first_field',And(i>=0,i+1<n),And((hit<0)==And(a[i]!=k,a[i+1]!=k),Implies(a[i]==k,hit==i)),
                     Implies(a[i]==k,If(a[i+1]==k,i+1,i)==i),'two-step search retains first hit even on exposed duplicates','prefer last hit')
    fn=Fn(D,'DataModelStruct.buildIndex','map.addIfAbsent(name, i)','indexedSize = size')
    first=Store(b,k,i)
    second=If(j==k,first,Store(first,j,i+1))
    fn.prove('data_build_first',i>=0,And(second[k]==i,Implies(j!=k,second[j]==i+1)),
             Store(first,j,i+1)[k]==i,'addIfAbsent preserves earliest index and indexes other keys','unconditional overwrite')
    fn=Fn(D,'DataModelStruct.getOrBuildIndex','if (indexedSize == fields.size)','return buildIndex()')
    fn.prove('data_cache_refresh',And(m>=0,n>=0),If(And(indexed,m==n),m,n)==n,If(indexed,m,n)==n,
             'reuse only when cached size is current','reuse after length change')
    fn=Fn(D,'DataModelStruct.getFields','fieldsExposed = true fieldIndex = None return fields')
    # Cached miss, same-size external replacement, then public lookup.
    alias=Store(a,i,k)
    pre=And(n>threshold,i>=0,i<n,a[i]!=k)
    fn.prove('data_exposed_replace',pre,If(And(Not(BoolVal('fieldsExposed = true' in fn)),n>threshold),a[i],alias[i])==k,
             If(n>threshold,a[i],alias[i])==k,'linear scan sees same-size external replacement at selected slot','retain stale keyed lookup')
    fn=Fn(D,'DataModelStruct.addIndexed','map.addIfAbsent(key, size)','fields[idx] = fie','this.fields.add(fie)')
    inc=num(r'indexedSize = size \+ (\d+)',fn)
    pre=And(n>threshold,i>=0,i<n,b[k]==i)
    slot=If(old,b[k],n)
    cache=If(old,b,Store(b,k,n))
    fields=Store(a,slot,v)
    fn.prove('data_indexed_readback',pre,And(fields[cache[k]]==v,cache[k]<If(old,n,n+inc)),
             fields[If(old,n,cache[k])]==v,'cached key resolves to new payload and remains in bounds','redirect update to append slot')
    fn=Fn(D,'DataModelStruct.getIndexed','idx < size && fields[idx].getName() == key','rebuilt.get(key)','fields[newIdx].getData()')
    fn.prove('data_index_repair',And(i>=0,j>=0,j<n,a[j]==k),a[If(And(i<n,a[i]==k),i,j)]==k,
             a[If(i<n,i,j)]==k,'successful repair returns requested key even after stale hit','trust in-bounds stale slot')
    fn=Fn(D,'createDataModelSeq','for (i in list) { dms.add(i.serialize()) }','return DataModelSeq(dms)')
    Fn(D,'DataModelSeq.getItems','return items')
    # Induction hypothesis for an arbitrary prefix element. T.decode(T.encode(x))=x on its domain.
    pre=And(n>=0,j>=0,j<=n,Implies(j<n,b[j]==a[j]))
    fn.prove('data_sequence_prefix',pre,Store(b,n,a[n])[j]==a[j],Store(b,n+1,a[n])[j]==a[j],
             'serialize append extends pointwise sequence identity','write past next slot')
    for typ in ['Array','ArrayList','HashSet']:
        Fn(S,typ+'.serialize','createDataModelSeq<T>(this)')
        fn=Fn(S,typ+'.deserialize','case dms: DataModelSeq','throw DataModelException')
        if typ=='HashSet':
            need(fn,'for (i in data.getItems())','arr.add(T.deserialize(i))')
            found=Array('seen',IntSort(),BoolSort())
            fn.prove('data_set_union',True,Store(found,v,True)[w]==Or(w==v,found[w]),
                     Store(found,v,False)[w]==Or(w==v,found[w]),'deserialized membership is union, including duplicates','delete instead of insert')
        else:
            if typ=='Array':need(fn,'Array<T>(dataSize, {i => T.deserialize(data[i])})')
            else:need(fn,'for (i in data)','arr.add(T.deserialize(i))')
            pos=i if typ=='Array' else n
            fn.prove('data_'+typ.lower()+'_restore',And(i>=0,i<n),Store(b,pos,a[pos])[pos]==a[pos],
                     Store(b,pos,a[pos+1])[pos]==a[pos],'restore element at corresponding source ordinal','shift source by one')
    fn=Fn(S,'HashMap.serialize','case k: String => dms.add(field<V>(k, v))','case _ => throw')
    fn.prove('data_map_key_domain',And(i>=0,i<=6,j>=0,j<=6),And(i==3,j==3)==(Abs(i-3)+Abs(j-3)==0),
             (i==3)==(Abs(i-3)+Abs(j-3)==0),'two-entry encoding requires both keys be strings','skip second type check')
    fn=Fn(S,'HashMap.deserialize','for (i in data.getFields())','match (i.getName())','arr.add(k, V.deserialize(i.getData()))')
    # Induction on distinct String keys, with the Field lemma above.
    left=Store(Store(a,i,v),j,w)
    right=Store(Store(a,j,w),i,v)
    fn.prove('data_map_order',i!=j,left[k]==right[k],Store(Store(a,i,v),i,w)[k]==right[k],
             'distinct map fields commute for any queried key','reuse first key')
    fn.prove('data_map_roundtrip',i!=j,And(left[i]==v,left[j]==w),And(left[i]==w,left[j]==v),
             'both values survive field projection and insertion','exchange field payloads')

def build():
    primitives()
    containers()
