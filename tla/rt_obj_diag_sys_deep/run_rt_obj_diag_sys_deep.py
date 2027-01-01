#!/usr/bin/env python3
"""Run the finite models, source-linked boundary witnesses, TLC and Z3.

The checkout is data only. Safety proofs assume live, correctly sized buffers,
well-formed metadata with representable decoded lengths, a single TypeInfo
constructor, SC abstraction of published fields, and no profiler ticket wrap.
The mapping model assumes exact placement for successful fixed calls,
aligned hints and successful cleanup. The checks do not require fairness.
String denotes the byte RawArray consumed by zMccStringDedupCanonical.
[FIND] lines are model witnesses at the stated inputs, including conditional
and theoretical API boundaries. They do not establish production reachability.
"""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from check_rt_obj_diag_sys_smt import TI, D, I, U, LIMIT, NS

HERE = Path(__file__).resolve().parent
MODEL = "RtObjDiagSys"
DEFAULT = "repos/cjcj-runtime"
SLOTS, FRAMES, STEPS = 3, 2, 4


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


# BFS uses bit masks instead of TLA+ sets. Each generator yields every
# non-stuttering successor, including both successful and failed I/O.
def objects(state, fault):
    n, w, parent, ready, size, length, word = state
    if not ready:
        for p in (8, 16):
            yield n, w, p, 0, 0, -1, 0
        if parent or fault == "early UUID":
            yield n, w, parent, 1, 0, -1, 0
    elif not size:
        if n >= 0 and (w == 0 or n < 32 // w):
            yield n, w, parent, ready, (16+n*w+7) & ~7, -1, 0
    elif length < 0:
        yield n, w, parent, ready, size, n, 0
        if fault == "early header":
            yield n, w, parent, ready, size, -1, 24
    elif not word:
        yield n, w, parent, ready, size, length, 24
    else:
        yield n, w, parent, ready, size, length, word ^ (16 if fault == "overlap" else 128)


def object_safe(state):
    n, w, parent, ready, size, length, word = state
    return ((not ready or parent in (8, 16))
            and (not size or (ready and n >= 0 and size % 8 == 0
                              and 16+n*w <= size <= min(48, 23+n*w)))
            and (not word or (size >= 16 and length == n and word in (24, 152))))


def profiler(state, fault):
    phase, gen, raw, pending, tags, scan, mask, sent = state
    if phase == 'off' and gen < 2:
        yield 'on', gen+1, 0, 0, tags, 0, 0, 0
    if phase == 'on':
        if raw < SLOTS:
            cleared = tags[:raw] + (0,) + tags[raw+1:]
            yield phase, gen, raw+1, pending | (1 << raw), cleared, scan, mask, sent
        elif raw == SLOTS:
            yield phase, gen, raw+1, pending, tags, scan, mask, sent
        yield ('drain',) + state[1:]
    for i in range(SLOTS):
        if pending & (1 << i):
            stored = tags[:i] + (gen,) + tags[i+1:]
            yield phase, gen, raw, pending ^ (1 << i), stored, scan, mask, sent
    if phase == 'drain' and (not pending or fault == 'skip drain'):
        yield ('scan',) + state[1:]
    if phase == 'scan':
        if scan < min(SLOTS, raw):
            if tags[scan] == gen and fault != 'lose tag':
                mask |= 1 << scan
            yield phase, gen, raw, pending, tags, scan+1, mask, sent
        else:
            yield ('write',) + state[1:]
    if phase == 'write':
        total = 4 + 2 * mask.bit_count()
        for end in range(sent+1, total+1+(fault == 'over-report')):
            yield state[:-1] + (end,)
        yield ('off',) + state[1:]


def profile_safe(state):
    phase, gen, raw, pending, tags, scan, mask, sent = state
    count = min(raw, SLOTS)
    valid = (1 << count)-1
    current = sum(1 << i for i in range(count) if tags[i] == gen)
    return (0 <= raw <= SLOTS+1 and 0 <= pending <= valid
            and 0 <= scan <= count and 0 <= mask < (1 << scan)
            and current == valid ^ pending
            and (phase in ('on', 'drain') or pending == 0)
            and (phase != 'write' or mask == valid)
            and 0 <= sent <= 4+2*mask.bit_count() <= 4+2*SLOTS)


def traces(state, fault):
    phase, cap, steps, kept, pos, copied, term = state
    if phase == 'walk':
        if steps < STEPS+(fault == 'extra step') and kept < FRAMES:
            for keep in (0, 1):
                yield phase, cap, steps+1, kept+keep, pos, copied, term
        if kept:
            yield ('decode',) + state[1:]
    elif phase == 'decode':
        if pos < 4:
            take = pos < cap - (fault != 'no NUL')
            yield phase, cap, steps, kept, pos+1, copied+take, term
        yield 'done', cap, steps, kept, pos, copied, min(pos, cap-1)


def trace_safe(state):
    phase, cap, steps, kept, pos, copied, term = state
    return (0 <= kept <= min(steps, FRAMES) and steps <= STEPS
            and copied == min(pos, max(cap-1, 0))
            and (phase != 'done' or term == (copied if cap else -1)))


def mappings(state, fault):
    platform, phase, base, live = state
    if phase == 'request' and platform in ('OHOS', 'Darwin'):
        yield platform, 'hint', 0, 0
    if phase in ('request', 'hint'):
        yield platform, 'failed', 0, 0
        if phase == 'hint' or platform != 'Darwin':
            yield platform, 'reserved', 4, 4
    if phase == 'hint':
        yield platform, 'cleanup', 0, 8
        if fault == 'wrong hint':
            yield platform, 'reserved', 8, 8
    if phase == 'cleanup':
        yield platform, 'failed', 0, live if fault == 'leak' else 0
    if phase in ('reserved', 'rw', 'guard'):
        yield platform, 'guard' if phase == 'rw' else 'rw', base, live
        yield platform, 'released', 0, 0


def map_safe(state):
    _, phase, base, live = state
    if phase in ('reserved', 'rw', 'guard'):
        return base == live == 4
    return base == 0 and live == (8 if phase == 'cleanup' else 0)


def timers(state, fault):
    os_name, budget, left, spent, chunk, phase = state
    if phase == 'done':
        return
    if os_name in ('Linux', 'OHOS'):
        for elapsed in range(left+1):
            rem = budget if fault == 'EINTR restart' else left-elapsed
            yield os_name, budget, rem, spent+elapsed, chunk, phase
    if os_name == 'Windows' and left:
        k = min(left, 4 if fault == 'infinite chunk' else 3)
        yield os_name, budget, left-k, spent+k, k, phase
    else:
        yield os_name, budget, 0, spent+left, chunk, 'done'


def timer_safe(state):
    os_name, budget, left, spent, chunk, phase = state
    return (0 <= left <= budget and spent+left == budget
            and (phase != 'done' or left == 0)
            and (os_name != 'Windows' or 0 <= chunk < 4))


def explore(initial, successors, safe, fault=None):
    seen = set(initial)
    queue = deque((s, 0) for s in initial)
    while queue:
        state, depth = queue.popleft()
        if not safe(state):
            require(fault, f"{successors.__name__} invariant violated at {state}")
            print(f"[NEG] BFS {fault} detected at depth {depth}")
            return
        for nxt in successors(state, fault):
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, depth+1))
    require(not fault, f"undetected mutation: {fault}")
    print(f"[BFS] {successors.__name__} {len(seen)} states")
    return len(seen)


def bfs():
    cases = [
        ([(platform, t, t, 0, 0, 'wait') for t in range(9)
          for platform in ('Linux', 'OHOS', 'Windows', 'Darwin')],
         timers, timer_safe, ('EINTR restart', 'infinite chunk')),
        ([(n, w, 0, 0, 0, -1, 0) for n in range(-1, 7) for w in (0, 1, 3, 8)],
         objects, object_safe, ('early UUID', 'early header', 'overlap')),
        ([('off', 0, 0, 0, (0,)*SLOTS, 0, 0, 0)], profiler, profile_safe,
         ('skip drain', 'lose tag', 'over-report')),
        ([('walk', cap, 0, 0, 0, 0, -1) for cap in range(4)],
         traces, trace_safe, ('extra step', 'no NUL')),
        ([(os_name, 'request', 0, 0) for os_name in ('Linux', 'Darwin', 'OHOS', 'Windows')],
         mappings, map_safe, ('wrong hint', 'leak'))]
    total = 0
    for initial, steps, invariant, faults in cases:
        total += explore(initial, steps, invariant)
        for fault in faults:
            explore(initial, steps, invariant, fault)
    return total


def sources(root):
    manifest = json.loads((HERE / 'anchors.json').read_text())
    files = {}
    declarations = 0
    for item in manifest["anchors"]:
        path = item['file']
        require(item['repo'] == 'cjcj-runtime' and item['model'] == MODEL, path)
        # Remove line comments without disturbing offsets of subsequent lines.
        src = re.sub(r'//[^\n]*', '', (root / path).read_text())
        files[Path(path).stem] = path, src
        for name in item['symbols']:
            require(re.search(r'\b(?:func|struct|const|var|let)\s+' + re.escape(name) + r'\b', src),
                    f"{path}: missing declaration {name}")
            declarations += 1
        for pattern in item.get('patterns', []):
            require(re.search(pattern, src), f"{path}: algorithm drift at {pattern}")

    def constants(file, **values):
        src = files[file][1]
        for name, expected in values.items():
            match = re.search(r'\bconst\s+' + name + r'\s*:\s*\w+\s*=\s*(0x[\da-fA-F_]+|[\d_]+)(?:[ui]\d+)?\s*$', src, re.M)
            require(match and int(match[1].replace('_', ''), 0) == expected,
                    f"{file}: expected {name}={expected}")

    constants("object_header", OBJECT_STATE_WORD_OFFSET=0, OBJECT_HEADER_SIZE=8,
              ARRAY_LENGTH_OFFSET=8, ARRAY_HEADER_SIZE=16, MAX_MANAGED_ARRAY_BYTES=LIMIT,
              OBJECT_STATE_INVISIBLE_BIT=4, STATE_WORD_ADDRESS_ALIGN_MASK=7,
              STATE_WORD_LOW32_MASK=D, STATE_WORD_HIGH16_MASK=65535,
              STATE_WORD_ADDR48_MASK=2**48-1, STATE_WORD_STATE_MASK=65535,
              STATE_WORD_STATE_SHIFT=48, STATE_WORD_OBJECT_STATE_BYTE_OFFSET=6,
              TI64_REQUIRED_ALIGN=8)
    fields = ("NAME TYPE FLAG FIELD_NUM INSTANCE_SIZE GCTIB UUID ALIGN TYPE_ARGS_NUM "
              "VALID_INHERIT_NUM FIELD_OFFSETS SOURCE_GENERIC TYPE_ARGS FIELDS SUPER "
              "VEXTENSION_START MTABLE_DESC REFLECT_INFO").split()
    for bits, offsets in TI.items():
        values = {f"TI{bits}_{field}_OFFSET": off for field, off in zip(fields, offsets)}
        values[f"TI{bits}_TOTAL_SIZE"] = offsets[-1]
        constants("object_header", **values)
    constants("diag", DIAG_BUFFER_BYTES=4096, DIAG_MAX_CPU_SAMPLES=1024, DIAG_SAMPLE_ENTRY_BYTES=16)
    constants("exception_state", EH_MAX_TRACE_FRAMES=64, EH_SLOT_OFF_TRACE_PCS=128,
              EH_SAVED_CONTEXT=640, EH_SLOT_BYTES=896)
    constants("stack_unwind", UNWIND_MAX_RAW_STEPS=256, UNWIND_MAX_FRAME_STRIDE=16777216)
    constants("stackmap", STACKMAP_PC_OFF_BITS=32, STACKMAP_MAX_ROW_BITS=1024)
    constants("z_mcc_runtime", ZRT_DEDUP_CAP=4096, ZRT_DEDUP_ENTRY_BYTES=16)
    constants("vmem", SYS_DEFAULT_PAGE_SIZE=4096, VMEM_MAP_FIXED_NOREPLACE=0x100000)
    constants("platform_darwin", DARWIN_SIGUSR2=31, DARWIN_EAGAIN=35, DARWIN_ENOSYS=78,
              DARWIN_ETIMEDOUT=60)
    constants("platform_windows", WIN_INFINITE=D, WIN_EPOCH_DELTA_100NS=116444736000000000,
              WIN_EXCREC_OFF_INFO0=32, WIN_EXCREC_OFF_INFO1=40, WIN_EXCREC_OFF_ADDR=16)
    constants("syscall_linux", SYS_EINTR=4, SYS_EIO=5, SYS_EAGAIN=11, SYS_ETIMEDOUT=110,
              SYS_ENOSYS=38)
    syscalls = files["syscall_linux"][1]
    for arch, numbers in [('x86_64', (1, 9, 13, 14, 62, 228, 234)),
                          ('aarch64', (64, 222, 134, 135, 129, 113, 131))]:
        pairs = re.findall(r'@When\[arch == "' + arch + r'"\]\s+public const SYS_NR_(\w+): Int64 = (\d+)', syscalls)
        table = dict(pairs)
        names = 'WRITE MMAP RT_SIGACTION RT_SIGPROCMASK KILL CLOCK_GETTIME TGKILL'.split()
        require(tuple(int(table[k]) for k in names) == numbers, f"{arch} syscall table drift")
    print(f"[ANCHOR] {root} — {len(files)} files, {declarations} declarations")
    return files


def findings(files):
    """Concrete boundary executions. Match the relevant expression inside
    its function so a second occurrence elsewhere cannot supply a line."""
    count = 0
    print("[SCOPE] Boundary witnesses include hypothetical OS results and "
          "representation limits. Production reachability is not established.")

    def report(file, func, needle, observed, message, *, fragment=None):
        nonlocal count
        path, src = files[file]
        body = re.search(r'\bfunc\s+' + func + r'\(.*?^\}', src, re.M | re.S)
        require(body, f"{path}: cannot locate {func}")
        code = body[0]
        if needle not in code or (fragment and fragment not in code):
            return  # Do not attribute the old expression to a changed implementation.
        require(observed, f"witness no longer reproduces: {func} {needle}")
        line = 1 + src.count('\n', 0, body.start()+code.index(needle))
        print(f"[FIND] {path}:{line} {func} — {message}")
        count += 1

    def array(n, w, cap):
        if n < 0:
            return cap
        if not w:
            return 16
        return cap if n >= ((cap-16) & U)//w else (16+n*w) & U

    report('object_header', 'calculateArrayByteSize', 'maxArrayBytes - headerBytes',
           array(1, 8, 8) == 24, 'cap 8 underflows the header subtraction and returns 24 for one 8-byte element. The managed caller uses a larger cap.')
    n = (LIMIT-16)//5
    report('object_header', 'calculateArrayByteSize', 'count >= maxLength',
           array(n, 5, LIMIT) == LIMIT and 16+n*5 < LIMIT,
           f'conservative rejection at n={n}, width=5. Unrounded size {16+n*5} is below sentinel {LIMIT}.')
    report('diag', 'diagRecordCpuSample', 'let idx = atomicFetchAddU64',
           min((U+1) & U, 1024) == 0,
           'theoretical rollover after 2^64 reservations in one session resets the visible count to zero despite committed slots.')

    # strPoolDecode reads NUL before checking an outstanding continuation.
    def decode(stream):
        value = shift = 0
        indices = []
        for byte in stream:
            if not byte:
                break
            if shift > 63:
                return "malformed", indices
            value |= ((byte & 127) << shift) & U
            if byte & 128:
                shift += 7
            else:
                if value != 1:  # one-entry dictionary
                    return "invalid", indices
                indices.append(value)
                value = shift = 0
        return "ok", indices

    report('func_desc', 'strPoolDecode', 'if (b == 0u8)', decode([0x81, 0]) == ('ok', []),
           '81 00 ends with an unfinished ULEB but returns OK.', fragment='if (shift > 63u32)')
    report('func_desc', 'strPoolDecode', 'value = value |',
           decode([0x81]+[0x80]*8+[2, 0]) == ('ok', [1]),
           'tenth group 02 at shift 63 loses bit 64, so 2^64+1 aliases dictionary index 1.')
    report('func_desc', 'appendDictSegment', 'if (w < cap - 1)', 0 < ((-I-2) & U),
           'cap=Int64.MinValue wraps cap-1 to Int64.MaxValue, enabling writes for a nonpositive capacity.')

    darwin, win = 'platform_darwin', 'platform_windows'
    report(darwin, 'vmemCommitAnon', 'let alignedSize =',
           all(((U+p-1) & U & -p) == 0 for p in (4096, 16384)),
           'UInt64.MaxValue rounds to zero and reaches sysMmap with zero length.',
           fragment='let r = sysMmap(0u64, alignedSize')
    # Environment branch documented in platform_android_ohos.cj. No
    # kernel call is performed. An ignored flag can still yield success.
    hint, returned = 4096, 8192
    for file, func, expr in [('platform_android_ohos', 'vmemReserveMobileSafe', 'return fixedRes.valU64()'),
                             ('vmem', 'vmemReserve', 'return res.valU64()')]:
        report(file, func, expr, returned != hint and returned > 0,
               'if the kernel ignores FIXED_NOREPLACE, success at 8192 is returned for hint 4096 without an exact-placement check.',
               fragment='VMEM_MAP_FIXED_NOREPLACE')

    for file in ('clock_tls', darwin, win):
        sec, nsec = divmod(U+1, NS)
        report(file, 'sysClockMonotonicNanos', 'return UInt64(ts.tvSec)',
               (sec*NS+nsec) & U == 0,
               f'representation limit at ({sec}s,{nsec}ns) wraps to zero, the error sentinel.')
    report(darwin, 'sysMachAbsoluteNanos', 'return q * UInt64(info.numer)',
           (2*(1 << 63)) & U == 0,
           'representation limit with ticks=2^63 and ratio 2/1 wraps the final product to zero.')
    remainder = I//NS+1
    report(win, 'sysClockGettime', 'ts.tvNsec = ((counter % frequency)',
           I < remainder*NS <= U,
           f'counter={remainder}, frequency={remainder+1} overflows the signed fractional product before division. Conditional on a frequency above 9.22 GHz.')
    for op in ('read', 'write'):
        report(win, 'sys'+op.title(), '_'+op+'(fd, buf, UInt32(count))',
               ((D+1) & D) == 0, 'count=2^32 narrows to zero for the CRT call.')
    report(win, 'sysWinEnumModules', 'maxHandles * 8u32', ((2**29*8) & D) == 0,
           'maxHandles=2^29 yields a zero byte capacity, yet cbNeeded=8 can report one handle written.')
    report(win, 'winProtect', 'return WIN_PAGE_EXECUTE_READWRITE',
           2 not in {0, 1, 3, 5}, 'a write-only request (2) falls through to execute/read/write.')

    def windows_map_args(hint, length, prot, flags, fd, offset):
        # Parameters consumed by VirtualAlloc. A file-backed request
        # should either be distinguished or return an unsupported error.
        reserve_only = prot == 0 and flags & 0x4000
        return hint, length, 0x2000 if reserve_only else 0x3000, prot

    report(win, 'sysMmap', 'let _ = fd',
           windows_map_args(0, 4096, 3, 1, 5, 0) == windows_map_args(0, 4096, 3, 1, 6, 65536),
           'file-backed requests with different descriptors and offsets issue identical VirtualAlloc calls.',
           fragment='let _ = offset')

    def wake_mode(max_wake):
        return 'one' if max_wake <= 1 else 'all'

    for file in (darwin, win):
        report(file, 'sysSyscall6', 'if (Int32(a2) <= 1i32)',
               wake_mode(2) == 'all' and wake_mode(0) == 'one',
               'FUTEX_WAKE with a limit of 2 requests wake-all, while a limit of 0 requests one wake.',
               fragment='osAddrWakeAll32(uaddr)')

    def windows_kill(pid_exists, sig):
        if sig == 0:
            return "success"
        if sig in (9, 15):
            return "terminate" if pid_exists else "error"
        return "unsupported"

    def darwin_tgkill(caller, target):
        return caller if target[1] == caller[1] else (target[0], None)

    report(win, 'sysSyscall6', 'if (sig == 0i32)', windows_kill(False, 0) == "success",
           'the signal-zero probe returns success even for an absent PID.',
           fragment='if (sig == 0i32) {\n            return SysResult.make(0i64)')
    report(darwin, 'sysSyscall6', 'if (Int32(a1) == sysGetTid())',
           darwin_tgkill((1, 7), (2, 7)) == (1, 7),
           'tgkill(2,7,sig) selects the calling thread (pid=1,tid=7) solely by TID.',
           fragment='return sysPthreadKill(sysThreadSelf(), Int32(a2))')
    return count


def tlc(tmp, expected_states, timeout):
    # Always run TLC in a private directory, including Java's preference
    # store, extracted standard modules and any counterexample dumps.
    tools = Path(os.getenv("TLC_HOME", ".tools/tla"))
    jar = os.getenv("TLA2TOOLS_JAR") or os.getenv("TLA_JAR") or os.getenv("TLC_JAR")
    if not jar:
        jar = next((str(p) for p in (HERE/'tla2tools.jar', tools/'tla2tools.jar',
                    Path('/opt/tla2tools.jar'), Path('/usr/share/java/tla2tools.jar'))
                    if p.is_file()), None)
    java = os.getenv("JAVA") or shutil.which("java")
    if not java:
        jdk = Path(os.getenv('JAVA_HOME', tools/'jre'))
        if (jdk/'bin/java').is_file():
            java = str(jdk/'bin/java')
    launcher = shutil.which('tlc')
    options = ['-XX:-UsePerfData', '-XX:+UseParallelGC', '-Xmx256m',
               f'-Duser.home={tmp}', f'-Djava.io.tmpdir={tmp}']
    env = dict(os.environ, HOME=str(tmp), TMPDIR=str(tmp), XDG_CACHE_HOME=str(tmp))
    if jar and java:
        cmd = [java, *options, '-cp', str(Path(jar).resolve()), 'tlc2.TLC']
    elif launcher:
        cmd = [launcher]
        env['JAVA_TOOL_OPTIONS'] = ' '.join(options)
    else:
        print("[SKIP] TLC unavailable. Supply Java and TLA2TOOLS_JAR to enable it.")
        return
    for suffix in ('.tla', '.cfg'):
        shutil.copyfile(HERE/(MODEL+suffix), tmp/(MODEL+suffix))
    result = subprocess.run(cmd+['-workers', '1', '-config', MODEL+'.cfg', MODEL],
                            cwd=tmp, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=timeout)
    log = result.stdout
    require(result.returncode == 0 and "No error has been found" in log, log[-3000:])
    match = re.search(r'([\d,]+) distinct states found, 0 states left', log)
    require(match and int(match[1].replace(',', '')) == expected_states,
            f"TLC and BFS disagree ({expected_states} BFS states)\n{log[-600:]}")
    print(f"[TLC] {expected_states} distinct states, matching Python BFS")

    # Check the invariant itself with TLC as well. Use only a private copy.
    model_path = tmp / (MODEL+'.tla')
    original = model_path.read_text()
    drain = r's.phase = "drain" /\ s.pending = {}'
    require(original.count(drain) == 1, "cannot identify TLC mutation site")
    model_path.write_text(original.replace(drain, 's.phase = "drain"'))
    bad = subprocess.run(cmd+['-workers', '1', '-config', MODEL+'.cfg', MODEL],
                         cwd=tmp, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, timeout=min(timeout, 6))
    require(bad.returncode != 0 and "Invariant Safe is violated" in bad.stdout,
            "TLC failed to reject premature scan: " + bad.stdout[-1000:])
    print("[NEG] TLC rejected scan with pending samplers")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=os.getenv("RUNTIME_ROOT") or DEFAULT,
                        help=f"runtime checkout (default RUNTIME_ROOT or {DEFAULT})")
    args = parser.parse_args()
    files = sources(args.runtime.resolve())
    nfind = findings(files)
    total = bfs()
    with tempfile.TemporaryDirectory(prefix='.verification-', dir=HERE) as work:
        tmp = Path(work)
        sys.stdout.flush()
        result = subprocess.run([sys.executable, '-B', str(HERE/'check_rt_obj_diag_sys_smt.py')],
                                cwd=tmp, env=dict(os.environ, TMPDIR=work),
                                stdout=subprocess.PIPE, text=True, timeout=120)
        print(result.stdout, end='')
        proofs = result.stdout.count('[SMT] UNSAT')
        require(result.returncode == 0 and proofs > 0, 'Z3 proof suite failed')
        tlc(tmp, total, max(1, 28-(time.monotonic()-start)))
    elapsed = time.monotonic()-start
    print(f"[PASS] {total} BFS states, {proofs} proofs, {nfind} non-blocking findings, {elapsed:.2f}s")


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"[FAIL] {error}")
