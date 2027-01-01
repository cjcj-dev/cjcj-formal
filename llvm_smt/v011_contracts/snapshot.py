"""Extract the versioned inputs for offline replay, independently of the five-repo pins."""
import hashlib
import json
from pathlib import Path
import re
import sys


def extract(tools, compiler, llvm):
    files = {}

    def read(root, path, *guards):
        data = (root / path).read_bytes()
        text = data.decode()
        files[path] = hashlib.sha256(data).hexdigest()
        for guard in guards:
            if guard not in text:
                raise ValueError(f'{path}: missing {guard}')
        return text

    cjpm = 'packages/cjpm/src/'
    protocol = read(tools, cjpm+'implement/build_script_protocol.cj',
                    'name != "NUM_JOBS"', 'stamp == "missing"', '!output.hasRerunDirective()',
                    'getVariable(name) != value', 'deleteFile(context.recordPath)',
                    'DEP_${envIdentifier(links)}_${envIdentifier(key)}')
    read(tools, cjpm+'implement/build_script_stage.cj', 'dependency in dependencies.get(modulePath)',
         '!output.links.isEmpty()', 'inputs.cjc = state.cjcPath')
    read(tools, cjpm+'implement/build_script.cj', 'withHostCompiler(')
    read(tools, cjpm+'config/compiler_override.cj', '!hasCompilerInPath()', 'useHostCompiler = false')
    read(compiler, 'llvm_passes/lib/Transforms/Scalar/CJSimpleOpt.cpp',
         'Triple::x86_64 && !TT.isAArch64()', 'CreateIntrinsic(Intrinsic::cj_get_thread_id, {})')
    read(llvm, 'llvm/include/llvm/IR/Intrinsics.td', 'int_cj_get_thread_id')
    read(llvm, 'llvm/include/llvm/Analysis/TargetTransformInfoImpl.h',
         'if (F->isIntrinsic())\n      return false;', 'if (F->isCangjieStackCheck())\n      return false;')
    read(llvm, 'llvm/lib/Transforms/Instrumentation/CGProfile.cpp', '!TTI.isLoweredToCall(CalledF)',
         'CalledF->hasDLLImportStorageClass()', 'SaturatingAdd(Count, NewCount)')
    layouts = read(llvm, 'llvm/include/llvm/CodeGen/CangjieRuntimeLayout.h')
    asm = read(llvm, 'llvm/lib/CodeGen/AsmPrinter/AsmPrinter.cpp')
    targets = 'llvm/lib/Target/'
    for arch, td, printer, register, branch in (
        ('X86', 'X86InstrCompiler', 'X86MCInstLower', 'R15', 'X86::COND_E'),
        ('AArch64', 'AArch64InstrInfo', 'AArch64AsmPrinter', 'X28', 'AArch64::CBZX'),
    ):
        base = targets + arch + '/'
        read(llvm, base+td+'.td', 'def CJ_GET_THREAD_ID', '(int_cj_get_thread_id)')
        read(llvm, base+printer+'.cpp', arch+'::CJ_GET_THREAD_ID:', 'emitGetCJThreadId(*MI)')
        read(llvm, base+'Cangjie'+printer+'.cpp', f'EmitLoad({arch}::{register}, getCJThreadOffsetInCJTLS())',
             branch, 'EmitLoad(Dst,')
    return dict(files=files, env=re.findall(r'env.add\(\("(\w+)", (.*)\)\)', protocol),
                hash_limit=int(re.search(r'HASHED_FILE_SIZE = (\d+)', protocol)[1]),
                tls=int(re.search(r'getCJThreadOffsetInCJTLS\(\) const \{ return (\d+)', asm)[1]),
                offsets={k: int(v) for k,v in re.findall(r'ThreadId(\w+)Offset = (\d+)', layouts)})


if __name__ == '__main__':
    data = extract(*map(Path, sys.argv[1:]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != json.loads(json.dumps(data)):
            sys.exit('Source drift: review the v0.0.11 contracts')
        print('Verified', len(data['files']), 'feature sources')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
