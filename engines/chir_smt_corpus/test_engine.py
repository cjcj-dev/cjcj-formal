from corpus import *
from extract import *
from checker import *
import time,sys
for p in (sys.argv[1:] or [*NEGATIVE,*POSITIVE,*SELECTION]):
 m=Module(p,BASE/'dumps'/f'{p}.chirtxt')
 for a in m.selected():
  print(a[0],end=' ',flush=True)
  start=time.time()
  f=Function(m,*a)
  e=Engine(f)
  e.explore()
  print('ar',len(f.arms),'vc',len(f.checks),'cuts',len(e.cuts),end=' ',flush=True)
  for key in f.arms:
   if not any(e.solve(t.pc) is not None for t in e.reached[key]):print('DEAD',key,end=' ')
  for k,(i,h) in f.checks.items():
   if any(e.solve(z.simplify(t.pc)) is not None for t in e.sites[k]): print('BAD',k,h,f.location(i),end=' ',flush=True)
  print(round(time.time()-start,3),flush=True)
