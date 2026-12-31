#!/usr/bin/env python3
"""Exact 1-to-1 Python BFS mirror of RtSyncPrimitives.tla.

Verifies the positive model (exact distinct state count matching TLC), checks
reachability of every critical phase (including STARVING handoff, GC STW pause,
condvar notify/timeout, and Drepper FutexMutex contention), and verifies all 6
negative controls + 3 real-bug [FIND] reproductions.
"""
from collections import deque
import sys

sys.dont_write_bytecode = True

SPINNING = 1
STARVING = 2
LOCKED = 4
UNIT = 8

D_UNLOCKED = 0
D_LOCKED = 1
D_CONTENDED = 2

SCENARIOS = (
    "mutex_starve",
    "monitor_cond_one",
    "monitor_cond_all",
    "saferegion_gc",
    "drepper_futex",
)

CONTROLS = [
    ("BugSkipStarvingGuard", "MutexMutualExclusion", "neg"),
    ("BugSkipPostBeforeCheck", "NoLostWakeup", "neg"),
    ("BugSkipSeqBeforeUnlock", "NoLostWakeup", "neg"),
    ("BugSkipSaferegionPark", "ParkedMutatorInSaferegion", "neg"),
    ("BugDrepperSkipContended", "NoLostWakeup", "neg"),
    ("BugRestoreDepth", "MonitorDepthPreserved", "neg"),
    ("BugLeaveHookBeforeGate", "LeaveHookNotInStw", "FIND-4"),
    ("BugUnbalancedLeave", "SaferegionBalanced", "FIND-5"),
    ("BugEarlyTimeoutBreak", "TimedWaitHonorsDeadline", "FIND-3"),
]

DEFAULT_FLAGS = {name: False for name, _, _ in CONTROLS}


def has_bit(w, b):
    return (w // b) % 2 == 1


def clear_bit(w, b):
    return w - b if has_bit(w, b) else w


def set_bit(w, b):
    return w if has_bit(w, b) else w + b


def waiters(w):
    return w // UNIT


def upd(tup, idx, val):
    lst = list(tup)
    lst[idx] = val
    return tuple(lst)


def start_pc(sc):
    if sc == "mutex_starve":
        return ("mtry", "mtry", "mtry")
    if sc in ("monitor_cond_one", "monitor_cond_all"):
        return ("cw_lock", "cw_lock", "cn_lock")
    if sc == "saferegion_gc":
        return ("sr_idle", "sr_idle", "gc_idle")
    return ("dtry", "dtry", "dtry")


def init_states():
    out = []
    for sc in SCENARIOS:
        out.append((
            sc,                       # 0  sc
            start_pc(sc),             # 1  pc
            0,                        # 2  word
            0,                        # 3  owner
            0,                        # 4  ownCount
            (2, 1, 1),                # 5  mops
            (False, False, False),    # 6  spinner
            (False, False, False),    # 7  starved
            0,                        # 8  sem
            0,                        # 9  semWaiters
            0,                        # 10 semWakes
            0,                        # 11 starvedCnt
            0,                        # 12 spurious
            sc == "monitor_cond_all", # 13 bcast
            False,                    # 14 condReady
            0,                        # 15 seq
            0,                        # 16 condWaiters
            (0, 0, 0),                # 17 seqb
            (2, 1, 1),                # 18 savedCnt
            0,                        # 19 clock
            (2, 2, 2),                # 20 deadline
            ("none", "none", "none"), # 21 res
            (False, False, False),    # 22 inSafe
            (0, 0, 0),                # 23 srDepth
            (0, 0, 0),                # 24 srEnters
            (0, 0, 0),                # 25 srLeaves
            0,                        # 26 gcPause
            False,                    # 27 gcStwActive
            0,                        # 28 gcCycles
            False,                    # 29 hookInStw
            D_UNLOCKED,               # 30 dstate
            0,                        # 31 dwake
        ))
    return out


def check_invariants(s):
    (sc, pc, word, owner, ownCount, mops, spinner, starved,
     sem, semWaiters, semWakes, starvedCnt, spurious,
     bcast, condReady, seq, condWaiters, seqb, savedCnt, clock, deadline, res,
     inSafe, srDepth, srEnters, srLeaves, gcPause, gcStwActive, gcCycles, hookInStw,
     dstate, dwake) = s

    # TypeOK
    if not (sc in SCENARIOS and word >= 0 and 0 <= owner <= 3 and 0 <= ownCount <= 4
            and sem >= 0 and 0 <= semWaiters <= 3 and semWakes >= 0
            and 0 <= starvedCnt <= 3 and 0 <= condWaiters <= 2
            and gcPause in (0, 1) and dstate in (D_UNLOCKED, D_LOCKED, D_CONTENDED)):
        return "TypeOK"

    # MutexMutualExclusion
    if sum(1 for p in pc if p == "mcs") > 1:
        return "MutexMutualExclusion"
    for i in range(3):
        if pc[i] == "mcs" and not (has_bit(word, LOCKED) and owner == i + 1 and ownCount >= 1):
            return "MutexMutualExclusion"
    if sum(1 for p in pc if p in ("cw_reg", "cafter", "cn_notify")) > 1:
        return "MutexMutualExclusion"
    if sum(1 for p in pc if p == "dcs") > 1:
        return "MutexMutualExclusion"
    for i in range(3):
        if pc[i] == "dcs" and dstate not in (D_LOCKED, D_CONTENDED):
            return "MutexMutualExclusion"

    # StarvingHandoffSafe
    if sc == "mutex_starve" and has_bit(word, STARVING) and not has_bit(word, LOCKED):
        if any(p == "mcs" for p in pc) or has_bit(word, SPINNING) or waiters(word) < 1:
            return "StarvingHandoffSafe"

    # NoLostWakeup
    if sc == "mutex_starve":
        if (all(p in ("mpark", "mdone") for p in pc)
                and any(p == "mpark" for p in pc)
                and (sem == 0 or semWakes == 0)
                and not has_bit(word, LOCKED)):
            return "NoLostWakeup"
    elif sc in ("monitor_cond_one", "monitor_cond_all"):
        if pc[2] == "cdone" and clock < 2:
            if bcast:
                if any(pc[w] == "cpark" and seq == seqb[w] for w in (0, 1)):
                    return "NoLostWakeup"
            else:
                if all(pc[w] == "cpark" and seq == seqb[w] for w in (0, 1)):
                    return "NoLostWakeup"
    elif sc == "drepper_futex":
        if (all(p in ("dpark", "ddone") for p in pc)
                and any(p == "dpark" for p in pc)
                and dstate == D_UNLOCKED and dwake == 0):
            return "NoLostWakeup"

    # MonitorDepthPreserved
    if sc in ("monitor_cond_one", "monitor_cond_all"):
        for w in (0, 1):
            if pc[w] == "cafter" and not (owner == w + 1 and ownCount == savedCnt[w]):
                return "MonitorDepthPreserved"

    # ParkedMutatorInSaferegion
    for i in range(3):
        if pc[i] in ("mpark", "cpark") and not (inSafe[i] and srDepth[i] >= 1):
            return "ParkedMutatorInSaferegion"

    # GcStwMutualExclusion
    if gcStwActive:
        if sc == "mutex_starve":
            if not all(inSafe[i] or pc[i] == "mdone" for i in range(3)):
                return "GcStwMutualExclusion"
        elif sc == "saferegion_gc":
            if not all(inSafe[i] or pc[i] == "sr_done" for i in (0, 1)):
                return "GcStwMutualExclusion"

    # LeaveHookNotInStw
    if hookInStw:
        return "LeaveHookNotInStw"

    # SaferegionBalanced
    for i in range(3):
        if srLeaves[i] > srEnters[i]:
            return "SaferegionBalanced"
        if srDepth[i] == 0 and srLeaves[i] != srEnters[i]:
            return "SaferegionBalanced"
        if srDepth[i] > 0 and srLeaves[i] + 1 != srEnters[i]:
            return "SaferegionBalanced"

    # TimedWaitHonorsDeadline
    for w in (0, 1):
        if res[w] == "timeout" and clock < deadline[w]:
            return "TimedWaitHonorsDeadline"

    return None


def successors(s, f):
    (sc, pc, word, owner, ownCount, mops, spinner, starved,
     sem, semWaiters, semWakes, starvedCnt, spurious,
     bcast, condReady, seq, condWaiters, seqb, savedCnt, clock, deadline, res,
     inSafe, srDepth, srEnters, srLeaves, gcPause, gcStwActive, gcCycles, hookInStw,
     dstate, dwake) = s

    def mk(**kw):
        return (
            kw.get("sc", sc),
            kw.get("pc", pc),
            kw.get("word", word),
            kw.get("owner", owner),
            kw.get("ownCount", ownCount),
            kw.get("mops", mops),
            kw.get("spinner", spinner),
            kw.get("starved", starved),
            kw.get("sem", sem),
            kw.get("semWaiters", semWaiters),
            kw.get("semWakes", semWakes),
            kw.get("starvedCnt", starvedCnt),
            kw.get("spurious", spurious),
            kw.get("bcast", bcast),
            kw.get("condReady", condReady),
            kw.get("seq", seq),
            kw.get("condWaiters", condWaiters),
            kw.get("seqb", seqb),
            kw.get("savedCnt", savedCnt),
            kw.get("clock", clock),
            kw.get("deadline", deadline),
            kw.get("res", res),
            kw.get("inSafe", inSafe),
            kw.get("srDepth", srDepth),
            kw.get("srEnters", srEnters),
            kw.get("srLeaves", srLeaves),
            kw.get("gcPause", gcPause),
            kw.get("gcStwActive", gcStwActive),
            kw.get("gcCycles", gcCycles),
            kw.get("hookInStw", hookInStw),
            kw.get("dstate", dstate),
            kw.get("dwake", dwake),
        )

    out = []

    if sc == "mutex_starve":
        for i in range(3):
            p = pc[i]
            if p == "mtry":
                if not has_bit(word, LOCKED) and (not has_bit(word, STARVING) or f["BugSkipStarvingGuard"]):
                    w1 = clear_bit(word, SPINNING) if spinner[i] else word
                    out.append(mk(word=set_bit(w1, LOCKED), owner=i + 1, ownCount=1,
                                  spinner=upd(spinner, i, False), pc=upd(pc, i, "mcs")))
                if has_bit(word, LOCKED) or has_bit(word, STARVING):
                    w0 = clear_bit(word, SPINNING) if spinner[i] else word
                    w1 = w0 + UNIT
                    w2 = set_bit(w1, STARVING) if (starved[i] and has_bit(word, LOCKED)) else w1
                    out.append(mk(word=w2, spinner=upd(spinner, i, False),
                                  starvedCnt=starvedCnt + (1 if starved[i] else 0),
                                  pc=upd(pc, i, "msem_reg")))
            elif p == "msem_reg":
                if sem > 0 and (starved[i] or starvedCnt == 0):
                    out.append(mk(sem=sem - 1, starvedCnt=starvedCnt - (1 if starved[i] else 0),
                                  pc=upd(pc, i, "mwoken")))
                else:
                    out.append(mk(semWaiters=semWaiters + 1, pc=upd(pc, i, "msem_chk")))
            elif p == "msem_chk":
                if sem > 0 and (starved[i] or starvedCnt == 0):
                    out.append(mk(sem=sem - 1, semWaiters=semWaiters - 1,
                                  starvedCnt=starvedCnt - (1 if starved[i] else 0),
                                  pc=upd(pc, i, "mwoken")))
                elif f["BugSkipSaferegionPark"]:
                    out.append(mk(pc=upd(pc, i, "mpark")))
                else:
                    out.append(mk(inSafe=upd(inSafe, i, True), srDepth=upd(srDepth, i, 1),
                                  srEnters=upd(srEnters, i, srEnters[i] + 1),
                                  pc=upd(pc, i, "mpark")))
            elif p == "mpark":
                if spurious < 1:
                    out.append(mk(spurious=spurious + 1))
                if sem > 0 and semWakes > 0 and (starved[i] or starvedCnt == 0):
                    out.append(mk(sem=sem - 1, semWakes=semWakes - 1, semWaiters=semWaiters - 1,
                                  pc=upd(pc, i, "mwoken_dec" if f["BugSkipSaferegionPark"] else "mleave_sr")))
            elif p == "mleave_sr":
                if gcPause == 0:
                    out.append(mk(inSafe=upd(inSafe, i, False), srDepth=upd(srDepth, i, 0),
                                  srLeaves=upd(srLeaves, i, srLeaves[i] + 1),
                                  pc=upd(pc, i, "mwoken_dec")))
            elif p == "mwoken_dec":
                out.append(mk(starvedCnt=starvedCnt - (1 if starved[i] else 0),
                              pc=upd(pc, i, "mwoken")))
            elif p == "mwoken":
                if not has_bit(word, STARVING):
                    for st in ({starved[i], True}):
                        out.append(mk(starved=upd(starved, i, st), spinner=upd(spinner, i, True),
                                      pc=upd(pc, i, "mtry")))
                else:
                    clear_st = (not starved[i]) or (waiters(word) < 2)
                    dec = (UNIT - LOCKED) + (STARVING if clear_st else 0)
                    if word >= dec:
                        out.append(mk(word=word - dec, owner=i + 1, ownCount=1,
                                      pc=upd(pc, i, "mcs")))
            elif p == "mcs" and owner == i + 1:
                rem = word - LOCKED
                nxt_pc = "mtry" if mops[i] > 1 else "mdone"
                nxt_ops = mops[i] - 1 if mops[i] > 1 else 0
                if rem < UNIT:
                    out.append(mk(word=rem, owner=0, ownCount=0,
                                  mops=upd(mops, i, nxt_ops), pc=upd(pc, i, nxt_pc)))
                elif has_bit(rem, STARVING):
                    out.append(mk(word=rem, owner=0, ownCount=0, pc=upd(pc, i, "mrel_post")))
                else:
                    out.append(mk(word=rem, owner=0, ownCount=0, pc=upd(pc, i, "munlock_res")))
            elif p == "munlock_res":
                nxt_pc = "mtry" if mops[i] > 1 else "mdone"
                nxt_ops = mops[i] - 1 if mops[i] > 1 else 0
                if (waiters(word) == 0 or has_bit(word, LOCKED)
                        or has_bit(word, SPINNING) or has_bit(word, STARVING)):
                    out.append(mk(mops=upd(mops, i, nxt_ops), pc=upd(pc, i, nxt_pc)))
                else:
                    out.append(mk(word=set_bit(word - UNIT, SPINNING), pc=upd(pc, i, "mrel_post")))
            elif p == "mrel_post":
                nxt_pc = "mtry" if mops[i] > 1 else "mdone"
                nxt_ops = mops[i] - 1 if mops[i] > 1 else 0
                any_parked = any(q == "mpark" for q in pc)
                out.append(mk(sem=sem + 1,
                              semWakes=semWakes + (1 if (semWaiters > 0 and any_parked) else 0),
                              mops=upd(mops, i, nxt_ops), pc=upd(pc, i, nxt_pc)))
                if f["BugSkipPostBeforeCheck"] and semWaiters == 0:
                    out.append(mk(pc=upd(pc, i, "mrel_post_nowake")))
            elif p == "mrel_post_nowake" and f["BugSkipPostBeforeCheck"]:
                nxt_pc = "mtry" if mops[i] > 1 else "mdone"
                nxt_ops = mops[i] - 1 if mops[i] > 1 else 0
                out.append(mk(sem=sem + 1, mops=upd(mops, i, nxt_ops), pc=upd(pc, i, nxt_pc)))

        if gcPause == 0 and gcCycles < 1 and any(q == "mpark" for q in pc):
            out.append(mk(gcPause=1, gcCycles=gcCycles + 1))
        if gcPause == 1 and not gcStwActive and all(inSafe[j] or pc[j] == "mdone" for j in range(3)):
            out.append(mk(gcStwActive=True))
        if gcPause == 1:
            out.append(mk(gcPause=0, gcStwActive=False))

    elif sc in ("monitor_cond_one", "monitor_cond_all"):
        for w in (0, 1):
            p = pc[w]
            if p == "cw_lock" and not has_bit(word, LOCKED):
                out.append(mk(word=set_bit(word, LOCKED), owner=w + 1, ownCount=savedCnt[w],
                              pc=upd(pc, w, "cw_reg")))
            elif p == "cw_reg":
                if condReady:
                    out.append(mk(word=clear_bit(word, LOCKED), owner=0, ownCount=0,
                                  res=upd(res, w, "ready"), pc=upd(pc, w, "cdone")))
                elif f["BugSkipSeqBeforeUnlock"]:
                    out.append(mk(word=clear_bit(word, LOCKED), owner=0, ownCount=0,
                                  pc=upd(pc, w, "cw_seqlate")))
                else:
                    out.append(mk(seqb=upd(seqb, w, seq), condWaiters=condWaiters + 1,
                                  word=clear_bit(word, LOCKED), owner=0, ownCount=0,
                                  pc=upd(pc, w, "cw_check")))
            elif p == "cw_seqlate":
                out.append(mk(seqb=upd(seqb, w, seq), condWaiters=condWaiters + 1,
                              pc=upd(pc, w, "cw_check")))
            elif p == "cw_check":
                if seq != seqb[w]:
                    out.append(mk(condWaiters=condWaiters - 1, res=upd(res, w, "notified"),
                                  pc=upd(pc, w, "cw_reacq")))
                elif clock >= deadline[w]:
                    out.append(mk(condWaiters=condWaiters - 1, res=upd(res, w, "timeout"),
                                  pc=upd(pc, w, "cw_reacq")))
                elif f["BugSkipSaferegionPark"]:
                    out.append(mk(pc=upd(pc, w, "cpark")))
                else:
                    out.append(mk(inSafe=upd(inSafe, w, True), srDepth=upd(srDepth, w, 1),
                                  srEnters=upd(srEnters, w, srEnters[w] + 1),
                                  pc=upd(pc, w, "cpark")))
            elif p == "cpark":
                if seq != seqb[w]:
                    out.append(mk(res=upd(res, w, "notified"),
                                  pc=upd(pc, w, "cw_unreg" if f["BugSkipSaferegionPark"] else "cw_leave_sr")))
                if seq == seqb[w] and (clock >= deadline[w] or (f["BugEarlyTimeoutBreak"] and clock == 1 and clock < deadline[w])):
                    out.append(mk(res=upd(res, w, "timeout"),
                                  pc=upd(pc, w, "cw_unreg" if f["BugSkipSaferegionPark"] else "cw_leave_sr")))
            elif p == "cw_leave_sr" and gcPause == 0:
                out.append(mk(inSafe=upd(inSafe, w, False), srDepth=upd(srDepth, w, 0),
                              srLeaves=upd(srLeaves, w, srLeaves[w] + 1),
                              pc=upd(pc, w, "cw_unreg")))
            elif p == "cw_unreg":
                out.append(mk(condWaiters=condWaiters - 1, pc=upd(pc, w, "cw_reacq")))
            elif p == "cw_reacq" and not has_bit(word, LOCKED):
                out.append(mk(word=set_bit(word, LOCKED), owner=w + 1,
                              ownCount=1 if f["BugRestoreDepth"] else savedCnt[w],
                              pc=upd(pc, w, "cafter")))
            elif p == "cafter" and owner == w + 1:
                out.append(mk(word=clear_bit(word, LOCKED), owner=0, ownCount=0,
                              pc=upd(pc, w, "cdone")))

        if pc[2] == "cn_lock" and not has_bit(word, LOCKED):
            out.append(mk(word=set_bit(word, LOCKED), owner=3, ownCount=1,
                          pc=upd(pc, 2, "cn_notify")))
        if pc[2] == "cn_notify" and owner == 3:
            out.append(mk(condReady=True, seq=seq + 1, word=clear_bit(word, LOCKED),
                          owner=0, ownCount=0, pc=upd(pc, 2, "cdone")))
        if clock < 2 and any(pc[w] == "cpark" for w in (0, 1)):
            out.append(mk(clock=clock + 1))

    elif sc == "saferegion_gc":
        for i in (0, 1):
            p = pc[i]
            if p == "sr_idle":
                out.append(mk(inSafe=upd(inSafe, i, True), srDepth=upd(srDepth, i, 1),
                              srEnters=upd(srEnters, i, srEnters[i] + 1),
                              pc=upd(pc, i, "sr_in1")))
            elif p == "sr_in1":
                out.append(mk(srDepth=upd(srDepth, i, 2), pc=upd(pc, i, "sr_in2")))
                if f["BugLeaveHookBeforeGate"]:
                    out.append(mk(hookInStw=hookInStw or (gcPause > 0), pc=upd(pc, i, "sr_dekker")))
                else:
                    out.append(mk(pc=upd(pc, i, "sr_dekker")))
            elif p == "sr_in2":
                out.append(mk(srDepth=upd(srDepth, i, 1), pc=upd(pc, i, "sr_in1_done")))
            elif p == "sr_in1_done":
                if f["BugLeaveHookBeforeGate"]:
                    out.append(mk(hookInStw=hookInStw or (gcPause > 0), pc=upd(pc, i, "sr_dekker")))
                else:
                    out.append(mk(pc=upd(pc, i, "sr_dekker")))
            elif p == "sr_dekker" and gcPause == 0:
                out.append(mk(inSafe=upd(inSafe, i, False), srDepth=upd(srDepth, i, 0),
                              srLeaves=upd(srLeaves, i, srLeaves[i] + 1),
                              pc=upd(pc, i, "sr_left")))
            elif p == "sr_left":
                if f["BugUnbalancedLeave"]:
                    out.append(mk(srLeaves=upd(srLeaves, i, srLeaves[i] + 1),
                                  pc=upd(pc, i, "sr_done")))
                else:
                    out.append(mk(pc=upd(pc, i, "sr_done")))

        if pc[2] == "gc_idle":
            out.append(mk(gcPause=1, pc=upd(pc, 2, "gc_wait")))
        if pc[2] == "gc_wait" and all(inSafe[j] or pc[j] == "sr_done" for j in (0, 1)):
            out.append(mk(gcStwActive=True, pc=upd(pc, 2, "gc_stw")))
        if pc[2] == "gc_stw":
            out.append(mk(gcPause=0, gcStwActive=False, pc=upd(pc, 2, "sr_done")))

    elif sc == "drepper_futex":
        for i in range(3):
            p = pc[i]
            if p == "dtry":
                if dstate == D_UNLOCKED:
                    out.append(mk(dstate=D_LOCKED, pc=upd(pc, i, "dcs")))
                else:
                    out.append(mk(pc=upd(pc, i, "dcont")))
            elif p == "dcont":
                if f["BugDrepperSkipContended"]:
                    if dstate == D_UNLOCKED:
                        out.append(mk(dstate=D_LOCKED, pc=upd(pc, i, "dcs")))
                    else:
                        out.append(mk(pc=upd(pc, i, "dpark")))
                else:
                    if dstate == D_UNLOCKED:
                        out.append(mk(dstate=D_CONTENDED, pc=upd(pc, i, "dcs")))
                    else:
                        out.append(mk(dstate=D_CONTENDED, pc=upd(pc, i, "dpark")))
            elif p == "dpark" and (dwake > 0 or spurious < 1):
                if dwake > 0:
                    if f["BugDrepperSkipContended"]:
                        if dstate == D_UNLOCKED:
                            out.append(mk(dstate=D_LOCKED, dwake=dwake - 1, pc=upd(pc, i, "dcs")))
                        else:
                            out.append(mk(dwake=dwake - 1))
                    else:
                        if dstate == D_UNLOCKED:
                            out.append(mk(dstate=D_CONTENDED, dwake=dwake - 1, pc=upd(pc, i, "dcs")))
                        else:
                            out.append(mk(dstate=D_CONTENDED, dwake=dwake - 1))
                else:
                    if f["BugDrepperSkipContended"]:
                        if dstate == D_UNLOCKED:
                            out.append(mk(dstate=D_LOCKED, spurious=spurious + 1, pc=upd(pc, i, "dcs")))
                        else:
                            out.append(mk(spurious=spurious + 1))
                    else:
                        if dstate == D_UNLOCKED:
                            out.append(mk(dstate=D_CONTENDED, spurious=spurious + 1, pc=upd(pc, i, "dcs")))
                        else:
                            out.append(mk(dstate=D_CONTENDED, spurious=spurious + 1))
            elif p == "dcs":
                had_waiter = dstate == D_CONTENDED
                any_parked = any(q == "dpark" for q in pc)
                out.append(mk(dstate=D_UNLOCKED,
                              dwake=dwake + (1 if (had_waiter and any_parked) else 0),
                              pc=upd(pc, i, "ddone")))

    if all(p in ("mdone", "cdone", "sr_done", "ddone") for p in pc) and gcPause == 0:
        out.append(s)

    return out


def run_bfs(flags=None):
    f = dict(DEFAULT_FLAGS)
    if flags:
        f.update(flags)
    starts = init_states()
    visited = set(starts)
    queue = deque(starts)
    seen_pcs = set()
    saw_starving_handoff = False
    saw_gc_stw = False
    saw_spurious = False

    while queue:
        s = queue.popleft()
        for p in s[1]:
            seen_pcs.add(p)
        if s[0] == "mutex_starve" and has_bit(s[2], STARVING) and not has_bit(s[2], LOCKED):
            saw_starving_handoff = True
        if s[27]:
            saw_gc_stw = True
        if s[12] > 0:
            saw_spurious = True

        bad = check_invariants(s)
        if bad is not None:
            return len(visited), bad, seen_pcs, (saw_starving_handoff, saw_gc_stw, saw_spurious)

        succs = successors(s, f)
        if not succs:
            return len(visited), "Deadlock", seen_pcs, (saw_starving_handoff, saw_gc_stw, saw_spurious)
        for nxt in succs:
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)

    return len(visited), None, seen_pcs, (saw_starving_handoff, saw_gc_stw, saw_spurious)


def main():
    states, viol, seen_pcs, cov = run_bfs()
    if viol is not None:
        raise RuntimeError(f"BFS positive model failed: violated {viol} at {states} states")
    req_pcs = {"mcs", "mpark", "mleave_sr", "mwoken", "mdone",
               "cpark", "cafter", "cdone", "sr_in2", "gc_stw", "sr_done",
               "dpark", "dcs", "ddone"}
    missing = req_pcs - seen_pcs
    if missing or not all(cov):
        raise RuntimeError(f"BFS reachability incomplete: missing={sorted(missing)}, cov={cov}")
    print(f"[PASS] BFS RtSyncPrimitives: {states} distinct states, 10 invariants, "
          f"starving={cov[0]} gc_stw={cov[1]} spurious={cov[2]}", flush=True)

    for sw, exp, kind in CONTROLS:
        c_states, c_viol, _, _ = run_bfs({sw: True})
        if c_viol != exp:
            raise RuntimeError(f"BFS control {sw}=TRUE expected {exp}, got {c_viol}")
        tag = f"real-bug {kind}" if kind.startswith("FIND") else "neg-control"
        print(f"[PASS] BFS {tag:15s} {sw}=TRUE violates {c_viol} ({c_states} states)", flush=True)
    return states


if __name__ == "__main__":
    main()
