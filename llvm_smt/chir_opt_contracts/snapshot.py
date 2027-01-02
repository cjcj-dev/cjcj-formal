"""Record the optimizer, code generation and import sources that the checks model."""
import hashlib
import json
from pathlib import Path
import sys


def extract(compiler):
    files = {}

    def read(path, *guards):
        data = (compiler / path).read_bytes()
        text = ' '.join(data.decode().split())
        files[path] = hashlib.sha256(data).hexdigest()
        for guard in guards:
            if guard not in text:
                raise ValueError(f'{path}: missing {guard}')

    read('packages/chir/src/opt/ArenaEscapeAnalysis.cj', '| NoEscape | ArgEscape | GlobalEscape',
         'if (IsGlobalEscape() || other.IsGlobalEscape()) { return GlobalEscape }',
         'if (IsNoEscape()) { return other } return this', '(UInt64(root) << 32) | UInt64(field)',
         'ESCAPE_UNKNOWN: UInt64 = 0xFFFF_FFFF_FFFF_FFFFu64')
    read('packages/chir/src/opt/ArenaScalarReplacement.cj', 'fieldIndex < UInt64(UInt32.Max)',
         '(UInt64(UInt32(parent + 1)) << 32) | fieldIndex',
         'if (!acrossCFG && pathTable.HasAccess(path)) { return false } pathTable.MarkPrefix(path)',
         'if (!acrossCFG && pathTable.HasPrefix(path)) { return false }',
         'replacement = latest[Int64(path)] if (replacement == ARENA_INVALID_ID) { return None }',
         'if (path != target || !IsStoreAccess(expr)) { return None }',
         'if (seen.add(next)) { work.add(next) }')
    read('packages/codegen/src/OverflowDispatcher.cj',
         'ir.CreateOr(earlierOverflow, ir.CreateExtractValue(pair, 1u32))',
         'if (exponent % 2 == 0) { return (square, overflow) }',
         'case ExprKind.ADD => ir.CreateICmp(LLVMIntPredicate.SGT, left, zero)',
         'case ExprKind.SUB => ir.CreateICmp(LLVMIntPredicate.SGE, left, zero)',
         'let signs = ir.CreateBinary(ExprKind.BITXOR, left, right)',
         'if (kind == ExprKind.SUB) { 0u64 } else { UInt64.Max }')
    read('packages/codegen/src/LLVMTextVerifier.cj', 'while (a < b) { a = idom[a] }',
         'while (b < a) { b = idom[b] }', 'else if (!dominates(defB, bi))',
         'else if (defB == inIdx && def.opcode == OP_INVOKE)')
    read('packages/modules/src/CjoPrefetch.cj',
         'let allowHostFallback = allowStdMacroHostFallback && isMacroRelated && !isVisibleImport')
    read('packages/modules/src/ImportResolution.cj',
         'if (allowHostFallback || (allowStdMacroHostFallback && IsStdMacroPackage(mapped)))',
         'let allowHostFallback = !rootPkg.isMacroPackage && isMacroRelated && !isVisibleImport')
    return {'files': files}


if __name__ == '__main__':
    data = extract(Path(sys.argv[1]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != data:
            sys.exit('Source drift: review the optimizer contracts')
        print('snapshot matches')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
