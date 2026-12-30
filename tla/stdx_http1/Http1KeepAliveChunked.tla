------------------------ MODULE Http1KeepAliveChunked ------------------------
(***************************************************************************)
(* HTTP/1.1 framing, body draining, keep-alive and client pooling in       *)
(* cangjie-stdx src/stdx/net/http (audited at 1d65f0de).                   *)
(*                                                                         *)
(* Init picks a role, so the two halves are explored as a union rather     *)
(* than a product:                                                         *)
(*  "client"  HttpEngine1 / ConnNode: checkout, request body, response     *)
(*            framing, body providers, returnConn, idle eviction, timers.  *)
(*  "server"  HttpServer1 / HttpEngineConn1: request framing, a handler    *)
(*            that may stop early or swallow a body error, consumeRequest, *)
(*            the response, and the next pipelined request.                *)
(*                                                                         *)
(* Bytes are abstracted to framing tokens:                                 *)
(*  D data   S1 chunk-size 1   S0 last-chunk   CRLF end of chunk           *)
(*  END empty trailer section  BAD malformed chunk-size                    *)
(*  TBAD malformed trailer     X surplus bytes  REQ a pipelined request    *)
(*                                                                         *)
(* Each constant switch is one protection. All TRUE is the fixed protocol. *)
(* At 1d65f0de CheckResidue, CloseOnSkippedBody, LatchBodyError and        *)
(* HonorResponseClose are absent; see AUDIT.md.                            *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
    NumConns, NumReqs, PoolSize, MaxExchanges,
    CheckResidue,        \* returnConn refuses a connection with buffered bytes
    CloseOnSkippedBody,  \* a declared but unsent request body forces close
    LatchBodyError,      \* a request framing error is sticky and forces close
    HonorResponseClose,  \* server closes after sending Connection: close
    RejectAmbiguous,     \* checkClAndTe / checkCl
    HonorShouldClose,    \* returnConn tests shouldClose
    DrainBody,           \* consumeRequest
    GuardTimer,          \* lifeState CAS makes stale timers harmless
    AtomicPop            \* tryGetConnFromPool pops under connLock

VARIABLES
    role, ambAccepted,
    pool, open, used, wire, owed, must, holder, rst, unsent, budget,
    sPhase, sShape, sWire, sOwn, sParse, sErr, sReqClose, sAnnounced

cvars == <<pool, open, used, wire, owed, must, holder, rst, unsent, budget>>
svars == <<sPhase, sShape, sWire, sOwn, sParse, sErr, sReqClose, sAnnounced>>
vars  == <<role, ambAccepted, cvars, svars>>

Conns == 1..NumConns
Reqs  == 1..NumReqs

Tokens     == {"D", "S1", "S0", "CRLF", "END", "BAD", "TBAD", "X", "REQ"}
BodyStates == {"cl", "until", "size", "data", "crlf", "trailer"}
RespShapes == {"EMPTY", "CL1", "CHUNK", "CHUNKBAD", "UNTIL", "AMB"}
ReqShapes  == {"NOBODY", "CL1", "CHUNK", "BADSIZE", "BADTRAILER", "AMB"}

SafeHead(s) == IF Len(s) = 0 THEN "NONE" ELSE Head(s)
SafeTail(s) == IF Len(s) = 0 THEN <<>> ELSE Tail(s)
Range(s)    == {s[i] : i \in 1..Len(s)}

(* One step of HttpNormalBodyProvider / HttpChunkedBodyProvider.read.      *)
ParseTok(st, t) ==
    CASE st = "cl"      /\ t = "D"    -> "eof"
      [] st = "size"    /\ t = "S1"   -> "data"
      [] st = "size"    /\ t = "S0"   -> "trailer"
      [] st = "data"    /\ t = "D"    -> "crlf"
      [] st = "crlf"    /\ t = "CRLF" -> "size"
      [] st = "trailer" /\ t = "END"  -> "eof"
      [] OTHER                        -> "err"

RespBody(sh) ==
    CASE sh = "EMPTY"    -> <<>>
      [] sh = "CHUNK"    -> <<"S1", "D", "CRLF", "S0", "END">>
      [] sh = "CHUNKBAD" -> <<"BAD">>
      [] OTHER           -> <<"D">>

RespParse(sh) ==
    CASE sh \in {"CHUNK", "CHUNKBAD"} -> "size"
      [] sh = "UNTIL"                 -> "until"
      [] OTHER                        -> "cl"

(* A malformed message has no valid end, so every later token belongs to it. *)
ReqWire(sh) ==
    CASE sh = "NOBODY"     -> <<"REQ">>
      [] sh = "CHUNK"      -> <<"S1", "D", "CRLF", "S0", "END", "REQ">>
      [] sh = "BADSIZE"    -> <<"BAD", "S0", "END", "REQ">>
      [] sh = "BADTRAILER" -> <<"S0", "TBAD", "REQ">>
      [] OTHER             -> <<"D", "REQ">>

ReqOwn(sh) ==
    CASE sh = "NOBODY"     -> 0
      [] sh = "CHUNK"      -> 5
      [] sh = "BADSIZE"    -> 4
      [] sh = "BADTRAILER" -> 3
      [] OTHER             -> 1

ReqParse(sh) ==
    CASE sh = "NOBODY"                             -> "eof"
      [] sh \in {"CHUNK", "BADSIZE", "BADTRAILER"} -> "size"
      [] OTHER                                     -> "cl"

-----------------------------------------------------------------------------
Init ==
    /\ ambAccepted = FALSE
    /\ pool = <<>>
    /\ open = [c \in Conns |-> FALSE]
    /\ used = [c \in Conns |-> FALSE]
    /\ wire = [c \in Conns |-> <<>>]
    /\ owed = [c \in Conns |-> FALSE]
    /\ must = [c \in Conns |-> FALSE]
    /\ holder = [r \in Reqs |-> 0]
    /\ rst = [r \in Reqs |-> "idle"]
    /\ unsent = [r \in Reqs |-> FALSE]
    /\ sErr = FALSE
    /\ sAnnounced = FALSE
    /\ sParse = "none"
    /\ \/ /\ role = "client"
          /\ budget = MaxExchanges
          /\ sPhase = "off" /\ sShape = "NOBODY" /\ sWire = <<>>
          /\ sOwn = 0 /\ sReqClose = FALSE
       \/ /\ role = "server"
          /\ budget = 0
          /\ sPhase = "head0"
          /\ sShape \in ReqShapes
          /\ sWire = ReqWire(sShape) /\ sOwn = ReqOwn(sShape)
          /\ sReqClose \in BOOLEAN

-----------------------------------------------------------------------------
(* Client half *)

InUse == Cardinality({r \in Reqs : holder[r] # 0})
Fresh == {c \in Conns : ~used[c]}

CloseNode(r, c) ==
    /\ open'   = [open EXCEPT ![c] = FALSE]
    /\ wire'   = [wire EXCEPT ![c] = <<>>]
    /\ owed'   = [owed EXCEPT ![c] = FALSE]
    /\ must'   = [must EXCEPT ![c] = FALSE]
    /\ holder' = [holder EXCEPT ![r] = 0]
    /\ rst'    = [rst EXCEPT ![r] = "idle"]
    /\ unsent' = [unsent EXCEPT ![r] = FALSE]
    /\ UNCHANGED pool

(* HttpEngine1.returnConn: w unread input, o unsent output, m shouldClose. *)
ReleaseNode(r, c, w, o, m) ==
    IF \/ HonorShouldClose /\ m
       \/ CheckResidue /\ Len(w) > 0
       \/ Len(pool) >= PoolSize
    THEN CloseNode(r, c)
    ELSE /\ pool'   = <<c>> \o pool
         /\ wire'   = [wire EXCEPT ![c] = w]
         /\ owed'   = [owed EXCEPT ![c] = o]
         /\ must'   = [must EXCEPT ![c] = m]
         /\ holder' = [holder EXCEPT ![r] = 0]
         /\ rst'    = [rst EXCEPT ![r] = "idle"]
         /\ unsent' = [unsent EXCEPT ![r] = FALSE]
         /\ UNCHANGED open

(* tryGetConnFromPool *)
CheckoutPool(r, b) ==
    /\ role = "client" /\ rst[r] = "idle" /\ budget > 0
    /\ InUse < PoolSize /\ Len(pool) > 0
    /\ pool'   = IF AtomicPop THEN SafeTail(pool) ELSE pool
    /\ holder' = [holder EXCEPT ![r] = pool[1]]
    /\ rst'    = [rst EXCEPT ![r] = "await"]
    /\ unsent' = [unsent EXCEPT ![r] = b]
    /\ budget' = budget - 1
    /\ UNCHANGED <<role, ambAccepted, open, used, wire, owed, must, svars>>

(* createReservedConn; also stands for forceNew and the other sub-pool. *)
CheckoutNew(r, b) ==
    /\ role = "client" /\ rst[r] = "idle" /\ budget > 0
    /\ InUse < PoolSize /\ Fresh # {}
    /\ LET c == CHOOSE x \in Fresh : \A y \in Fresh : x <= y IN
         /\ used'   = [used EXCEPT ![c] = TRUE]
         /\ open'   = [open EXCEPT ![c] = TRUE]
         /\ holder' = [holder EXCEPT ![r] = c]
    /\ rst'    = [rst EXCEPT ![r] = "await"]
    /\ unsent' = [unsent EXCEPT ![r] = b]
    /\ budget' = budget - 1
    /\ UNCHANGED <<role, ambAccepted, pool, wire, owed, must, svars>>

(* The spawned sendRequestBodyTimeout coroutine. *)
SendBody(r) ==
    /\ role = "client" /\ rst[r] = "await" /\ unsent[r]
    /\ unsent' = [unsent EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<role, ambAccepted, pool, open, used, wire, owed, must,
                   holder, rst, budget, svars>>

(* Final response: sh framing, sur surplus bytes, cl Connection: close.    *)
(* A body still unsent now is never sent (shouldSendBody.swap(false)).     *)
Respond(r, sh, sur, cl) ==
    /\ role = "client" /\ rst[r] = "await"
    /\ LET c == holder[r]
           w == wire[c] \o RespBody(sh) \o (IF sur THEN <<"X">> ELSE <<>>)
           o == owed[c] \/ unsent[r]
           m == cl \/ (CloseOnSkippedBody /\ unsent[r])
       IN /\ ambAccepted' = (ambAccepted \/ (sh = "AMB" /\ ~RejectAmbiguous))
          /\ IF sh = "AMB" /\ RejectAmbiguous THEN CloseNode(r, c)
             ELSE IF sh = "EMPTY" THEN ReleaseNode(r, c, w, o, m)
             ELSE /\ wire'   = [wire EXCEPT ![c] = w]
                  /\ owed'   = [owed EXCEPT ![c] = o]
                  /\ must'   = [must EXCEPT ![c] = m]
                  /\ rst'    = [rst EXCEPT ![r] = RespParse(sh)]
                  /\ unsent' = [unsent EXCEPT ![r] = FALSE]
                  /\ UNCHANGED <<pool, open, holder>>
    /\ UNCHANGED <<role, used, budget, svars>>

ReadBody(r) ==
    /\ role = "client" /\ rst[r] \in BodyStates \ {"until"}
    /\ LET c == holder[r]
           n == ParseTok(rst[r], SafeHead(wire[c]))
           w == SafeTail(wire[c])
       IN /\ Len(wire[c]) > 0
          /\ IF n = "err" THEN CloseNode(r, c)
             ELSE IF n = "eof" THEN ReleaseNode(r, c, w, owed[c], must[c])
             ELSE /\ wire' = [wire EXCEPT ![c] = w]
                  /\ rst'  = [rst EXCEPT ![r] = n]
                  /\ UNCHANGED <<pool, open, owed, must, holder, unsent>>
    /\ UNCHANGED <<role, ambAccepted, used, budget, svars>>

(* User close() before EOF, a timeout, or EOF of a close-delimited body. *)
AbortBody(r) ==
    /\ role = "client" /\ rst[r] # "idle"
    /\ CloseNode(r, holder[r])
    /\ UNCHANGED <<role, ambAccepted, used, budget, svars>>

(* A timer armed during the previous use fires once the conn is pooled. *)
StaleTimer(c) ==
    /\ role = "client" /\ ~GuardTimer
    /\ c \in Range(pool) /\ open[c]
    /\ open' = [open EXCEPT ![c] = FALSE]
    /\ UNCHANGED <<role, ambAccepted, pool, used, wire, owed, must, holder,
                   rst, unsent, budget, svars>>

-----------------------------------------------------------------------------
(* Server half *)

SHead ==
    /\ role = "server" /\ sPhase = "head0"
    /\ IF sShape = "AMB" /\ RejectAmbiguous
       THEN sPhase' = "closed" /\ UNCHANGED <<sParse, ambAccepted>>
       ELSE /\ sPhase' = "handler"
            /\ sParse' = ReqParse(sShape)
            /\ ambAccepted' = (sShape = "AMB")
    /\ UNCHANGED <<role, cvars, sShape, sWire, sOwn, sErr, sReqClose, sAnnounced>>

(* On a framing error the handler either swallows the exception (to drain) *)
(* or lets it propagate (closed). eof is set before the trailer is parsed. *)
SHandlerRead ==
    /\ role = "server" /\ sPhase = "handler"
    /\ sParse # "eof" /\ Len(sWire) > 0
    /\ LET n == ParseTok(sParse, SafeHead(sWire)) IN
         IF n = "err"
         THEN /\ sErr' = TRUE
              /\ sParse' = IF sParse = "trailer" THEN "eof" ELSE sParse
              /\ sPhase' \in {"drain", "closed"}
         ELSE sParse' = n /\ UNCHANGED <<sErr, sPhase>>
    /\ sWire' = SafeTail(sWire)
    /\ sOwn'  = IF sOwn > 0 THEN sOwn - 1 ELSE 0
    /\ UNCHANGED <<role, ambAccepted, cvars, sShape, sReqClose, sAnnounced>>

SHandlerDone ==
    /\ role = "server" /\ sPhase = "handler"
    /\ sPhase' = "drain"
    /\ UNCHANGED <<role, ambAccepted, cvars, sShape, sWire, sOwn, sParse, sErr,
                   sReqClose, sAnnounced>>

(* consumeRequest *)
SDrain ==
    /\ role = "server" /\ sPhase = "drain"
    /\ IF LatchBodyError /\ sErr
       THEN sPhase' = "closed" /\ UNCHANGED <<sWire, sOwn, sParse, sErr>>
       ELSE IF ~DrainBody \/ sParse = "eof"
       THEN sPhase' = "respond" /\ UNCHANGED <<sWire, sOwn, sParse, sErr>>
       ELSE LET n == ParseTok(sParse, SafeHead(sWire)) IN
            /\ sWire' = SafeTail(sWire)
            /\ sOwn'  = IF sOwn > 0 THEN sOwn - 1 ELSE 0
            /\ IF n = "err"
               THEN sPhase' = "closed" /\ sErr' = TRUE /\ UNCHANGED sParse
               ELSE sParse' = n /\ UNCHANGED <<sPhase, sErr>>
    /\ UNCHANGED <<role, ambAccepted, cvars, sShape, sReqClose, sAnnounced>>

(* h: the handler put Connection: close on the response. *)
SRespond(h) ==
    /\ role = "server" /\ sPhase = "respond"
    /\ sPhase' = IF sReqClose \/ (h /\ HonorResponseClose)
                 THEN "closed" ELSE "head"
    /\ sAnnounced' = (h \/ sReqClose)
    /\ UNCHANGED <<role, ambAccepted, cvars, sShape, sWire, sOwn, sParse, sErr,
                   sReqClose>>

SNext ==
    /\ role = "server" /\ sPhase = "head" /\ Len(sWire) > 0
    /\ sPhase' = IF SafeHead(sWire) = "REQ" THEN "served2" ELSE "closed"
    /\ sWire'  = SafeTail(sWire)
    /\ UNCHANGED <<role, ambAccepted, cvars, sShape, sOwn, sParse, sErr,
                   sReqClose, sAnnounced>>

-----------------------------------------------------------------------------
(* Stuttering is allowed only when finished, so TLC's deadlock check stays *)
(* meaningful for every unfinished state.                                  *)
Finished ==
    /\ \/ role = "client" /\ budget = 0 /\ \A r \in Reqs : rst[r] = "idle"
       \/ role = "client" /\ InUse = 0 /\ Len(pool) = 0 /\ Fresh = {}
       \/ role = "server" /\ sPhase \in {"closed", "served2"}
    /\ UNCHANGED vars

Next ==
    \/ \E r \in Reqs, b \in BOOLEAN : CheckoutPool(r, b) \/ CheckoutNew(r, b)
    \/ \E r \in Reqs : SendBody(r) \/ ReadBody(r) \/ AbortBody(r)
    \/ \E r \in Reqs, sh \in RespShapes, sur \in BOOLEAN, cl \in BOOLEAN :
          Respond(r, sh, sur, cl)
    \/ \E c \in Conns : StaleTimer(c)
    \/ SHead \/ SHandlerRead \/ SHandlerDone \/ SDrain \/ SNext
    \/ \E h \in BOOLEAN : SRespond(h)
    \/ Finished

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
TypeOK ==
    /\ role \in {"client", "server"}
    /\ ambAccepted \in BOOLEAN
    /\ Range(pool) \subseteq Conns
    /\ Len(pool) <= PoolSize
    /\ open \in [Conns -> BOOLEAN] /\ used \in [Conns -> BOOLEAN]
    /\ owed \in [Conns -> BOOLEAN] /\ must \in [Conns -> BOOLEAN]
    /\ \A c \in Conns : Range(wire[c]) \subseteq Tokens
    /\ holder \in [Reqs -> 0..NumConns]
    /\ rst \in [Reqs -> {"idle", "await"} \cup BodyStates]
    /\ unsent \in [Reqs -> BOOLEAN]
    /\ budget \in 0..MaxExchanges
    /\ sPhase \in {"off", "head0", "handler", "drain", "respond", "head",
                   "served2", "closed"}
    /\ Range(sWire) \subseteq Tokens
    /\ sOwn \in 0..5

(* CL+TE or differing Content-Length never yields a usable connection. *)
NoAmbiguousClTeAccepted == ~ambAccepted

(* Nothing of the previous exchange is left in either direction on a       *)
(* pooled connection, nor on a server connection awaiting a new request.   *)
NoUnconsumedBodyReuse ==
    /\ \A c \in Range(pool) : Len(wire[c]) = 0 /\ ~owed[c]
    /\ sPhase \in {"head", "served2"} => sOwn = 0

NoDoubleCheckoutFromPool ==
    /\ Cardinality(Range(pool)) = Len(pool)
    /\ \A r \in Reqs : holder[r] # 0 => holder[r] \notin Range(pool)
    /\ \A r1, r2 \in Reqs :
          (r1 # r2 /\ holder[r1] # 0) => holder[r1] # holder[r2]

(* Also: a server that announced close never waits for another request. *)
ClosedConnNeverReused ==
    /\ \A c \in Range(pool) : open[c] /\ ~must[c]
    /\ \A r \in Reqs : holder[r] # 0 => open[holder[r]]
    /\ sPhase \in {"head", "served2"} => ~sAnnounced

(* Every open connection is pooled or held. *)
NoPoolLeak ==
    \A c \in Conns :
        open[c] => (c \in Range(pool) \/ \E r \in Reqs : holder[r] = c)
=============================================================================
