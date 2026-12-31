"""Read-only bindings to the algorithmic parts of cjcj. No compiler invocation."""
import argparse
import json
import os
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ALPHABET = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
# Independent oracle, in the same target order as the TLA+ table.
# Release key, architecture, kernel spelling, simple environment.
TARGETS = (
    ('linux-x64', 'x86_64', 'Linux', 'gnu'),
    ('linux-aarch64', 'aarch64', 'Linux', 'gnu'),
    ('darwin-arm64', 'aarch64', 'macOS', ''),
    ('darwin-x64', 'x86_64', 'macOS', ''),
    ('windows-x64', 'x86_64', 'Windows', 'gnu'),
    ('android-aarch64', 'aarch64', 'Linux', 'android'),
    ('ios-aarch64', 'aarch64', 'iOS', ''),
    ('ios-simulator-aarch64', 'aarch64', 'iOS', 'simulator'),
    ('ios-simulator-x86_64', 'x86_64', 'iOS', 'simulator'),
    ('ohos-aarch64', 'aarch64', 'Linux', 'ohos'),
    ('ohos-x86_64', 'x86_64', 'Linux', 'ohos'),
    ('wasm32-wasi', 'wasm32', 'WASI', ''),
    ('wasm32-wasip2', 'wasm32', 'WASI', ''),
    ('wasm32-wasip3', 'wasm32', 'WASI', ''),
    ('wasm32-js', 'wasm32', 'JS', ''),
)
FLAGS = ('debug', 'test', 'wasm', 'wasm_stack_switching', 'wasm32_wasi',
         'wasm32_wasip2', 'wasm32_wasip3', 'wasm32_js')


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cjcj', type=Path,
                        default=os.environ.get('CJCJ_ROOT', '/tmp/wt_cjcj_integrated'))
    return parser.parse_args().cjcj.resolve()


def section(s, start, stop):
    return s.split(start, 1)[1].split(stop, 1)[0]


class Sources:
    def __init__(self, root):
        self.files = {}
        self.paths = {}
        manifest = json.loads((HERE / 'anchors.json').read_text())
        require(manifest['repo'] == 'cjcj' and manifest['anchors'], 'empty anchors')
        for entry in manifest['anchors']:
            path = entry['file']
            s = (root / path).read_text(encoding='utf-8')
            key = Path(path).stem
            self.files[key], self.paths[key] = s, path
            for name in entry['symbols']:
                require(re.search(r'\b(?:func|class|struct|let|enum|const|prop)\s+' + name + r'\b', s),
                        f'{path} missing definition {name}')
            for pattern in entry.get('patterns', []):
                require(re.search(pattern, s), f'{path} model drift at {pattern}')
        self.std = dict(re.findall(r'case "(std\.[^"]+)" => "(..)"', self['StdPkg']))
        self.primitive = dict(re.findall(r'case TypeKind\.(\w+) => "(\w+)"', self['MangleUtils']))
        tags = dict(re.findall(r'let MANGLE_(\w+): String = "([^"]+)"', self['MangleUtils']))
        for key, value in dict(CANGJIE_PREFIX='_C', NESTED_PREFIX='N', SUFFIX='E',
                               FILE_ID_PREFIX='U', TYPE_STRUCT_PREFIX='R', TYPE_CLASS_PREFIX='C',
                               TYPE_ENUM_PREFIX='N', FUNC_PARAM_TYPE_PREFIX='H', VOID_TY_SUFFIX='v',
                               COUNT_PREFIX='K', LAMBDA_PREFIX='L', EXTEND_PREFIX='X',
                               GENERIC_PREFIX='I', GENERIC_TYPE_PREFIX='G', COMPRESSED_PREFIX='Y',
                               GENERAL_FUNC_PREFIX='F0', CFUNC_PREFIX='FC', WILDCARD_PREFIX='_',
                               VARRAY_PREFIX='V', POINTER_PREFIX='P', TUPLE_PREFIX='T',
                               TYPE_ARRAY_PREFIX='A').items():
            require(tags[key] == value, f'MANGLE_{key}')
        require(len(set(self.std.values())) == len(self.std) == 67, 'std package codebook')
        require(len(set(self.primitive.values())) == len(self.primitive) == 17, 'primitive codebook')
        for key in ('MangleUtils', 'Compression', 'DeCompression', 'Demangler'):
            require(ALPHABET in self[key], key + ' base62')
        self.when_tables()

    def __getitem__(self, key):
        return self.files[key]

    def location(self, key, fragment):
        s = self[key]
        require(s.count(fragment) == 1, f'expected one source site for {fragment}')
        return self.paths[key] + ':' + str(1 + s.count('\n', 0, s.index(fragment)))

    def when_tables(self):
        platforms = self['platforms']
        hosts = re.findall(r"\['([^']+)'", section(platforms, 'const hosts = [', '];'))
        cross = re.findall(r"'([^']+)':", section(platforms, 'const crossTuples = {', '};'))
        wasm = re.findall(r"'([^']+)'", section(platforms, 'const WASM_TARGETS =', ');'))
        require(set(hosts + cross) == {t[0] for t in TARGETS}
                and wasm == [t[0] for t in TARGETS[11:]], 'SDK target set changed')
        cc, tables = self['ConditionalCompilation'], self['ConditionalCompilationTables']
        names = dict(re.findall(r'let (\w+_STR): String = "(\w+)"', cc))
        keys = re.findall(r'\b\w+_STR\b', section(tables, 'let TARGET_CONDITION:', ']'))
        cache = re.findall(r'builtinConditionCache.add\((\w+_STR),', cc)
        ops = {names[k]: re.findall(r'TokenKind\.(\w+)', body)
               for k, body in re.findall(r'\((\w+_STR), \[([^\]]*)\]', section(
                   tables, 'let CONDITION_OP:', 'let CONDITION_VALUES:'))}
        self.values = {names[k]: re.findall(r'"([^"]*)"', body)
                       for k, body in re.findall(r'\((\w+_STR), \[([^\]]*)\]', tables)
                       if '"' in body}
        require(sorted(keys) == sorted(cache) == sorted(names) and len(names) == 13
                and set(names.values()) == set(ops) == set(FLAGS) | set(self.values) | {'cjc_version'},
                'predicate coverage')
        require(set(self.values) == {'os', 'arch', 'backend', 'env'}, 'comparison keys')
        for key, values in ops.items():
            expected = [] if key in FLAGS else ['EQUAL', 'NOTEQ']
            if key == 'cjc_version':
                expected += ['GT', 'LT', 'GE', 'LE']
            require(sorted(values) == sorted(expected), 'operators ' + key)
        require('feature' not in names.values(), 'feature must be user-defined')
        triple = self['Triple']
        def cases(enum):
            return dict(re.findall(r'case ' + enum + r'\.(\w+) => "([^"]*)"', triple))
        arch, env = cases('ArchType'), cases('EnvironmentType')
        os_names = {}
        for lhs, literal in re.findall(r'case (OSType\.[^\n]+?) => return "(\w+)"', cc):
            for name in re.findall(r'OSType\.(\w+)', lhs):
                os_names[name] = literal
        self.rows = []
        for target, _, _, _ in TARGETS:
            family, suffix = target.split('-', 1)
            a = 'WASM32' if family == 'wasm32' else (
                'X86_64' if suffix.endswith(('x64', 'x86_64')) else 'AARCH64')
            os_key = suffix.upper() if a == 'WASM32' else (
                'LINUX' if family in ('android', 'ohos') else family.upper())
            e = {'windows': 'GNU', 'linux': 'GNU', 'android': 'ANDROID', 'ohos': 'OHOS'}.get(
                family, 'SIMULATOR' if 'simulator' in target else 'NOT_AVAILABLE')
            self.rows.append(dict(arch=arch[a], os=os_names[os_key], env=env[e],
                                  backend=cases('BackendType')['CJNATIVE'], wasm=a == 'WASM32',
                                  wasm32_wasi=os_key in ('WASI', 'WASIP2', 'WASIP3'),
                                  wasm32_wasip2=os_key == 'WASIP2', wasm32_wasip3=os_key == 'WASIP3',
                                  wasm32_js=os_key == 'JS'))


def judge(row, key, rhs):
    if key == 'os' and rhs in ('Android', 'OHOS'):
        key, rhs = 'env', rhs.lower()
    if key == 'backend' and rhs == 'cjcj':
        rhs = 'cjnative'
    if key not in row:
        raise ValueError('missing condition')
    return row[key] == rhs
