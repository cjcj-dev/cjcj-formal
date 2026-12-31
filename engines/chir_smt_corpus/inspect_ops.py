from scan import *
from corpus import *
for p,sel in SELECTION.items():
 s=open(glob.glob(p+'/*CHIR/0*')[0]).read()
 g=dict(re.findall(r'^global (\S+): .*? = (.*)$',s,re.M))
 fs=list(funcs(p))
 print(p)
 for n in sel.split():
  matched=[f for f in fs if str(len(n))+n+'H' in f.splitlines()[0] and (p!='core' or 'RangeIlE' in f.splitlines()[0])]
  if len(matched)!=1:print(n,len(matched))
  for f in matched:
   for a in set(re.findall(r'Load (@\S+)',f)):
    if not re.fullmatch(r'-?\d+',g.get(a,'')):print(n,a,g.get(a))
   print('',end='')
   ops=set(re.findall(r'= (\w+)',f)) - set('Debug Allocate Constant Load Store LShift RShift BitOr BitAnd BitXor Neg Not Add Sub Mul Div Mod NumericCast Equal NotEqual GE LE GT LT Field FieldByName Tuple ClassStaticCast GetElementByName'.split())
   if ops:print(n,ops, re.findall(r'Apply (\S+)',f)[:3])
