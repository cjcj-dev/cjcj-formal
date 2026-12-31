--------------------------- MODULE StdxActorsTlsX509 ---------------------------
EXTENDS Naturals, Sequences

CONSTANTS
    MaxMsg,
    Cap,
    Fault

VARIABLES
    \* Actor mailbox, priority queues, semaphore, future completion & shutdown
    nextMsg,
    q1,
    q2,
    semCnt,
    futState,
    execCnt,
    postPrio,
    completedSeq,
    actorPhase,
    \* TLS handshake, X.509 verify gate, ALPN/version, close_notify & lifecycle
    tlsPhase,
    maxTlsPhase,
    certOk,
    tlsVer,
    tlsAlpn,
    sentCN,
    rcvdCN,
    peerEof,
    readRes

actorVars == <<nextMsg, q1, q2, semCnt, futState, execCnt, postPrio, completedSeq, actorPhase>>
tlsVars   == <<tlsPhase, maxTlsPhase, certOk, tlsVer, tlsAlpn, sentCN, rcvdCN, peerEof, readRes>>
vars      == <<nextMsg, q1, q2, semCnt, futState, execCnt, postPrio, completedSeq, actorPhase,
               tlsPhase, maxTlsPhase, certOk, tlsVer, tlsAlpn, sentCN, rcvdCN, peerEof, readRes>>

Msgs == 1..MaxMsg

InSeq(x, s) == \E i \in 1..Len(s) : s[i] = x

PhaseOrd(p) ==
    CASE p = "ready"     -> 0
      [] p = "handshake" -> 1
      [] p = "connected" -> 2
      [] OTHER           -> 3

PopFront(s) == SubSeq(s, 2, Len(s))
PopBack(s)  == SubSeq(s, 1, Len(s) - 1)

Init ==
    /\ nextMsg = 1
    /\ q1 = <<>>
    /\ q2 = <<>>
    /\ semCnt = 0
    /\ futState = [m \in Msgs |-> "unposted"]
    /\ execCnt = [m \in Msgs |-> 0]
    /\ postPrio = [m \in Msgs |-> 0]
    /\ completedSeq = <<>>
    /\ actorPhase = "running"
    /\ tlsPhase = "ready"
    /\ maxTlsPhase = 0
    /\ certOk = FALSE
    /\ tlsVer = "none"
    /\ tlsAlpn = "none"
    /\ sentCN = FALSE
    /\ rcvdCN = FALSE
    /\ peerEof = FALSE
    /\ readRes = "idle"

\* ---------------------------------------------------------------------------
\* Actor transitions: bounded priority mailbox, FIFO within priority,
\* SingleConsumerSemaphore conservation, ActorFuture single completion,
\* and shutdown draining.
\* ---------------------------------------------------------------------------

ActorPost(p) ==
    /\ actorPhase = "running"
    /\ nextMsg <= MaxMsg
    /\ IF p = 1 THEN Len(q1) < Cap ELSE Len(q2) < Cap
    /\ nextMsg' = nextMsg + 1
    /\ q1' = IF p = 1 THEN Append(q1, nextMsg) ELSE q1
    /\ q2' = IF p = 2 THEN Append(q2, nextMsg) ELSE q2
    /\ semCnt' = semCnt + 1
    /\ futState' = [futState EXCEPT ![nextMsg] = "pending"]
    /\ postPrio' = [postPrio EXCEPT ![nextMsg] = p]
    /\ UNCHANGED <<execCnt, completedSeq, actorPhase>>
    /\ UNCHANGED tlsVars

ActorDequeueExec(outcome) ==
    /\ actorPhase \in {"running", "draining"}
    /\ semCnt > 0
    /\ LET useQ2 == Len(q2) > 0
           srcQ  == IF useQ2 THEN q2 ELSE q1
           popBack == (Fault = "fifo_order") /\ (Len(srcQ) > 1)
           m     == IF popBack THEN srcQ[Len(srcQ)] ELSE Head(srcQ)
           remQ  == IF popBack THEN PopBack(srcQ) ELSE PopFront(srcQ)
       IN /\ q1' = IF useQ2 THEN q1 ELSE remQ
          /\ q2' = IF useQ2 THEN remQ ELSE q2
          /\ semCnt' = semCnt - 1
          /\ futState' = [futState EXCEPT ![m] = outcome]
          /\ execCnt' = [execCnt EXCEPT ![m] = @ + 1]
          /\ completedSeq' = Append(completedSeq, m)
    /\ UNCHANGED <<nextMsg, postPrio, actorPhase>>
    /\ UNCHANGED tlsVars

ActorRequestCancel ==
    /\ actorPhase = "running"
    /\ actorPhase' = IF Fault = "drop_drain"
                     THEN "stopped"
                     ELSE IF semCnt = 0 THEN "stopped" ELSE "draining"
    /\ UNCHANGED <<nextMsg, q1, q2, semCnt, futState, execCnt, postPrio, completedSeq>>
    /\ UNCHANGED tlsVars

ActorFinishDrain ==
    /\ actorPhase = "draining"
    /\ semCnt = 0
    /\ actorPhase' = "stopped"
    /\ UNCHANGED <<nextMsg, q1, q2, semCnt, futState, execCnt, postPrio, completedSeq>>
    /\ UNCHANGED tlsVars

ActorFaultDoubleComplete(m) ==
    /\ Fault = "double_complete"
    /\ futState[m] \in {"okay", "exc"}
    /\ execCnt[m] < 2
    /\ futState' = [futState EXCEPT ![m] = IF @ = "okay" THEN "exc" ELSE "okay"]
    /\ execCnt' = [execCnt EXCEPT ![m] = @ + 1]
    /\ UNCHANGED <<nextMsg, q1, q2, semCnt, postPrio, completedSeq, actorPhase>>
    /\ UNCHANGED tlsVars

\* ---------------------------------------------------------------------------
\* TLS + X.509 transitions: lifecycle monotonicity, X.509 verify gate,
\* version/ALPN negotiation, and close_notify truncation separation.
\* ---------------------------------------------------------------------------

TlsStartHandshake ==
    /\ tlsPhase = "ready"
    /\ tlsPhase' = "handshake"
    /\ maxTlsPhase' = 1
    /\ UNCHANGED <<certOk, tlsVer, tlsAlpn, sentCN, rcvdCN, peerEof, readRes>>
    /\ UNCHANGED actorVars

TlsVerifyCert ==
    /\ tlsPhase = "handshake"
    /\ ~certOk
    /\ certOk' = TRUE
    /\ UNCHANGED <<tlsPhase, maxTlsPhase, tlsVer, tlsAlpn, sentCN, rcvdCN, peerEof, readRes>>
    /\ UNCHANGED actorVars

TlsCompleteHandshake(v, a) ==
    /\ tlsPhase = "handshake"
    /\ (certOk \/ Fault = "fail_open_verify")
    /\ tlsPhase' = "connected"
    /\ maxTlsPhase' = 2
    /\ tlsVer' = v
    /\ tlsAlpn' = a
    /\ UNCHANGED <<certOk, sentCN, rcvdCN, peerEof, readRes>>
    /\ UNCHANGED actorVars

TlsRecvCloseNotify ==
    /\ tlsPhase = "connected"
    /\ ~rcvdCN
    /\ ~peerEof
    /\ rcvdCN' = TRUE
    /\ readRes' = "eof"
    /\ UNCHANGED <<tlsPhase, maxTlsPhase, certOk, tlsVer, tlsAlpn, sentCN, peerEof>>
    /\ UNCHANGED actorVars

TlsSendCloseNotify ==
    /\ tlsPhase = "connected"
    /\ ~sentCN
    /\ sentCN' = TRUE
    /\ UNCHANGED <<tlsPhase, maxTlsPhase, certOk, tlsVer, tlsAlpn, rcvdCN, peerEof, readRes>>
    /\ UNCHANGED actorVars

TlsPeerTransportEof ==
    /\ tlsPhase = "connected"
    /\ ~peerEof
    /\ peerEof' = TRUE
    /\ readRes' = IF Fault = "trunc_eof"
                  THEN "eof"
                  ELSE IF (rcvdCN \/ sentCN) THEN "eof" ELSE "trunc_err"
    /\ UNCHANGED <<tlsPhase, maxTlsPhase, certOk, tlsVer, tlsAlpn, sentCN, rcvdCN>>
    /\ UNCHANGED actorVars

TlsClose ==
    /\ tlsPhase \in {"ready", "handshake", "connected"}
    /\ tlsPhase' = "closed"
    /\ maxTlsPhase' = 3
    /\ sentCN' = IF tlsPhase = "connected" THEN TRUE ELSE sentCN
    /\ UNCHANGED <<certOk, tlsVer, tlsAlpn, rcvdCN, peerEof, readRes>>
    /\ UNCHANGED actorVars

TlsFaultRehandshake ==
    /\ Fault = "tls_rehandshake"
    /\ tlsPhase \in {"connected", "closed"}
    /\ tlsPhase' = "handshake"
    /\ UNCHANGED <<maxTlsPhase, certOk, tlsVer, tlsAlpn, sentCN, rcvdCN, peerEof, readRes>>
    /\ UNCHANGED actorVars

Next ==
    \/ \E p \in {1, 2} : ActorPost(p)
    \/ \E o \in {"okay", "exc"} : ActorDequeueExec(o)
    \/ ActorRequestCancel
    \/ ActorFinishDrain
    \/ \E m \in Msgs : ActorFaultDoubleComplete(m)
    \/ TlsStartHandshake
    \/ TlsVerifyCert
    \/ \E v \in {"v1_2", "v1_3"}, a \in {"none", "h2"} : TlsCompleteHandshake(v, a)
    \/ TlsRecvCloseNotify
    \/ TlsSendCloseNotify
    \/ TlsPeerTransportEof
    \/ TlsClose
    \/ TlsFaultRehandshake

Spec == Init /\ [][Next]_vars

\* ---------------------------------------------------------------------------
\* Invariants
\* ---------------------------------------------------------------------------

TypeOK ==
    /\ nextMsg \in 1..(MaxMsg + 1)
    /\ Len(q1) <= Cap
    /\ Len(q2) <= Cap
    /\ semCnt \in 0..(2 * Cap)
    /\ \A m \in Msgs : futState[m] \in {"unposted", "pending", "okay", "exc"}
    /\ \A m \in Msgs : execCnt[m] \in 0..2
    /\ \A m \in Msgs : postPrio[m] \in 0..2
    /\ Len(completedSeq) <= MaxMsg
    /\ actorPhase \in {"running", "draining", "stopped"}
    /\ tlsPhase \in {"ready", "handshake", "connected", "closed"}
    /\ maxTlsPhase \in 0..3
    /\ certOk \in BOOLEAN
    /\ tlsVer \in {"none", "v1_2", "v1_3"}
    /\ tlsAlpn \in {"none", "h2"}
    /\ sentCN \in BOOLEAN
    /\ rcvdCN \in BOOLEAN
    /\ peerEof \in BOOLEAN
    /\ readRes \in {"idle", "ok", "eof", "trunc_err"}

ActorSingleCompletionOK ==
    \A m \in Msgs :
        /\ execCnt[m] <= 1
        /\ (execCnt[m] = 0 <=> futState[m] \in {"unposted", "pending"})
        /\ (execCnt[m] = 1 <=> futState[m] \in {"okay", "exc"})

ActorFifoConservationOK ==
    /\ semCnt = Len(q1) + Len(q2)
    /\ Len(q1) <= Cap /\ Len(q2) <= Cap
    /\ \A m \in Msgs :
        (futState[m] = "pending") <=> (InSeq(m, q1) \/ InSeq(m, q2))
    /\ ~(InSeq(1, q1) /\ InSeq(1, q2))
    /\ (MaxMsg >= 2 /\ postPrio[1] > 0 /\ postPrio[1] = postPrio[2] /\ Len(completedSeq) >= 1)
        => (completedSeq[1] = 1)

ActorShutdownDrainOK ==
    actorPhase = "stopped" =>
        (semCnt = 0 /\ \A m \in Msgs : futState[m] /= "pending")

TlsVerifyGateOK ==
    tlsPhase = "connected" =>
        (certOk = TRUE /\ tlsVer \in {"v1_2", "v1_3"} /\ tlsAlpn \in {"none", "h2"})

TlsCloseNotifyOK ==
    /\ (readRes = "eof" => (rcvdCN \/ sentCN))
    /\ ((peerEof /\ ~rcvdCN /\ ~sentCN /\ tlsPhase = "connected") => (readRes = "trunc_err"))

TlsLifecycleMonotonicOK ==
    PhaseOrd(tlsPhase) = maxTlsPhase

=============================================================================
