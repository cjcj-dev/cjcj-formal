-------------------------- MODULE LspDocumentSync --------------------------
EXTENDS Naturals, Sequences

(***************************************************************************
 One URI, one worker, one deferred request. History indexes immutable
 snapshots by worker generation. A zero version denotes absence, not a
 protocol version. Edits splice one line of UTF-16 units. Python expands
 this to multiline batches, byte offsets, clamping, and rollback.
 Rejected inputs are omitted. Client cancel is observable but ignored, as in
 server/src/main.cj. Reply decisions are linearized under the worker mutex.
 ***************************************************************************)
CONSTANTS MaxGen, MaxVersion
VARIABLES text, history, pending, running, completed, commitAt, notice, sent,
          phase, requested, decisionAt, replies, cancelSeen, stopped

vars == <<text, history, pending, running, completed, commitAt, notice, sent,
          phase, requested, decisionAt, replies, cancelSeen, stopped>>
Gen == Len(history)
Version(g) == IF g = 0 THEN 0 ELSE history[g]
Live == Version(Gen)
Outstanding == phase \in {"queued", "active"}
WorkerIdle == running = 0 /\ notice = 0 /\ phase # "active"

\* Keep the generation at the instant of publication, even after later edits.
Event(kind, ticket, v, atGen) ==
    [kind |-> kind, ticket |-> ticket, version |-> v, at |-> atGen]

Init ==
    /\ text = <<>>
    /\ history = <<>>
    /\ pending = 0 /\ running = 0 /\ completed = 0 /\ commitAt = 0
    /\ notice = 0 /\ sent = Event("none", 0, 0, 0)
    /\ phase = "idle" /\ requested = 0 /\ decisionAt = 0 /\ replies = 0
    /\ cancelSeen = FALSE /\ stopped = FALSE

\* DocumentStore.Open/Change/Close followed by AnalysisWorker.submit.
\* Close clears the old version and invalidates any in-flight ticket.
Submit(v, content) ==
    /\ text' = content
    /\ history' = Append(history, v)
    /\ pending' = Gen + 1
    /\ sent' = IF v = 0 THEN Event("clear", Gen, Live, Gen + 1) ELSE sent
    /\ UNCHANGED <<running, completed, commitAt, notice, phase, requested,
                   decisionAt, replies, cancelSeen, stopped>>

\* A supplementary scalar is H followed by L. A zero-based boundary i
\* lies after unit i and before unit i+1, so cutting after H is invalid.
Boundary(i) == IF i = 0 THEN TRUE ELSE text[i] # "H"
Splice(i, j, put) == SubSeq(text, 1, i) \o put \o SubSeq(text, j+1, Len(text))

DocumentStep ==
    /\ Gen < MaxGen
    /\ IF Live = 0
          THEN \E v \in 1..MaxVersion : Submit(v, <<"H", "L", "a">>)
          ELSE \/ Submit(0, <<>>)
               \/ \E v \in 1..MaxVersion :
                    /\ v > Live
                    /\ \E i, j \in 0..Len(text), put \in {<<>>, <<"a">>} :
                         /\ i <= j /\ Boundary(i) /\ Boundary(j)
                         /\ Submit(v, Splice(i, j, put))

Take ==
    /\ WorkerIdle /\ pending # 0
    /\ running' = pending /\ pending' = 0
    /\ UNCHANGED <<text, history, completed, commitAt, notice, sent, phase,
                   requested, decisionAt, replies, cancelSeen, stopped>>

\* A new submit can supersede either analysis or a committed notification.
Finish ==
    /\ running # 0
    /\ running' = 0
    /\ IF running = Gen
          THEN /\ completed' = running /\ commitAt' = Gen
               /\ notice' = IF Version(running) > 0 THEN running ELSE 0
          ELSE UNCHANGED <<completed, commitAt, notice>>
    /\ UNCHANGED <<text, history, pending, sent, phase, requested, decisionAt,
                   replies, cancelSeen, stopped>>

PublishOrDrop ==
    /\ notice # 0
    /\ sent' = IF notice = Gen
               THEN Event("publish", notice, Version(notice), Gen) ELSE sent
    /\ notice' = 0
    /\ UNCHANGED <<text, history, pending, running, completed, commitAt, phase,
                   requested, decisionAt, replies, cancelSeen, stopped>>

Request ==
    /\ Live > 0 /\ phase = "idle"
    /\ requested' = Gen /\ phase' = "queued"
    /\ UNCHANGED <<text, history, pending, running, completed, commitAt, notice,
                   sent, decisionAt, replies, cancelSeen, stopped>>

ClientCancel ==
    /\ Outstanding /\ ~cancelSeen
    /\ cancelSeen' = TRUE
    /\ UNCHANGED <<text, history, pending, running, completed, commitAt, notice,
                   sent, phase, requested, decisionAt, replies, stopped>>

Decide(outcome) ==
    /\ phase' = outcome /\ decisionAt' = Gen /\ replies' = replies + 1

Respond ==
    /\ \/ /\ WorkerIdle /\ pending = 0 /\ phase = "queued"
          /\ IF requested # Gen THEN Decide("changed")
             ELSE /\ completed = Gen /\ phase' = "active"
                  /\ UNCHANGED <<decisionAt, replies>>
       \/ /\ phase = "active"
          /\ Decide(IF requested = Gen THEN "ok" ELSE "changed")
    /\ UNCHANGED <<text, history, pending, running, completed, commitAt, notice,
                   sent, requested, cancelSeen, stopped>>

Stop ==
    /\ stopped' = TRUE
    /\ pending' = 0 /\ running' = 0 /\ notice' = 0
    /\ IF Outstanding THEN Decide("cancelled")
       ELSE UNCHANGED <<phase, decisionAt, replies>>
    /\ UNCHANGED <<text, history, completed, commitAt, sent, requested, cancelSeen>>

Next ==
    \/ /\ ~stopped
       /\ (\/ DocumentStep
           \/ Take \/ Finish \/ PublishOrDrop \/ Request \/ ClientCancel
           \/ Respond \/ Stop)
    \/ stopped /\ UNCHANGED vars

TypeOK ==
    /\ Gen <= MaxGen /\ history \in [1..Gen -> 0..MaxVersion]
    /\ {pending, running, completed, commitAt, notice, requested, decisionAt,
        sent.ticket, sent.at} \subseteq 0..Gen
    /\ sent.kind \in {"none", "clear", "publish"} /\ sent.version \in 0..MaxVersion
    /\ phase \in {"idle", "queued", "active", "ok", "changed", "cancelled"}
    /\ cancelSeen \in BOOLEAN /\ stopped \in BOOLEAN /\ replies \in Nat

TextIntegrity ==
    /\ (Live = 0 => text = <<>>)
    /\ text \in [1..Len(text) -> {"H", "L", "a"}]
    /\ \A i \in 1..Len(text) :
        /\ (text[i] = "H" => i < Len(text) /\ text[i+1] = "L")
        /\ (text[i] = "L" => i > 1 /\ text[i-1] = "H")

VersionOrder ==
    \A i \in 1..Gen :
        IF history[i] = 0 THEN Version(i-1) > 0 ELSE history[i] > Version(i-1)

WorkerOrder ==
    /\ pending \in {0, Gen}
    /\ (running # 0 => running > completed /\ notice = 0)
    /\ (notice # 0 => notice = completed)
    /\ (phase = "active" => completed = requested /\ running = 0 /\ notice = 0)
    /\ (~stopped /\ completed < Gen => pending = Gen \/ running = Gen)

CurrentCommit == completed = commitAt

DiagnosticOrder ==
    /\ (sent.kind = "publish" =>
         /\ sent.ticket = sent.at /\ sent.ticket <= completed
         /\ sent.version = Version(sent.at) /\ sent.version > 0)
    /\ (sent.kind = "clear" =>
         /\ sent.ticket + 1 = sent.at /\ Version(sent.at) = 0
         /\ sent.version = Version(sent.ticket) /\ sent.version > 0)
    /\ (Live = 0 /\ Gen > 0 => sent.kind = "clear" /\ sent.at = Gen)

ReplyOrder ==
    /\ replies = (IF phase = "idle" \/ Outstanding THEN 0 ELSE 1)
    /\ (phase # "idle" => Version(requested) > 0)
    /\ (phase = "ok" => requested = decisionAt /\ requested <= completed)
    /\ (phase = "changed" => requested < decisionAt)
    /\ (phase = "cancelled" => stopped)
    /\ (stopped => ~Outstanding /\ WorkerIdle /\ pending = 0)
=============================================================================
