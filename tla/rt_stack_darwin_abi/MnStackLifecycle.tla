------------------------- MODULE MnStackLifecycle -------------------------
(* M:N coroutine stack lifecycle of cjcj-runtime: birth size selection
   (rtStartMn), pooled slab slots vs. private reservations
   (allocSlabTask / allocCJThreadStack), in-place growth (rtExtendStack),
   StackOverflowError guard disarm / expand, unwind + re-arm
   (ehPrepareTransfer / ehReArmStackGuard), nested overflow in a catch
   handler (printStackTrace) and reuse (resetCachedStack).

   Units are KiB. Every address is a DEPTH below highBase, so the stack top
   is depth `size`, the birth guard is depth size-Reserved, and a larger
   number is a lower address. A prologue for frame f overflows when
   sp + f >= guard.

   Abstractions: one coroutine; arbitrary call chains are the jump Recurse;
   the SOE constructor + unwinder use at most MaxFrame KiB (assumption, not
   measured); a throw inside a catch body is never caught by that same try. *)
EXTENDS Integers, FiniteSets

CONSTANTS DefaultKbNoGrow,  \* rt_mn.cj: 8192. Negative control: 16
          UnwindProgress    \* TRUE; negative control FALSE = same catch re-entered

FullStackKb == 8192         \* the specified value; deliberately independent
SlotLimit   == 8192
SlotMargin  == 64
RetainLimit == 256
MaxStack    == 1048576
GrowCap     == 8192         \* rtExtendStack refuses target > 8 MiB
Unset       == 9999999
Frames      == {16, 64}
MinFrame    == 16
MaxFrame    == 64
MaxK        == 5
MaxGen      == 2
OvfBound    == 1 + (MaxFrame \div MinFrame)

Configs == [page : {4, 16}, grow : {0, 1}, prot : BOOLEAN,
            ce : {Unset, 0, 1, 64, 8192, 16384, 1048576, 2000000},
            je : {Unset, 0, 16, 8192, 2000000}]

VARIABLES phase, cfg, size, initSz, guardD, expanded, tlsG, saved, sp,
          deep, ovf, catchK, gen
vars == <<phase, cfg, size, initSz, guardD, expanded, tlsG, saved, sp,
          deep, ovf, catchK, gen>>

AlignUp(x, p)   == ((x + p - 1) \div p) * p
AlignDown(x, p) == (x \div p) * p
Max(a, b) == IF a > b THEN a ELSE b
Min(a, b) == IF a < b THEN a ELSE b

EnvKb == IF cfg.ce # Unset THEN cfg.ce ELSE IF cfg.je # Unset THEN cfg.je ELSE 0
DefaultUsed == EnvKb = 0 \/ EnvKb > 1048576
Kb1 == IF DefaultUsed THEN (IF cfg.grow = 1 THEN 16 ELSE DefaultKbNoGrow) ELSE EnvKb
Kb  == IF cfg.prot THEN Max(Kb1, 128) ELSE Kb1
BirthSize == AlignUp(Max(Kb, 8), cfg.page)
Pooled   == ~cfg.prot /\ BirthSize <= SlotLimit
Reserved == IF cfg.prot THEN 64 ELSE 4
BirthGuard(s) == s - Reserved
Retain == Min(Max(initSz, AlignDown(RetainLimit, cfg.page)), MaxStack)

RECURSIVE NextSize(_, _)
NextSize(cur, need) ==
    IF need > MaxStack THEN MaxStack + 1
    ELSE LET s == IF cur > MaxStack \div 2 THEN MaxStack ELSE cur * 2
         IN IF s >= need THEN s ELSE NextSize(s, need)

Init == /\ phase = "boot" /\ cfg \in Configs
        /\ size = 0 /\ initSz = 0 /\ guardD = 0 /\ expanded = FALSE
        /\ tlsG = 0 /\ saved = 0 /\ sp = 0 /\ deep = 0 /\ ovf = 0
        /\ catchK = 0 /\ gen = 0

Birth == /\ phase = "boot" /\ phase' = "run"
         /\ size' = BirthSize /\ initSz' = BirthSize
         /\ guardD' = BirthGuard(BirthSize) /\ tlsG' = BirthGuard(BirthSize)
         /\ saved' = BirthGuard(BirthSize) /\ sp' = 1
         /\ UNCHANGED <<cfg, expanded, deep, ovf, catchK, gen>>

Recurse == /\ phase = "run"
           /\ \E d \in {1, 33} : /\ guardD - d > sp /\ sp' = guardD - d
           /\ UNCHANGED <<phase, cfg, size, initSz, guardD, expanded, tlsG,
                          saved, deep, ovf, catchK, gen>>

\* Growth is reached from the prologue stub (growth images only) or from the
\* C2N stub's rtC2nTryGrowStack (any image).
Grow(f) == LET t == NextSize(size, sp + f + Reserved) IN
           /\ phase = "run" /\ sp + f >= guardD /\ t <= GrowCap
           /\ size' = t /\ guardD' = BirthGuard(t) /\ tlsG' = BirthGuard(t)
           /\ saved' = BirthGuard(t) /\ sp' = sp + f
           /\ UNCHANGED <<phase, cfg, initSz, expanded, deep, ovf, catchK, gen>>

\* disarm: TLS+40 := 0 (live path). expand: schedLiveStackGuardExpand.
RaiseSOE(viaExpand) ==
    /\ phase' = "construct" /\ ovf' = ovf + 1 /\ saved' = BirthGuard(size)
    /\ IF viaExpand
       THEN expanded' = TRUE /\ guardD' = size /\ tlsG' = size
       ELSE expanded' = expanded /\ guardD' = guardD /\ tlsG' = 0

Overflow(f, x) ==
    /\ phase = "run" /\ sp + f >= guardD
    /\ cfg.grow = 0 \/ NextSize(size, sp + f + Reserved) > GrowCap
    /\ RaiseSOE(x)
    /\ UNCHANGED <<cfg, size, initSz, sp, deep, catchK, gen>>

Construct(h) == /\ phase = "construct" /\ phase' = "unwind" /\ deep' = sp + h
                /\ UNCHANGED <<cfg, size, initSz, guardD, expanded, tlsG,
                               saved, sp, ovf, catchK, gen>>

\* Landing pad SP is above the saved guard, so the guard is re-armed.
Catch(k) == LET c == saved - 1 - MinFrame * k IN
            /\ phase = "unwind" /\ k >= catchK /\ c >= 1 /\ c <= sp
            /\ phase' = "handler" /\ sp' = c /\ catchK' = k
            /\ IF c < saved
               THEN expanded' = FALSE /\ guardD' = saved /\ tlsG' = saved
               ELSE UNCHANGED <<expanded, guardD, tlsG>>
            /\ UNCHANGED <<cfg, size, initSz, saved, deep, ovf, gen>>

\* Terminates with the guard possibly still disarmed / expanded.
Uncaught == /\ phase = "unwind" /\ phase' = "exited"
            /\ UNCHANGED <<cfg, size, initSz, guardD, expanded, tlsG, saved,
                           sp, deep, ovf, catchK, gen>>

HandlerOk(p) == /\ phase = "handler" /\ sp + p < guardD
                /\ phase' = "run" /\ ovf' = 0 /\ catchK' = 0 /\ deep' = 0
                /\ UNCHANGED <<cfg, size, initSz, guardD, expanded, tlsG,
                               saved, sp, gen>>

HandlerOverflow(p, x) ==
    /\ phase = "handler" /\ sp + p >= guardD /\ ovf <= OvfBound
    /\ RaiseSOE(x)
    /\ catchK' = IF UnwindProgress THEN catchK + 1 ELSE catchK
    /\ UNCHANGED <<cfg, size, initSz, sp, deep, gen>>

Exit == /\ phase = "run" /\ phase' = "exited"
        /\ UNCHANGED <<cfg, size, initSz, guardD, expanded, tlsG, saved, sp,
                       deep, ovf, catchK, gen>>

\* resetCachedStack: RecoverFor(cjt, 0), then shrink to the retain target.
Reuse == LET g == IF expanded THEN guardD - Reserved ELSE guardD
             s == Min(size, Retain) IN
         /\ phase = "exited" /\ gen < MaxGen
         /\ IF g # BirthGuard(size)
            THEN /\ phase' = "dead"
                 /\ UNCHANGED <<size, guardD, expanded, tlsG, saved, sp,
                                deep, ovf, catchK, gen>>
            ELSE /\ phase' = "run" /\ size' = s /\ expanded' = FALSE
                 /\ guardD' = BirthGuard(s) /\ tlsG' = BirthGuard(s)
                 /\ saved' = BirthGuard(s) /\ sp' = 1 /\ deep' = 0
                 /\ ovf' = 0 /\ catchK' = 0 /\ gen' = gen + 1
         /\ UNCHANGED <<cfg, initSz>>

Next == \/ Birth \/ Recurse \/ Uncaught \/ Exit \/ Reuse
        \/ \E f \in Frames : Grow(f) \/ Construct(f) \/ HandlerOk(f)
        \/ \E f \in Frames, x \in BOOLEAN : Overflow(f, x) \/ HandlerOverflow(f, x)
        \/ \E k \in 0..MaxK : Catch(k)

Spec == Init /\ [][Next]_vars

Born == phase # "boot"
TypeOK == /\ phase \in {"boot", "run", "construct", "unwind", "handler", "exited", "dead"}
          /\ cfg \in Configs /\ expanded \in BOOLEAN /\ gen \in 0..MaxGen

\* (a) at birth and after every reuse
FullStackWhenGrowthDisabled ==
    (Born /\ cfg.grow = 0 /\ (DefaultUsed \/ EnvKb >= FullStackKb))
        => size - Reserved >= FullStackKb - Reserved
\* (b)
GuardInBounds == Born => (guardD > 0 /\ guardD <= size)
GuardCleanWhenRunning ==
    phase \in {"run", "handler"} =>
        (~expanded /\ guardD = BirthGuard(size) /\ tlsG = guardD)
ResetNeverRejects == phase # "dead"
\* (c) pooled: never reach the neighbour slot; guarded: 64 KiB reserve
UnwindHeadroom ==
    Born => /\ Pooled => deep <= SlotLimit + SlotMargin
            /\ cfg.prot => deep <= size
\* (d)
NoDoubleOverflowLoop == ovf <= OvfBound
WithinReservation == (Born /\ Pooled) => size <= SlotLimit

\* Violated by the current runtime: see [FIND-1] in AUDIT.md.
UnpooledUnwindHeadroom == (Born /\ ~Pooled) => deep <= size
=============================================================================
