#!/usr/bin/env python3
"""Optional slow native rebuild and evidence comparison, separate from the fast checks."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
from source_tree import HERE, DEFAULT, PIN, git, hashes, snapshot

DEPS = ('basic utils lex option ast parse flatbuffers conditional_compilation modules '
        'macro_pkg meta_transformation mangle sema chir codegen incremental_compilation frontend')
SDK = Path('/root/verify_each_work/sdk')
FRONT = Path('/tmp/wt_cjcj_integrated')


def build(root, work, run, sdk, front):
    paths = [str(front/'target/release'/(pkg+'@cjcj')) for pkg in DEPS.split()]
    native = front/'runtime_shim'
    link = ' '.join(str(native/p) for p in
                    ('cjc_runtime_config.o', 'cjselfhost_llvmshim.o', 'libcjselfhost_support.a'))
    link += ' ' + str(sdk/'third_party/llvm/lib/libLLVM.so.23.1') + ' -lstdc++'
    for tool, pkg in [('cjfmt', 'cjfmt'), ('cjlint', 'cjlint'), ('cjtrace-recover', 'trace')]:
        print('Building', tool, flush=True)
        base = work/pkg
        base.mkdir()
        names = git(root, 'ls-tree', '-r', '--name-only', PIN, 'packages/'+tool+'/src',
                    'packages/'+tool+'/config').decode().splitlines()
        for path in names:
            if not path.endswith(('.cj', '.json', '.toml')):
                continue
            dest = base/Path(path).relative_to('packages/'+tool)
            dest.parent.mkdir(exist_ok=True, parents=True)
            prelude = b'package trace\n' if pkg == 'trace' else b''
            dest.write_bytes(prelude + git(root, 'show', PIN+':'+path))
        (base/'cjpm.toml').write_text(f'''[package]
name = "{pkg}"
version = "1.3.0"
cjc-version = "1.1.0"
output-type = "executable"
src-dir = "src"
compile-option = "-O0"
link-option = "{link}"
[target.x86_64-unknown-linux-gnu.bin-dependencies]
path-option = {json.dumps(paths)}
''')
        run('cjpm', 'build', '-j2', cwd=base)
        (base/'bin').mkdir()
        shutil.copy(base/'target/release/bin/main', base/'bin'/pkg)


def aggregate(work, run, files, root):
    test = work/'test'
    test.mkdir()
    for name in ('hprof', 'elf', 'cli', 'report', 'i18n'):
        path = 'packages/cjprof/src/'+name+'.cj'
        (test/(name+'.cj')).write_bytes(git(root, 'show', PIN+':'+path))

    def lines(src, start, end):
        text = git(root, 'show', PIN+':packages/'+src+'.cj').decode()
        return ''.join(text.splitlines(keepends=True)[start-1:end])

    cov = 'cjcov/src/core/parsecov'
    body = 'package cjprof\nimport std.collection.*\nimport std.convert.*\nimport std.math.*\nimport std.sort.sort\n'
    body += ''.join(lines(cov, l, h) for l, h in [(25, 72), (105, 118), (199, 234), (348, 423), (498, 554)])
    body += lines('cjcov/src/util/common', 160, 162)
    body += lines('cjprof/src/analysis', 8, 17) + lines('cjprof/src/cache', 15, 21)
    (test/'probe.cj').write_text(body + files['aggregation_probe.cj'])
    run('cjc', '-p', 'test', '-o', 'probe', '-lstdc++')
    header = bytearray(64)
    header[:6] = b'\x7fELF\x02\x01'
    header[58] = 64
    (work/'stub.elf').write_bytes(header)
    return run('./probe').stdout


def observe(work, run, files):
    def write(name, data):
        p = work/name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(data)

    write('config/cjlint_rule_list.json', '{"RuleList":["G.TST.01","G.TST.02","G.TST.03"]}')
    write('src/demo_test.cj', files['lint_cases.cj'])

    def lint(src, report, *flags):
        r = run('cjlint/bin/cjlint', '-f', src, '-c', '.', '-o', report, *flags, ok=(0, 1))
        rows = json.loads((work/report).read_text())
        diagnostics = [[d['description'].split(':')[0], re.findall("'([^']+)'", d['description'])[-1]]
                       for d in rows]
        return dict(rc=r.returncode, rows=diagnostics, summary=r.stderr.strip())

    data = {'lint': lint('src', 'old.json'),
            'empty': lint('src', 'empty.json', '--baseline', ''),
            'same': lint('src', 'same.json', '--ratchet-diff=old.json')}
    write('src/demo_test.cj', 'sleep(Duration.second)\n    sleep(Duration.second)'.join(
          files['lint_cases.cj'].rsplit('sleep(Duration.second)', 1)))
    data['duplicate'] = lint('src', 'new.json', '--baseline=old.json')
    moved = '@Test\nfunc moved(): Unit {}\n'
    write('one/x_test.cj', 'package one\n'+moved)
    write('two/x_test.cj', 'package two\n')
    data['before'] = lint('one two', 'roots.json')
    write('one/x_test.cj', 'package one\n')
    write('two/x_test.cj', 'package two\n'+moved)
    data['current'] = lint('one two', 'current.json')
    data['moved'] = lint('one two', 'moved.json', '--baseline', 'roots.json')
    write('old/sub/x_test.cj', moved)
    write('new/x_test.cj', moved)
    data['sub'] = lint('old', 'sub.json')
    data['suffix'] = lint('new', 'suffix.json', '--ratchet-diff', 'sub.json')
    directive = 'dual/moved_test.cj'
    write(directive, '@Test\nfunc withDirective(): Unit { sleep(Duration.second) } // cjlint-ignore !G.TST.02\n')
    data['directive_before'] = lint('dual', 'before_fmt.json')
    run('cjfmt/bin/cjfmt', '-f', directive)
    data['formatted_directive'] = (work/directive).read_text()
    data['directive_after'] = lint('dual', 'after_fmt.json')
    data['fmt'] = {}
    for key, src, width in [
        ('unstable', 'func f(a:Int64,b:Int64):Int64{a+b}\n', 20),
        ('interp', 'main(){let s="""\n  ${3+4 // foo\n}\n"""\nprintln(s)}\n', 120),
        ('list', 'main(){println(7 // hi\n)}\n', 120),
        ('modal', 'func modal(value:Int64 @local!):Int64 @local? { value }\n', 120),
        ('multi', 'main(){let s="""\n  ${let a=3\nlet b=4\na+b}\n"""\nprintln(s)}\n', 32),
        ('region', 'main() {\nprintln(1)\nprintln(2)\n}\n', 120),
        ('nested', 'main(){/* outer /* inner */ end */println(7)}\n', 120)]:
        write('case.cj', src)
        write('width.toml', f'linelimitLength = {width}\n')
        record = dict(input=src, width=width)
        for name in ['first', 'second']:
            extra = ['-l', '2:2'] if key == 'region' else []
            r = run('cjfmt/bin/cjfmt', '-f', 'case.cj', '-c', 'width.toml', *extra)
            if 'original source retained' in r.stdout and 'formatted source failed to parse' not in r.stdout:
                raise AssertionError(r.stdout)
            record[name] = (work/'case.cj').read_text()
            record[name+'_fallback'] = 'original source retained' in r.stdout
        data['fmt'][key] = record
    mapping = 'foo a file.cj\nbar _b file.cj\nuser.main rt file.cj\n'
    trace = ('at a(SOURCE:0)\nat _b(SOURCE:0)\nat a(my file.cj:4)\n'
             'at a(SOURCE:0)\rat a(SOURCE:0)\nat rt(SOURCE:0)\nmessage\n')
    write('mapping', mapping)
    write('stack', trace)
    data['trace'] = dict(mapping=mapping, input=trace,
                         output=run('trace/bin/trace', '-m', 'mapping', '-f', 'stack').stdout)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tools', type=Path, default=os.environ.get('TOOLS_ROOT') or DEFAULT)
    parser.add_argument('--sdk', type=Path, default=SDK)
    parser.add_argument('--frontend', type=Path, default=FRONT)
    parser.add_argument('--record', action='store_true', help='replace native.json after a successful run')
    args = parser.parse_args()
    root = args.tools.resolve()
    sdk, front = args.sdk.resolve(), args.frontend.resolve()
    files = snapshot(root)
    for path in files:
        if files[path].encode() != git(root, 'show', PIN+':'+path):
            raise ValueError('native build requires clean pinned inputs')
    for name in ('lint_cases.cj', 'aggregation_probe.cj', 'replay_native.py'):
        files[name] = (HERE/name).read_text()
    result = dict(commit=PIN, sha256=hashes(files))
    with tempfile.TemporaryDirectory(dir=HERE, prefix='.native-') as temp:
        work = Path(temp)
        env = dict(os.environ, HOME=temp, TMPDIR=temp, CJPM_CONFIG=temp+'/cache',
                   CANGJIE_HOME=str(sdk), LANG='C', LC_ALL='C',
                   PATH=f'{sdk}/bin:{sdk}/tools/bin:/usr/bin:/bin',
                   LD_LIBRARY_PATH=f'{sdk}/runtime/lib/linux_x86_64_cjnative:{sdk}/tools/lib:{sdk}/third_party/llvm/lib')

        def run(*argv, cwd=work, ok=(0,)):
            p = subprocess.run(['bwrap', '--ro-bind', '/', '/', '--bind', temp, temp,
                                '--dev', '/dev', '--proc', '/proc', '--', *argv],
                               text=True, capture_output=True, env=env, cwd=cwd, timeout=180)
            if p.returncode not in ok:
                raise RuntimeError(f'{argv}: {p.returncode}\n{p.stdout[-1800:]}\n{p.stderr[-1800:]}')
            return p

        build(root, work, run, sdk, front)
        result.update(observe(work, run, files))
        result['aggregate'] = aggregate(work, run, files, root)
    dest = HERE/'native.json'
    if args.record:
        dest.write_text(json.dumps(result, indent=2)+'\n')
    elif json.loads(dest.read_text()) != result:
        raise AssertionError('native evidence changed')
    print('Native evidence', 'recorded' if args.record else 'reproduced')


if __name__ == '__main__':
    main()
