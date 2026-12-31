from pathlib import Path
import sys
for i in sys.argv[1:]:
 f=next(Path('/tmp/cangjie_spec/docs').glob('Chapter_'+i+'*'))
 en=False
 for n,l in enumerate(f.read_text().splitlines(),1):
  if l.startswith(':::'):en=l.startswith(':::en')
  elif l and (en or l.startswith('#')):print(n,l)
