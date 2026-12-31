"""Compile into fresh private directories and index the raw CHIR, before optimization."""
import hashlib
import re
import subprocess
import tempfile
from corpus import BASE, SELECTION, package_dir, compiler_args


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compile_package(p):
    cmd = compiler_args(p)
    with tempfile.TemporaryDirectory(dir=BASE, prefix='compile-'+p+'-') as work:
        from pathlib import Path
        log = BASE/'logs'/f'{p}.log'
        with log.open('wb') as out:
            result = subprocess.run(cmd, cwd=work, stdout=out, stderr=subprocess.STDOUT, timeout=240)
        if result.returncode:
            raise RuntimeError(f'{p} cjc exited {result.returncode}, see {log}')
        raw, = Path(work).glob('*_CHIR/0_AST_CHIR.chirtxt')
        dest = BASE/'dumps'/f'{p}.chirtxt'
        raw.replace(dest)
        print(f'compiled {p}', flush=True)
        return dest


def source(p, name, symbol):
    root = package_dir(p)
    files = [root] if root.is_file() else sorted(root.glob('*.cj'))
    if p in ('core','collection'):
        files = [root / ('range.cj' if p == 'core' else 'hash_map.cj')]
    matches = []
    decl = re.compile(r'\bfunc\s+'+name+r'\(')
    for file in files:
        if file.name.endswith('_test.cj'):
            continue
        lines = file.read_text().splitlines()
        for i, raw in enumerate(lines):
            sig = raw.split('//')[0]
            if not decl.search(sig) or '@local' in sig:
                continue
            if p == 'numeric' and name in ('countOnes','countZero'):
                if ('UInt64' if symbol.endswith('Hm') else 'UInt32') not in sig:
                    continue
            start = i
            while start and lines[start-1].strip().startswith('@'):
                start -= 1
            wrapping = '@OverflowWrapping' in '\n'.join(lines[start:i+1])
            depth = 0
            body = {}
            for j in range(i,len(lines)):
                s = lines[j].split('//')[0]
                body[j+1] = s
                depth += s.count('{') - s.count('}')
                if depth == 0 and '}' in s:
                    break
            matches.append((file, body, wrapping))
    if len(matches) != 1:
        raise ValueError((p,name,[(str(f), min(b)) for f,b,_ in matches]))
    return matches[0]


class Module:
    def __init__(self, p, path):
        self.key = p
        self.path = path
        raw = path.read_text()
        self.package = raw.splitlines()[1].removeprefix('package: ')
        if not raw.startswith('ToCHIRPhase: raw\n') or self.package != (
            {'core':'std.core','numeric':'std.math.numeric','collection':'std.collection',
             'utils':'cjcj::utils','sema':'cjcj::sema','chir':'cjcj::chir'}.get(
                 p, p if p in SELECTION else 'default')):
            raise ValueError(f'wrong dump for {p}: {raw[:80]}')
        self.globals = dict(re.findall(r'^global (\S+): .*? = (\S+)$',raw,re.M))
        self.enums = {t: re.findall(r'^  case (\S+):',cases,re.M)
                      for t,cases in re.findall(r'^enum (\S+)\n((?:  case .*\n)+)',raw,re.M)}
        self.defs = {}
        for m in re.finditer(r'^func (@\S+): .*? \{\n(?s:.*?)^\}',raw,re.M):
            self.defs[m[1]] = m[0]
        self.raw = raw
        self.constants = {}

    def selected(self):
        p = self.key
        for name in SELECTION.get(p,p).split():
            symbols = [s for s in self.defs if f'{len(name)}{name}H' in s]
            overload = p == 'numeric' and name in ('countZero','countOnes')
            if overload:
                symbols = [s for s in symbols if s.endswith(('Hm','Hj'))]
            if p == 'core':
                symbols = [s for s in symbols if '5RangeIlE' in s]
            if len(symbols) != (2 if overload else 1):
                raise ValueError((p,name,symbols))
            for s in symbols:
                yield name,s,source(p,name,s)

    def constant(self, symbol):
        """Only literal globals and straight-line constant initializers are accepted."""
        if symbol in self.constants:
            return self.constants[symbol]
        rhs = self.globals[symbol]
        if not rhs.startswith('@'):
            result = int(rhs)
        else:
            vals = {}
            result = None
            for line in self.defs[rhs].splitlines()[3:-2]:
                dst,typ,op,args = re.fullmatch(r'    (%\d+): (\S+) = (\w+)(.*)',line).groups()
                args = args.strip().split(', ')
                if op == 'Allocate' and typ == 'Ref<Unit>':
                    continue
                if op == 'Store' and args[1] == symbol:
                    result = vals[args[0]]
                    continue
                if op == 'Constant':
                    v = int(args[0])
                elif op == 'Load':
                    v = self.constant(args[0])
                elif op in ('LShift','Mul'):
                    a,b = (vals[k] for k in args)
                    if op == 'LShift' and not 0 <= b < int(re.search(r'\d+',typ)[0]):
                        raise ValueError(line)
                    v = a << b if op == 'LShift' else a*b
                else:
                    raise ValueError(line)
                vals[dst] = v
            if result is None:
                raise ValueError(symbol)
        self.constants[symbol] = result
        return result
