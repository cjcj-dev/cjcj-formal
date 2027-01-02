"""Record the session manager and the callers that the search models."""
import hashlib
import json
from pathlib import Path
import sys

PACKAGE_OBJECT = (
    'let outputFile = PackageObjectPath(pkgName, modules)',
    'let destFile = driverOptions.GetHashedObjFileNameForPackage(pkgName, pkgName) + ".o"',
    'cacheCopyTool.AppendArg(outputFile) cacheCopyTool.AppendArg(destFile) chain.add(cacheCopyTool)')
GUARDS = {
    'packages/option/src/TempFileManager.cj': (
        'session.outer = Current() current.set(session)', 'if (!opened) { session.close() }',
        'return Current() ?? unscoped', 'while (let Some(manager) <- session && manager.closed) { session = manager.outer }',
        'current.set(this) try { return body() } finally { current.set(previous) }',
        'closed = true current.set(Current()) try { DeleteTempFiles() } finally { SetLive(false) }',
        'if (!deleteState.compareAndSwap(NOT_DELETED, DELETING)) { return }',
        'let managers = live.load().managers', 'managers[i].DeleteOwnFilesSignalSafe()',
        'FSDirectory.create(candidate) tempDir = candidate',
        'for (path in options.bcInputFiles) { savedInputs.add(SavedPathKey(path)) }',
        'for (path in options.inputObjs) { savedInputs.add(SavedPathKey(path)) }',
        'for (option in options.inputLinkOptionOrder) { ReserveLinkInput(option.value) }',
        'for (option in SplitString(group.value, " ")) { ReserveLinkInput(option) }',
        'SavedPathKey(opts.tempFolderPath) == SavedPathKey(cache)',
        'savedInputs.add(SavedPathKey(option[pos + 1..]))',
        'else if (savesIntoCache || (!savedInputs.isEmpty() && savedInputs.contains(SavedPathKey(path)))) '
        '{ return CreateUniqueTempFileInfo(kind, stem: info.fileName) }',
        'let directory = FSDirectory.createTemp(tempDir).toString() let path = FileUtil.JoinPath(directory, stem)',
        'if (opts.saveTemps) { savedInputs.add(SavedPathKey(file.filePath)) }'),
    'packages/option/src/TempFileInfo.cj': (
        'case TempFileKind.T_BC => ".bc"', 'case TempFileKind.T_OPT_BC => ".opt.bc"',
        'case TempFileKind.T_ASM => ".s"'),
    'packages/option/src/OptionPaths.cj': (
        'JoinPath(compilationCachedDir, StableHashString(compilationCachedFileName + objFileName))',),
    'packages/driver/src/CJNATIVEBackend.cj': (
        'let first = claimed.add(key) if (input.isForeignInput && (!first ||',
        'output.filePath = manager.CreateUniqueTempFileInfo(kind, stem: input.fileName).filePath',
        'CreateBackendOutput(bitCodeFile, kind, claimed)', 'CreateBackendOutput(bitCodeFile, fileKind, claimed)',
        'if (objFile.isForeignInput) { continue }',
        'driverOptions.GetHashedObjFileName(FileUtil.GetFileNameWithoutExtension(srcFile)) + ".o"',
        'tool.AppendArg(srcFile) tool.AppendArg(destFile) batch.add(tool)'),
    'packages/driver/src/ToolChain.cj': (
        'CreateNewFileInfo(merged, TempFileKind.T_OBJ).filePath',),
    'packages/driver/src/Gnu.cj': PACKAGE_OBJECT,
    'packages/driver/src/MachO.cj': PACKAGE_OBJECT,
    'packages/driver/src/Driver.cj': ('TempFileManager.Open(driverOptions, false) ?? return false',
                                      'try (scope = session)'),
    'packages/driver/src/Tool.cj': (
        'name == "CacheCopy") { let full = GetFullArgs() if (full.size < 3) { return false } return CopyFile(full[1], full[2]) }',
        'let session = TempFileManager.Instance() return { => session.Bind<Bool>({ => InternalImplementedCommandExec() }) }',),
}


def extract(compiler):
    files = {}
    for path, guards in GUARDS.items():
        data = (compiler / path).read_bytes()
        files[path] = hashlib.sha256(data).hexdigest()
        lines = [line for line in data.decode().splitlines() if not line.lstrip().startswith('//')]
        text = ' '.join(' '.join(lines).split())
        for guard in guards:
            if guard not in text:
                raise ValueError(f'{path}: missing {guard}')
    return {'files': files}


if __name__ == '__main__':
    data = extract(Path(sys.argv[1]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != data:
            sys.exit('Source drift: review the temp session contracts')
        print('snapshot matches')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
