"""Record the barrier source that the array copy queries model."""
import hashlib
import json
from pathlib import Path
import sys

PATH = 'packages/rt_zgc_cycle/src/z_mcc_barriers.cj'
GUARDS = {
    'func zBarAcqLoad(': ('ptrAtomicLoad<UInt64>(zU64ToU64Ptr(addr), Z_BAR_ACQUIRE)',),
    'func zBarRelStore(': ('ptrAtomicStore<UInt64>(zU64ToU64Ptr(addr), val, Z_BAR_RELEASE)',),
    'func zRangeInBoundHeap(': ('vsize >= bytes && (addr - base) <= (vsize - bytes)',),
    'func zArrayCopyRefHeapForward(': (
        'let toBoundary = (granuleBytes - (off & granuleMask)) >> 3u64',
        'var chunk = if (rem < toBoundary) { rem } else { toBoundary } rem -= chunk',
        'zBarRelStore(d, r0) zBarRelStore(d + 8u64, r1) zBarRelStore(d + 16u64, r2) zBarRelStore(d + 24u64, r3)'),
    'func zArrayCopyRefHeapBackward(': (
        'let canBatch4 = (dstStart - srcStart) >= 32u64', 'let lastOff = (d - 8u64) - base',
        'let inGranule = ((lastOff & granuleMask) >> 3u64) + 1u64',
        'var chunk = if (rem < inGranule) { rem } else { inGranule } rem -= chunk',
        'zBarRelStore(d + 24u64, r3) zBarRelStore(d + 16u64, r2) zBarRelStore(d + 8u64, r1) zBarRelStore(d, r0)'),
    'func zArrayCopyStruct24MidForward(': (
        'while (rem >= 24u64)', 'let refOff = (d + 8u64) - base',
        'let toBoundary = granuleBytes - (refOff & granuleMask)', 'if (end < d + 24u64)', 'rem -= (d - dStart)'),
    'func zMccArrayCopyRef(': (
        'let backward = dstField > srcField && (dstField - srcField) < copyBytes',
        'if (!isLocal && ((dstField | srcField) & 7u64) == 0u64)'),
    'func zArrayCopyStructHeapInline(': (
        'let maxLast = totalBytes - stride while (maxLast - lastOff >= stride) { lastOff = lastOff + stride }',
        'if (off < stride) { break } off -= stride'),
    'func zMccArrayCopyStruct(': (
        'let stride = zLd32(', '((dstField | srcField | stride) & 7u64) == 0u64 && srcSize >= stride',
        'if (srcSize < stride) { return 0u64 }',
        'let maxLast = srcSize - stride while (maxLast - lastOff >= stride) { lastOff = lastOff + stride }',
        'if (off < stride) { break } off = off - stride'),
}


def extract(runtime):
    data = (runtime / PATH).read_bytes()
    lines = [line for line in data.decode().splitlines() if not line.lstrip().startswith('//')]
    text = ' '.join(' '.join(lines).split())
    for function, guards in GUARDS.items():
        if text.count(function) != 1:
            raise ValueError(f'{PATH}: expected one {function}')
        body = text.split(function)[1].split(' func ')[0]
        for guard in guards:
            if guard not in body:
                raise ValueError(f'{function}: missing {guard}')
    return {'files': {PATH: hashlib.sha256(data).hexdigest()}}


if __name__ == '__main__':
    data = extract(Path(sys.argv[1]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != data:
            sys.exit('Source drift: review the array copy contracts')
        print('snapshot matches')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
