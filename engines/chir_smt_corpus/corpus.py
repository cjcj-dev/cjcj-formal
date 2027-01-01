import os
from pathlib import Path

BASE = Path(__file__).resolve().parent
BUILD = Path(__file__).resolve().parents[2] / 'repos'
SDK = Path(os.getenv("CANGJIE_HOME", "sdk")).resolve()
RT = Path(os.getenv('RT_ROOT', BUILD / 'cjcj-runtime')).resolve() / 'packages'
STD = Path(os.getenv('STDLIB_ROOT', BUILD / 'cjcj-std')).resolve()
STD = (STD if (STD / 'libs/std').is_dir() else STD / 'stdlib') / 'libs/std'
CJCJ = Path(os.getenv('CJCJ_ROOT', BUILD / 'cjcj')).resolve()
# Select by source declaration and require matching raw, defined CHIR symbols.
SELECTION = {
 'rt_zgc': 'zIsPowerOf2 zBarrierLiveIsLoadGoodOrNull zBarrierLiveIsMarkGood zBarrierLiveIsStoreGood zBarrierLiveIsMarkYoungGood zBarrierLiveIsFinalizableGood zHashUInt32 zForwardingNEntries zAlignUp zAlignDown zPageAgeNext zPageAgeGeneration zThreadLocalAllocBufferLiveUsed zThreadLocalAllocBufferLiveInitialWaste',
 'rt_mem': 'packPageCounts unpackFreeCount unpackTotalSlots',
 'rt_obj': 'lsdaTtypeEncodingSupported ctzU64 isValidTypeInfoAddress calculateArrayByteSize isStructLikeTypeKind stateWordBitsTypeInfoAddr typeKindIsClass typeKindIsGeneric typeKindIsPrimitiveType isInlineGCTibWord stackMapIsCompressed stackMapHasOopSlot aarch64CalleeSavedByteOffset',
 'rt_sync': 'srHashTid srIsPrimarySlot',
 'rt_sched': 'alignUpU64 alignDownU64 packTaggedSlot unpackSlot unpackNextTag handshakeComputeSpinTimeNs schedNormalizeSnapshotState timerCalcDeadline widthSubSat widthMinU64 widthMaxU64 parseIsBlank dequeIsPowerOfTwo stealStride',
 'core': 'isEmpty last',
 'collection': 'mixHash shiftForCap maxLoadForCap tableSizeForCapacity packedBucket position',
 'numeric': 'countOnes countZero arrIndexAndU32Index deltaSizeAndU32Shift shiftLeftUInt64 addUInt64 getAbsBit parseFloat32Bits parseFloat64Bits',
 'chir': 'HashCombine ArenaIsProvisionalId ArenaValueTag ArenaValueIndex ArenaOpcodeAllowsSuccessors OpHasExceptionHandler SignedMulOverflows',
 'sema': 'MixCandidateSigHash MixCandidateSigHashU64 FinishCandidateSigHash DecodeVArraySize MixDescriptorHash PrimitiveLayoutSize',
 'utils': 'isStouiWhitespace isContinuation byteSwapUTF32 IsASCII IsAlnum IsDigit IsASCIIIdStart IsLegalUnicode isHangulSyllable',
}

NEGATIVE = {
    'zeroDiv': 'division_by_zero', 'zeroRem': 'division_by_zero',
    'indexEnd': 'bounds', 'indexNeg': 'bounds',
    'shiftHigh': 'shift_range', 'shiftRight': 'shift_range',
    'deadAnd': 'dead_true', 'deadNested': 'dead_true',
    'addWrap': 'wrap', 'subWrap': 'wrap', 'unsignedWrap': 'wrap',
    'unwrapNone': 'unwrap',
}
POSITIVE = ['safeGuards']


def package_dir(p):
    if p.startswith('rt_'):
        root = RT/p
        return root/'src' if (root/'src').is_dir() else root
    if p in ('core','collection','numeric'):
        return STD / ('math/numeric' if p == 'numeric' else p)
    if p in SELECTION:
        return CJCJ / 'packages' / p / 'src'
    return BASE / 'controls' / (p + '.cj')


def compiler_args(p):
    args = [str(SDK/'bin/cjc'), '--dump-chir', '-O0', '--lto=full', '--output-type=staticlib']
    if p.startswith('rt_'):
        args += ['--freestanding','--import-path',str(SDK/'modules/linux_x86_64_cjnative')]
    elif p in ('core','collection'):
        args += ['--experimental','--enable-local-mode','--cfg','local_mode_api=off']
        if p == 'core':
            args += ['--no-prelude','--cfg','arkts_interop=off']
    elif p in ('utils','chir','sema'):
        for path in sorted((CJCJ/'target/release').glob('*@cjcj')):
            args += ['--import-path',str(path)]
    if p in SELECTION:
        args.append('-p')
    return args + [str(package_dir(p))]
