---------------------- MODULE SpecStdlibTimeSortSync ----------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Fault
VARIABLE s
\* Disjoint union of independent experiments. All indexes on Cangjie arrays
\* below are zero-based, TLA sequences use one-based indexes.
Bit(p) == IF p THEN 1 ELSE 0
When(p,x) == IF p THEN {x} ELSE {}

\* 1. Local date at ordinal d (zero based). ISO is the Thursday rule.
Years == {1899,1900,1999,2000,2004,2009,2015,2016,2019,2020,2021,2100}
Leap(y) == y%4=0 /\ (y%100#0 \/ y%400=0)
YearDays(y) == 365+Bit(Leap(y))
Jan(y) == LET n == y-1 IN 365*n+n\div 4-n\div 100+n\div 400
Base == <<0,31,59,90,120,151,181,212,243,273,304,334,365>>
MonthStart(y,m) == Base[m]+Bit(m>2 /\ Leap(y))
MonthLen(y,m) == <<31,28,31,30,31,30,31,31,30,31,30,31>>[m]+Bit(m=2 /\ Leap(y))
Dates == UNION {{<<1,y,d>> : d \in {0,1,2,3,4,5,6,57,58,59,60,61} \cup
                     (YearDays(y)-7..YearDays(y)-1)} : y \in Years}
Iso(y,d) ==
    LET w == (Jan(y)+d+1)%7
        t == d+(IF w=0 /\ Fault#4 THEN -3 ELSE 4-w)
        delta == Bit(t>=YearDays(y))-Bit(t<0)
    IN <<y+delta,1+(t+Jan(y)-Jan(y+delta))\div 7>>
\* Reference interval for week k starts k-1 Mondays after Jan 4's Monday.
First(y) == Jan(y)+3-((Jan(y)+3)%7)
WeekSpec(y,d) ==
    LET x == Jan(y)+d
        a == IF x<First(y) THEN y-1 ELSE IF x>=First(y+1) THEN y+1 ELSE y
    IN <<a,1+(x-First(a))\div 7>>
DateOK(y,d) ==
    LET m == CHOOSE i \in 1..12 : MonthStart(y,i)<=d /\ d<MonthStart(y,i+1)
        dd == d-MonthStart(y,m)+1
    IN /\ dd \in 1..MonthLen(y,m)
       /\ \A i \in 1..12 : MonthStart(y,i+1)-MonthStart(y,i)=MonthLen(y,i)
       /\ Iso(y,d)[2] \in 1..53
       /\ Jan(y+1)-Jan(y)=YearDays(y)

\* Fixed-zone and TZif APIs reject non-fixed points of this clamp.
Offsets == {-90000,-89999,-3600,-1,0,1,3599,93599,93600}
Clamp(o) == IF o < -89999 THEN -89999 ELSE IF o>93599 THEN 93599 ELSE o
Accept(o) == ~(o < -(24*3600+3599) \/ o>25*3600+3599)
Pair(n) == <<n\div 10,n%10>>
ReadPair(p) == 10*p[1]+p[2]
OffsetOK(o) ==
    LET a == IF o<0 THEN -o ELSE o
        v == 3600*ReadPair(Pair(a\div 3600))+60*ReadPair(Pair((a%3600)\div 60))+ReadPair(Pair(a%60))
    IN /\ Clamp(o) \in -89999..93599
       /\ Accept(o) => (IF o<0 THEN -v ELSE v)=o

\* Check the fixed-width numeric tokens of yyyy-MM-ddTHH:mm:ss.
\* Separators are fixed literals. Fraction trimming is tested in Python.
CivilRoundTrip(y,d,sec) ==
    LET m == CHOOSE i \in 1..12 : MonthStart(y,i)<=d /\ d<MonthStart(y,i+1)
        day == d-MonthStart(y,m)+1
        year == 100*ReadPair(Pair(y\div 100))+ReadPair(Pair(y%100))
        mm == ReadPair(Pair(m))
        dd == ReadPair(Pair(day))
        hour == ReadPair(Pair(sec\div 3600))
        minute == ReadPair(Pair((sec%3600)\div 60))
        second == ReadPair(Pair(sec%60))
    IN /\ year=y /\ mm \in 1..12 /\ dd \in 1..MonthLen(year,mm)
       /\ Base[mm]+dd-1+Bit(mm>2 /\ Leap(year))=d
       /\ hour*3600+minute*60+second=sec

\* 2. Three tagged keys. Strict adjacent compares implement insertion.
\* Unstable mode permits either orientation of ties at the contract level.
Ids == <<1,2,3>>
Perms == {p \in [1..3 -> 1..3] : Cardinality({p[i] : i \in 1..3})=3}
Compare(a,k,p,i) ==
    LET x == k[p[i]]
        y == k[p[i+1]]
        r == [p EXCEPT ![i]=p[i+1], ![i+1]=p[i]]
    IN When(x<=y,p) \cup When(x>y \/ ((a=0 \/ Fault=5) /\ x=y),r)
Layer(a,k,P,i) == UNION {Compare(a,k,p,i) : p \in P}
Sorted(a,k) == Layer(a,k,Layer(a,k,Layer(a,k,{Ids},1),2),1)
Orders(a,k) == {p \in Perms : \A i,j \in 1..3 : i<j =>
    (k[p[i]]<k[p[j]] \/ (k[p[i]]=k[p[j]] /\ (a=0 \/ p[i]<p[j])))}

\* 3. maybeMerge on arbitrary positive runs with total <= 16.
RECURSIVE Total(_)
Total(r) == IF Len(r)=0 THEN 0 ELSE Head(r)+Total(Tail(r))
Collapse(r) ==
    LET n == Len(r)
    IN IF n<2 THEN 0 ELSE
       LET bad == (n>=3 /\ r[n-2]<=r[n-1]+r[n]) \/
                  (n>=4 /\ r[n-3]<=r[n-2]+r[n-1])
       IN IF bad /\ r[n-2]<r[n] THEN n-2
          ELSE IF bad \/ r[n-1]<=r[n] THEN n-1 ELSE 0
Settled(r) ==
    /\ \A i \in 1..(Len(r)-1) : r[i]>r[i+1]
    /\ \A i \in 1..(Len(r)-2) : r[i]>r[i+1]+r[i+2]
Combine(r,i) == SubSeq(r,1,i-1) \o <<r[i]+r[i+1]>> \o SubSeq(r,i+2,Len(r))
StackSteps(r,t) ==
    LET i == Collapse(r)
    IN IF i>0 THEN {<<3,Combine(r,i),t>>}
       ELSE IF t=16 THEN {<<3,r,t>>}
       ELSE {<<3,Append(r,x),t+x>> : x \in 1..(16-t)}
\* 4. One distinguished blocking call, competitors may try or release.
\* Positive wait amount is asleep, negative has been notified but must retry.
SemSteps(c,w) ==
    LET take == {<<4,c-a,w>> : a \in (IF Fault=2 THEN {} ELSE 0..c)}
        give == {<<4,IF a>2-c /\ Fault#1 THEN 2 ELSE c+a,IF w>0 THEN -w ELSE w>> : a \in 0..2}
        wait == IF w=0 THEN {<<4,c,a>> : a \in (c+1)..2}
                ELSE IF w<0 THEN {IF c+w>=0 THEN <<4,c+w,0>> ELSE <<4,c,-w>>} ELSE {}
    IN take \cup give \cup wait
SemRef(c,w) ==
    {<<4,n,w>> : n \in 0..c} \cup {<<4,n,IF w>0 THEN -w ELSE w>> : n \in c..2}
    \cup (IF w=0 THEN {<<4,c,n>> : n \in (c+1)..2} ELSE {})
    \cup When(w<0 /\ c>= -w,<<4,c+w,0>>) \cup When(w<0 /\ c< -w,<<4,c,-w>>)

\* 5. Worker = <<read depth,write depth,saved depth>>. Negative saved
\* depth means queued. Codes 1..2 mean notified, 3..4 mean timed out.
\* Both outcomes require restoring the saved depth before returning.
Idle == <<0,0,0>>
RWPair(p,q) ==
    LET r == p[1]  w == p[2]  h == p[3]
        free == q[1]+q[2]=0
    IN IF h#0 THEN
         When(h<0,<<<<0,0,2-h>>,q>>) \cup
         When(h>0 /\ free,<<<<0,IF h>2 THEN h-2 ELSE h,0>>,q>>)
       ELSE
         When(r<2 /\ q[2]=0,<<<<r+1,w,0>>,q>>) \cup
         When(r>0,<<<<r-1,w,0>>,q>>) \cup
         When(w<2 /\ free /\ (w>0 \/ r=0),<<<<r,w+1,0>>,q>>) \cup
         When(w>0,<<<<r,w-1,0>>,q>>) \cup
         When(w>0 /\ r=0,<<<<0,0,-w>>,q>>) \cup
         When(w>0 /\ q[3]<0,<<p,<<0,0,-q[3]>>>>)
RWSteps(p,q) == {<<5,t[1],t[2]>> : t \in RWPair(p,q)} \cup
                {<<5,t[2],t[1]>> : t \in RWPair(q,p)}
LockOK(p,q) ==
    /\ p[1] \in 0..2 /\ p[2] \in 0..2 /\ p[3] \in -2..4
    /\ (p[2]>0 => q[1]+q[2]=0)
    /\ (p[3]#0 => p[1]+p[2]=0)

\* 6. One queued timer. Split cancel's CAS from counter increment and
\* scheduler's unlink from cleanup. Execution starts at enabled check.
\* c=0 enabled, 1 disabled, 2 saw queued, 3 owes increment, 4 recheck, 5 done.
\* p=0 queued, 1 unlinked, 2 dispatch, 3 running, 4 finished.
TimerSteps(c,p,a,n) ==
    LET cancel == CASE c=0 -> {<<6,1,p,a,n>>}
                   [] c=1 -> {<<6,IF p=0 THEN 2 ELSE 5,p,a,n>>}
                   [] c=2 -> {<<6,3,p,1,n>>}
                   [] c=3 -> {<<6,4,p,a,n+1>>}
                   [] c=4 -> {IF p=0 THEN <<6,5,p,a,n>> ELSE <<6,5,p,0,n-a>>}
                   [] OTHER -> {}
        sched == CASE p=0 -> {<<6,c,1,a,n>>}
                  [] p=1 -> {<<6,c,2,0,n-a>>}
                  [] p=2 -> {<<6,c,IF c=0 THEN 3 ELSE 4,a,n>>}
                  [] p=3 -> {<<6,c,4,a,n>>} \cup When(c=0,<<6,0,0,0,0>>)
                  [] OTHER -> {}
    IN cancel \cup sched \cup {<<6,c,p,a,n>>}
TimerOK(c,p,a,n) ==
    /\ a \in 0..1 /\ n+Bit(c=3)=a
    /\ (c=0 => a=0)
    /\ (p>=2 /\ c=5 => n=0)
    /\ (c>0 => \A t \in TimerSteps(c,p,a,n) : t[2]#0 /\ (p#3 => t[3]#3))

\* 7. A representative shard, two different workers, three object identities.
\* Slot = <<CAS state,owner,item,in-flight token>>. Move to/from the local
\* register separately from the publishing store. Single overflow cell.
Empty == <<0,0,0,0>>
SlotOK(p) ==
    LET k == p[1]  w == p[2]  i == p[3]  h == p[4]
    IN \/ p=Empty
       \/ k=2 /\ w=0 /\ i \in 1..3 /\ h=0
       \/ k \in {1,3} /\ w \in 1..2 /\ <<i,h>> \in {<<0,i+h>>,<<i+h,0>>} /\ i+h \in 1..3
Token(p) == p[3]+p[4]
PoolOK(p,q,o) ==
    /\ SlotOK(p) /\ SlotOK(q) /\ o \in 0..3
    /\ (p[2]=0 \/ p[2]#q[2])
    /\ Cardinality({Token(p),Token(q),o} \ {0})=Bit(Token(p)>0)+Bit(Token(q)>0)+Bit(o>0)
SlotNext(p,q,free,first) ==
    LET workers == (1..2) \ {q[2]}
    IN CASE p[1]=0 -> IF first \/ q[1]#0 THEN
                UNION {{<<1,w,0,x>> : x \in free} : w \in workers} ELSE {}
        [] p[1]=1 -> {IF p[3]=0 /\ Fault#3 THEN <<1,p[2],p[4],0>> ELSE <<2,0,p[3],0>>}
        [] p[1]=2 -> IF first \/ q[1]#2 THEN {<<3,w,p[3],0>> : w \in workers} ELSE {}
        [] OTHER -> {IF p[3]#0 THEN <<3,p[2],0,p[3]>> ELSE Empty}
PoolSteps(p,q,o) ==
    LET free == (1..3) \ {Token(p),Token(q),o}
        idle == {p[2],q[2]} # {1,2}
    IN {<<7,t,q,o>> : t \in SlotNext(p,q,free,TRUE)} \cup
       {<<7,p,t,o>> : t \in SlotNext(q,p,free,FALSE)} \cup
       (IF idle /\ o=0 /\ p[1]#0 /\ q[1]#0 THEN {<<7,p,q,x>> : x \in free} ELSE {}) \cup
       When(idle /\ o#0 /\ p[1]#2 /\ q[1]#2,<<7,p,q,0>>)

\* 9. Inclusive recursion outside the skipped equal band [l,h].
Pivots == UNION {UNION {{<<9,n,l,h>> : l \in 0..h} : h \in 0..(n-1)} : n \in {17,18,64}}
PivotOK(n,l,h) ==
    LET m == n\div 2  off == n\div 4
    IN /\ m \in 1..(n-2) /\ (n>=64 => off<m /\ m+off<n-1)
       /\ l-1 \in -1..(n-2) /\ h+1 \in 1..n
       /\ l+(h-l+1)+(n-h-1)=n

\* Independent observable transition contracts. For a lock, enumerate
\* possible local states and filter by depth change and global exclusion.
Workers == {<<r,w,0>> : r,w \in 0..2} \cup {<<0,0,v>> : v \in {-2,-1,1,2,3,4}}
LocalMove(p,q,t) ==
    LET r == p[1]  w == p[2]  v == p[3]
    IN CASE v<0 -> t[3]+v=2 \/ (q[2]>0 /\ t[3]+v=0)
        [] v>0 -> t = <<0,1+((v-1)%2),0>>
        [] OTHER ->
          \/ r=0 /\ w>0 /\ t[3]= -w
          \/ /\ t[3]=0
             /\ \/ t[1]=r /\ t[2]-w \in {-1,1} /\ (r=0 \/ w>0)
                \/ t[2]=w /\ t[1]-r \in {-1,1}
Allowed(p,q) == {t \in Workers : LocalMove(p,q,t) /\ LockOK(t,q) /\ LockOK(q,t)}
LockRef(p,q) == {<<5,t,q>> : t \in Allowed(p,q)} \cup {<<5,p,t>> : t \in Allowed(q,p)}

\* Derive the accounting contribution from the two protocol counters.
\* The flag may still be set after unlink if cancel saw an earlier enqueue.
Account(c,p,a) == <<6,c,p,a,a-Bit(c=3)>>
TimerRef(c,p,a) ==
    LET cancels == <<1,IF p=0 THEN 2 ELSE 5,3,4,5>>
        ticks == <<1,2,IF c=0 THEN 3 ELSE 4,4>>
        credit == IF c=2 THEN 1 ELSE IF c=4 /\ p#0 THEN 0 ELSE a
    IN {Account(c,p,a)} \cup When(c=0 /\ p=3,Account(0,0,0)) \cup
       (IF c<5 THEN {Account(cancels[c+1],p,credit)} ELSE {}) \cup
       (IF p<4 THEN {Account(c,ticks[p+1],IF p=1 THEN 0 ELSE a)} ELSE {})

\* A legal slot cycles through six physical configurations in order.
\* For acquisition, choose the first available location. During a claim
\* exactly one owner advances its own token, regardless of the other slot.
Ring(w,x) == <<Empty,<<1,w,0,x>>,<<1,w,x,0>>,<<2,0,x,0>>,<<3,w,x,0>>,<<3,w,0,x>>>>
Phase(t) == CASE t[1]=0 -> 1
             [] t[1]=1 -> 2+Bit(t[3]#0)
             [] t[1]=2 -> 4
             [] OTHER -> 5+Bit(t[3]=0)
PoolRef(p,q,o) ==
    LET slots == <<p,q>>
        unused == {1,2,3} \ {o,Token(p),Token(q)}
        workers == {1,2} \ {p[2],q[2]}
        loc(k) == IF p[1]=k THEN 1 ELSE IF q[1]=k THEN 2 ELSE 3
        change(j,t) == IF j=1 THEN <<7,t,q,o>> ELSE <<7,p,t,o>>
        advance(j) == LET t == slots[j] IN change(j,Ring(t[2],Token(t))[1+(Phase(t)%6)])
        claims(w) ==
            (IF loc(0)=3 THEN (IF o=0 THEN {<<7,p,q,x>> : x \in unused} ELSE {})
             ELSE {change(loc(0),Ring(w,x)[2]) : x \in unused}) \cup
            (IF loc(2)=3 THEN When(o#0,<<7,p,q,0>>)
             ELSE {change(loc(2),Ring(w,Token(slots[loc(2)]))[5])})
    IN {advance(j) : j \in {i \in 1..2 : slots[i][2]#0}} \cup
       UNION {claims(w) : w \in workers}

Init == s \in Dates \cup {<<8,o>> : o \in Offsets} \cup Pivots \cup
         (UNION {{<<2,a,k>> : k \in [1..3 -> 0..2]} : a \in 0..1}) \cup
         {<<3,<<>>,0>>, <<4,2,0>>, <<5,Idle,Idle>>, <<6,0,0,0,0>>, <<7,Empty,Empty,0>>}
Next == s' \in CASE s[1]=3 -> StackSteps(s[2],s[3])
                [] s[1]=4 -> SemSteps(s[2],s[3])
                [] s[1]=5 -> RWSteps(s[2],s[3])
                [] s[1]=6 -> TimerSteps(s[2],s[3],s[4],s[5])
                [] s[1]=7 -> PoolSteps(s[2],s[3],s[4])
                [] OTHER -> {s}
Impl == CASE s[1]=1 -> {Iso(s[2],s[3])}
         [] s[1]=2 -> Sorted(s[2],s[3])
         [] s[1]=3 -> {Collapse(s[2])=0}
         [] s[1]=4 -> SemSteps(s[2],s[3])
         [] s[1]=5 -> RWSteps(s[2],s[3])
         [] s[1]=6 -> TimerSteps(s[2],s[3],s[4],s[5])
         [] s[1]=7 -> PoolSteps(s[2],s[3],s[4])
         [] s[1]=8 -> {Accept(s[2])}
         [] s[1]=9 -> {<<s[3]-1,s[4]+1>>}
Ref == CASE s[1]=1 -> {WeekSpec(s[2],s[3])}
        [] s[1]=2 -> Orders(s[2],s[3])
        [] s[1]=3 -> {Settled(s[2])}
        [] s[1]=4 -> SemRef(s[2],s[3])
        [] s[1]=5 -> LockRef(s[2],s[3])
        [] s[1]=6 -> TimerRef(s[2],s[3],s[4])
        [] s[1]=7 -> PoolRef(s[2],s[3],s[4])
        [] s[1]=8 -> {Clamp(s[2])=s[2]}
        [] s[1]=9 -> {<<Cardinality(0..(s[3]-1))-1,s[2]-Cardinality((s[4]+1)..(s[2]-1))>>}
Soundness == Impl \subseteq Ref
Completeness == Ref \subseteq Impl
Safety == CASE s[1]=1 -> DateOK(s[2],s[3]) /\
               (\A sec \in {0,1,43200,86399} : CivilRoundTrip(s[2],s[3],sec))
           [] s[1]=2 -> Sorted(s[2],s[3])#{}
           [] s[1]=3 -> Total(s[2])=s[3] /\ Len(s[2])<=8 /\ \A i \in DOMAIN s[2] : s[2][i]>0
           [] s[1]=4 -> s[2] \in 0..2 /\ s[3] \in -2..2
           [] s[1]=5 -> LockOK(s[2],s[3]) /\ LockOK(s[3],s[2])
           [] s[1]=6 -> TimerOK(s[2],s[3],s[4],s[5])
           [] s[1]=7 -> PoolOK(s[2],s[3],s[4])
           [] s[1]=8 -> OffsetOK(s[2])
           [] s[1]=9 -> PivotOK(s[2],s[3],s[4])
=============================================================================
