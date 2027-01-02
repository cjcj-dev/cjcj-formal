"""Record the session manager and the callers that the search models."""
import hashlib
import json
from pathlib import Path
import sys

GUARDS = {
    'packages/option/src/TempFileManager.cj': (
        'session.outer = Current() current.set(session)', 'if (!opened) { session.close() }',
        'return Current() ?? unscoped', 'while (let Some(manager) <- session && manager.closed) { session = manager.outer }',
        'current.set(this) try { return body() } finally { current.set(previous) }',
        'closed = true current.set(Current()) try { DeleteTempFiles() } finally { SetLive(false) }',
        'if (!deleteState.compareAndSwap(NOT_DELETED, DELETING)) { return }',
        'let managers = live.load().managers', 'managers[i].DeleteOwnFilesSignalSafe()'),
    'packages/driver/src/Driver.cj': ('TempFileManager.Open(driverOptions, false) ?? return false',
                                      'try (scope = session)'),
    'packages/driver/src/Tool.cj': (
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
