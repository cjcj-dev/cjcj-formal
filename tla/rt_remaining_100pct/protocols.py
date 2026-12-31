"""Small explicit-state protocols. Unchanged error returns and retry loops are self edges."""
from collections import namedtuple
from itertools import product
from checks import explore, number, sources


def put(xs, i, v):
    return xs[:i] + (v,) + xs[i+1:]


def package():
    # One physical slot, two distinct image keys. Sample/check/wait/relock
    # are separate, so completion and slot recycling can race with parking.
    State = namedtuple("Unit", "key status owner token nxt active seq waiter sample wrong")
    start = State(0, "empty", 0, 0, 1, 0, 0, "idle", 0, False)

    def steps(s, fault):
        if s.status == "empty" and s.nxt <= 2:
            for caller in (1, 2):
                yield f"begin {s.nxt} by {caller}", s._replace(key=s.nxt, status="busy",
                    owner=caller, token=s.nxt, nxt=s.nxt+1, active=s.active+1)
        if s.status == "busy":
            # Only actual holder with matching token can complete. Owner exit
            # fails its active unit without a supplied token.
            for caller, token in product((1, 2), (1, 2)):
                if token >= s.nxt or caller != s.owner or (token != s.token and fault != "skipToken"):
                    continue
                for result in ("ready", "failed", "ownerExit"):
                    if result == "ownerExit" and token != s.token:
                        continue
                    yield f"{result}({token})", s._replace(status="ready" if result == "ready" else "failed",
                        owner=0, token=0, active=s.active-1, seq=s.seq+1, wrong=token != s.token,
                        waiter="relock" if s.waiter == "asleep" else s.waiter)
            if s.key == 1 and s.waiter == "idle":
                yield "other samples A", s._replace(waiter="check", sample=s.seq)
        elif s.key:
            yield "purge", s._replace(status="empty", key=0, seq=0 if fault == "zero" else s.seq+1,
                                      waiter="relock" if s.waiter == "asleep" else s.waiter)
        if s.waiter == "check":
            yield "load status", s._replace(waiter="wait" if s.status == "busy" else "relock")
        if s.waiter == "wait":
            yield "wait if equal", s._replace(waiter="asleep" if s.sample == s.seq else "relock")
        if s.waiter == "asleep":
            yield "spurious", s._replace(waiter="relock")
        if s.waiter == "relock":
            out = "unavailable" if s.key != 1 and fault != "skipKey" else (
                "idle" if s.status == "busy" else "foreign" if s.key != 1 else "done")
            yield "revalidate", s._replace(waiter=out)

    def bad(s):
        if s.wrong:
            return "StaleToken"
        if s.active != int(s.status == "busy") or bool(s.owner) != bool(s.active) or s.token != s.key*s.active:
            return "OwnerAccounting"
        if s.waiter == "asleep" and s.status != "busy":
            return "Stranded"
        if s.waiter == "foreign":
            return "ForeignResult"

    explore("Package", start, steps, bad, [("skipToken", "StaleToken"), ("zero", "Stranded"),
                                          ("skipKey", "ForeignResult")])

    # Edge i -> owner of unit being waited on. One fixed unit per owner.
    def edges(g, fault):
        for i in range(len(g)):
            if g[i] != -1:
                yield f"clear {i}", put(g, i, -1)
                continue
            for target in range(len(g)):
                if target == i:  # reentrant return
                    continue
                cur = target
                for _ in range(1 if fault else len(g)):
                    if cur in (-1, i):
                        break
                    cur = g[cur]
                if cur != i:
                    yield f"{i} waits for {target}", put(g, i, target)

    def cyclic(g):
        for i in range(len(g)):
            seen = set()
            while i != -1:
                if i in seen:
                    return "Cycle"
                seen.add(i)
                i = g[i]

    explore("WaitGraph", (-1,)*4, edges, cyclic, [("shortWalk", "Cycle")])


def typeinfo():
    # Flat native fields. 0=unit, 1/4=primitive, 8=reference.
    # The abstract error edge represents tiTypeSize returning TL_ERR.
    State = namedtuple("Layout", "stage fields offsets size align refs bitmap error")
    start = State("empty", (), (), 0, 1, False, 0, False)

    def steps(s, fault):
        if s.stage == "empty":
            yield "reserve shell", s._replace(stage="build")
        if s.stage == "build":
            if len(s.fields) < 4:
                for w in (0, 1, 4, 8):
                    offset = (s.size+w-1) & -w if w else 0
                    yield f"field {w}", s._replace(fields=s.fields+(w,), offsets=s.offsets+(offset,),
                        size=offset+w if w else s.size, align=max(s.align,w), refs=s.refs or w == 8)
            yield "size error", s._replace(stage="finish" if fault == "ignore" else "abort", error=True)
            yield "finish", s._replace(stage="finish")
        if s.stage == "finish":
            rounded = (s.size+s.align-1) & -s.align
            yield "seal", s._replace(size=rounded, stage="mark")
        if s.stage == "mark":
            cursor = bits = 0
            for w in s.fields:
                if not w:
                    continue
                cursor = ((cursor+w-1)//w)*w
                if w == 8:
                    bits |= 1 << (cursor//8 + int(fault == "shift"))
                cursor += w
            yield "build GCTib", s._replace(bitmap=bits, stage="ready")
        if s.stage == "ready":
            yield "purge", s._replace(stage="retiring")
        if s.stage in ("retiring", "abort"):
            yield "clear", start

    def bad(s):
        if s.stage != "ready":
            return
        if s.error:
            return "PublishedLayoutError"
        end = expect = 0
        for width, off in zip(s.fields, s.offsets):
            if width:
                if off < end or off%width or off+width > s.size:
                    return "FieldExtent"
                end = off+width
                if width == 8:
                    expect |= 1 << (off//8)
        if s.size%s.align or s.size-end >= s.align:
            return "Padding"
        if bool(expect) != s.refs or expect != s.bitmap:
            return "ReferenceBitmap"

    explore("NativeLayout", start, steps, bad, [("shift", "ReferenceBitmap")],
            [("ignore", "PublishedLayoutError")])

    # Generic parameter metadata: abstract a single deterministic resolution.
    def writes(s, fault):
        stage, generic, target = s
        if stage == "open":
            yield "unresolved", s
            yield "known struct", ("done", False, "known")
            yield "bare generic", ("publish", fault != "late", "unresolved")
        if stage == "publish":
            yield "release type", ("done", generic, "resolved")

    def check(s):
        if s[2] == "resolved" and not s[1]:
            return "TypeBeforeFlag"

    explore("Parameters", ("open", False, "unresolved"), writes, check, [("late", "TypeBeforeFlag")])


def metadata():
    # Bounded init table including interior zeroes. Array length is the number
    # of complete 8-byte entries. Sources after the first null must be ignored.
    def steps(s, fault):
        table, out, done = s
        if table is None:
            for n in range(5):
                for entries in product((0,1,2), repeat=n):
                    yield str(entries), (entries, (), False)
        elif not done:
            if len(out) == len(table) or (not table[len(out)] and not fault):
                yield "stop", (table, out, True)
            else:
                yield "copy", (table, out+(table[len(out)],), False)

    def bad(s):
        table, out, done = s
        if table is not None:
            cut = table.index(0) if 0 in table else len(table)
            if len(out) > cut or out != table[:len(out)] or (done and len(out) != cut):
                return "InitPrefix"

    explore("InitPrefix", (None, (), False), steps, bad, [("copyNull", "InitPrefix")])


def mutex():
    # The relaxed load is a hint only. CAS must validate it again.
    def steps(s, fault):
        lock, pc = s
        for i, op in enumerate(pc):
            if op == "load" and not lock:
                yield f"{i}:free", (lock, put(pc,i,"try"))
            if op == "try":
                ok = not lock or fault == "store"
                yield f"{i}:claim", (True, put(pc,i,"held" if ok else "load"))
            if op == "held":
                yield f"{i}:unlock", (False, put(pc,i,"load"))

    def bad(s):
        lock, pc = s
        if pc.count("held") > 1:
            return "Exclusive"
        if lock != ("held" in pc):
            return "LockWord"

    explore("Mutex", (False, ("load",)*3), steps, bad, [("store", "Exclusive")])


def publication():
    # One serialized installer/resetter. The flag is read at the observation point.
    def steps(s, fault):
        n, wired, reset = s
        if not reset and not wired:
            if n < 5:
                yield "store pointer", (n+1, False, False)
            if n == 5 or fault:
                yield "release flags", (n, True, False)
        if wired:
            yield "clear flags", (n, False, True)
        if reset:
            yield "clear pointer" if n else "reset done", (n-1, False, True) if n else (0,False,False)

    def bad(s):
        if s[1] and s[0] != 5:
            return "PartialTable"

    explore("Callbacks", (0,False,False), steps, bad, [("early", "PartialTable")])

    def snap(s, fault):
        pc, array, trace, freed, count = s
        if pc == "capture":
            yield "OOM", ("cleanup",False,False,False,0)
            yield "root array", ("next",True,False,False,0)
        if pc == "next":
            yield "finish or OOM", ("cleanup",array,False,False,count)
            if count < 2:
                yield "trace allocated", ("frame",array,True,False,count)
        if pc == "frame":
            yield "frame failed", ("cleanup",array,bool(fault),False,count)
            yield "handoff", ("store",array,False,False,count)
        if pc == "store":
            yield "written", ("next",array,False,False,count+1)
        if pc == "cleanup":
            yield "free + unroot", ("return" if count == 2 and array else "fail",False,trace,True,count)

    def snap_bad(s):
        pc, array, trace, freed, count = s
        if pc == "frame" and not (array and trace):
            return "RootBeforeFrame"
        if pc in ("return","fail") and (array or trace or not freed):
            return "RootLeak"
        if pc == "return" and count != 2:
            return "PartialSnapshot"

    explore("Snapshots", ("capture",False,False,False,0), snap, snap_bad, [("leak", "RootLeak")])


def exception_handling():
    # Strings are decimal length tokens followed by the available name bytes.
    def parse(s, fault):
        text, pos, acc, stage = s
        if stage == "start":
            for chars in product("012x", repeat=4):
                yield "".join(chars), ("".join(chars), 0, 0, "digits")
        elif stage == "digits":
            if pos == 0 and text[0] == '0':
                yield "zero", (text, 1, 0, "name")
            elif pos < len(text) and text[pos].isdigit():
                yield "digit", (text,pos+1,10*acc+int(text[pos]),stage)
            else:
                yield "end digits", (text,pos,acc,"name")
        elif stage == "name":
            if acc == 0 or (acc > len(text)-pos and not fault):
                yield "reject", (text,len(text),0,"invalid")
            else:
                yield "consume", (text,pos+acc,acc,"ok")

    def parsed(s):
        text, pos, acc, stage = s
        if pos > len(text) or (stage == "invalid" and pos != len(text)):
            return "Cursor"
        if stage == "ok" and (not acc or int(text[:pos-acc]) != acc):
            return "Length"

    explore("Name", ("",0,0,"start"), parse, parsed, [("skipRemaining", "Cursor")])

    # Finite vector of recorded frames or live chain terminated by an anchor.
    def step(s, fault):
        mode, data, i, roots, done = s
        if mode == "start":
            for kind in ("recorded", "live"):
                for frames in product("MNX", repeat=3):
                    yield kind+str(frames), (kind,frames,0,(),frames[0] == "X")
        elif not done or fault:
            # Consume current frame, record a root visit only for managed frames
            # under update-map enabled and empty register map.
            visits = roots + ((i,) if i < len(data) and data[i] == "M" else ())
            j = i+1
            yield "next", (mode,data,j,visits,j >= len(data) or data[j] == "X")

    def safe(s):
        mode, data, i, roots, done = s
        if mode != "start":
            stop = data.index("X") if "X" in data else len(data)
            if i > stop or done != (i == stop):
                return "End"
            if roots != tuple(k for k in range(i) if data[k] == "M"):
                return "RootFilter"

    explore("StackStream", ("start",(),0,(),False), step, safe, [("pastDone", "End")])


def gc():
    # Three page identities, equal page sizes, three occupied bucket choices.
    # Count, prefix-sum, scatter, then apply the strict savings test.
    def select(s, fault):
        rows, dest, fingers, i, best, prev_to, entries = s
        if not rows:
            for pages in product((1,2,3), repeat=3):
                counts = [pages.count(k) for k in range(1,4)]
                first = tuple(sum(counts[:j]) for j in range(3))
                yield str(pages), (pages,(-1,)*3,first,0,0,0,0)
        elif i < 3:
            part = rows[i]-1
            slot = fingers[part]
            nxt = put(fingers,part,slot+(0 if fault == "overwrite" else 1))
            yield "scatter", (rows,put(dest,slot,i),nxt,i+1,best,prev_to,entries)
        elif i < 6:
            n = i-2
            to = (sum(rows[k] for k in dest[:n])+3)//4
            if 75000*(n-best) > 100000*(to-prev_to):
                best, prev_to, entries = n,to,sum(k+1 for k in dest[:n])
            yield "select", (rows,dest,fingers,i+1,best,prev_to,entries)

    def selected(s):
        rows,dest,fingers,i,best,prev_to,entries = s
        if i >= 3:
            if list(dest) != sorted(range(3),key=rows.__getitem__):
                return "StablePermutation"
            if best > i-3 or entries != sum(k+1 for k in dest[:best]):
                return "SelectedEntries"
            if best and (4*prev_to >= 3*best or 4*prev_to < sum(rows[k] for k in dest[:best])):
                return "Savings"

    explore("Selector", ((),(),(),0,0,0,0),select,selected,[("overwrite","StablePermutation")])

    # Slots are indexed in words, omitting the 16-byte array header.
    def slots(s, fault):
        n, width, mask, element, stream, out = s
        if n == -1:
            for count, w in product(range(4),range(1,4)):
                for bits in range(1 << w):
                    yield f"{count}x{w}/{bits}", (count*w,w,bits,0,(),())
        elif stream:
            yield "next slot", (n,width,mask,element,stream[1:],out+stream[:1])
        elif element < n:
            todo = tuple(element+j for j in range(width) if (mask >> j)&1)
            yield "start element", (n,width,mask,element+(1 if fault else width),todo,out)

    def slots_ok(s):
        n, width, mask, element, stream, out = s
        if n != -1:
            expected = tuple(i for i in range(n) if mask & (1 << (i%width)))
            if (out+stream != expected[:len(out+stream)] or
                    (element >= n and not stream and out != expected)):
                return "ExactSlots"

    explore("SlotIter", (-1,0,0,0,(),()),slots,slots_ok,[("badStride","ExactSlots")])


def wasm():
    # Two distinct types collide in the exact hash. The third argument
    # is a structural alias for the first, with a different exact hash.
    mask = number(sources["wasm_typeinfo"],"CJW_INST_BUCKETS")-1

    def bucket(arg):
        h = (((7*2654435761) ^ 1 ^ arg)*2246822519) & 0xffffffff
        return (h ^ (h>>16)) & mask

    collision = next(x for x in range(2,1000) if bucket(x) == bucket(1))
    alias = next(x for x in range(2,1000) if bucket(x) != bucket(1))

    def semantic(k):
        return 1 if k == alias else k

    def insert(s, fault):
        entries, heads, building = s
        if building:
            yield "finish layout + unlock", (entries,heads,False)
            return
        for arg in (1, collision, alias):
            b = bucket(arg)
            cur = heads[b]
            while cur and entries[cur-1][0] != arg:
                cur = entries[cur-1][1]
            if cur or (fault != "exactOnly" and any(semantic(x) == semantic(arg) for x,_ in entries)):
                yield "hit", s
                continue
            yield "allocation failure", s
            new = (arg, 0 if fault == "dropLink" else heads[b])
            yield f"insert {arg}", (entries+(new,),put(heads,b,len(entries)+1),True)

    def valid(s):
        entries, heads, building = s
        if len({semantic(k) for k,_ in entries}) != len(entries):
            return "Canonical"
        seen = set()
        for b, cur in enumerate(heads):
            while cur:
                if cur in seen or not 1 <= cur <= len(entries):
                    return "Chain"
                seen.add(cur)
                arg, nxt = entries[cur-1]
                if bucket(arg) != b or nxt >= cur:
                    return "Chain"
                cur = nxt
        if len(seen) != len(entries):
            return "Chain"

    explore("WasmIntern", ((),(0,)*(mask+1),False),insert,valid,
            [("dropLink","Chain"),("exactOnly","Canonical")])

    # Model the operand stack for the actual main trampoline.
    text = sources["wasm_start"].split("cjw_call_main:")[1].split("end_function")[0]
    ops = [line.strip() for line in text.splitlines() if line.strip() and ".functype" not in line]
    def main_steps(s, fault):
        pc, stack, args = s
        if pc < len(ops):
            op = ops[pc]
            if op.startswith("local.get"):
                n = int(op.split()[-1])
                yield op, (pc+1,stack+((1-n if fault else n),),args)
            elif op == "call main":
                yield op, (pc+1,stack[:-2],stack[-2:])
            else:
                raise ValueError(op)

    def main_safe(s):
        if s[0] == len(ops) and s[1:] != ((),(0,1)):
            return "ArgumentOrder"

    explore("Main", (0,(),()), main_steps, main_safe,[("swap","ArgumentOrder")])


def signal_scan():
    # One consumer, one concurrent arrival. Start with both slots nonempty:
    # the lower slot cannot become empty before this take succeeds.
    def steps(s, fault):
        counters, added, i, sample, result = s
        if result:
            return
        if not added:
            for k in (0,1):
                yield f"add {k+1}", (put(counters,k,counters[k]+1),True,i,sample,0)
        if sample == -1:
            yield f"read {i+1}", (counters,added,i,counters[i],0)
        elif sample == counters[i]:
            yield "CAS", (put(counters,i,sample-1),added,i,sample,i+1)
        else:
            yield "CAS miss", (counters,added,i+int(bool(fault)),-1,0)

    def bad(s):
        counters, added, i, sample, result = s
        if min(counters) < 0 or sum(counters)+int(bool(result)) != 2+int(added):
            return "Accounting"
        if result == 2:
            return "SkippedLower"

    explore("Priority", ((1,1),False,0,-1,0),steps,bad,known=[("advance","SkippedLower")])


def borrow():
    # Two borrowers on one page. The low bit represents a permanent pin.
    # The release-side test and subtraction can interleave between callers.
    def steps(s, fault):
        perm, pins, clients = s
        if perm == -1:
            for bit in (0,1):
                yield f"permanent={bit}", (bit,bit,clients)
            return
        for i, state in enumerate(clients):
            if state == "idle":
                yield f"pin {i}", (perm,pins+2,put(clients,i,"borrowed"))
            if state == "borrowed" and pins >= 2:
                yield f"release test {i}", (perm,pins,put(clients,i,"releasing"))
            if state == "releasing":
                yield f"unpin {i}", (perm,pins-(1 if fault else 2),put(clients,i,"idle"))

    def bad(s):
        perm, pins, clients = s
        if perm >= 0 and (pins%2 != perm or pins//2 != len(clients)-clients.count("idle")):
            return "PinAccounting"

    explore("Borrow", (-1,0,("idle","idle")),steps,bad,[("subtractOne","PinAccounting")])


def hook_install():
    # Model only the loader registry, distinct from the LLVM hook tables.
    import re
    from checks import ROOT
    src = sources["rt_loader_hooks"]
    registry = (ROOT/"packages/rt_loader/src/image_registry.cj").read_text()
    ids = tuple(number(registry,key) for key in re.findall(r"rtLoaderHook\((LOADER_HOOK_\w+),",src))
    n = number(registry,"LOADER_HOOK_COUNT")
    def steps(s, fault):
        mode, i, bits = s
        if mode == "install":
            if i < len(ids):
                yield "install", (mode,i+1,bits | (1 << ids[i]))
            else:
                yield "success", ("ready",0,bits)
        if mode == "ready":
            yield "uninstall", ("clear",0,bits)
        if mode == "clear":
            if i < n-int(bool(fault)):
                yield "clear", (mode,i+1,bits & ~(1 << i))
            else:
                yield "done", ("empty",0,bits)

    def bad(s):
        mode, i, bits = s
        if mode == "ready" and bits.bit_count() != n-1:
            return "Wiring"
        if mode == "empty" and bits:
            return "Leftover"

    explore("LoaderHooks", ("install",0,0),steps,bad,[("shortClear","Leftover")])


def shard_accept():
    """One shard: init, armed multishot accept, stop. A CQE that is stale or
    lands after stop closes its descriptor instead of publishing it."""
    # state, armed, live kernel request, open descriptors, tracked connections
    def steps(s, fault):
        state, armed, kernel, fds, active = s
        if state == "init":
            yield "init fails", ("failed", False, False, 0, 0)
            yield "init", ("running", False, False, 0, 0)
        if state == "running":
            if not armed and not kernel:
                yield "arm", (state, True, True, fds, active)
            yield "stop", ("draining", armed, kernel, fds, active)
        if kernel and fds < 3:
            take = (state == "running" and armed) or fault == "publishStale"
            if take:
                yield "accept", (state, armed, kernel, fds + 1, active + 1)
            else:
                yield "close stale", (state, armed, kernel, fds, active)
        if kernel:
            yield "terminal CQE", (state, False, False, fds, active)
        if active:
            yield "conn closed", (state, armed, kernel, fds - 1, active - 1)
        if state == "draining" and not kernel and (active == 0 or fault == "stopEarly"):
            yield "stopped", ("stopped", False, False, fds, active)

    def bad(s):
        state, armed, kernel, fds, active = s
        if fds != active:
            return "Accounting"
        if state in ("stopped", "failed") and (kernel or fds):
            return "StopLeak"

    explore("ShardAccept", ("init", False, False, 0, 0), steps, bad, [("stopEarly", "StopLeak")])


def lock_order():
    """Three locks, two threads. An edge held -> target is inserted only when
    target cannot already reach a held lock, so the order graph stays acyclic."""
    n = 3

    def reach(edges, a, b):
        seen, todo = {a}, [a]
        while todo:
            x = todo.pop()
            if x == b:
                return True
            for y in range(n):
                if (x, y) in edges and y not in seen:
                    seen.add(y)
                    todo.append(y)
        return False

    def steps(s, fault):
        edges, held = s
        for t in range(2):
            for lock in range(n):
                if lock in held[t]:
                    yield f"unlock {t}", (edges, put(held, t, tuple(x for x in held[t] if x != lock)))
                    continue
                cycle = any(reach(edges, lock, h) for h in held[t])
                if cycle and fault != "addAnyway":
                    continue
                added = edges | {(h, lock) for h in held[t]}
                yield f"check {t}", (frozenset(added), put(held, t, (*held[t], lock)))

    def bad(s):
        if any(reach(s[0], b, a) for a, b in s[0]):
            return "CyclicOrder"

    explore("LockOrder", (frozenset(), ((), ())), steps, bad, [("addAnyway", "CyclicOrder")])


def run():
    for model in (package, typeinfo, metadata, mutex, publication, exception_handling, gc, wasm,
                  signal_scan, borrow, hook_install, shard_accept, lock_order):
        model()


