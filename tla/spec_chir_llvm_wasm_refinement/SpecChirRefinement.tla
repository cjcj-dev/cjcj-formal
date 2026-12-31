------------------------- MODULE SpecChirRefinement -------------------------
(***************************************************************************)
(* CHIR range analysis -> LLVM CGU tiering / Wasm lowering refinement.      *)
(*                                                                         *)
(* "loop"        while (i + g <= limit) { a[i]; i += step }, run in         *)
(*               lockstep by the fully checked source semantics (src) and   *)
(*               by the code left after check elision (tgt).                *)
(* "div" "mod"   one x op y with x in [xl,xh] and y in [yl,yh].             *)
(* "cgu"         two builds of byte-identical bitcode sharing one object    *)
(*               cache, with independent tiers and options.                  *)
(*                                                                         *)
(* Trap lowering: "llvm", "wasmC" (compactTraps) or "wasmF" (full text).    *)
(* The *Rule constants select the shipped rule or a deliberately broken one.*)
(***************************************************************************)
EXTENDS Integers

CONSTANTS HALF,            \* loop word is -HALF .. HALF-1
          DHALF,           \* DIV/MOD word is -DHALF .. DHALF-1
          StepRule,        \* "gap"   | "lt"       (any strict order elides)
          BoundRule,       \* "hop"   | "nohop"    (ignore limit <= size)
          DivRule,         \* "exact" | "nomin"    (ignore MIN / -1)
          GateRule,        \* "closed"| "nocov"    (coverage does not disable)
          DigestRule,      \* "config"| "notier"   (hash before tier resolve)
          AbiRule          \* "ptrlen"| "swapped"

MIN  == -HALF
MAX  == HALF - 1
DMIN == -DHALF
DMAX == DHALF - 1

VARIABLES pc, kind, be, p, src, tgt, pan, art
vars == <<pc, kind, be, p, src, tgt, pan, art>>

Backends == {"llvm", "wasmC", "wasmF"}
NoP == <<0, 0>>
Traps == {"panic", "ovf", "oob", "dz"}

(* ---- loop shapes: g is the proven gap (i + g <= limit in the body) ---- *)
Shapes == { [g |-> 1, step |-> 1],     \* while (i < n)     i += 1
            [g |-> 2, step |-> 2],     \* while (i + 1 < n) i += 2
            [g |-> 1, step |-> 2] }    \* while (i < n)     i += 2

ElideStep(q)  == IF StepRule = "gap" THEN q.g >= q.step ELSE q.g >= 1
ElideBound(q) == (q.hop \/ BoundRule = "nohop") /\ q.start >= 0

(* ---- DIV/MOD rule, ArenaRangePropagation.ProvesNoOverflow ---- *)
HasZero(q)  == q.yl <= 0 /\ 0 <= q.yh
HasMinM1(q) == q.xl = DMIN /\ q.yl <= -1 /\ -1 <= q.yh
ElideDiv(q) == ~HasZero(q) /\ (DivRule = "nomin" \/ ~HasMinM1(q))

SrcDiv(k, x, y) == IF y = 0 THEN "dz"
                   ELSE IF k = "div" /\ x = DMIN /\ y = -1 THEN "ovf"
                   ELSE "ok"

(* ---- cj.panic(ptr, len) data layout ---- *)
Msg(b, t) ==
  IF b = "llvm" THEN NoP
  ELSE IF b = "wasmC" THEN
    CASE t = "panic" -> <<100, 1>> [] t = "ovf" -> <<101, 1>>
      [] t = "oob"   -> <<102, 1>> [] t = "dz"  -> <<103, 1>>
  ELSE
    CASE t = "panic" -> <<100, 13>> [] t = "ovf" -> <<113, 17>>
      [] t = "oob"   -> <<130, 25>> [] t = "dz"  -> <<155, 19>>
Push(b, t) == IF AbiRule = "ptrlen" \/ b = "llvm" THEN Msg(b, t)
              ELSE <<Msg(b, t)[2], Msg(b, t)[1]>>

(* ---- CGU tiering ---- *)
Tiers == {"meta", "cold", "hot"}
Cfgs  == {"none", "cov", "san", "pgo", "lto", "custom"}
Lvls  == {"O1", "O2", "O3"}
(* ShouldUseInProcessBackend rejects LTO and custom opt/llc arguments. *)
InProc(c) == c \notin {"lto", "custom"}
(* CanUseTieredCGUOpt *)
Gate(c, l) == /\ l \in {"O2", "O3"}
              /\ (c = "none" \/ (GateRule = "nocov" /\ c = "cov"))
Tiered(t, c, l) == t # "hot" /\ InProc(c) /\ Gate(c, l)
Pipe(t, c, l) == IF Tiered(t, c, l) THEN t ELSE l
Fresh(t, c, l) == <<Pipe(t, c, l), c, l>>
Digest(t, c, l) == IF DigestRule = "config" THEN <<Pipe(t, c, l), c, l>>
                   ELSE <<"base", c, l>>

InitLoop ==
  /\ kind = "loop" /\ be \in Backends
  /\ \E s \in Shapes, st \in -1..1, size \in 0..MAX, lim \in MIN..MAX,
        hop \in BOOLEAN :
       /\ hop => lim <= size
       /\ p = [g |-> s.g, step |-> s.step, start |-> st, i |-> st,
               size |-> size, limit |-> lim, hop |-> hop]
InitDiv ==
  /\ kind \in {"div", "mod"} /\ be \in Backends
  /\ \E xl \in DMIN..DMAX : \E xh \in xl..DMAX : \E x \in xl..xh :
     \E yl \in DMIN..DMAX : \E yh \in yl..DMAX : \E y \in yl..yh :
       p = [xl |-> xl, xh |-> xh, x |-> x, yl |-> yl, yh |-> yh, y |-> y]
InitCgu ==
  /\ kind = "cgu" /\ be = "llvm"
  /\ \E t1 \in Tiers, t2 \in Tiers, c1 \in Cfgs, c2 \in Cfgs,
        l1 \in Lvls, l2 \in Lvls :
       p = [t1 |-> t1, c1 |-> c1, l1 |-> l1, t2 |-> t2, c2 |-> c2, l2 |-> l2]
Init == /\ pc = "head" /\ src = "run" /\ tgt = "run" /\ pan = NoP
        /\ art = <<"none", "none", "none">>
        /\ (InitLoop \/ InitDiv \/ InitCgu)

(* A trap the source takes is either emitted or, if elided, lost. *)
Trap(t, elided) ==
  /\ src' = t /\ tgt' = (IF elided THEN "lost" ELSE t)
  /\ pan' = (IF elided THEN NoP ELSE Push(be, t))
  /\ pc' = "done" /\ UNCHANGED <<kind, be, p, art>>
Finish == /\ src' = "ok" /\ tgt' = "ok" /\ pc' = "done"
          /\ UNCHANGED <<kind, be, p, pan, art>>
Goto(l) == pc' = l /\ UNCHANGED <<kind, be, p, src, tgt, pan, art>>

(* The header evaluates i + (g-1) with a check that is never elided. *)
Head == /\ kind = "loop" /\ pc = "head"
        /\ IF p.i + p.g - 1 > MAX THEN Trap("ovf", FALSE)
           ELSE IF p.i + p.g <= p.limit THEN Goto("index") ELSE Finish
Index == /\ kind = "loop" /\ pc = "index"
         /\ IF p.i < 0 \/ p.i >= p.size THEN Trap("oob", ElideBound(p))
            ELSE Goto("add")
Add == /\ kind = "loop" /\ pc = "add"
       /\ IF p.i + p.step > MAX THEN Trap("ovf", ElideStep(p))
          ELSE /\ p' = [p EXCEPT !.i = @ + p.step] /\ pc' = "head"
               /\ UNCHANGED <<kind, be, src, tgt, pan, art>>
DivStep == /\ kind \in {"div", "mod"} /\ pc = "head"
           /\ LET s == SrcDiv(kind, p.x, p.y)
              IN IF s = "ok" THEN Finish ELSE Trap(s, ElideDiv(p))

(* Build 1 fills the cache; build 2 reuses on an equal digest. *)
Build1 == /\ kind = "cgu" /\ pc = "head" /\ pc' = "build2"
          /\ art' = Fresh(p.t1, p.c1, p.l1)
          /\ UNCHANGED <<kind, be, p, src, tgt, pan>>
Build2 == /\ kind = "cgu" /\ pc = "build2" /\ pc' = "done"
          /\ art' = (IF Digest(p.t1, p.c1, p.l1) = Digest(p.t2, p.c2, p.l2)
                     THEN art ELSE Fresh(p.t2, p.c2, p.l2))
          /\ src' = "ok" /\ tgt' = "ok"
          /\ UNCHANGED <<kind, be, p, pan>>
Done == pc = "done" /\ UNCHANGED vars

Next == Head \/ Index \/ Add \/ DivStep \/ Build1 \/ Build2 \/ Done
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

(* ======================= SOUNDNESS ======================= *)
TypeOK == /\ pc \in {"head", "index", "add", "build2", "done"}
          /\ kind \in {"loop", "div", "mod", "cgu"} /\ be \in Backends
          /\ src \in Traps \cup {"run", "ok"}
          /\ tgt \in Traps \cup {"run", "ok", "lost"}
NoLostTrap == tgt = src
(* The host decodes (ptr, len) back to exactly the trap that fired. *)
PanicAbi == (pc = "done" /\ be # "llvm" /\ tgt \in Traps) =>
               /\ pan = Msg(be, tgt) /\ pan[2] >= 1
               /\ \A t \in Traps : pan = Msg(be, t) => t = tgt
GateFailClosed ==
  (kind = "cgu" /\ pc = "build2" /\ art[1] \in {"meta", "cold"})
      => p.c1 = "none" /\ p.l1 \in {"O2", "O3"} /\ p.t1 = art[1]
CacheSound == (kind = "cgu" /\ pc = "done") => art = Fresh(p.t2, p.c2, p.l2)

(* ============ COMPLETENESS: a check stays only when needed ============ *)
CompleteStep == (kind = "loop" /\ pc = "head") =>
  (ElideStep(p) <=> \A i \in MIN..MAX, n \in MIN..MAX :
                       i + p.g <= n => i + p.step <= MAX)
CompleteBound == (kind = "loop" /\ pc = "head") =>
  (ElideBound(p) <=> \A i \in p.start..MAX, n \in MIN..MAX, sz \in 0..MAX :
                       (i + p.g <= n /\ (p.hop => n <= sz)) => (0 <= i /\ i < sz))
CompleteDiv == (kind = "div" /\ pc = "head") =>
  (ElideDiv(p) <=> \A a \in p.xl..p.xh, b \in p.yl..p.yh : SrcDiv("div", a, b) = "ok")
(* MOD is only one-sided: MIN % -1 is representable but keeps its check. *)
CompleteMod == (kind = "mod" /\ pc = "head") =>
  ((\A a \in p.xl..p.xh, b \in p.yl..p.yh : SrcDiv("mod", a, b) = "ok")
     => (ElideDiv(p) \/ HasMinM1(p)))
(* A tierable CGU with no blocking option really is tiered. *)
CompleteTier == (kind = "cgu" /\ pc = "build2") =>
  ((p.t1 # "hot" /\ p.c1 = "none" /\ p.l1 \in {"O2", "O3"}) => art[1] = p.t1)

Termination == <>(pc = "done")
=============================================================================
