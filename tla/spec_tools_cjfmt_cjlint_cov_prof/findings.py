"""Compare native observations with fixture-specific oracles. Locate each cause in source."""
from collections import Counter
import re
from bfs import require

LINT = 'cjlint/TestQualityRules'
RATCHET = 'cjlint/RatchetDiff'
LAYOUT = 'cjfmt/Layout'
COV = 'cjcov/core/parsecov'
ELF = 'cjprof/elf'
TRACE = 'cjtrace-recover/cjtrace-recover'


def audit(files, evidence):
    reports = []

    def source(which):
        pkg, tail = which.split('/', 1)
        return f'packages/{pkg}/src/{tail}.cj'

    def finding(condition, kind, which, marker, explanation):
        path = source(which)
        lines = [i for i, line in enumerate(files[path].splitlines(), 1) if marker in line]
        require(len(lines) == 1, f'{path} ambiguous evidence marker {marker} at {lines}')
        if condition:
            reports.append(f'[FIND-{kind}] {path}:{lines[0]} {explanation}')

    # Each fixture has at most one desired diagnostic. Compare multisets so
    # a wrong rule is visible as BOTH a false alarm and a missing diagnostic.
    reasons = {
        'dormant': ('if ((node as FuncDecl).isSome()) { return VisitAction.SKIP_CHILDREN }',
                    'the only assertion is inside a lambda that is never invoked'),
        'deadSleep': ('findings.add(Finding(entry.filePath, call.begin, call.end,',
                      'the sleep belongs to an uncalled local function'),
        'siblings': ('if (let Some(locals) <- localByFn.get(fn))',
                     'outer() calls asserting sibling inner() in the enclosing scope'),
        'breaks': ('if ((node as JumpExpr).isSome())',
                   'break can bypass the assertion in a one-iteration for loop'),
        'shadow': ('return isAssertionCallName(name)',
                   'user-defined assertTrue(String) only prints'),
        'emptyOverload': ('if (let Some(ids) <- byScopeAndName.get("::${name}"))',
                          'verify() borrows a check from the one-argument overload'),
        'checkedOverload': ('if (let Some(ids) <- byScopeAndName.get("::${name}"))',
                            'verify(1) is unconditional but the zero-argument overload dilutes mustCheck')
    }
    expected = Counter((f'G.TST.0{r}', fn) for fn, r in [
        ('dormant', 1), ('breaks', 3), ('emptyOverload', 1), ('shadow', 1),
        ('noAssert', 1), ('sleepy', 2)])
    actual = Counter(map(tuple, evidence['lint']['rows']))
    require(evidence['lint']['rc'] == 0 and actual['G.TST.01', 'noAssert'] == 1 and
            actual['G.TST.02', 'sleepy'] == 1, 'lint controls failed')
    for delta, kind, action in ((expected-actual, 'UNSOUND', 'missed'), (actual-expected, 'FP', 'spurious')):
        for rule, fn in delta.elements():
            marker, reason = reasons[fn]
            finding(True, kind, LINT, marker, f'{action} {rule} in {fn}(), {reason}')

    same, dup = evidence['same'], evidence['duplicate']
    require(same['rc'] == 0 and same['rows'] == [] and 'new=0, resolved=0' in same['summary']
            and dup['rc'] == 1 and dup['rows'] == [['G.TST.02', 'sleepy']]
            and 'new=1, resolved=0' in dup['summary'], 'native credit controls failed')
    for name in ('before', 'current', 'sub'):
        require(evidence[name]['rows'] == [['G.TST.01', 'moved']], name)
    for name, marker, reason in [
        ('moved', 'return path[withSlash.size..]', 'one/x_test.cj pays for a new test in two/x_test.cj'),
        ('suffix', 'if (count == 1) { return matched }', 'old/sub/x_test.cj pays for new/x_test.cj across checkouts')]:
        # One resolved and one new row, despite the same rule and description.
        result = evidence[name]
        finding(result['rc'] == 0 and not result['rows'] and 'new=0, resolved=0' in result['summary'],
                'UNSOUND', RATCHET, marker, reason+' (expected new=1 resolved=1, got 0/0)')
    finding(evidence['empty']['rc'] == 0 and evidence['empty']['rows'] == evidence['lint']['rows'],
            'UNSOUND', 'cjlint/Main', 'case "--ratchet-diff" | "--baseline" =>',
            'separate empty --baseline argument silently disables gating, unlike --baseline=')

    directive = ['G.TST.02', 'withDirective']
    finding(directive not in evidence['directive_before']['rows'] and
            directive in evidence['directive_after']['rows'] and
            '\n} // cjlint-ignore !G.TST.02' in evidence['formatted_directive'],
            'UNSOUND', 'cjfmt/Frontend', 'commentsBefore[i] != commentsAfter[i]',
            'sameProgram accepts moving sleep off its cjlint-ignore line, re-enabling G.TST.02')
    fmt = evidence['fmt']
    for key, part in [('modal', 'Int64 @local!): Int64 @local?'), ('multi', '${\n      let a = 3'),
                      ('nested', '/* outer /* inner */ end */'), ('region', '\n    println(1)\nprintln(2)\n')]:
        f = fmt[key]
        require(not f['first_fallback'] and not f['second_fallback'] and f['first'] == f['second']
                and part in f['first'] and f['first'] != f['input'], f'formatter control {key}')
    unstable = fmt['unstable']
    finding(unstable['first'] != unstable['second'], 'UNSOUND', 'cjfmt/Frontend',
            'if (params.params.size >= 2 &&', 'width 20, f(a:Int64,b:Int64) gains a newline after ( on pass two')
    for key, marker, reason in [
        ('interp', 'else { block.add(group(doc)) }', 'single-statement multiline interpolation'),
        ('list', 'parts.add(nest(concat(body), options.indentWidth)); parts.add(if (forcedList)',
         'last argument in println(7 // hi ...)')]:
        f = fmt[key]
        finding(f['first_fallback'] and f['first'] == f['input'], 'FP', LAYOUT, marker,
                reason+' loses the newline after //, reparse rejects layout and retains valid input')

    aggregate = evidence['aggregate']
    require('merged=1/2,1/2' in aggregate, 'native duplicate line / branch controls failed')
    finding('noncode=[1, 2]' in aggregate, 'UNSOUND', COV, 'newLine.contains("@Test")',
            'literal and comment containing @Test remove a hit and a miss from executable lines')
    branches = re.search(r'parsed=true .* branches=(\d+),(\d+),(\d+)', aggregate)
    require(branches, 'bad coverage evidence')
    finding(int(branches[1]) == 0, 'UNSOUND', COV, 'Int64.tryParse(fields[3]) ?? 0',
            'branch taken 2^63 silently becomes a miss instead of saturation or rejection')
    finding(int(branches[2]) == 1, 'FP', COV, 'let branchField = Int64.tryParse(fields[1])',
            'negative branch ID -1 contributes a fictitious covered edge')
    finding(int(branches[3]) == 0, 'FP', COV, 'Int64.tryParse(fields[3]) ?? 0',
            'malformed "taken bad" adds a fictitious uncovered edge')
    finding('overlap=[]' in aggregate, 'UNSOUND', ELF, 'let s=symbols[lo-1]',
            'PC 120 misses enclosing symbol [100,150) after shorter [110,115) ends')
    finding('200.00%     100.00%    loop' in aggregate, 'FP', 'cjprof/report',
            'count.children += stack.count', 'one [loop,loop] sample contributes 200% under inclusive sample semantics')
    leaf = re.findall(r'^ (\d+\.\d+)% +100\.00% +loop$', aggregate, re.M)
    finding(leaf[1:] == ['0.00', '100.00'], 'UNSOUND', 'cjprof/report',
            'if (stack.names.size == 1)', 'adding only a caller changes leaf Children from 0% to 100%')
    finding('missing-name=[]' in aggregate, 'UNSOUND', 'cjprof/hprof',
            'func text(id: UInt64)', 'missing name ID 99 silently aggregates as an empty symbol')
    finding('names.clear()' not in files[source(ELF)] and aggregate.endswith('[A+0x2]\n[A+0x2]\n'),
            'UNSOUND', ELF, 'if(let Some(name)<-names.get(address))',
            'after map replacement A to B, address 12 still resolves to [A+0x2]')

    trace = evidence['trace']
    out = trace['output'].splitlines()
    require(out[0] == 'at foo(file.cj)' and out[-1] == 'message' and 'at rt(' not in trace['output'],
            'trace mapping/filter controls failed')
    finding('bar _b file.cj' in trace['mapping'] and 'at _b(SOURCE:0)' in out, 'UNSOUND', TRACE,
            'name = name[1..name.size]', 'stripping _ before exact lookup misses explicit _b -> bar')
    finding('at a(my file.cj:4)' in out, 'UNSOUND', TRACE, 'let findPatten = Regex',
            'space in source path prevents recovery of mapped symbol a')
    finding('at a(SOURCE:0)at a(SOURCE:0)' in out, 'UNSOUND', TRACE,
            "else if (bytesBuf[pos] != UInt8(UInt32(r'\\r')))", 'bare CR is deleted, fusing two stack frames')
    for report in reports:
        print(report)
    return len(reports)
