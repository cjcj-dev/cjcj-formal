#!/usr/bin/env python3
"""Read LLVM anchors, check finite and symbolic contracts, print nonfatal findings."""
import sys
sys.dont_write_bytecode = True

import argparse
from collections import deque
from dataclasses import dataclass, replace
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

import check_llvm_cj_struct_gc_meta_smt as smt

HERE = Path(__file__).resolve().parent
MODEL = 'LlvmCjStructGcMeta'
DEFAULT = '/root/cj_build/wt_010_llvm'
ABIS = ('xELF', 'xCOFF', 'xMach', 'aELF', 'aMach')
BODIES = frozenset(range(1, 5))
MUTANTS = {'round': 'RootExact', 'native': 'RootExact', 'spill': 'FrameOK',
           'slot': 'SlotExact', 'pop': 'FrameOK', 'name': 'Owners',
           'rel': 'Packing', 'pad': 'Packing'}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sources(root):
    """Check the same boundaries as the external anchors checker, plus ABI maps."""
    manifest = json.loads((HERE / 'anchors.json').read_text())
    cache = {}
    for item in manifest['anchors']:
        file = item['file']
        require(item['repo'] == 'cjcj-llvm' and item['model'] == MODEL, file)
        source = (root / file).read_text()
        cache[file] = source
        for symbol in item['symbols']:
            require(re.search(r'\b' + re.escape(symbol) + r'\b', source),
                    f'{file} missing symbol {symbol}')
        for pattern in item.get('patterns', []):
            require(re.search(pattern, source), f'{file} missing pattern {pattern}')
    lib = root / 'llvm/lib'
    matches = {str(file.relative_to(root)) for sub in ('CodeGen', 'Transforms', 'Target')
               for file in (lib/sub).rglob('*')
               if ('CJ' in file.name or 'Cangjie' in file.name) and file.is_file()}
    require(matches <= cache.keys(), f'Unreviewed LLVM files {matches - cache.keys()}')
    for arch, regs in smt.REGISTERS.items():
        body = cache['llvm/lib/CodeGen/StackMaps.cpp'].split(
            arch + 'CalleeSavedReg = {', 1)[1].split('};', 1)[0]
        pairs = re.findall(r'\{(\d+),\s*1\s*<<\s*(\d+)\}', body)
        observed = sorted((int(b), int(r)) for r, b in pairs)
        require(observed == list(enumerate(regs)), f'{arch} DWARF save map changed')
    print(f'[PASS] {len(cache)} source files, {len(matches)} named CJ/Cangjie files, 3 save maps in {root}')
    return cache


@dataclass(frozen=True)
class State:
    abi: str
    legacy: bool
    phase: str = 'walk'
    todo: frozenset = frozenset(range(1, 5))
    bits: frozenset = frozenset()
    refs: frozenset = frozenset()
    sp: int = 0
    saves: tuple = ()
    slots: frozenset = frozenset()
    bodies: tuple = ()
    rows: tuple = ()
    desc: int = 4096
    entry: int = 8192


def successors(s, fault):
    # A different representation of the TLA+ actions. Addresses come from
    # field paths, stack slots run downwards from the maximum root.
    mach = s.abi.endswith('Mach')
    area = 32 if s.abi.startswith('a') else 16
    if s.phase == 'walk':
        for i in s.todo:
            path = ((1, 1, 6), (16,), (24, 0), (24, 8))[i-1]
            off = sum(path)
            bit = sum(n//8 for n in path) if fault == 'round' else off//8
            todo = s.todo - {i}
            yield replace(s, todo=todo, phase='walk' if todo else 'save',
                          refs=s.refs | ({off} if i != 2 else set()),
                          bits=s.bits | ({bit} if i != 2 or fault == 'native' else set()))
    elif s.phase == 'save':
        sign = 1 if s.abi == 'aELF' else -1
        yield replace(s, phase='map', sp=s.sp-area-48,
                      saves=(8*sign, sign*(12 if fault == 'spill' else 16)))
    elif s.phase == 'map':
        unit = 4 if fault == 'slot' else 8
        yield replace(s, phase='restore', slots=frozenset((max(s.refs)-x)//unit for x in s.refs))
    elif s.phase == 'restore':
        yield replace(s, phase='record', sp=s.sp+area+(40 if fault == 'pop' else 48))
    elif s.phase == 'record':
        for f in BODIES.difference(s.bodies):
            yield replace(s, bodies=s.bodies+(f,), phase='emit' if len(s.bodies) == 3 else 'record')
    elif s.phase == 'emit':
        methods = tuple(f for f in s.bodies if f < 3) + (3, 4)
        f = methods[len(s.rows)]
        owner = 1 if mach and fault == 'name' and f == 2 else f
        start = 16384 + f*256
        end = start + 12*f
        flags = 4 + 4 + 16 + (8 if mach else 4)
        base = 0 if s.legacy else s.entry
        ptr = s.desc-base-(4 if not s.legacy and fault == 'rel' else 0)
        row = owner, s.desc, start-base, end-start, flags, ptr
        yield replace(s, phase='done' if len(s.rows) == 3 else 'emit',
                      desc=s.desc+flags+4+(4 if mach and fault != 'pad' else 0),
                      entry=s.entry+(16 if s.legacy else 8), rows=s.rows+(row,))
    elif s.phase == 'done':
        yield s


def violation(s):
    wanted = {off for i, off in ((1, 8), (3, 24), (4, 32)) if i not in s.todo}
    if s.refs != wanted or {b*8 for b in s.bits} != wanted:
        return 'RootExact'
    depth = (80 if s.abi[0] == 'a' else 64) if s.phase in ('map', 'restore') else 0
    saves = (8, 16) if s.abi == 'aELF' else (-8, -16)
    if s.sp != -depth or (s.phase not in ('walk', 'save') and s.saves != saves):
        return 'FrameOK'
    if s.phase not in ('walk', 'save', 'map'):
        if {32 - 8*k for k in s.slots} != wanted:
            return 'SlotExact'
    order = sorted(s.bodies, key=lambda f: max(2, f))
    if len(set(s.bodies)) != len(s.bodies) or [row[0] for row in s.rows] != order[:len(s.rows)]:
        return 'Owners'
    if s.phase == 'done' and (set(order) != BODIES or len(s.rows) != 4):
        return 'Owners'
    stride, poll = (40, 32) if s.abi.endswith('Mach') else (32, 28)
    step = 16 if s.legacy else 8
    if (s.desc, s.entry) != (4096+len(s.rows)*stride, 8192+len(s.rows)*step):
        return 'Packing'
    for k, (f, d, pc, size, flag, ptr) in enumerate(s.rows):
        base = 0 if s.legacy else 8192 + step*k
        if (d, ptr+base, pc+base, size, flag) != (
                4096+stride*k, d, 16384+256*f, 12*f, poll):
            return 'Packing'


def bfs(fault='none'):
    q = deque(State(*args) for args in product(ABIS, (True, False)))
    seen = set(q)
    total = len(q)
    complete = 0
    while q:
        s = q.popleft()
        bad = violation(s)
        if bad:
            require(MUTANTS.get(fault) == bad, f'{bad} failed on {s}')
            return bad
        complete += s.phase == 'done'
        steps = list(successors(s, fault))
        require(steps, f'deadlock {s}')
        for t in steps:
            total += 1
            if t not in seen:
                seen.add(t)
                q.append(t)
    require(fault == 'none', f'BFS mutant survived {fault}')
    require(complete == 5*2*24, 'incomplete target/order coverage')
    print(f'[PASS] BFS generated {total}, distinct {len(seen)}, complete {complete}')
    return total, len(seen)


def tlc(counts):
    dl = Path('/tmp/npt_tlc_dl')
    jar = dl/'tla2tools.jar'
    java = dl/'jre/bin/java'
    if not java.is_file():
        java = shutil.which('java')
    if not jar.is_file() or not java:
        print('[SKIP] TLC jar or Java missing, Python BFS completed')
        return
    # TLC may generate trace modules next to its input. Run isolated copies
    # and put JVM temporary files, preferences and error logs in the same tree.
    with tempfile.TemporaryDirectory(dir=HERE, prefix='.tlc-') as work:
        path = Path(work)
        shutil.copyfile(HERE/(MODEL+'.tla'), path/(MODEL+'.tla'))
        cfg = (HERE/(MODEL+'.cfg')).read_text()
        for fault in ('none', *MUTANTS):
            (path/(MODEL+'.cfg')).write_text(cfg.replace('"none"', json.dumps(fault)))
            command = [str(java), '-XX:-UsePerfData', '-XX:+UseParallelGC', '-Xmx384m',
                       '-Duser.home='+work, '-Djava.io.tmpdir='+work, '-XX:ErrorFile='+work+'/hs%p.log',
                       '-cp', str(jar), 'tlc2.TLC', '-workers', '1', '-fp', '0', '-seed', '1',
                       '-noGenerateSpecTE', '-config', MODEL+'.cfg', MODEL+'.tla']
            proc = subprocess.run(command, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, env=dict(os.environ, TMPDIR=work, HOME=work), timeout=120)
            out = proc.stdout
            if fault == 'none':
                match = re.search(r'([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left', out)
                require(proc.returncode == 0 and 'No error has been found' in out and match, out)
                actual = tuple(int(n.replace(',', '')) for n in match.groups())
                require(actual == counts, f'TLC {actual} differs from BFS {counts}')
                print(f'[PASS] TLC agrees with BFS on both counts {actual}')
            else:
                require(proc.returncode != 0 and f'Invariant {MUTANTS[fault]} is violated' in out, out)
                print(f'[NEG] TLC and BFS rejected {fault} via {MUTANTS[fault]}')


def layout_checks():
    """Compare cursor-based GC info against indexed aggregate/stack walks.

    A node is a scalar, ('array', count, element) or ('struct', packed, fields).
    Compute actual allocation strides, including tail padding of array elements.
    """
    def align(x, n):
        return (x+n-1)//n*n

    cases = 0
    for p in (4, 8):
        def layout(t):
            if t in ('ref', 'raw'):
                return p, p, []
            if t == 'byte':
                return 1, 1, []
            kind, param, sub = t
            if kind == 'array':
                size, a, _ = layout(sub)
                return size*param, a, [(i*size, sub) for i in range(param)]
            fields = []
            size, a = 0, 1
            for field in sub:
                n, al, _ = layout(field)
                al = 1 if param else al
                size = align(size, al)
                fields.append((size, field))
                size += n
                a = max(a, al)
            return align(size, a), a, fields

        def roots(t, base):
            if t == 'ref':
                yield base
            for off, child in layout(t)[2]:
                yield from roots(child, base+off)

        def fill(t, base, marks):
            n, _, fields = layout(t)
            if t == 'ref':
                require(base % p == 0, 'test generated an unaligned leaf')
                marks.add(base//p)
            elif fields and t[0] == 'array':
                cursor = base
                for _, child in fields:
                    cursor = fill(child, cursor, marks)
                require(cursor == base+n, 'array cursor/stride mismatch')
            else:
                for off, child in fields:
                    fill(child, base+off, marks)
            return base+n

        for prefix, packed, count, tail in product(range(p), (False, True),
                                                   (0, 1, 2, 15, 31, 32, 63, 64, 65),
                                                   ('ref', 'raw')):
            # Inner offsets need not be pointer aligned. Include zero length
            # arrays, padded elements, and bit indices on both sides of 63.
            elem = ('struct', packed, (tail, 'byte') if not packed else (tail, 'raw'))
            inner = ('struct', True, (('array', p-prefix, 'byte'), tail))
            t = ('struct', True, (('array', prefix, 'byte'), inner,
                                  ('array', 2, ('array', count, elem)), 'byte'))
            marks = set()
            size = fill(t, 0, marks)
            expected = set(roots(t, 0))
            n = align(size, p)//p if marks else 0
            if p == 8 and n < 64:
                payload = (1 << 63) | sum(1 << i for i in marks)
                decoded = {i*p for i in range(63) if payload >> i & 1}
            else:
                payload = bytearray(align(n, 8)//8)
                for i in marks:
                    payload[i//8] |= 1 << (i%8)
                decoded = {i*p for i in range(8*len(payload)) if payload[i//8] >> (i%8) & 1}
            require(decoded == expected, f'bitmap mismatch for {t}')
            fp = -align(size+32, 16)
            offsets = set(roots(t, fp))
            high = max(offsets, default=0)
            for width in (31, 64):
                chunks = {}
                for off in offsets:
                    block, b = divmod((high-off)//p, width)
                    chunks[block] = chunks.get(block, 0) | 1 << b
                back = {high-(block*width+b)*p for block, word in chunks.items()
                        for b in range(width) if word >> b & 1}
                require(back == {fp+r for r in expected}, 'stack bitmap mismatch')
            cases += 1
    print(f'[PASS] {cases} nested aggregate layouts including empty and multiword maps')


def findings(src):
    """Source-conditioned witnesses. These test algorithm boundaries outside
    the proved subdomains. Resolve evidence lines against the selected tree.
    """
    ir = 'llvm/lib/IR/CJStructTypeGCInfo.cpp'
    meta = 'llvm/lib/CodeGen/CJMetadata.cpp'
    sm = 'llvm/lib/CodeGen/StackMaps.cpp'
    gc = 'llvm/lib/CodeGen/GCMetadata.cpp'
    dag = 'llvm/lib/CodeGen/SelectionDAG/StatepointLowering.cpp'
    aa = 'llvm/lib/Target/AArch64/'
    reg, td = aa+'AArch64RegisterInfo.cpp', aa+'AArch64CallingConvention.td'
    printer = aa+'CangjieAArch64AsmPrinter.cpp'
    count = 0

    def region(file, start, end='\n}'):
        body = src[file].partition(start)[2]
        return body.partition(end)[0]

    def report(condition, message, *evidence):
        nonlocal count
        if not condition:
            return
        sites = []
        for file, marker, *scope in evidence:
            start = src[file].find(scope[0]) if scope else 0
            pos = src[file].find(marker, start)
            if pos < 0 or start < 0:
                return
            sites.append(f'{file}:{src[file].count(chr(10), 0, pos)+1}')
        print('[FIND]', ', '.join(sites), message)
        count += 1

    # Verbatim ELF IR names lose SOH in the assembler symbol. MethodEntry
    # avoids reverse lookup, but the non-leaf per-function stack map does it.
    module = {'\x01f': 'group_f'}
    symbol = next(iter(module))[1:]
    report(symbol not in module and 'if (F && F->hasComdat())' in src[sm],
           r'ELF function sections, nonleaf COMDAT @"\01f" looks up f and loses stack-map group membership.',
           (sm, 'M->getFunction(FR.first->getName())'), (sm, 'if (F && F->hasComdat())'))
    init = region(meta, 'void CJMetadataInfo::emitGlobalInitFuncTable()')
    report('ComdatMethodTable' not in init and 'if (F.hasComdat())' in src[meta]
           and 'GlobalInitFuncNameSet.count(FuncName)' in init,
           'A pkg_init_func entry for a COMDAT cjinit goes only to ComdatMethodTable, which the init emitter skips.',
           (meta, 'ComdatMethodTable.push_back'), (meta, 'if (InitMethodTable.empty() && MethodTable.empty())'))
    report('GCStrategyMap.clear' not in region(gc, 'void GCModuleInfo::clear()'),
           'Reusing GCModuleInfo after clear() finds a stale strategy pointer after its owning list is destroyed.',
           (gc, 'GCStrategyList.clear()'), (gc, 'return NMI->getValue()'))

    fill = region(ir, 'void CJStructTypeGCInfo::fillBMInfo')
    report('assert(BaseOff % PtrSize' in fill and 'report_fatal_error' not in fill and (1//8)*8 != 1,
           'With assertions disabled a packed AS1 leaf at byte 1 marks byte 0, while global metadata retains byte 1.',
           (ir, 'BMInfo.BMStr[BaseOff / PtrSize]'), (meta, 'Refs.push_back(BaseOff)'))
    size = 2**32-1
    report(((size+7) % 2**32)//8 == 0 and 'uint32_t ObjSize' in src['llvm/include/llvm/IR/CJStructTypeGCInfo.h'],
           'A packed size of UINT32_MAX wraps the 32-bit ceiling to zero slots. A leading AS1 write has no bitmap storage. Sizes >= 2^32 also narrow.',
           (ir, 'Info.ObjSize = static_cast<uint32_t>'), (ir, 'std::string((Info.ObjSize + PtrSize'), (ir, 'BMInfo.BMStr[BaseOff / PtrSize]'))
    report((2**32-1+1) % 2**32 == 0 and 'while (Idx < NumElements)' in src[ir],
           'The unsigned array cursor wraps before a 2^32 element count, even for zero-size elements.',
           (ir, 'unsigned Idx = 0;', 'void CJStructTypeGCInfo::getOrInsertArrayTypeGCInfo'), (ir, 'while (Idx < NumElements)'))
    walkers = (fill, region(meta, 'void processAggregateTypeOffsets'),
               region(sm, 'void StackMaps::processAllocaStructType'))
    report(all(w and 'VectorType' not in w and 'isVectorTy' not in w for w in walkers)
           and 'isGCPointerType(VT->getScalarType())' in src['llvm/lib/IR/SafepointIRVerifier.cpp'],
           'A struct field <2 x ptr addrspace(1)> is protected by SROA but both AS1 lanes are absent from GCTib, mutable-global and whole-alloca walks.',
           (ir, 'else if (isReferenceType(Ty))'), (meta, 'if (auto *AT = dyn_cast<ArrayType>(Ty))'),
           (sm, 'dyn_cast<ArrayType>(ST->getElementType(i))'))
    whole = region(sm, 'StackMaps::parseAllocaOperand(')
    report('getAllocatedType()' in whole and 'getArraySize' not in whole and 'getAllocationSize' not in whole,
           'Whole struct-live on alloca ptr addrspace(1), i32 2 visits one allocated type, omitting the second root at +8.',
           (sm, 'dyn_cast<PointerType>(Inst->getAllocatedType())'), (sm, 'parseAllocaOperand(MOB + StructIdx'))
    # Replay the FI numbering and consumer indexing, with a distinct live FI.
    gclive, structs = ['A'], ['B']
    encoded = gclive + gclive + structs
    fields = [structs.index('B')]
    report(encoded[fields[0]] != 'B' and 'SI.GCArgs = SI.GCLives' in src[dag]
           and 'for (SDValue SDV : AllocaPtrs)' in src[dag],
           'Mixed gc-live FI A and struct-live FI B emit [A,A,B]. Struct index 0 selects A instead of B.',
           (dag, 'AllocaPtrsIndexMap[PtrSD] = AllocaPtrs.size() - 1'), (dag, 'for (Value *V : SI.GCLives)'),
           (sm, 'unsigned StructIdx = AllocaIndices[P.first]'))
    parse = region(sm, 'void StackMaps::parseCangjieStatepointOpers')
    report('for (auto &P : StructPairs)' in parse and parse.count('parseAllocaOperand(') == 1
           and 'SI.GCArgs = SI.GCLives' in src[dag],
           'An explicit gc-live alloca containing an AS1 slot with no struct-live pair is skipped by the CJ alloca parser.',
           (dag, 'for (Value *V : SI.GCLives)'), (sm, 'for (auto &P : StructPairs)'))
    report('CSInfo.RefPairs.emplace_back' in region(sm, 'StackMaps::parseImmOperand(')
           and 'while (NumDeoptArgs--)' in src[sm],
           'Two spilled i64 deopt operands enter RefPairs as a false base/derived pair. One unpaired spill triggers the odd-count fatal error.',
           (sm, 'MOI = parseOperand(MOI, CSInfo, false);', '// Record Deopt Args.'),
           (sm, 'CSInfo.RefPairs.emplace_back', 'StackMaps::parseImmOperand('),
           (sm, 'if (CSI.RefPairs.size() % 2 != 0)'))
    win = region(td, 'def CSR_Win_AArch64_AAPCS :', '>;')
    mask = region(td, 'def CSR_AArch64_CangjieGC\n', '>;')
    report('X0,' not in win and 'sequence "X%u", 0, 8' in mask
           and 'if (Windows)' in region(reg, 'case CallingConv::CangjieGC:', 'case CallingConv::CXX_FAST_TLS'),
           'Windows AArch64 CC 103 advertises X0 preserved to callers but selects a callee save list without X0.',
           (reg, 'return CSR_Win_AArch64_AAPCS_SaveList;', 'case CallingConv::CangjieGC:'),
           (reg, 'return CSR_AArch64_CangjieGC_RegMask'), (td, 'def CSR_Win_AArch64_AAPCS :'), (td, 'def CSR_AArch64_CangjieGC\n'))
    ffi = region(printer, 'void AArch64AsmPrinter::extendStackAndInsertFFIInfoForJmp')
    report('MOVZXi' in ffi and 'MOVK' not in ffi and 65536 % 16 == 0 and 65536 > 0xffff,
           'A 65536-byte aligned FFI argument area cannot be represented by the single unshifted MOVZ immediate sent to X10.',
           (printer, 'Mov.addOperand(MCOperand::createImm(CallFrameSize))'))
    return count


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llvm', type=Path, default=os.environ.get('LLVM_ROOT') or DEFAULT,
                        help='LLVM checkout containing llvm/lib (default LLVM_ROOT or %(default)s)')
    root = parser.parse_args().llvm.resolve()
    if (root/'lib/CodeGen/CJMetadata.cpp').is_file() and root.name == 'llvm':
        root = root.parent
    src = sources(root)
    n = findings(src)
    layout_checks()
    counts = bfs()
    for fault in MUTANTS:
        bfs(fault)
    print(f'[PASS] BFS rejected {len(MUTANTS)} negative controls')
    smt.main()
    tlc(counts)
    print(f'[PASS] suite completed in {time.monotonic()-start:.2f}s with {n} non-blocking findings')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as error:
        print(f'[FAIL] {error}', file=sys.stderr)
        sys.exit(1)
