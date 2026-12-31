"""Byte boundaries and normalization steps, with a bounded structural scan."""
from engine import *

P,U = 'fs/path','fs/utils'

def scans():
    # Arbitrary six-byte non-NUL POSIX path, partitioned by slash membership.
    n = Int('path_length')
    slash = [Bool('slash%d'%j) for j in range(6)]
    root = If(slash[0],1,0)
    pre = bounds(n,1,6)
    # Independent forward fold. Record the last nonseparator, beginning of
    # its run, and the previous run's one-past-end.
    first = stop = parent = root
    for i in range(6):
        data = And(i<n,Not(slash[i]))
        begin = And(data,True if i==0 else slash[i-1])
        parent = If(begin,stop,parent)
        first = If(begin,i,first)
        stop = If(data,i+1,stop)
    def backward(t):
        idx = n-int(capture(t,r'var end = path.size - (\d+)'))
        for var,cmp,neg in re.findall(r'while \((\w+) (>=|>) rootLen\) { if \((!?)isSlash',t):
            for j in reversed(range(6)):
                active = j>=root if cmp=='>=' else j>root
                skip = slash[j] if neg else Not(slash[j])
                idx = If(And(idx==j,active,skip),j-1,idx)
            if var=='end':
                end=idx
        if 'var start' not in t:
            return idx+int(capture(t,r'\.\.end \+ (\d+)'))
        a,b = capture(t,r'path\[start \+ (\d+)\.\.end \+ (\d+)\]')
        c = int(capture(t,r'path\[rootLen\.\.end \+ (\d+)\]'))
        return If(idx>=root,idx+int(a),root),end+If(idx>=root,int(b),c)
    for line in (240,269):
        b=Body(U,line,'end--','getRootLen(path)')
        b.pair(f'parent_prefix_{line}','end + 1','end + 2',pre,lambda t: backward(t)==parent)
        b.pair(f'parent_strip_runs_{line}','!isSlash(path[end])','isSlash(path[end])',
               pre,lambda t: backward(t)==parent,occurrence=-1)
    for line in (297,317):
        b=Body(U,line,'start--','end--','var start = end')
        b.pair(f'filename_last_run_{line}','start + 1','start + 0',pre,
               lambda t: And(backward(t)[0]==first,backward(t)[1]==stop))
        b.pair(f'filename_root_empty_{line}','rootLen..end + 1','rootLen..end + 2',
               And(pre,n==root),lambda t: backward(t)[0]==backward(t)[1])
        b.pair(f'filename_trailing_separator_{line}','!isSlash(path[end])','isSlash(path[end])',
               And(pre,slash[5],n==6),lambda t: backward(t)[1]==stop)

def verify():
    n,m,r,i,j,k,dot = Ints('size right root i j len dot')
    a,slash,letter,colon = Bools('absolute slash letter colon')
    scans()
    for line in (525,532):
        Body(P,line,'throw IllegalArgumentException').test('path_empty_guard_'+str(line),
            'path.isEmpty()','!path.isEmpty()',bounds(n),lambda fail: Implies(Not(fail),n>0),path_isEmpty=n==0)
    Body(P,538,'throw IllegalArgumentException').pair('path_nul_rejected','0u8','1u8',bounds(i,0,255),
        lambda t: Implies(i!=int(capture(t,r'indexOf\((\d+)u8')),i!=0))
    Body(P,570,'throwIfEmpty(name, path, isInput)','throwIfContainsNullByte(name, path, isInput)')
    for line,call in [(93,'getParent'),(113,'getFileName'),(133,'getFileName'),(148,'getFileName'),
                      (163,'isAbsolutePath'),(177,'isAbsolutePath'),(223,'path.isEmpty')]:
        b = Body(P,line,call+'(')
        def valid(t):
            fn = capture(t,r'PathValidator\.(\w+)\("path", _rawPath, false\)')
            fail = Or(a, And(fn=='throwIfEmptyOrContainsNullByte',n==0))
            return Implies(Not(fail),And(n-1>=0,Not(a)))
        b.pair('path_nonempty_receiver_'+str(line),'throwIfEmptyOrContainsNullByte','throwIfContainsNullByte',bounds(n),valid)
    b=Body(P,133,"name.lastIndexOf(b'.')",'return ""')
    b.test('extension_partition','dot + 1','dot + 0',And(bounds(n),bounds(dot,0,n-1)),
           lambda start: And(bounds(start,1,n),dot+1+(n-start)==n),dot=dot)
    b.test('extension_trailing_dot','dot + 1','dot + 2',And(bounds(n,1),dot==n-1),
           lambda start: n-start==0,dot=dot)
    Body(P,148,"name.lastIndexOf(b'.')").pair('stem_leading_dot','[..dot]','[..dot + 1]',
        And(n>0,dot==0),lambda t: scalar(capture(t,r'name\[\.\.(.*?)\]'),dot=dot)==0)
    for line in (341,349):
        b=Body(U,line,'isSlash(path[0])','return 1')
        b.test('posix_root_'+str(line),'path.size > 0','path.size >= 0',bounds(n),
               lambda g: bounds(If(And(g,slash),1,0),0,n),path_size=n)
    for line in (154,162):
        b=Body(U,line,'path[0].isAsciiLetter()','isSlash(path[2])')
        b.test('windows_drive_guard_'+str(line),'path.size >= 3','path.size >= 2',bounds(n),
               lambda g: Implies(And(g,letter,colon),2<n),path_size=n)
    for line in (449,506):
        b=Body(U,line,'return 3','return 2','isSlash(raw[2])')
        b.test('windows_drive_root_'+str(line),'raw.size > 2','raw.size > 1',bounds(n,2),
               lambda g: bounds(If(And(g,slash),3,2),2,n),raw_size=n)
        b.test('windows_unc_prefix_'+str(line),'raw.size > 7','raw.size >= 7',bounds(n,1),
               lambda g: Implies(g,n>=8),raw_size=n)
    b=Body(U,587,'prevSlash = true','n--','if (n == 0)')
    b.test('unc_separator_boundary','i + 1','i + 2',And(bounds(n),bounds(i,0,n-1)),
           lambda end: bounds(end,1,n),i=i)
    for line in (183,201):
        b=Body(P,line,'path[i + 2]','path[i - 1]')
        b.test('windows_special_prefix_scan_'+str(line),'path.size - 2','path.size - 1',
               And(bounds(n,4),i>=1),lambda stop: Implies(i<stop,bounds(i+2,0,n-1)),path_size=n)
    b=Body(P,223,'if (path.isEmpty())','return this','_rawPath + SLASH_STRING','throw FSException')
    b.pair('join_empty_suffix','if (isSlash(','if (!isSlash(',And(bounds(n,1,MAX-1),m==0),
           lambda t:If(scalar(capture(t,r'if \((!?isSlash)\('),isSlash=slash),n,n+1)==n+If(slash,0,1))
    b.pair('join_absolute_rejection','if (isAbsolutePath(path))','if (!isAbsolutePath(path))',m>0,
           lambda t: Implies(Not(scalar(capture(t,r'if \((!?isAbsolutePath)\(path\)'),isAbsolutePath=a)),Not(a)))
    b.pair('join_single_boundary','!isSlash','isSlash',n>0,lambda t:
           If(scalar(capture(t,r'addSlash = (!?isSlash)'),isSlash=slash),1,0)+If(slash,1,0)==1)
    b.test('join_final_byte','_rawPath.size - 1','_rawPath.size + 1',bounds(n,1),
           lambda idx: bounds(idx,0,n-1),_rawPath_size=n)
    b=Body(U,775,'if (addSlash) { 1 } else { 0 }','buf.setUnchecked(leftLen','leftRaw.copyTo')
    join=And(n>0,m>0,n+m+1<=MAX)
    b.test('join_copy_extent','leftLen + slashLen + rightLen','leftLen + rightLen',join,
           lambda end: And(end-m>=n,Implies(slash,n<end-m)),leftLen=n,rightLen=m,slashLen=If(slash,1,0))
    b.pair('join_suffix_offset','leftLen + slashLen, rightLen','leftLen + 0, rightLen',join,
           lambda t: scalar(capture(t,r'rightRaw.copyTo\(buf, 0, (.*?), rightLen'),leftLen=n,slashLen=If(slash,1,0))
                     +m==n+If(slash,1,0)+m)
    b=Body(P,329,'return Path(rootString)','var (left, right, newIdx) = (rootLen, rootLen, rootLen)')
    for label,guard in [('empty','_rawPath.isEmpty()'),('collapsed','newIdx == 0')]:
        b.pair('normalize_'+label,'Path(".")','Path("")',n==0,
               lambda t: n + len(capture(t,re.escape(guard)+r'\) { return Path\("([^"]*)"'))==1,
               occurrence=int(label=='collapsed'))
    b.test('normalize_root_fixed','_rawPath.size == rootLen','_rawPath.size < rootLen',
           And(bounds(n,1),r==n),lambda g: And(g,n-r==0),_rawPath_size=n,rootLen=r)
    b.test('normalize_cursor','right < _rawPath.size','right <= _rawPath.size',
           And(bounds(n),bounds(i,0,n)),lambda g: Implies(g,bounds(i+1,1,n)),right=i,_rawPath_size=n)
    b.test('normalize_segment_length','right - left','right + left',And(bounds(n),bounds(i,0,j),j<=n),
           lambda length: And(length>=0,i+length<=n),right=j,left=i)
    b=Body(P,398,'raw.copyTo(newPath, start, pos, len)','pos++','return newPathIdx')
    domain=And(bounds(n),bounds(r,0,i),j>=i+If(i==r,0,1),k>=1,j+k<=n)
    b.test('normalize_separator_space','pos != rootLen','pos == rootLen',domain,
           lambda add: i+If(add,1,0)+k<=n,pos=i,rootLen=r)
    b.test('normalize_copy_end','pos + len','pos + len + 1',domain,
           lambda end: bounds(end,r,n),pos=i+If(i==r,0,1),len=k)
    b.test('normalize_empty_segment','len == 0','len < 0',bounds(k),lambda g: Implies(Not(g),k>=1),len=k)
    b.test('normalize_dotdot_window','len == 2','len >= 1',bounds(k),lambda g: Implies(g,k>=2),len=k)
    b=Body(P,415,'return newIdx','newPath[rootLen - 1]','prev--')
    b.test('dotdot_root_floor','rootLen > 0','rootLen >= 0',bounds(r),
           lambda g: Implies(g,r-1>=0),rootLen=r)
    b.pair('dotdot_absolute_clamp','return newIdx }','return newIdx + 2 }',And(i==r,r>0),
           lambda t: scalar(capture(t,r'return (newIdx.*?) }'),newIdx=i)==r)
    b.test('dotdot_relative_bytes','newIdx + 2','newIdx + 3',And(i==r,r>=0,i+2<=n),
           lambda end: bounds(end,r+2,n),newIdx=i)
    b.test('dotdot_repeated_parent','newIdx + 3','newIdx + 4',And(i>=r+2,r>=0,i+3<=n),
           lambda end: bounds(end,i+3,n),newIdx=i)
    b.test('dotdot_scan_sentinel','prev >= rootLen','prev >= rootLen - 1',And(r>=0,j<i),
           lambda g: Implies(g,j-1>=r-1),prev=j,rootLen=r)
    b.pair('dotdot_pop_first','prev + 1','prev + 0',And(r>=0,j==r-1),
           lambda t:scalar(capture(t,r'else { (prev [^}]+) }'),prev=j)==r,occurrence=-1)
    for line in (240,269,297,317):
        scan=Body(U,line,'var end = path.size - 1','end--')
        scan.test('path_scan_floor_'+str(line),'end >= rootLen','end >= rootLen - 1',
                  And(bounds(n,1),bounds(r,0,n),bounds(i,r-1,n-1)),
                  lambda more:Implies(more,And(i>=0,i-1>=r-1)),end=i,rootLen=r)
    # The Windows helper is partial. Public normalize/parent/fileName
    # avoid this state via their empty path branches.
    for line in (449,506):
        win=Body(U,line,'if (isSlash(raw[0]))')
        sizes=list(map(int,re.findall(r'raw.size > (\d+)',win.text.split('if (isSlash(raw[0]))')[0])))
        witness('windows_empty_root_'+str(line),And(n==0,*[n<=s for s in sizes],0>=n),length=n,index=IntVal(0))
