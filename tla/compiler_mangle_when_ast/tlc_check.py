"""Run TLC in disposable subdirectories, keeping JVM writes local."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from compiler_model import HERE, require


def command():
    bundle = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = os.environ.get('JAVA') or shutil.which('java')
    if not java and os.getenv('JAVA_HOME'):
        java = str(Path(os.environ['JAVA_HOME']) / 'bin/java')
    trusted = (bundle.is_dir() and not bundle.is_symlink()
               and bundle.stat().st_uid == os.getuid() and not bundle.stat().st_mode & 0o022)
    if not java and trusted:
        java = str(bundle / 'jre/bin/java')
    jar = os.environ.get('TLA2TOOLS_JAR') or os.environ.get('TLA_TOOLS_JAR') or os.environ.get('TLC_JAR')
    jars = [Path(jar)] if jar else [HERE/'tla2tools.jar', Path('/usr/share/java/tla2tools.jar'),
                                   Path('/usr/local/lib/tla2tools.jar'), Path('/opt/tla2tools.jar')]
    if not jar and trusted:
        jars.append(bundle / 'tla2tools.jar')
    for candidate in jars:
        if java and shutil.which(java) and candidate.is_file():
            return [str(Path(shutil.which(java)).resolve()), '-XX:+UseParallelGC', '-Xmx384m',
                    '-cp', str(candidate.resolve()), 'tlc2.TLC']
    if jar:
        raise RuntimeError('Explicit TLC jar requires Java and a readable jar')
    if shutil.which('tlc'):
        return [shutil.which('tlc')]


def tlc(expected):
    cmd = command()
    if not cmd:
        print('[SKIP] TLC unavailable, set JAVA and TLA2TOOLS_JAR')
        return
    deadline = time.monotonic()+180
    for fault in ('none', 'EOF', 'backref', 'profile', 'column', 'alias'):
        with tempfile.TemporaryDirectory(dir=HERE) as td:
            shutil.copyfile(HERE/'MangleWhenModel.tla', Path(td)/'MangleWhenModel.tla')
            cfg = (HERE/'MangleWhenModel.cfg').read_text().replace('"none"', f'"{fault}"')
            (Path(td)/'MangleWhenModel.cfg').write_text(cfg)
            options = f'-XX:-UsePerfData -Djava.io.tmpdir={td} -Duser.home={td}'
            proc = subprocess.run(cmd + ['-workers', '1', '-nowarning', '-config',
                                         'MangleWhenModel.cfg', 'MangleWhenModel.tla'],
                                  cwd=td, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=max(0.1,deadline-time.monotonic()),
                                  env=dict(os.environ, HOME=td, TMPDIR=td, JAVA_TOOL_OPTIONS=options))
            if fault!='none':
                require(proc.returncode!=0 and 'Invariant Safety is violated' in proc.stdout,
                        f'TLC {fault} expected a Safety counterexample\n'+proc.stdout[-1600:])
                continue
            count = re.search(r'([\d,]+) distinct states found, 0 states left', proc.stdout)
            require(proc.returncode==0 and 'No error has been found' in proc.stdout and count,
                    proc.stdout[-2500:])
            states = int(count[1].replace(',',''))
            require(states==expected, f'TLC {states} vs BFS {expected}')
    print(f'[PASS] TLC Safety, {states} distinct states match BFS, 5 invariant counterexamples on mutants')
