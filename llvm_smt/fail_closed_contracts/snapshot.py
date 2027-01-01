"""Extract the source facts that run.py proves, independently of the five-repo pins.

usage: snapshot.py CJCJ RUNTIME RUNTIME_HOST
"""
import hashlib
import json
from pathlib import Path
import re
import sys


def body(text, signature):
    """Source of the function whose declaration contains `signature`."""
    start = text.index(signature)
    return text[start:text.index('\n}', start)]


def extract(cjcj, runtime, host):
    files = {}

    def read(root, path, *guards):
        data = (root / path).read_bytes()
        text = data.decode()
        files[path] = hashlib.sha256(data).hexdigest()
        for guard in guards:
            if guard not in text:
                raise ValueError(f'{path}: missing {guard}')
        return text

    def number(text, name):
        match = re.search(rf'const {name}(?:: \w+)? = (\d+)[iu]\d+', text)
        if match is None:
            raise ValueError(f'missing constant {name}')
        return int(match[1])

    enums = read(cjcj, 'packages/chir/src/Enums.cj')
    kinds = re.findall(r'\| (\w+)', body(enums, 'public enum ExprKind {'))
    wasm = read(cjcj, 'packages/wasmemit/src/ChirToWasmFunction.cj',
                'if (body.OperandCount(eid) > firstSucc) {\n                    rejectExceptionHandler(f, body)',
                'if (!errors.contains(message)) { errors.add(message) }',
                'errors.add("unsupported CHIR terminator: " + ExprKindName(kind))')
    arm = re.search(r'case ((?:ExprKind\.TRY_\w+[ |\n]*)+)=>\n\s+rejectExceptionHandler\(f, body\)', wasm)

    bridge = read(runtime, 'src/cjcj_abi_bridge.S')
    exports = read(runtime, 'src/local_export.map', 'AddHandlerToSignalStack;RemoveHandlerFromSignalStack;')
    read(runtime, 'build.cj', 'for (name in ["signal", "sigprocmask"] where defined.contains(prefix + name))')
    api = read(runtime, 'packages/rt_api/src/rt_live_api.cj')
    if 'return schedLiveSignalAddHandler(sig, saPtr)' not in body(api, 'func rtApiLiveAddHandlerToSignalStack('):
        raise ValueError('AddHandlerToSignalStack does not reach the scheduler')
    signals = read(runtime, 'packages/rt_sched/signal_live.cj',
                   'if (sig <= 0i32 || sig >= SIG_NSIG || saPtr == 0u64) { return 1u64 }',
                   'let ok = cnt < SIG_MAX_HANDLERS && markSignalLocked(sig, slot)',
                   'rawWriteU32(slot + SLOT_OFF_COUNT, cnt + 1u32)',
                   'return if (ok) { 0u64 } else { 1u64 }')

    state = read(host, 'packages/rt_sched/sched_state.cj',
                 'reported >= PAGE_SIZE_MIN && reported <= PAGE_SIZE_MAX && (reported & (reported - 1u64)) == 0u64',
                 'g_pageSize = checkedPageSize(sysHostPageSize(), g_pageSize)')
    read(host, 'packages/rt_sched/cjthread.cj', 'return (addr + (align - 1)) & !(align - 1)')
    windows = read(host, 'packages/rt_sys/src/platform_windows.cj',
                   'if (e > 0i64 && e <= 4095i64) { SysResult.make(-e) } else { SysResult.make(-Int64(SYS_EIO)) }',
                   'return if (err == -WIN_ERROR_TIMEOUT) { -SYS_ETIMEDOUT } else { err }')
    read(host, 'packages/rt_sys/src/darwin_address_wait.cj',
         'return if (r == -SYS_ENOENT) { 0i32 } else { -darwinNormalizeErrno(-r) }',
         'sysSchedYield()\n        return -SYS_ENOMEM',
         'if (lockRc != 0i32) { return pthreadStatus(lockRc) }')
    read(host, 'packages/rt_sys/src/mutex.cj',
         'func pthreadStatus(rc: Int32): Int32 { return if (rc == 0i32) { 0i32 } else { -darwinNormalizeErrno(rc) } }')
    darwin = read(host, 'packages/rt_sys/src/platform_darwin.cj',
                  'if (e == DARWIN_ETIMEDOUT) { return SYS_ETIMEDOUT }',
                  'if (e > 0i32 && e <= 4095i32) { return e }\n    return SYS_EIO')
    linux = read(host, 'packages/rt_sys/src/syscall_linux.cj')
    errno = {name: number(linux, 'SYS_' + name)
             for name in ('ENOENT', 'EIO', 'EAGAIN', 'ENOMEM', 'ENOSYS', 'ETIMEDOUT')}
    errno.update({'DARWIN_' + name: number(darwin, 'DARWIN_' + name) for name in ('EAGAIN', 'ETIMEDOUT', 'ENOSYS')})
    errno['WIN_TIMEOUT'] = number(windows, 'WIN_ERROR_TIMEOUT')
    return dict(
        files=files,
        expr_kinds=kinds,
        rejected_kinds=sorted(set(re.findall(r'TRY_\w+', arm[1]))),
        bridge_symbols=sorted(set(re.findall(r'(?:GlibcForward|\.globl)\s+([A-Za-z_]\w*)', bridge))),
        libc_exports=sorted(name for name in ('signal', 'sigprocmask')
                            if re.search(rf'(?<!\w){name}\*?;', exports)),
        signal=dict(nsig=number(signals, 'SIG_NSIG'), max_handlers=number(signals, 'SIG_MAX_HANDLERS')),
        page=dict(min=number(state, 'PAGE_SIZE_MIN'), max=number(state, 'PAGE_SIZE_MAX'),
                  fallbacks=sorted(int(n) for n in re.findall(r'var g_pageSize: UInt64 = (\d+)u64', state))),
        errno=errno)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    data = extract(*map(Path, sys.argv[1:]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != data:
            sys.exit('Source drift: review the fail-closed contracts')
        print('Verified', len(data['files']), 'feature sources')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
