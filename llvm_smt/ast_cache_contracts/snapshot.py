"""Record the AST hashers and the cache calculator that the queries model."""
import hashlib
import json
from pathlib import Path
import re
import sys


def extract(compiler):
    files = {}

    def read(path, *guards):
        data = (compiler / path).read_bytes()
        files[path] = hashlib.sha256(data).hexdigest()
        lines = [line for line in data.decode().splitlines() if not line.lstrip().startswith('//')]
        text = ' '.join(' '.join(lines).split())
        for guard in guards:
            if guard not in text:
                raise ValueError(f'{path}: missing {guard}')
        return text

    parse = 'packages/parse/src/'
    read(parse + 'ASTHasher.cj', 'return acc ^ (value + 0x9e3779b9u64 + (acc << 6) + (acc >> 2))')
    read(parse + 'ASTHasherCore.cj', 'HashPackage(pk, mode: NON_POSITION)',
         'CombineHash(node.isSome()) if (let Some(valueNode) <- node) { let _ = Hash(valueNode, mode: mode) }',
         'CombineHash(nodes.size) for (node in nodes) { let _ = Hash(node, mode: mode) }',
         'if (mode != NON_POSITION && needLineInfo) { CombineHash(pos) }')
    read(parse + 'ASTHasherNodes.cj', 'SuperHash(Int64(ASTKindIndex(node.astKind)), mode: mode)')
    nodes = read(parse + 'ASTHasherExpressions.cj')

    def operands(name):
        body = nodes.split(f'func {name}(')[1].split(' func ')[0]
        return re.findall(r'SuperHash\(re\.(\w+Expr), mode: mode\)', body), body

    bounds, body = operands('HashRangeExpr')
    if 'SuperHash(re.stepExpr, mode: mode) SuperHash(re.isClosed, mode: mode)' not in body:
        raise ValueError('HashRangeExpr: isClosed must follow the operands')
    resume, _ = operands('HashResumeExpr')
    cache = read('packages/incremental_compilation/src/ASTCacheCalculator.cj',
                 'var hash = ASTHasher.CombineHash(ASTHasher.HashSpecs(pkg), version)',
                 'hash = ASTHasher.CombineHash(hash, assembly)',
                 'result = ASTHasher.CombineHash(result, UInt64(enumDecl.constructors.size))',
                 'result = ASTHasher.CombineHash(result, UInt64(members.size))',
                 'memoizedFiles.removeIf({ path, _ => !paths.contains(path) })', 'memoizedFiles.clear()',
                 'for (entry in cached.collectedDecls) { entry.Restore() }')
    version = re.search(r'let version = SipHash\.GetHashValue\("([^"]+)"\)', cache)[1]
    return {'files': files, 'range': bounds, 'resume': resume, 'version': version}


if __name__ == '__main__':
    data = extract(Path(sys.argv[1]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != data:
            sys.exit('Source drift: review the AST cache contracts')
        print('snapshot matches')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
