"""Reflection lookup and metadata safety, conditional on native count contracts."""
from engine import *
T='reflect/type_info_cjnative'
C='reflect/class_type_info_cjnative'
S='reflect/struct_type_info_cjnative'
F='reflect/function_info_cjnative'
U='reflect/utils'
x,y,z,n,i,j,k,h=Ints('x y z n i j k h')
present,root,null,kind,box,anytype,sub,other=Bools('present root null kind box anytype sub other')
b=Body(T,727).need('if (supertype.qualifiedName == "Any") { return true }','if (isBox(supertype._info))','isSubType(_info, realTi)')
lookup=Function('isSubtype',IntSort(),IntSort(),BoolSort())
answer=Or(anytype,lookup(x,If(box,changed(y,z),z)))
b.prove('subtype_box','Any short-circuits and boxed supertype delegates to first type argument',
        'use box itself instead of its argument',x!=0,answer==Or(anytype,If(box,lookup(x,y),lookup(x,z))))
b=Body(T,682).need('if (pointer == _info) { continue }','if (this != anyType)','if (!hasAny) { interfaceList.add(anyType) }')
added=And(Not(root),b.e('!hasAny',('!',''),hasAny=present))
b.prove('super_any','non-Any hierarchy contains Any exactly once given duplicate-free inputs',
        'append only when already present',Not(root),If(present,1,0)+If(added,1,0)==1)
b=Body(C,93).need('if (qualifiedName == "Object") { None<ClassTypeInfo> }','if (pointer.isNull()) { throw',
                  'as ClassTypeInfo) ?? throw MisMatchException')
tag=If(root,0,If(b.branch('pointer.isNull()',null,Not(null)),1,If(kind,3,2)))
b.prove('parent','only Object has no parent and only a nonnull class yields Some','invert parent null guard',
        BoolVal(True),And((tag==0)==root,(tag==3)==And(Not(root),Not(null),kind)))
b=Body('reflect/interface_type_info_cjnative',85).need('if (ti.name == "Nothing") { continue }','if (ti.isSubtypeOf(curType))')
b.prove('subtypes','Nothing excluded even when subtype relation holds','remove bottom exclusion',BoolVal(True),
        And(changed(Not(root),BoolVal(True)),sub)==And(sub,Not(root)))
b=Body(T,745)
match=b.e('fn.name == name && matchesParameters(fn.parameters, parameterTypes)',('&&','||'),
          name=x,**{'fn.name':y,'matchesParameters(fn.parameters, parameterTypes)':present})
b.prove('overload','matching requires both requested name and parameter vector','accept either discriminator',
        BoolVal(True),match==And(x==y,present))
b=Body(C,176)
b.need('for (variable in variableArray().items where variable.name == name) { return variable }')
first=b.e('variable.name == name',('==','!='),name=x,**{'variable.name':y})
b.prove('class_field','first matching class field wins even with duplicate names','invert name filter',
        BoolVal(True),If(first,0,If(z==x,1,-1))==If(y==x,0,If(x==z,1,-1)))
b=Body(S,111).need('return variable','throw InfoNotFoundException')
found=b.e('variable.name == name',('==','!='),name=x,**{'variable.name':z})
b.prove('struct_field','extending a failed struct lookup succeeds iff appended field matches',
        'invert appended field test',y!=x,Or(y==x,found)==Or(y==x,z==x))
b=Body(S,91).need('for (i in 0..args.size)','parameterTypes.add(TypeInfo.of(args[i]))')
b.prove('struct_construct','constructor argument collection builds synchronized prefixes','skip one argument index',
        span(i,n),And(i+changed(1,2)<=n,i+changed(1,2)==i+1))
b=Body(T,842).need('if (name[0] == b\'$\')','name[1..name.size - 3]')
short=b.e('name.size < 4',('4','3'),**{'name.size':n})
b.prove('property_slice','property name is between dollar and three-byte accessor suffix','admit three-byte member',
        And(n>0,Not(short)),window(1,n-3,n))
for file,line,count,lookup_name,tagname in [
    (F,969,'actualParametersNum','getActualParameterInfo','parameter'),
    ('reflect/variable_info_cjnative',423,'num','getInstanceFieldInfo','field')]:
    b=Body(file,line).need('Int64('+count+')',lookup_name+'(','if (pointer.isNull()) { throw')
    width=b.num(r'UInt(\d+)\(index\)')
    idx=i%(2**width)
    mutant=i%(2**(16 if tagname=='parameter' else 8))
    b.prove(tagname+'_slot','UInt32 native '+tagname+' access preserves each callback index',
            'narrow '+tagname+' offset',And(span(i,n),n<=U32),
            And(changed(idx,mutant)==i,changed(idx,mutant)<n))
b=Body(F,993)
wrong=Or(b.e('genericTypeParameters.size != genericParams.size',**{'genericTypeParameters.size':h,'genericParams.size':j}),
         b.e('args.size != actualParamSize',('!=','<'),actualParamSize=n,**{'args.size':k}))
b.prove('generic_arity','generic call admits exactly two independently matching lengths','allow extra value arguments',
        And(h>=0,j>=0,k>=0,n>=0),Not(wrong)==And(h==j,k==n))
b=Body(U,82)
bad=b.e('params.size != types.size',('!=','>'),**{'params.size':k,'types.size':n})
b.prove('parameter_window','type loop cannot outgrow formal parameter list','allow short formals',
        And(k>=0,span(i,n),Not(bad)),span(i,k))
mis=b.e('!refEq(actual, types[i]) && actual != types[i]',('&&','||'),actual=x,
        **{'refEq(actual, types[i])':present,'types[i]':y})
b.prove('parameter_identity','reference shortcut respects structural type equality','require identical references',
        Implies(present,x==y),Not(mis)==(x==y))
b=Body(F,267).need('if (genericParams.size > 0)','checkArgsSizeAndType(parameters, args)','checkMethodDeclaringClassType(instance, _declaringTypeInfo)')
deny=b.e('isAbstract() && nullEntryPointer',('&&','||'),nullEntryPointer=null,**{'isAbstract()':root})
b.prove('method_entry','non-generic abstract dispatch permitted only with an entry point',
        'reject abstract overrides with entry points',root,Not(deny)==Not(null))
b=Body(T,86).need('if (parenDepth > 0) { parenDepth-- }')
comma=b.e("name[idx] == b',' && parenDepth == 0",('== 0','>= 0'),parenDepth=h,**{'name[idx]':x})
b.prove('template_comma','commas nested in function parameters do not split a template','ignore parentheses',
        And(h>=0,x==44),comma==(h==0))
b=Body(T,283)
b.prove('prefix_access','surviving prefix comparison reads within both byte arrays','allow one-byte overhang',
        And(i>=0,span(j,k),Not(b.e('start + prefix.size > bytes.size',('>','> 1 +'),start=i,
            **{'prefix.size':k,'bytes.size':n}))),span(i+j,n))
b=Body('reflect/variable_info_cjnative',136).need('if (!this.isMutable())','checkDeclaringClassType(instance) checkValueType(newValue, typeInfo) setInstanceFieldValue')
receiver=Body('reflect/variable_info_cjnative',145)
value=Body(U,148)
wrong_owner=receiver.e('!instanceTypeInfo.isSubtypeOf(declaringClassTypeInfo)',
                       **{'instanceTypeInfo.isSubtypeOf(declaringClassTypeInfo)':sub})
wrong_value=value.e('!valueTypeInfo.isSubtypeOf(typeInfo)',**{'valueTypeInfo.isSubtypeOf(typeInfo)':other})
write=And(present,Not(wrong_owner),Not(changed(wrong_value,wrong_owner)))
b.prove('field_write','mutable field requires compatible receiver and value independently',
        'repeat receiver check in place of value check',BoolVal(True),write==And(present,sub,other))
b=Body('reflect/parameter_info_cjnative',30)
b.need('Int64(getParameterIndex(_info))')
idx=BitVec('metadata_index',32)
b.prove('parameter_widen','unsigned parameter index widens without sign changes',
        'sign extend metadata index',BoolVal(True),
        And(changed(ZeroExt(32,idx),SignExt(32,idx))>=0,Extract(31,0,ZeroExt(32,idx))==idx))
