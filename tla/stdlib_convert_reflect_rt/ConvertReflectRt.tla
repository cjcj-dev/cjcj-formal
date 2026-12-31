------------------------- MODULE ConvertReflectRt -------------------------
EXTENDS Integers, Sequences
CONSTANT Fault
VARIABLES kind, s
vars == <<kind, s>>

\* Disjoint state spaces. A fault changes a transition, never the oracle.
\* After sign/prefix selection: limits for a reduced 3-bit integer.
\* -1 denotes '_'. Retain the consumed prefix for independent evaluation.
Parser == [base : {2,3}, lim : {3,4,7}, word : {<<>>}, acc : {0},
           sep : {FALSE}, bad : {FALSE}]
RECURSIVE Value(_, _), Digits(_, _)
Value(w, b) ==
    IF Len(w) = 0 THEN 0
    ELSE LET d == w[Len(w)]
             v == Value(SubSeq(w, 1, Len(w)-1), b)
         IN IF d = -1 THEN v ELSE v*b+d
Digits(n,b) == IF n < b THEN <<n>>
               ELSE Append(Digits(n \div b,b), n % b)
Read(d) ==
    LET b == s.base
        sep == d = -1
        reject == IF sep THEN Len(s.word) = 0 \/ s.sep
                  ELSE d >= b \/ s.acc > s.lim \div b
                       \/ (Fault # 1 /\ s.lim - s.acc*b < d)
    IN s' = [s EXCEPT !.word = Append(@,d), !.bad = reject, !.sep = sep,
                      !.acc = IF sep \/ reject THEN @ ELSE @*b+d]
ParseStep == /\ ~s.bad /\ Len(s.word) < 3 /\ \E d \in -1..3 : Read(d)
ParseOK ==
    LET w == s.word
        b == s.base
        v == Value(w,b)
        legal == \A i \in DOMAIN w :
                   IF w[i] = -1 THEN i > 1 /\ w[i-1] # -1 ELSE w[i] < b
        accept == ~s.bad /\ ~s.sep /\ Len(w) > 0
    IN /\ s.bad = (~legal \/ v > s.lim)
       /\ (~s.bad => s.acc = v)
       /\ accept = (legal /\ v <= s.lim /\ Len(w) > 0 /\ w[Len(w)] # -1)
       /\ (accept => Value(Digits(s.acc,b),b) = v)

\* Non-generic apply, after lookup. owner means qualified-name equality.
\* For constructors abs includes abstractness of the declaring class.
Reflect == [member : {"instance","static","ctor"}, abs : BOOLEAN,
            missing : BOOLEAN, owner : BOOLEAN, arity : 0..2, argc : 0..2,
            compatible : BOOLEAN, pc : {"lookup"}]
ReflectStep ==
    LET entry == CASE s.member = "ctor" -> ~s.abs /\ ~s.missing
                   [] s.member = "static" -> ~s.missing /\ s.owner
                   [] OTHER -> ~(s.abs /\ s.missing) /\ s.owner
    IN \/ /\ s.pc = "lookup"
          /\ s' = [s EXCEPT !.pc = IF entry THEN "args" ELSE "deny"]
       \/ /\ s.pc = "args"
          /\ s' = [s EXCEPT !.pc =
               IF (Fault = 2 \/ s.arity = s.argc) /\ s.compatible
               THEN "invoke" ELSE "deny"]
ReflectOK ==
    LET denied == \/ s.arity # s.argc \/ ~s.compatible
                  \/ (s.member # "ctor" /\ ~s.owner)
                  \/ (s.member = "ctor" /\ s.abs)
                  \/ (s.missing /\ (s.abs \/ s.member # "instance"))
    IN s.pc \in {"lookup","args"} \/ ((s.pc = "deny") = denied)

\* Heap cancellation is lazy. The worker load in execute commits a run.
\* The separate add phase permits a stale enqueue after the last load.
Timer == [pc : {"queue"}, now : {0}, due : {1}, count : 1..3,
          runs : {0}, enabled : {TRUE}, frozen : {-1}, cancels : {0}]
TimerStep ==
    \/ /\ s.enabled
       /\ s' = [s EXCEPT !.enabled = FALSE, !.frozen = s.runs, !.cancels = @+1]
    \/ /\ s.now < 4 /\ s.pc # "done"
       /\ s' = [s EXCEPT !.now = @+1]
    \/ /\ s.pc = "queue" /\ (IF s.enabled THEN s.now >= s.due ELSE TRUE)
       /\ s' = [s EXCEPT !.pc = IF s.enabled THEN "worker" ELSE "done"]
    \/ /\ s.pc = "worker"
       /\ s' = IF s.enabled \/ Fault = 3
               THEN [s EXCEPT !.pc = "task", !.runs = @+1]
               ELSE [s EXCEPT !.pc = "done"]
    \/ /\ s.pc = "task"
       /\ s' = [s EXCEPT !.pc = IF s.runs < s.count \/ Fault = 4
                                 THEN "reload" ELSE "done"]
    \/ /\ s.pc = "reload"
       /\ s' = [s EXCEPT !.pc = IF s.enabled THEN "check" ELSE "done",
                         !.due = IF s.enabled THEN s.now+1 ELSE @]
    \/ /\ s.pc = "check"
       /\ s' = [s EXCEPT !.pc = IF s.enabled THEN "add" ELSE "done"]
    \/ /\ s.pc = "add"
       /\ s' = [s EXCEPT !.pc = "queue"]
TimerOK ==
    /\ s.runs \in 0..s.count
    /\ IF s.enabled THEN s.cancels = 0 /\ s.frozen = -1
       ELSE s.cancels = 1 /\ s.runs = s.frozen
    /\ (s.pc \in {"worker","task"} => s.now >= s.due)
    /\ (s.pc \in {"queue","worker","reload","check","add"} => s.runs < s.count)

\* getUsedHeapSize after UIntNative -> Int64, including unknown errors.
Memory == [ret : -3..2, result : {"pending"}]
MemoryStep ==
    /\ s.result = "pending"
    /\ s' = [s EXCEPT !.result = CASE s.ret >= 0 -> "bytes"
                                  [] s.ret = -1 -> "open"
                                  [] s.ret = -2 /\ Fault # 5 -> "value"
                                  [] OTHER -> "unknown"]
MemoryOK == s.result = "pending" \/
    s.result = <<"unknown","value","open","bytes","bytes","bytes">>[s.ret+4]

\* parseFloat64Core: long strings can wrap to a zero accumulator.
\* nonzero indicates the mathematical mantissa, zeroLow its low 64 bits.
FloatInputs == [len : {1,19,20,21}, nonzero : BOOLEAN, zeroLow : BOOLEAN,
                negative : BOOLEAN, route : {"scan"}]
Float == {f \in FloatInputs :
    /\ (~f.nonzero => f.zeroLow)
    /\ (f.len <= 19 /\ f.zeroLow => ~f.nonzero)}
FloatStep ==
    /\ s.route = "scan"
    /\ s' = [s EXCEPT !.route =
        IF s.len > 19 /\ Fault # 6 THEN "original"
        ELSE IF ~s.zeroLow THEN "convert"
        ELSE IF s.negative THEN "-zero" ELSE "+zero"]
FloatOK == s.route = "scan" \/
    /\ ((s.route = "original") = (s.len >= 20))
    /\ (s.route = "convert" => s.nonzero)
    /\ (s.route \in {"+zero","-zero"} =>
         ~s.nonzero /\ ((s.route = "-zero") = s.negative))

\* unicodeToChar, after the hexadecimal fold.
Rune == [code : {0,55295,55296,57343,57344,1114111,1114112}, pc : {"hex"}]
RuneStep ==
    /\ s.pc = "hex"
    /\ s' = [s EXCEPT !.pc =
         IF s.code > 1114111 \/ (Fault # 7 /\ s.code >= 55296 /\ s.code <= 57343)
         THEN "reject" ELSE "scalar"]
RuneOK == s.pc = "hex" \/
          ((s.pc = "scalar") = (s.code \in 0..55295 \/ s.code \in 57344..1114111))

\* executeWithWindowsFd, shared by stopCPUProfiling and dumpHeapData.
\* Model the close attempt, not the behavior of the native file system.
Profile == [opened : BOOLEAN, success : BOOLEAN, pc : {"open"}, closed : {FALSE}]
ProfileStep ==
    \/ /\ s.pc = "open"
       /\ s' = [s EXCEPT !.pc = IF s.opened THEN "action" ELSE "error"]
    \/ /\ s.pc = "action"
       /\ s' = [s EXCEPT !.pc = IF s.success THEN "return" ELSE "error",
                         !.closed = s.success \/ Fault # 8]
ProfileOK == s.pc \in {"open","action"} \/
             /\ s.closed = s.opened
             /\ ((s.pc = "return") = (s.opened /\ s.success))

Init == \/ kind = "parse" /\ s \in Parser
        \/ kind = "reflect" /\ s \in Reflect
        \/ kind = "timer" /\ s \in Timer
        \/ kind = "memory" /\ s \in Memory
        \/ kind = "float" /\ s \in Float
        \/ kind = "rune" /\ s \in Rune
        \/ kind = "profile" /\ s \in Profile
Next == /\ UNCHANGED kind
        /\ CASE kind = "parse" -> ParseStep
             [] kind = "reflect" -> ReflectStep
             [] kind = "timer" -> TimerStep
             [] kind = "memory" -> MemoryStep
             [] kind = "float" -> FloatStep
             [] kind = "rune" -> RuneStep
             [] kind = "profile" -> ProfileStep
Safety == CASE kind = "parse" -> ParseOK
            [] kind = "reflect" -> ReflectOK
            [] kind = "timer" -> TimerOK
            [] kind = "memory" -> MemoryOK
            [] kind = "float" -> FloatOK
            [] kind = "rune" -> RuneOK
            [] kind = "profile" -> ProfileOK
Spec == Init /\ [][Next]_vars
=============================================================================
