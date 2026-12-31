---- MODULE MnNetPollerBackends_TTrace_1798675795 ----
EXTENDS Sequences, MnNetPollerBackends, TLCExt, Toolbox, Naturals, TLC

_expression ==
    LET MnNetPollerBackends_TEExpression == INSTANCE MnNetPollerBackends_TEExpression
    IN MnNetPollerBackends_TEExpression!expression
----

_trace ==
    LET MnNetPollerBackends_TETrace == INSTANCE MnNetPollerBackends_TETrace
    IN MnNetPollerBackends_TETrace!trace
----

_inv ==
    ~(
        TLCGet("level") = Len(_TETrace)
        /\
        s = ([be |-> "uring", slot |-> "NOWAIT", pc |-> "fin", gen |-> 0, st |-> "LIVE", cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> FALSE, got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE, op |-> "none", ccq |-> TRUE, canc |-> TRUE, cpc |-> "none", bad |-> "ok"])
    )
----

_init ==
    /\ s = _TETrace[1].s
----

_next ==
    /\ \E i,j \in DOMAIN _TETrace:
        /\ \/ /\ j = i + 1
              /\ i = TLCGet("level")
        /\ s  = _TETrace[i].s
        /\ s' = _TETrace[j].s

\* Uncomment the ASSUME below to write the states of the error trace
\* to the given file in Json format. Note that you can pass any tuple
\* to `JsonSerialize`. For example, a sub-sequence of _TETrace.
    \* ASSUME
    \*     LET J == INSTANCE Json
    \*         IN J!JsonSerialize("MnNetPollerBackends_TTrace_1798675795.json", _TETrace)

=============================================================================

 Note that you can extract this module `MnNetPollerBackends_TEExpression`
  to a dedicated file to reuse `expression` (the module in the 
  dedicated `MnNetPollerBackends_TEExpression.tla` file takes precedence 
  over the module `MnNetPollerBackends_TEExpression` below).

---- MODULE MnNetPollerBackends_TEExpression ----
EXTENDS Sequences, MnNetPollerBackends, TLCExt, Toolbox, Naturals, TLC

expression == 
    [
        \* To hide variables of the `MnNetPollerBackends` spec from the error trace,
        \* remove the variables below.  The trace will be written in the order
        \* of the fields of this record.
        s |-> s
        
        \* Put additional constant-, state-, and action-level expressions here:
        \* ,_stateNumber |-> _TEPosition
        \* ,_sUnchanged |-> s = s'
        
        \* Format the `s` variable as Json value.
        \* ,_sJson |->
        \*     LET J == INSTANCE Json
        \*     IN J!ToJson(s)
        
        \* Lastly, you may build expressions over arbitrary sets of states by
        \* leveraging the _TETrace operator.  For example, this is how to
        \* count the number of times a spec variable changed up to the current
        \* state in the trace.
        \* ,_sModCount |->
        \*     LET F[s \in DOMAIN _TETrace] ==
        \*         IF s = 1 THEN 0
        \*         ELSE IF _TETrace[s].s # _TETrace[s-1].s
        \*             THEN 1 + F[s-1] ELSE F[s-1]
        \*     IN F[_TEPosition - 1]
    ]

=============================================================================



Parsing and semantic processing can take forever if the trace below is long.
 In this case, it is advised to uncomment the module below to deserialize the
 trace from a generated binary file.

\*
\*---- MODULE MnNetPollerBackends_TETrace ----
\*EXTENDS IOUtils, MnNetPollerBackends, TLC
\*
\*trace == IODeserialize("MnNetPollerBackends_TTrace_1798675795.bin", TRUE)
\*
\*=============================================================================
\*

---- MODULE MnNetPollerBackends_TETrace ----
EXTENDS MnNetPollerBackends, TLC

trace == 
    <<
    ([s |-> [be |-> "uring", slot |-> "NOWAIT", pc |-> "idle", gen |-> 0, st |-> "LIVE", cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 0, timed |-> FALSE, got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE, op |-> "none", ccq |-> FALSE, canc |-> FALSE, cpc |-> "none", bad |-> "ok"]]),
    ([s |-> [be |-> "uring", slot |-> "NOWAIT", pc |-> "try", gen |-> 0, st |-> "LIVE", cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> FALSE, got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE, op |-> "none", ccq |-> FALSE, canc |-> FALSE, cpc |-> "none", bad |-> "ok"]]),
    ([s |-> [be |-> "uring", slot |-> "NOWAIT", pc |-> "uwait", gen |-> 0, st |-> "LIVE", cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> FALSE, got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE, op |-> "pending", ccq |-> FALSE, canc |-> FALSE, cpc |-> "none", bad |-> "ok"]]),
    ([s |-> [be |-> "uring", slot |-> "NOWAIT", pc |-> "uwait", gen |-> 0, st |-> "LIVE", cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> FALSE, got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE, op |-> "pending", ccq |-> TRUE, canc |-> TRUE, cpc |-> "none", bad |-> "ok"]]),
    ([s |-> [be |-> "uring", slot |-> "NOWAIT", pc |-> "fin", gen |-> 0, st |-> "LIVE", cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> FALSE, got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE, op |-> "none", ccq |-> TRUE, canc |-> TRUE, cpc |-> "none", bad |-> "ok"]])
    >>
----


=============================================================================

---- CONFIG MnNetPollerBackends_TTrace_1798675795 ----
CONSTANTS
    Backends = { "uring" }
    MaxGen = 1
    GenCheck = TRUE
    KeepReady = TRUE
    WinRepark = TRUE
    DrainTimer = TRUE
    URefs = FALSE
    WaitOnly = FALSE
    HonourReady = FALSE

INVARIANT
    _inv

CHECK_DEADLOCK
    \* CHECK_DEADLOCK off because of PROPERTY or INVARIANT above.
    FALSE

INIT
    _init

NEXT
    _next

CONSTANT
    _TETrace <- _trace

ALIAS
    _expression
=============================================================================
\* Generated on Thu Dec 31 08:09:55 CST 2026, ccq |-> FALSE, canc |-> FALSE, cpc |-> "wake", bad |-> "ok"]]),
    ([s |-> [be |-> "epoll", slot |-> "NOWAIT", pc |-> "after", gen |-> 0, st |-> "BUSY", cookie |-> 0, pin |-> FALSE, closing |-> TRUE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> TRUE, got |-> FALSE, timer |-> "off", firing |-> 1, stale |-> FALSE, op |-> "none", ccq |-> FALSE, canc |-> FALSE, cpc |-> "wake", bad |-> "ok"]]),
    ([s |-> [be |-> "epoll", slot |-> "NOWAIT", pc |-> "ret", gen |-> 0, st |-> "BUSY", cookie |-> 0, pin |-> FALSE, closing |-> TRUE, mask |-> FALSE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> TRUE, got |-> FALSE, timer |-> "off", firing |-> 1, stale |-> TRUE, op |-> "none", ccq |-> FALSE, canc |-> FALSE, cpc |-> "wake", bad |-> "ok"]]),
    ([s |-> [be |-> "epoll", slot |-> "NOWAIT", pc |-> "ret", gen |-> 0, st |-> "BUSY", cookie |-> 0, pin |-> FALSE, closing |-> TRUE, mask |-> TRUE, data |-> FALSE, edge |-> FALSE, ev |-> 99, refs |-> 1, timed |-> TRUE, got |-> FALSE, timer |-> "off", firing |-> 2, stale |-> TRUE, op |-> "none", ccq |-> FALSE, canc |-> FALSE, cpc |-> "wake", bad |-> "latetimer"]])
    >>
----


=============================================================================

---- CONFIG MnNetPollerBackends_TTrace_1798675795 ----
CONSTANTS
    Backends = { "epoll" , "kqueue" }
    MaxGen = 1
    GenCheck = TRUE
    KeepReady = TRUE
    WinRepark = TRUE
    DrainTimer = FALSE
    URefs = TRUE
    WaitOnly = FALSE
    HonourReady = FALSE

INVARIANT
    _inv

CHECK_DEADLOCK
    \* CHECK_DEADLOCK off because of PROPERTY or INVARIANT above.
    FALSE

INIT
    _init

NEXT
    _next

CONSTANT
    _TETrace <- _trace

ALIAS
    _expression
=============================================================================
\* Generated on Thu Dec 31 08:09:55 CST 2026