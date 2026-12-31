import re,glob,sys
def funcs(p):
 s=open(glob.glob(p+'/*CHIR/0*')[0]).read()
 for f in re.findall(r'^func @.*? \{\n(?s:.*?)^\}',s,re.M):
  yield f
if __name__=='__main__':
 for p in sys.argv[1:]:
  print(p)
  for f in funcs(p):
   name=f.splitlines()[0]
   if not re.search(r': \((?:(?:U?Int\w+|Bool|Rune)(?:, )?)+\) -> (?:U?Int|Bool|Tuple|Rune)',name):continue
   if 'Apply' in f or 'Invoke' in f or 'Intrinsic' in f:continue
   print(name.split(': (')[0][6:],f.count('Branch'),len(f.splitlines()),'*' if 'MultiBranch' in f else '')
