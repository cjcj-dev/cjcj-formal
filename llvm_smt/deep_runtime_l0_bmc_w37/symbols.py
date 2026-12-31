"""Contracts for the bodied L0/L1 symbols. Contracts are written by hand and never derived from the lowered body."""
import json, os, re
from engine import *
HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = json.load(open(os.path.join(HERE, 'targets.json')))
CAST = dict.fromkeys('''liveBytePtr diagBytePtr ehTableLock dynLockPtr ptrOf registryLock piU32Ptr piLockPtr pePtrOf tfmWordPtr timLockPtr timU32Ptr timU64Ptr
intrusiveNodeFromAddr netU32Ptr netU64Ptr netMutexPtr ptrFromAddr u64ToU32Ptr u64ToU64Ptr u64ToU8Ptr u64ToUnitPtr syncAddrToU32Ptr syncAddrToU64Ptr syncAddrToTsPtr
poolLockPtr syncAddrToHookFnPtr darwinBytePtr toBytePtr fromAddr'''.split(), 0)
CAST['arenaLock'] = 40
EMPTY = set('''rtRestoreUiStack elfUnmap loaderGetQualifiedName shardGroupNoopComplete signalRingCloseForFd resetStreamHints noteReadMiss init signalWake
CJ_MCC_SetReferenceMethods CJ_MCC_RegisterImplicitExceptionRaisers CJ_MCC_CheckThreadLocalDataOffset cjw_tlab_return CJ_MCC_CrossAccessBarrier cjw_trace_handles
SetDebugLocation CJ_MCC_ReleaseRawData zPrefetchMark@614'''.split())
D = {  # name: ([(callee, args)...], sibling callee used by the mutant or None = call dropped); args index the parameters
 'rtEndCatch': ('ehEndCatch', [], None), 'asmTriggerSafepointPoll': ('cj_safepoint_poll_trampoline', [], None), 'asmCpuPause': ('cj_cpu_pause', [], None),
 'asmAtomicFenceAcquire': ('cj_atomic_fence_acq', [], 'cj_atomic_fence_rel'), 'asmAtomicFenceRelease': ('cj_atomic_fence_rel', [], 'cj_atomic_fence_acq'),
 'asmAtomicFenceSeqCst': ('cj_atomic_fence_seqcst', [], 'cj_atomic_fence_acq'), 'atomicFenceAcquire': ('asmAtomicFenceAcquire', [], 'asmAtomicFenceRelease'),
 'atomicFenceRelease': ('asmAtomicFenceRelease', [], 'asmAtomicFenceAcquire'), 'atomicFenceSeqCst': ('asmAtomicFenceSeqCst', [], 'asmAtomicFenceAcquire'),
 'cpuPause': ('asmCpuPause', [], None), 'schedThreadYield': ('sysSchedYield', [], 'asmCpuPause'), 'piExitProcess': ('cjTrap', [], None),
 'storeLock': ('futexMutexLock', [0], 'futexMutexTryLock'), 'storeUnlock': ('futexMutexUnlock', [0], 'futexMutexLock'),
 'osDlopen@23': ('sysDlOpen', [0], None), 'osDlopen@30': ('dlopen', [0, ...], None), 'osDlsym@37': ('sysDlSym', [0, 1], None), 'osDlsym@44': ('dlsym', [0, 1], None),
 'sysSchedYield@745': ('sched_yield', [], None), 'sysSchedYield@742': ('SwitchToThread', [], None), 'cjwAtExitRedzones': ('checkRedzones', [], None),
 'CJ_MCC_StackCheck': ('cjw_safepoint', [], None), 'CJ_MRT_CjRuntimeInit': ('cjw_context', [], None), 'cjw_dispose': ('cjw_reactor_dispose', [], None),
 'cjw_collect': ('cjw_gc_collect', [], None), 'CJ_MCC_InvokeGC': ('cjw_gc_collect', [], 'cjw_safepoint'), 'CJ_MCC_InvokeGCImpl': ('cjw_gc_collect', [], 'cjw_safepoint'),
 'cjw_park': ('cjw_park_activity', [], None), 'CJ_MCC_HandleSafepoint': ('cjw_safepoint', [], 'cjw_context'), 'destroy': ('.destroy', [], None)}
A, B, C = (lambda a, i=0: a[i]), 0, 0
REGS = ['rbx', 'rbp', 'r12', 'r13', 'r14', 'r15', 'rdi', 'rsi']
AREG = ['x%d' % i for i in range(19, 31)] + ['d%d' % i for i in range(8, 16)]
WARN = b'[CJCJ_RT_LOCKDEP] lock-order inversion detected\n'
SYM = b'_CJMetadataStart\0'
def off(a, n): return binop('+', conv(a, 64), I(n))
def last(E, i=-1): return E.trace[i][2]
def bytes_at(E, a, s): return AND(*[eq(E.rd(conv(a, 64).v + i, 8), I(c, 8)) for i, c in enumerate(s)])
X = {  # name: (property(E, args, ret), old text, new text, summary)
 'rtCarrierStackBounds': (lambda E, a, r: AND(tr_eq(E.trace, [('asmReadFp', [])]), eq(r, (I(0), last(E)))), '0u64', '1u64', 'low bound 0, high bound = frame pointer'),
 'ctrlBytePtr': (lambda E, a, r: AND(tr_eq(E.trace, [('gld:g_ctrlSlabAddr', [])]), eq(r, binop('+', last(E), a[0]))), 'base + Int64', 'base - Int64', 'slab base + byte offset'),
 'dynMetadataHeader@994': (lambda E, a, r: AND(tr_eq(E.trace, [('loaderCallHook3', [..., a[0], ..., I(0)]), ('dynResolveMetadataHeaderSymbol', [last(E, 0)])]), bytes_at(E, E.trace[0][1][2], SYM), eq(r, last(E))), '83, 116', '84, 116', 'dlsym hook gets "_CJMetadataStart\\0", result resolved'),
 'dynMetadataHeader@1005': (lambda E, a, r: AND(tr_eq(E.trace, [('loaderCallHook3', [..., a[0], ..., I(0)])]), bytes_at(E, E.trace[0][1][2], SYM), eq(r, last(E))), '116, 0]', '116, 1]', 'dlsym hook gets NUL-terminated "_CJMetadataStart"'),
 'ehFrameAnchor': (lambda E, a, r: AND(tr_eq(E.trace, [('rtStackMapDecodeFrameSize', [a[1]])]), eq(r, binop('+', a[0], conv(last(E), 64)))), 'fp + UInt64', 'fp - UInt64', 'anchor = fp + decoded frame size'),
 'cjImageRecordCount': (lambda E, a, r: AND(tr_eq(E.trace, [('kindTable', [a[1]]), ('cjHeaderTable', [a[0], conv(last(E, 0), 64)]), ('.size', []), ('kindStride', [a[1]])]), eq(r, binop('/', conv(last(E, 2), 64), conv(last(E, 3), 64)))), ' / ', ' % ', 'count = table bytes / stride of the same kind'),
 'netPalWritev': (lambda E, a, r: AND(tr_eq(E.trace, [('sysSyscall3', [..., conv(a[0], 64, True), ..., I(0x4040)])]), OR(*[eq(E.trace[0][1][0], I(n)) for n in (46, 211)]),
        *[eq(E.rd(conv(E.trace[0][1][2], 64).v + 8 * i, 64), I(v)) for i, v in enumerate([0, 0, None, 2, 0, 0, 0]) if v is not None],
        *[eq(E.rd(conv(E.rd(conv(E.trace[0][1][2], 64).v + 16, 64), 64).v + 8 * i, 64), conv(v, 64)) for i, v in enumerate(a[1:5])], eq(r, last(E))), 'iov, 2,', 'iov, 1,', 'msghdr/iovec layout, 2 segments, non-blocking no-signal sendmsg'),
 'rawAddressSlots': (lambda E, a, r: AND(tr_eq(E.trace, [('sysCarrierTid', [])]), binop('<', binop('-', r, I(E.globs['g_rawAddressPool'][0])), I(512)), eq(binop('&', r, I(63)), I(E.globs['g_rawAddressPool'][0] & 63))), '7u64', '15u64', 'slot row stays inside the 512-byte pool, 64-byte stride'),
 'rtObjHasWrappedEnv': (lambda E, a, r: AND(tr_eq(E.trace, [('rtObjGetObjClass', [a[0]]), ('rtObjIsWrapperClassForAutoEnv', [last(E, 0)])]), eq(r, last(E))), 'rtObjGetObjClass(p)', 'p', 'class of obj is what the predicate receives'),
 'pollDecode': (lambda E, a, r: AND(tr_eq(E.trace, [('ld32', [a[0]]), ('epollEventReadData', [a[0]])]), eq(r, (last(E, 0), last(E, 1)))), 'epollEventReadData(addr)', 'epollEventReadData(addr + 4u64)', 'mask at +0 and data from the same record'),
 'schedLiveGetCommandLineArgCount': (lambda E, a, r: AND(tr_eq(E.trace, [('spinLockAddr', [I(E.globs['g_rtCmdLock'][0])]), ('gld:g_rtCmdArgc', []), ('spinUnlockAddr', [I(E.globs['g_rtCmdLock'][0])])]), eq(r, conv(last(E, 1), 32, True))), 'spinLockAddr(lockAddr)', '()', 'argc is read inside the command lock'),
 'schedLiveResetRuntimeStateForTest': (lambda E, a, r: AND(tr_eq(E.trace, [('spinLockAddr', [I(E.globs['g_rtLifecycleLock'][0])]), ('schedLiveFreeCommandLineArgs', [])] + [('gst:g_rt' + n, [I(v)]) for n, v in
        [('MainThreadHandle', 0), ('ConfigEntries', 0), ('ConfigCount', 0), ('CoStackKB', 1024), ('ThStackKB', 1024), ('ProcNum', 1), ('StartExecCount', 0)]] + [('st32', [I(E.globs['g_rtLifecycleState'][0]), I(0, 32)]), ('spinUnlockAddr', [I(E.globs['g_rtLifecycleLock'][0])])]), eq(r, I(0))), 'g_rtProcNum = 1u32', 'g_rtProcNum = 0u32', 'all defaults published under the lifecycle lock'),
 'lockdepEmitWarning': (lambda E, a, r: AND(tr_eq(E.trace, [('sysWrite', [I(2, 32), ..., I(48)])]), bytes_at(E, E.trace[0][1][1], WARN)), '48u64', '49u64', 'fd 2, exactly the 48 message bytes'),
 'CJ_MCC_GetCurrentThreadSnapshot': (lambda E, a, r: AND(tr_eq(E.trace, [('cjw_context', []), ('lockRegistry', []), ('copyThreadRecord', [last(E, 0), ...]), ('unlockRegistry', []), ('cjw_add_root', [...]), ('CJ_MCC_NewArrayGeneric', [a[0], I(0)]),
        ('makeSnapshotFromRecord', [E.trace[2][1][1], last(E, 5), a[1]]), ('cjw_remove_root', [E.trace[4][1][0]])]), eq(r, last(E, 6))), 'cjw_remove_root(slotAddr)', 'cjw_remove_root(recAddr)', 'record copied under the lock; trace rooted across the second allocation; same root removed'),
 'next': (lambda E, a, r: AND(tr_eq(E.trace, [('at', [r[1]])]), eq(r[1], binop('&', off(a[0], 1), binop('-', bv('cap'), I(1)))), binop('<', r[1], bv('cap'))), 'capacity - 1u64', 'capacity', 'wrapping cursor stays below a power-of-two capacity'),
 'winRawReadU32': (lambda E, a, r: AND(tr_eq(E.trace, [('ld32', [a[0]])]), eq(r, last(E))), 'CPointer<UInt32>(', 'CPointer<UInt64>(', '4-byte load at addr'),
 'winRawReadU64': (lambda E, a, r: AND(tr_eq(E.trace, [('ld64', [a[0]])]), eq(r, last(E))), 'CPointer<UInt64>(', 'CPointer<UInt32>(', '8-byte load at addr'),
 'winRawWriteU8': (lambda E, a, r: tr_eq(E.trace, [('st8', [a[0], a[1]])]), 'CPointer<UInt8>() + Int64(addr)', 'CPointer<UInt8>() + Int64(addr + 1u64)', '1-byte store at addr'),
 'winRawWriteU32': (lambda E, a, r: tr_eq(E.trace, [('st32', [a[0], a[1]])]), 'CPointer<UInt32>(', 'CPointer<UInt64>(', '4-byte store at addr'),
 'winRawWriteU64': (lambda E, a, r: tr_eq(E.trace, [('st64', [a[0], a[1]])]), 'CPointer<UInt64>(', 'CPointer<UInt32>(', '8-byte store at addr'),
 'zxLoadU64': (lambda E, a, r: AND(tr_eq(E.trace, [('ld64', [a[0]])]), eq(r, last(E))), '[{ptr}]', '[{ptr}+8]', 'one 8-byte load of *ptr is returned'),
 'zxLoadU32': (lambda E, a, r: AND(tr_eq(E.trace, [('ld32', [a[0]])]), eq(r, last(E))), '{out:e}', '{out}', 'one 4-byte load of *ptr is returned'),
 'zxCasU64': (lambda E, a, r: AND(tr_eq(E.trace, [('casv64', [a[0], a[1], a[2]])]), eq(r, last(E))), 'var old = expected', 'var old = desired', 'cmpxchg(ptr, expected, desired) returns the witness'),
 'zxExchangeU64': (lambda E, a, r: AND(tr_eq(E.trace, [('xchg64', [a[0], a[1]])]), eq(r, last(E))), 'return old', 'return value', 'xchg returns the previous word'),
 'zxStoreU64': (lambda E, a, r: AND(tr_eq(E.trace, [('st64', [a[0], a[1]])]), eq(r, a[1])), 'mov [{ptr}], {value}', 'mov [{ptr}], {ptr}', 'one 8-byte store'),
 'zxAddU64': (lambda E, a, r: AND(tr_eq(E.trace, [('+64', [a[0], a[1]])]), eq(r, a[1])), 'lock add', 'lock sub', 'atomic 8-byte add'),
 'zxAddU32': (lambda E, a, r: AND(tr_eq(E.trace, [('+32', [a[0], a[1]])]), eq(r, a[1])), '{value:e}', '{value}', 'atomic 4-byte add does not touch the neighbour word'),
 'zxPrefetch': (lambda E, a, r: AND(tr_eq(E.trace, [('prefetch', [a[0]])]), eq(r, a[0])), 'return address', 'return address + 8u64', 'prefetch only, address unchanged'),
 'zPrefetchMark@608': (lambda E, a, r: tr_eq(E.trace, [('prefetch', [a[0]]), ('prefetch', [a[1]])]), '[{b}]', '[{a}]', 'prefetches the object and its type info'),
 'zStRel': (lambda E, a, r: tr_eq(E.trace, [('st64', [a[0], a[1]])]), 'mov [{ptr}], {value}', 'mov [{ptr}+8], {value}', 'one 8-byte store at addr'),
 'zSaveRegisters@969': (lambda E, a, r: AND(tr_eq(E.trace, [('st64', [off(a[0], 8 * i), bv('reg_' + n)]) for i, n in enumerate(REGS)]), 8 * len(E.trace) <= 4096 - 3840), '+56]', '+48]', '8 callee-saved/argument registers, disjoint slots, 64 of 256 bytes'),
 'zSaveRegisters@978': (lambda E, a, r: AND(tr_eq(E.trace, [('st64', [off(a[0], 8 * i), bv('reg_' + n)]) for i, n in enumerate(AREG)]), 8 * len(E.trace) <= 4096 - 3840), '#144', '#128', 'x19-x30 and d8-d15, disjoint slots, 160 of 256 bytes')}
L2 = lambda E, a, r: IMP(binop('!=', a[0], I(0)), eq(binop('>>', a[0], r), I(1)))
CT = lambda E, a, r: IMP(binop('!=', a[0], I(0)), AND(eq(binop('&', binop('>>', a[0], r), I(1)), I(1)), eq(binop('&', a[0], binop('-', binop('<<', I(1), r), I(1))), I(0)), binop('<', r, I(64))))
X['zxLog2Floor@85'] = (L2, 'bsr', 'bsf', 'v != 0 -> v >> r == 1'); X['zxLog2Floor@97'] = (L2, '63u64 - out', '64u64 - out', 'v != 0 -> v >> r == 1')
X['zxCtz@130'] = (CT, 'rep bsf', 'bsr', 'v != 0 -> r is the lowest set bit'); X['zxCtz@142'] = (CT, 'rbit {out}, {value}\\nclz {out}, {out}', 'clz {out}, {value}', 'v != 0 -> r is the lowest set bit')
def mkargs(f):
    out = []
    for i, (n, t) in enumerate(f.params):
        if t in IT and t != 'Bool': out.append(bv('arg%d' % i, *IT[t]))
        elif t == 'Bool': out.append(z3.Bool('arg%d' % i))
        elif t.startswith('CPointer'): out.append(P(bv('arg%d' % i), t[9:-1]))
        else: out.append(O('Opaque', {}, ''))
    return out
def model(t):
    """-> (harness, fn key, old, new, vc summary, mutant summary)"""
    rel = t['file'].replace('packages/', '', 1); f = src().at(rel, t['line']); n = t['name']; k = '%s@%d' % (n, t['line']); body = f.text()
    this = {'raw': bv('raw'), 'capacity': bv('cap'), 'map': O('Opaque', {}, '')} if f.cls and 'static' not in f.f.src[f.f.src.rfind('\n', 0, f.ps[0]):f.ps[0]] else None
    if n in X or k in X: prop, old, new, txt = X.get(k) or X[n]
    elif n in CAST:
        m = re.search(r'Int64\(([^()]*)\)', body); old = m.group(0); new = 'Int64(UInt32(%s))' % m.group(1); o = CAST[n]; txt = 'for all 2^64 addr: result = addr + %d' % o
        prop = lambda E, a, r: AND(E.trace == [], eq(r.f['ptr'] if isinstance(r, O) else r, off(a[0] if a else bv('raw'), o)))
    elif n in EMPTY or k in EMPTY:
        prop = lambda E, a, r: AND(tr_eq(E.trace, []), r is None); txt = 'no observable effect'
        old, new = ('let _ = ti', 'let _ = rawReadU64(0u64)') if 'let _ = ti' in body else (body, '{ injectedEffect() }')
    elif n in D or k in D:
        cal, ar, sib = D.get(k) or D[n]; c = cal.lstrip('.')
        old = re.search((r'map\.' if cal[0] == '.' else r'\b') + re.escape(c) + r'\(', body).group(0)
        if sib: new = sib + '('
        else: i = body.index(old); j = i + len(old) + body[i + len(old):].index(')') + 1; old = body[i:j]; new = '0u64'
        prop = lambda E, a, r: AND(tr_eq(E.trace, [(cal, [... if x is ... else a[x] for x in ar])]), eq(r, last(E)) if f.ret in IT and E.trace else True); txt = 'exactly one call, %s, arguments forwarded' % c
    elif n == 'cjTrap':
        op = 'ud2' if t['line'] == 370 else 'brk'
        def h(E):
            E.unwind = 3
            try: E.call(f)
            except Unwound: E.check(tr_eq(E.trace, [(op, [])] * 3)); return
            E.check(False)
        return h, f.key(), 'while (true)', 'while (false)', 'never returns; every iteration traps'
    else: return None
    def h(E):
        a = mkargs(f)
        if n == 'next': E.assume(AND(binop('!=', bv('cap'), I(0)), eq(binop('&', bv('cap'), binop('-', bv('cap'), I(1))), I(0))))
        r = E.call(f, *a, this=O(f.cls, dict(this), rel) if this else None); E.check(prop(E, a, r))
    return h, f.key(), old, new, txt
