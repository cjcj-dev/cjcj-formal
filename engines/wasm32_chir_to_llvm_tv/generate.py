"""Compiler and z3py dependencies are isolated from offline replay."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import os
import platform
import re
import subprocess
import z3

from contracts import CONTAINS, HASHER, STRING
from probe import Probe
from abi import Inputs, Types, PREFIX
from chir import execute
from controls import CLOSURES, HELPER, MUTANTS
from llvm_ir import LLVM as Module, llvm_execution, require
from proof import obligation
from wire import Package


def symbols(symbols):
    result = {}
    for s in symbols:
        m = re.fullmatch(PREFIX + r'(\d+)(\w+)', s)
        if m:
            n = int(m[1])
            if m[2][n:].startswith('H'):
                name = m[2][:n]
                require(name not in result, name)
                result[name] = s
    return result


def generate(work, output, source, names, sdk, compiler, digest):
    env = dict(os.environ, CANGJIE_HOME=str(sdk), TMPDIR=str(work))
    env['PATH'] = f"{sdk}/bin:{sdk}/tools/bin:" + env['PATH']
    host = f'{platform.system().lower()}_{platform.machine()}_cjnative'
    env['LD_LIBRARY_PATH'] = os.pathsep.join([str(sdk / d) for d in
        (f'runtime/lib/{host}', f'lib/{host}', 'tools/lib')]
        + [env.get('LD_LIBRARY_PATH', '')])
    assembler = sdk/'third_party/llvm/bin/llvm-as'

    def run(cmd, cwd=work, data=None):
        p = subprocess.run(cmd, cwd=cwd, env=env, input=data, text=True, timeout=180,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(p.returncode == 0, f'{cmd} exited {p.returncode}\n{p.stdout}')
        return p.stdout.strip()

    common = [str(compiler), 'corpus.cj', '--target=wasm32-js', '-j', '2', '--output-type=staticlib', '--int-overflow', 'wrapping']
    commands = {
        'raw': common + ['-O0', '--emit-chir=raw', '-o', 'corpus.chir'],
        'opt': common + ['-O2', '--emit-chir=opt', '-o', 'corpus.chir'],
        'llvm': common + ['-O2', '--dump-ir', '--apc-split-num', '1'],
    }
    compiler_hash = digest(compiler)

    def build(key):
        cwd = work/key
        cwd.mkdir()
        (cwd/'corpus.cj').write_bytes(source)
        run(commands[key], cwd)
        if key == 'llvm':
            path, = (cwd/'corpus_IR/0_FinalizedIR').glob('*.ll')
            run([assembler, path, '-o', os.devnull])
            return path
        return cwd/'corpus.chir'

    with ThreadPoolExecutor(max_workers=3) as pool:
        raw, opt, llvm = pool.map(build, commands)
    require(compiler_hash == digest(compiler), 'compiler changed during build')
    pre, post = Package(raw), Package(opt)
    require((pre.phase, post.phase, pre.name, post.name) == (0, 1, 'corpus', 'corpus'), 'phase/package')
    text = llvm.read_text()
    module = Module(text)
    index = symbols(post.bodies)
    require(set(index) == set(names) and index == symbols(pre.bodies) == symbols(module.functions),
            'different source, raw, opt or LLVM inventory')
    types = Types(post)
    layouts = {}
    require(types.fields[STRING][1] == [('myData','Ref<RawArray<UInt8>>'), ('start','UInt32'), ('length','UInt32')]
            and types.fields[HASHER][1] == [('res','Int64')], 'stdlib fields')
    for ty in (HASHER, STRING, '@_CNat6OptionIG_E<Int32>'):
        types.layout(ty, module, layouts)
    artifacts = output/'artifacts'
    artifacts.mkdir()
    dumps = {}
    for filename, path in [('raw.chir', raw), ('opt.chir', opt), ('final.ll', llvm)]:
        dumps[filename] = digest(path)
        (artifacts/(filename+'.gz')).write_bytes(gzip.compress(path.read_bytes(), 2, mtime=0))

    rows, queries = {}, {}
    for stage in ('llvm','closures','library','controls'):
        (output/'smt2'/stage).mkdir(parents=True)

    def save(stage, key, a, b, edit=None):
        folder = 'controls' if edit else stage
        path = output/'smt2'/folder/(key+'.smt2')
        label = f'{stage} {symbol} {key}'
        path.write_text(obligation(inputs, a, b, f.signature[-1], label, bool(edit)))
        row = dict(function=name, stage=stage, sha256=digest(path),
                   expected='sat' if edit else 'unsat')
        if edit:
            row['mutation'] = edit
        queries[path.relative_to(output).as_posix()] = row

    def stats(t):
        return dict(blocks_visited=len(t.seen), paths=len(t.ends),
                    max_visits=max((max(Counter(e.path).values()) for e in t.ends), default=0))

    def assemble(patched):
        run([assembler, '-', '-o', os.devnull], data=patched)

    with ThreadPoolExecutor(max_workers=4) as pool:
        checks = []
        domain = z3.Solver()
        for name, symbol in sorted((index | {HELPER: CONTAINS}).items()):
            f = post.function(symbol)
            fn = module.functions[symbol]
            stage = 'library' if name == HELPER else 'llvm'
            probe = Probe(post, f.signature, module, fn) if name == HELPER else None
            inputs = probe or Inputs(types, f.signature, module, fn)
            layouts.update(inputs.layouts)
            if inputs.domain:
                require(domain.check(*inputs.domain) == z3.sat, f'empty input relation for {symbol}')
            a = execute(post, f, inputs.cargs, probe=probe)
            b = llvm_execution(module, fn, inputs)
            save(stage, name, a, b)
            row = dict(symbol=symbol, signature=f.signature, opt=stats(a), llvm=stats(b),
                       opt_ops=Counter(i.op for i in f.instructions()),
                       llvm_invokes=fn[2].count('invoke void '),
                       llvm_landingpads=fn[2].count('landingpad token'),
                       calls=[i.extra for i in f.instructions() if i.op == 'Apply'])
            if name == HELPER:
                library = row
            else:
                rows[name] = row
                row['line'] = names[name]
            if name in CLOSURES:
                g = pre.function(symbol)
                require(g.signature == f.signature and any(i.op == 'Lambda' for i in g.instructions()), symbol)
                raw_trace = execute(pre, g, inputs.cargs)
                save('closures', name, raw_trace, b)
                row['raw'] = stats(raw_trace)
                row['raw_ops'] = Counter(i.op for i in g.instructions())
            for key, (target, old, new) in MUTANTS.items():
                if target != name:
                    continue
                ret, params, body = fn
                require(body.count(old) == 1, (name, old))
                start = re.search(r'^define .*?' + re.escape(symbol) + r'\(.*\n', text, re.M).end()
                require(text.startswith(body, start), symbol)
                changed = body.replace(old, new)
                patched = text[:start] + changed + text[start+len(body):]
                checks.append(pool.submit(assemble, patched))
                result = llvm_execution(module, (ret, params, changed), inputs)
                save(stage, key, a, result, dict(before=old, after=new, llvm_as='valid'))
        for check in checks:
            check.result()
    require(sum(bool(r['llvm_landingpads']) for r in rows.values()) >= 5, 'missing handlers')
    require(compiler_hash == digest(compiler), 'compiler changed during validation')
    version = run([compiler, '--version']).splitlines()
    return dict(compiler=version[0], host=version[1:], compiler_sha256=compiler_hash,
                target='wasm32-js', triple=module.triple, datalayout=module.layout_string,
                commands={k:['cjc', *cmd[1:]] for k,cmd in commands.items()},
                z3_python=z3.get_version_string(), assembler=run([assembler, '--version']),
                functions=rows, library=library, layouts=layouts, dumps=dumps, queries=queries)
