#!/usr/bin/env python3
"""Runner: anchors, TLC (safety + liveness + negative controls), Python BFS, Z3, source findings.
Exit 0 iff every proof, count cross-check and negative control behaves as expected.
[FIND-*] lines are non-blocking. Source tree: --rt or RT_ROOT."""
import argparse, json, os, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); SCR = os.path.join(HERE, '.scratch'); MOD = 'SpecRtSchmonIoUring'
ap = argparse.ArgumentParser(); ap.add_argument('--rt', default=os.environ.get('RT_ROOT', 'repos/cjcj-runtime'))
ap.add_argument('--tlc-dir', default=os.environ.get('TLC_DIR', os.getenv("TLC_HOME", ".tools/tla"))); args = ap.parse_args()
T0 = time.time(); fails = []; src = {}

def check(ok, msg):
    print('[%s] %s' % ('PASS' if ok else 'FAIL', msg), flush=True)
    if not ok: fails.append(msg)
def text(rel):
    if rel not in src:
        try: src[rel] = open(os.path.join(args.rt, rel), encoding='utf-8', errors='replace').read()
        except OSError: src[rel] = ''
    return src[rel]

# (name, base cfg, constant overrides, invariants/properties to keep or None, expected violation or None)
JOBS = [('safety_all', '', {}, None, None), ('safety_schmon', '_schmon', {}, None, None),
        ('safety_width', '_width', {}, None, None), ('safety_uring', '_uring', {}, None, None),
        ('live_schmon', '_live_schmon', {}, None, None), ('live_uring', '_live_uring', {}, None, None)]
for bug, comp, keep in (('late_arm', 'schmon', 'NoLostWakeup'), ('late_sample', 'schmon', 'NoLostWakeup'),
                        ('no_disarm', 'schmon', 'QuiescentBound'), ('no_cooldown', 'width', 'NoThrash'),
                        ('no_clamp', 'width', 'WidthBounds'), ('no_gate', 'uring', 'DrainGate'),
                        ('cancel_is_drain', 'uring', 'DrainGate'), ('cancel_is_drain', 'uring', 'FdHeld'),
                        ('infl_leak', 'uring', 'InflightExact')):
    JOBS.append(('neg_%s_%s' % (bug, keep), '_' + comp, {'Bug': '"%s"' % bug}, [keep], keep))
JOBS += [('neg_no_gate_no_gen_NoAba', '_uring', {'Bug': '"no_gate"', 'GenMod': '1'}, ['NoAba'], 'NoAba'),
         ('layer_gen_alone_blocks_aba', '_uring', {'Bug': '"no_gate"', 'MaxUid': '6'}, ['NoAba'], None),
         ('neg_live_no_disarm', '_live_schmon', {'Bug': '"no_disarm"'}, ['EventuallyQuiescent'], 'TEMPORAL'),
         ('neg_live_late_sample', '_live_schmon', {'Bug': '"late_sample"'}, ['TimerServed'], 'TEMPORAL'),
         ('neg_live_no_cancel', '_live_uring', {'Bug': '"no_cancel"'}, ['CloseDrains'], 'TEMPORAL'),
         ('neg_live_no_cancel_exit', '_live_uring', {'Bug': '"no_cancel"'}, ['ShutdownDrains'], 'TEMPORAL')]

def find_tlc(tlc_dir):
    java = os.environ.get('JAVA') or (os.path.join(tlc_dir, 'jre/bin/java') if os.path.isfile(os.path.join(tlc_dir, 'jre/bin/java')) else shutil.which('java'))
    jar = next((p for p in (os.environ.get('TLA2TOOLS_JAR'), os.path.join(tlc_dir, 'tla2tools.jar'), '/usr/local/lib/tla2tools.jar', '/usr/share/java/tla2tools.jar') if p and os.path.isfile(p)), None)
    return java, jar

JAVA_BIN, TLA_JAR = find_tlc(args.tlc_dir)

def tlc(job):
    name, base, over, keep, want = job
    c = open(os.path.join(HERE, MOD + base + '.cfg')).read()
    for k, v in over.items(): c = re.sub(r'(?m)^  %s = .*$' % k, '  %s = %s' % (k, v), c)
    if keep: c = re.sub(r'(INVARIANTS|PROPERTIES)\n(  \w+\n)+', lambda m: m.group(1) + '\n' + ''.join('  %s\n' % k for k in keep), c)
    cfg = os.path.join(SCR, name + '.cfg'); open(cfg, 'w').write(c); t = time.time()
    cmd = [JAVA_BIN or 'java', '-Djava.io.tmpdir=' + SCR, '-XX:+UseParallelGC', '-XX:ParallelGCThreads=2',
           '-XX:-UsePerfData', '-Xmx512m', '-cp', TLA_JAR or os.path.join(args.tlc_dir, 'tla2tools.jar'), 'tlc2.TLC', '-noGenerateSpecTE', '-lncheck', 'final',
           '-workers', '4' if name == 'safety_all' else '2', '-metadir', os.path.join(SCR, name), '-config', cfg, os.path.join(HERE, MOD + '.tla')]
    try: out = subprocess.run(cmd, cwd=SCR, capture_output=True, text=True, timeout=180).stdout
    except (subprocess.TimeoutExpired, OSError) as e: out = 'RUNNER ' + type(e).__name__
    m = re.findall(r'(\d+) states generated, (\d+) distinct states found, 0 states left', out)
    if 'No error has been found' in out: got = None
    elif re.search(r'Temporal propert(y|ies)\b.*violated', out): got = 'TEMPORAL'
    else:
        v = re.search(r'Invariant (\w+) is violated', out); got = v.group(1) if v else 'ERROR ' + ' | '.join([l for l in out.splitlines() if 'Error' in l or 'RUNNER' in l][:3])[:300]
    return name, want, got, (int(m[-1][1]), int(m[-1][0])) if m else None, time.time() - t
def script(*a):
    try: p = subprocess.run([sys.executable, *a], cwd=HERE, capture_output=True, text=True, timeout=180, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    except subprocess.TimeoutExpired: return 1, 'timeout'
    return p.returncode, p.stdout + p.stderr

shutil.rmtree(SCR, ignore_errors=True); os.makedirs(SCR)
try:
    with ThreadPoolExecutor(4) as ex:
        ft = [ex.submit(tlc, j) for j in JOBS]
        fb = {c: ex.submit(script, 'bfs_spec_rt_schmon_iouring.py', c) for c in ('schmon', 'width', 'uring')}
        fz = ex.submit(script, 'check_spec_rt_schmon_iouring_smt.py')
        anchors = json.load(open(os.path.join(HERE, 'anchors.json')))['anchors']; miss = []; n = 0
        for a in anchors:
            for s in a['symbols']:
                n += 1
                if not re.search(r'\b%s\b' % re.escape(s), text(a['file'])): miss.append(a['file'] + ':' + s)
        check(not miss, 'anchors: %d symbols in %d entries under %s%s' % (n, len(anchors), args.rt, ' missing ' + ', '.join(miss) if miss else ''))
        ring = text('packages/rt_net/src/iouring_ring.cj')
        check(all(re.search(p, ring) for p in (r'= 58\b|= 58u', r'(?i)0x0*3FF_?FFFFu?', r'= 32\b|= 32u')), 'source packing constants still match the model (58/32/26-bit gen)')
        cnt = {}; neg = 0
        for f in ft:
            name, want, got, c, secs = f.result(); cnt[name] = c; neg += want is not None and got == want
            check(got == want and (want is not None or c is not None), 'TLC %-34s %s%s %.1fs' % (name, 'holds' if got is None else 'violates ' + got, ' distinct=%d generated=%d' % c if c and got is None else '', secs))
        for c, f in fb.items():
            rc, out = f.result(); d = json.loads(out.splitlines()[-1]) if rc == 0 else {}
            check(rc == 0 and cnt['safety_' + c] == (d['distinct'], d['generated']), 'BFS %s == TLC: %s' % (c, json.dumps(d) if d else out[-300:]))
            if c == 'width': below = d.get('below_half_entitlement', 0)
        rc, out = fz.result(); check(rc == 0, out.strip().splitlines()[-1]); [print('  ' + l) for l in out.splitlines() if l.startswith('[FAIL]')]
finally:
    shutil.rmtree(SCR, ignore_errors=True)

def body(rel, fn):
    m = re.search(r'(?ms)^(?:public )?func %s\(.*?^}' % fn, text(rel)); return m.group(0) if m else ''
def find(kind, rel, pat, msg, cond=True):
    m = re.search(pat, text(rel))
    if m and cond: print('[%s] %s:%d %s' % (kind, rel, text(rel)[:m.start()].count('\n') + 1, msg)); return 1
    print('[FIND-GONE] %s /%s/ no longer applies' % (rel, pat)); return 0
SL, WC = 'packages/rt_sched/sched_live.cj', 'packages/rt_sched/width_ctl.cj'
k = find('FIND-FP', WC, r'never below half the effective entitlement', 'the half-entitlement floor limits sheds only (proved); after quota growth a held-back target can sit below half the new entitlement (%d reachable model states) until +1 probes or an idle restore: slow recovery, not a shed bug' % below, below > 0)
k += find('FIND-FP', SL, r'func elect\(', 'elect/popLocked/procAlloc do not themselves consult effectiveWidth; only startBurst and searchCapacity do, so SCH_WIDTH_LIMIT looks advisory for single wakes (source reading, not modelled; startLocked/acceptSearchLocked not checked)', bool(body(SL, 'elect')) and not any('effectiveWidth' in body(SL, f) for f in ('elect', 'popLocked', 'procAlloc')))
k += find('FIND-FP', 'packages/rt_sched/netpoll_live.cj', r'timeout > 100i32', 'pollIdle caps each block at 100 ms and its return re-arms schmon: 0% CPU holds only with no netpoll waiter and no timer (commented as deliberate)')
k += find('FIND-FP', 'packages/rt_net/src/iouring_worker.cj', r'remain < 1_000_000u64', 'a worker with pending ring IO wakes at least every 1 ms while idle, so it is not 0% CPU')
k += find('FIND-FP', SL, r'nextCtlNs == 0u64 \|\| now >= nextCtlNs', 'width epochs run only while schmon is awake: a shed width persists through a disarmed idle period, the idle warm restore cannot run')
print('no [FIND-UNSOUND] reported')
print('SUMMARY tlc_jobs=%d negative_controls=%d/%d findings=%d failures=%d runtime=%.1fs' % (len(JOBS), neg, sum(j[4] is not None for j in JOBS), k, len(fails), time.time() - T0))
sys.exit(1 if fails else 0)
