-------------------------- MODULE FsIoNetProc --------------------------
EXTENDS Integers, Sequences, TLC
CONSTANT Bound
VARIABLE s
\* Independent initial states avoid an irrelevant Cartesian product.
Min(a,b) == IF a < b THEN a ELSE b
Max(a,b) == IF a > b THEN a ELSE b
Span == 0..Bound
Roots == {"relative","driveRelative","posix","drive","unc","device"}
Anchored(r) == r \notin {"relative","driveRelative"}
PathInit == \E r \in Roots : s = [kind |-> "path", root |-> r, stack |-> <<>>]
Part(r,p,x) ==
    IF x = "." THEN p
    ELSE IF x # ".." THEN Append(p,x)
    ELSE IF Len(p) = 0 THEN IF Anchored(r) THEN p ELSE <<x>>
    ELSE IF p[Len(p)] = ".." THEN Append(p,x)
    ELSE SubSeq(p,1,Len(p)-1)
RECURSIVE Fold(_,_)
Fold(r,p) == IF Len(p) = 0 THEN <<>>
             ELSE Part(r,Fold(r,SubSeq(p,1,Len(p)-1)),p[Len(p)])
PathStep ==
    \E x \in {".","..","a","b"} :
        LET q == Part(s.root,s.stack,x) IN
        /\ Len(q) <= Bound
        /\ s' = [s EXCEPT !.stack = q]
PathSafe ==
    /\ s.root \in Roots
    /\ Len(s.stack) <= Bound
    /\ Anchored(s.root) => \A i \in DOMAIN s.stack : s.stack[i] # ".."
    /\ Fold(s.root,s.stack) = s.stack

Modes == {"Read","Write","ReadWrite","Append"}
FileInit ==
    \E m \in Modes, n \in Span :
        s = [kind |-> "file", mode |-> m, closed |-> FALSE,
             pos |-> IF m = "Append" THEN n ELSE 0,
             size |-> IF m = "Write" THEN 0 ELSE n, original |-> n]
FileStep ==
    /\ ~s.closed
    /\ \/ s' = [s EXCEPT !.closed = TRUE]
       \/ /\ s.mode # "Append"
          /\ \E i \in Span : s' = [s EXCEPT !.pos = i]
       \/ /\ s.mode \in {"Write","ReadWrite"}
          /\ \E i \in Span : s' = [s EXCEPT !.size = i]
       \/ /\ s.mode \in {"Read","ReadWrite"} /\ s.pos < s.size
          /\ s' = [s EXCEPT !.pos = @+1]
       \/ /\ s.mode # "Read" /\ s.pos < Bound
          /\ s' = [s EXCEPT !.pos = @+1, !.size = Max(@,s.pos+1)]
FileSafe ==
    /\ s.pos \in Span /\ s.size \in Span /\ s.closed \in BOOLEAN
    /\ s.mode = "Read" => s.size = s.original
    /\ s.mode = "Append" => s.pos = s.size /\ s.size >= s.original

\* endPos is a ghost EOF, independent of the signed remaining length.
ByteInit == \E c \in Span :
    s = [kind |-> "byte", pos |-> 0, avail |-> 0, cap |-> c, endPos |-> 0]
ByteStep ==
    \/ \E i \in Span : s' = [s EXCEPT !.pos = i, !.avail = @ + s.pos - i]
    \/ \E n \in 1..Bound :
        LET k == Min(n,s.avail) IN
        /\ k > 0
        /\ s' = [s EXCEPT !.pos = @+k, !.avail = @-k]
    \/ \E n \in 1..Bound :
        LET base == IF s.avail < 0 THEN s.pos ELSE s.cap
            c == IF n <= s.cap-s.pos-Max(0,s.avail) THEN s.cap
                 ELSE Max(base+n,s.cap+(s.cap \div 2))
        IN /\ c <= Bound
           /\ s' = [s EXCEPT !.cap = c, !.avail = Max(0,@)+n,
                            !.endPos = Max(s.endPos,s.pos)+n]
    \/ \E n \in Span :
        LET c == IF n <= s.cap THEN s.cap ELSE Max(n,s.cap+(s.cap \div 2))
        IN /\ c <= Bound
           /\ s' = [s EXCEPT !.pos = Min(@,n), !.avail = n-Min(s.pos,n),
                            !.cap = c, !.endPos = n]
ByteSafe ==
    /\ s.pos \in Span /\ s.cap \in Span /\ s.endPos \in 0..s.cap
    /\ s.pos+s.avail = s.endPos

\* Physical cursor, logical cursor and local buffer cursor are distinct.
StreamInit == \E k \in {"in","out"} :
    s = [kind |-> k, phys |-> 0, logical |-> 0, cur |-> 0, avail |-> 0]
Cap == 2
Unread == Max(s.avail,0)
InputStep ==
    \/ /\ s.avail = 0
       /\ \E n \in 0..Min(Cap,Bound-s.phys) :
           s' = IF n = 0 THEN [s EXCEPT !.avail = -1]
                ELSE [s EXCEPT !.cur = 0, !.avail = n, !.phys = @+n]
    \/ \E n \in 1..Unread :
           s' = [s EXCEPT !.cur = @+n, !.avail = @-n, !.logical = @+n]
    \/ /\ s.avail = 0
       /\ \E n \in 1..(Bound-s.phys) :
           s' = [s EXCEPT !.phys = @+n, !.logical = @+n]
    \/ \E d \in (-s.logical)..(Bound-s.logical) :
           s' = [s EXCEPT !.phys = @+(d-Unread), !.logical = @+d,
                          !.cur = 0, !.avail = 0]
OutputStep ==
    \/ \E n \in 1..(Bound-s.logical) :
         LET fit == n < Cap /\ n <= Cap-s.cur
         IN s' = [s EXCEPT !.logical = @+n,
                      !.phys = IF fit THEN @ ELSE @+s.cur+(IF n >= Cap THEN n ELSE 0),
                      !.cur = IF fit THEN @+n ELSE IF n >= Cap THEN 0 ELSE n]
    \/ \E d \in (-s.logical)..(Bound-s.logical) :
         s' = [s EXCEPT !.phys = @+s.cur+d, !.logical = @+d, !.cur = 0]
StreamSafe ==
    /\ s.phys \in Span /\ s.logical \in Span /\ s.cur \in 0..Cap
    /\ IF s.kind = "in" THEN
          /\ s.avail \in (-1)..(Cap-s.cur)
          /\ s.phys-Unread = s.logical
       ELSE s.phys+s.cur = s.logical

\* Field-level parsing. gap is the number of explicit words before "::".
IPInit == \E w \in {4,8} :
    s = [kind |-> "ip", width |-> w, fields |-> <<>>, gap |-> -1]
IPStep ==
    \/ /\ Len(s.fields) < s.width-(IF s.gap < 0 THEN 0 ELSE 1)
       /\ \E x \in {0,1} : s' = [s EXCEPT !.fields = Append(@,x)]
    \/ /\ s.width = 8 /\ s.gap < 0 /\ Len(s.fields) < 8
       /\ s' = [s EXCEPT !.gap = Len(s.fields)]
IPSafe ==
    LET n == Len(s.fields)
        g == s.gap
        fill == [i \in 1..(8-n) |-> 0]
    IN /\ n <= s.width
       /\ g # -1 =>
           /\ s.width = 8 /\ g \in 0..n /\ n < 8
           /\ LET expanded == SubSeq(s.fields,1,g) \o fill \o SubSeq(s.fields,g+1,n)
              IN /\ Len(expanded) = 8
                 /\ \A i \in 1..n : expanded[IF i <= g THEN i ELSE i+8-n] = s.fields[i]

\* Three bits abstract the validated Pipe redirects. Cache publication
\* and successful stream cleanup are separate critical sections.
ProcInit == s = [kind |-> "proc", phase |-> "new", pipes |-> 0, owned |-> 0,
                 code |-> -1, cached |-> -1, reaps |-> 0]
ProcStep ==
    \/ /\ s.phase = "new"
       /\ \E p \in 0..7 : s' = [s EXCEPT !.phase = "setup", !.pipes = p, !.owned = p]
    \/ /\ s.phase \in {"new","setup"}
       /\ s' = [s EXCEPT !.phase = "failed", !.owned = 0]
    \/ /\ s.phase = "setup" /\ s' = [s EXCEPT !.phase = "live"]
    \/ /\ s.phase = "live" /\ s' = [s EXCEPT !.phase = "timeout"]
    \/ /\ s.phase \in {"live","timeout"}
       /\ \E c \in {0,1} : s' = [s EXCEPT !.phase = "exited", !.code = c]
    \/ /\ s.phase = "exited"
       /\ s' = [s EXCEPT !.phase = "reaped", !.cached = s.code, !.reaps = @+1]
    \/ /\ s.phase = "reaped" /\ s' = [s EXCEPT !.phase = "done", !.owned = 0]
ProcSafe ==
    /\ s.owned = (IF s.phase \in {"failed","done"} THEN 0 ELSE s.pipes)
    /\ s.pipes \in 0..7
    /\ IF s.phase \in {"reaped","done"}
       THEN s.cached = s.code /\ s.code \in {0,1} /\ s.reaps = 1
       ELSE s.reaps = 0 /\ s.cached = -1

Init == PathInit \/ FileInit \/ ByteInit \/ StreamInit \/ IPInit \/ ProcInit
Next ==
    \/ UNCHANGED s
    \/ CASE s.kind = "path" -> PathStep
         [] s.kind = "file" -> FileStep
         [] s.kind = "byte" -> ByteStep
         [] s.kind = "in" -> InputStep
         [] s.kind = "out" -> OutputStep
         [] s.kind = "ip" -> IPStep
         [] s.kind = "proc" -> ProcStep
Safe == CASE s.kind = "path" -> PathSafe
          [] s.kind = "file" -> FileSafe
          [] s.kind = "byte" -> ByteSafe
          [] s.kind \in {"in","out"} -> StreamSafe
          [] s.kind = "ip" -> IPSafe
          [] s.kind = "proc" -> ProcSafe
Spec == Init /\ [][Next]_s
=============================================================================
