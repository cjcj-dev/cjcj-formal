"""Read the existing positive-control matrix without invoking any suite's main."""
from dataclasses import dataclass
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parents[1]


def pinned(formal, key, repo, prefix, override):
    if override:
        return override.resolve()
    sha = json.loads((formal / 'pins.json').read_text())['repos'][key]['sha']
    out = HERE / '.sources' / sha
    if not (out / '.ready').exists():
        out.mkdir(parents=True, exist_ok=True)
        archive = subprocess.check_output(['git', '-C', formal.parent / repo, 'archive', sha, prefix])
        subprocess.run(['tar', '-xf', '-', '-C', out], input=archive, check=True)
        (out / '.ready').touch()
    return out


@dataclass
class Build:
    source: Path
    flags: list
    cases: list
    native: tuple = ()
    forbidden: tuple = ()

    @property
    def name(self):
        return self.source.parent.name + '/' + self.source.name


def matrix(formal, stdlib, stdx, work):
    root = formal / 'cbmc'
    roots = dict(stdlib=stdlib, stdx=stdx)
    base = runpy.run_path(str(root / 'run_cbmc.py'))
    for s in base['HARNESSES']:
        yield Build(root / 'harnesses' / s.source, base['build_include_flags'](s, stdx, stdlib),
                    [(s.unwind, [])], s.extra_cflags)
    for script in sorted(root.glob('*/run_cbmc*.py')):
        d = script.parent
        suite = d.name
        if suite == 'std_ast_macro_host_c':
            # Snapshot-backed suite outside the 46-source harness_*.c matrix.
            continue
        m = SimpleNamespace(**runpy.run_path(str(script)))
        if suite == 'binary_parsers':
            for filename, spec in m.SUITE.items():
                yield Build(d / filename, [], [(spec['unwind'], [f'-DONLY={k}']) for k in spec['cbmc']])
        elif suite == 'cjcj_runtime_c_abi':
            yield Build(d / 'harness_rt_c_abi.c', ['-DMUTANT=0'], [(4, [])])
        elif suite.startswith('stdlib_'):
            ctx = SimpleNamespace(root=stdlib, stdlib=stdlib, roots=roots)
            for s in m.HARNESSES:
                args = ['--no-malloc-may-fail'] if '--no-malloc-may-fail' in m.CBMC_FLAGS else []
                cases = [(u, args + ([] if c is None else [f'-DCBMC_CASE={c}', f'-DCBMC_SHAPE={n}']))
                         for c, u, n in s.proofs]
                yield Build(d / s.source, m.Suite.flags(ctx, s, None), cases,
                            forbidden=tuple(getattr(m, 'FORBIDDEN', ())))
        else:
            if suite == 'stdx_crypto':
                m.write_vectors(work / 'vectors.inc')
            for s in m.SPECS:
                native = getattr(s, 'cflags', ())
                if suite == 'ext':
                    repo, path = m.SOURCES[s.source]
                    flags = [f'-I{m.COMMON}', f'-I{d}', f'-D{s.source}="{roots[repo]/path}"', *s.defines]
                elif suite == 'stdx_crypto_compress_c':
                    flags = m.flags_for(s, stdx, d / s.stubs if s.stubs else None)
                else:
                    flags = m.flags_for(s, stdx)
                if suite == 'stdx_crypto':
                    native = (f'-DSC_VECTORS="{work / "vectors.inc"}"',)
                if suite.startswith('ext'):
                    cases = [(s.unwind, [f'-DEXT_LEN={n}']) for n in s.lengths] or [(s.unwind, [])]
                else:
                    p = 'SC' if suite in ('stdx_crypto', 'stdx_fuzz_net_c') else 'TK'
                    cases = [(u, [f'-D{p}_CASE={c}', f'-D{p}_LEN={n}', *getattr(s, 'cbmc_args', ())])
                             for c, n, u in s.jobs]
                yield Build(d / s.harness, flags, cases, native)
