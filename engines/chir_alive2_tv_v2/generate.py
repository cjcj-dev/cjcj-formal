"""Compiler and z3py dependencies are isolated from offline replay."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import os
import re
import shutil
import subprocess
import z3

from abi import Inputs, Types, PREFIX
from chir import execute
from controls import CHIR, LLVM, SSA, LOOPS, change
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
    env['LD_LIBRARY_PATH'] = ':'.join([str(sdk / d) for d in
        ('runtime/lib/linux_x86_64_cjnative', 'lib/linux_x86_64_cjnative', 'tools/lib')]
        + [env.get('LD_LIBRARY_PATH', '')])
    assembler = sdk/'third_party/llvm/bin/llvm-as'

    def run(cmd, cwd=work, data=None):
        p = subprocess.run(cmd, cwd=cwd, env=env, input=data, text=True, timeout=12,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(p.returncode == 0, f'{cmd} exited {p.returncode}\n{p.stdout}')
        return p.stdout.strip()

    common = [str(compiler), 'corpus.cj', '-j', '2', '--output-type=staticlib', '--int-overflow', 'wrapping']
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
    promotion = [str(assembler.with_name('opt')), '-passes=mem2reg', '-S', 'final.ll', '-o', 'ssa.ll']
    shutil.copyfile(llvm, work/'final.ll')
    run(promotion)
    ssa = work/'ssa.ll'
    promoted = ssa.read_text()
    ssa_module = Module(promoted)
    index = symbols(pre.bodies)
    require(set(index) == set(names) and index == symbols(post.bodies) == symbols(module.functions),
            'different source, raw, opt or LLVM inventory')
    types = Types(pre)
    require(vars(types) == vars(Types(post)), 'type definition change')
    artifacts = output/'artifacts'
    artifacts.mkdir()
    for filename, path in [('raw.chir', raw), ('opt.chir', opt), ('final.ll', llvm), ('ssa.ll', ssa)]:
        (artifacts/(filename+'.gz')).write_bytes(gzip.compress(path.read_bytes(), 2, mtime=0))

    rows, layouts, queries = {}, {}, {}
    for stage in ('chir','llvm','ssa','controls'):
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
        for name, symbol in sorted(index.items()):
            f, g = pre.function(symbol), post.function(symbol)
            require(f.signature == g.signature, symbol)
            fn = module.functions[symbol]
            inputs = Inputs(types, f.signature, module, fn)
            layouts.update(inputs.layouts)
            if inputs.domain:
                require(domain.check(*inputs.domain) == z3.sat, f'empty input relation for {symbol}')
            a = execute(pre, f, inputs.cargs)
            b = execute(post, g, inputs.cargs)
            c = llvm_execution(module, fn, inputs)
            save('chir', name, a, b)
            save('llvm', name, b, c)
            rows[name] = dict(line=names[name], symbol=symbol, signature=f.signature,
                              raw=stats(a), opt=stats(b), llvm=stats(c),
                              raw_ops=Counter(i.op for i in f.instructions()),
                              opt_ops=Counter(i.op for i in g.instructions()),
                              llvm_invokes=fn[2].count('invoke void '),
                              llvm_landingpads=fn[2].count('landingpad token'),
                              calls=[i.extra for i in f.instructions() if i.op == 'Apply'])
            if name in LOOPS:
                promoted_fn = ssa_module.functions[symbol]
                phi_count = promoted_fn[2].count(' = phi ')
                require(phi_count and promoted_fn[:2] == fn[:2], ('loop promotion', symbol))
                loop = llvm_execution(ssa_module, promoted_fn, inputs)
                save('ssa', name, b, loop)
                rows[name].update(ssa=stats(loop), phi_count=phi_count)
            for key, rule in CHIR.items():
                if name == rule[0]:
                    mutant = post.function(symbol)
                    edit = change(mutant, rule)
                    save('chir', key, a, execute(post, mutant, inputs.cargs), edit)
            for key, (target, old, new) in (LLVM | SSA).items():
                if target != name:
                    continue
                stage, original, ir = ('ssa', promoted, ssa_module) if key in SSA else ('llvm', text, module)
                ret, params, body = ir.functions[symbol]
                require(body.count(old) == 1, (name, old))
                start = re.search(r'^define .*?' + re.escape(symbol) + r'\(.*\n', original, re.M).end()
                require(original.startswith(body, start), symbol)
                changed = body.replace(old, new)
                patched = original[:start] + changed + original[start+len(body):]
                checks.append(pool.submit(assemble, patched))
                result = llvm_execution(ir, (ret, params, changed), inputs)
                save(stage, key, b, result, dict(before=old, after=new, llvm_as='valid'))
        for check in checks:
            check.result()
    require(sum(bool(r['calls']) for r in rows.values()) >= 12, 'missing generic calls')
    require(sum(bool(r['llvm_landingpads']) for r in rows.values()) >= 9, 'missing handlers')
    return dict(compiler=run([compiler, '--version']), compiler_sha256=compiler_hash,
                commands={k: ['cjc', *cmd[1:]] for k, cmd in commands.items()},
                promotion=['opt', *promotion[1:]], z3_python=z3.get_version_string(),
                assembler=run([assembler, '--version']), functions=rows, layouts=layouts,
                dumps={'raw.chir':digest(raw), 'opt.chir':digest(opt), 'final.ll':digest(llvm), 'ssa.ll':digest(ssa)},
                queries=queries)
