#!/usr/bin/env python3
"""Run read-only source checks, finite models, negative controls and Z3.

usage: run_compiler_mangle_when_ast.py [--cjcj DIR] [--help]
"""
import sys
sys.dont_write_bytecode = True

from itertools import product
import re
import subprocess
import time

from compiler_model import Sources, arguments, require, section, judge, FLAGS, TARGETS
from wire import check_bfs, check_grammar, number, read_number
from ast_checks import clone_checks, identifiers, positions
from check_mangle_when_smt import check as smt
from tlc_check import tlc


def when(src):
    count = 0
    for row, (_,arch,kernel,env) in zip(src.rows,TARGETS):
        for debug,test,stack,feature in product((False,True),(False,True),(False,True),(None,'','on','off')):
            # GetRelatedInfo gives the builtin cache precedence over passed fields.
            cfg = dict(arch='shadowed',**({} if feature is None else {'feature':feature}))
            cfg.update(row,debug=debug,test=test,wasm_stack_switching=stack)
            for key,values in src.values.items():
                hits = {v for v in values if judge(cfg,key,v)}
                expected = {'arch':{arch}, 'os':{kernel}, 'env':{env},
                            'backend':{'cjnative','cjcj'}}
                if env in ('ohos','android'):
                    expected['os'].add('OHOS' if env=='ohos' else 'Android')
                require(hits==expected[key], f'{key} {hits}')
            try:
                enabled = judge(cfg,'feature','on')
            except ValueError:
                require(feature is None, 'missing supplied feature')
                continue
            require(enabled==(feature=='on'), 'feature equality')
            for name in FLAGS:
                # ! only applies to Boolean builtin references. Negate
                # comparisons by exchanging == and !=, including custom cfg.
                a = '1' if cfg[name] else '0'
                b = enabled or judge(cfg,'os','OHOS')
                require((not (a=='1' and b)) == (a!='1' or not b)
                        and (not (a=='1' or b)) == (a!='1' and not b), 'predicate dual')
            count += 1
    require(count==360,'configuration coverage')
    print('[PASS] @When 11 native + 4 wasm, 360 supplied and 120 missing feature cases')


def findings(src):
    """Report source-specific counterexamples, separate from proof failures."""
    results = []
    def found(key, fragment, reason):
        results.append(f'[FIND] {src.location(key,fragment)} {reason}')

    inverse = dict(re.findall(r'case "(..)" => "([^"]+)"',src['DemangleUtils']))
    for name,code in src.std.items():
        if inverse.get(code)!=name:
            forward = src.location('StdPkg', f'case "{name}" => "{code}"')
            found('DemangleUtils','func MANGLE_STDPKG_MAP(',
                  f'{code} encodes {name} but reverse lookup gives {inverse.get(code)!r} '
                  f'({forward})')
    package = section(src['Demangler'],'func DemanglePackageName()', 'private func DemangleStringName')
    if re.search(r"\n        if \(mangledName\[currentIndex\] == b'0'\)",package):
        after = package.split('currentIndex += MANGLE_SPECIAL_NAME_LEN',1)[1].split("== b'0'",1)[0]
        if 'currentIndex < mangledName.size' not in after and 'at' in inverse:
            found('Demangler',"if (mangledName[currentIndex] == b'0') {\n            currentIndex++\n            return DemangleInfo",
                  'DemanglePackageName("at") consumes std.core then reads index 2 of 2')
    if 'base62 += base62Chars[idx..idx + 1]' in src['MangleUtils']:
        witness = next(i for i in range(100) if read_number(number(i),tree=True)!=i)
        code = number(witness)
        found('MangleUtils','base62 += base62Chars[idx..idx + 1]',
              f'ordinal {witness} emits {code.decode()} low digit first, '
              f'DemangleManglingNumber reads {read_number(code,tree=True)} '
              f'({src.location("Demangler","value += i * power")}). Y references use a separate encoder')
    if ('if (let Some(parsed) <- Stoi(decimal))' in src['MangleUtils']
            and 'MANGLE_VARRAY_PREFIX + DecimalToManglingNumber' in src['BaseMangler']
            and 'var size: Int64' in src['Types'] and 'GetVArrayTy(elemTy, lit.constNumValue.asInt.' in src['TypeCheck']):
        a,b = (b'V'+number(i)+b'i' for i in (2**31,2**31+1))
        if a==b:
            found('BaseMangler','MANGLE_VARRAY_PREFIX + DecimalToManglingNumber',
                  f'VArray<Int32> sizes 2147483648 and 2147483649 both encode {a.decode()} '
                  f'after Int32-limited Stoi ({src.location("MangleUtils","if (let Some(parsed) <- Stoi(decimal))")})')
    # Check both compiler comparators, in particular their different file keys.
    diag = src['DiagnosticEngine']
    if ('return begin == right.begin && end == right.end' in diag
            and 'return begin.fileID ^' in diag and 'return Int64(Hash())' in diag):
        def range_hash(f,r,c):
            return f ^ (r<<8) ^ (c<<16) ^ (f<<24) ^ (r<<32) ^ (c<<40)
        if range_hash(1,1,1)!=range_hash(2,1,1):
            found('DiagnosticEngine','return begin.fileID ^',
                  'equal ranges (1,1)..(1,2) in files 1 and 2 have unequal non-arm hashCode values. '
                  'Range.== ignores fileID')
    sort = section(src['Searcher'],'func PosAsc(', 'func PosDesc(')
    if 'if (bothCjmp && leftFile.filePath != rightFile.filePath)' in sort and 'if (!bothCjmp &&' in sort:
        def earlier(x,y):
            if x[2] and y[2] and x[1]!=y[1]:
                return x[1]<y[1]
            return x[0]<y[0]
        a,b,c = (1,'z',True),(2,'m',False),(3,'a',True)
        if earlier(a,b) and earlier(b,c) and earlier(c,a):
            found('Searcher','return leftFile.filePath < rightFile.filePath',
                  'PosAsc cycle for (ID,path,kind) (1,z,common) < (2,m,ordinary) < '
                  '(3,a,specific) < (1,z,common). Mixed pairs compare IDs')
    cl = src['Clone']
    invalid = section(cl,'func CloneInvalidExpr(', '\n    }')
    if ('InvalidExpr(source.begin)' in invalid and 'target.end' not in invalid
            and 'if (clonedExpr.astKind != ASTKind.INVALID_EXPR)' in cl
            and 'end = pos' in section(src['ExprNodes'],'class InvalidExpr ', '\n}')):
        found('Clone','let target = InvalidExpr(source.begin)',
              'CloneInvalidExpr collapses a (1,1)..(1,4) recovery span to (1,1)..(1,1) '
              f'({src.location("ParseAtom","ret.end = PeekView().End()")})')
    ty = section(cl,'func CloneType(source: Type,','\n    }')
    common = section(cl,'func CopyNodeField(', '\n}')
    if ('var modal: Option<ASTModalInfo> = None' in src['TypeNodes']
            and 'ty.modal = ReadLocalModeSuffix()' in src['ParseType']
            and 'PrimitiveType()' in ty and '.modal' not in ty+common and 'copyType(' not in ty):
        found('Clone','case ASTKind.PRIMITIVE_TYPE => PrimitiveType()\n            case ASTKind.PAREN_TYPE => CloneParenType',
              'CloneType loses explicit Type.modal on Int64 @local!, even though resolvedMode is copied')
    available = section(cl,'func CloneIfAvailableExpr(', '\n    }')
    lam = section(cl,'func CloneLambdaExpr(', '\n    }')
    if ('CloneLambdaExpr(source.GetLambda1()' in available and 'CopyNodeField' not in lam+available
            and 'target.begin' not in lam and 'target.end' not in lam):
        found('Clone','let lambda1 = CloneLambdaExpr(source.GetLambda1()',
              'CloneIfAvailableExpr bypasses CloneExpr for lambda children, losing non-default begin/end')
    return results


def main():
    start = time.monotonic()
    src = Sources(arguments())
    print(f'[PASS] {len(src.files)} source anchors')
    issues = findings(src)
    for line in issues:
        print(line)
    n = check_bfs(src)
    check_grammar(src)
    when(src)
    positions()
    identifiers(src)
    clone_checks(src)
    smt(src)
    tlc(n)
    print(f'[PASS] {len(issues)} non-blocking findings, elapsed {time.monotonic()-start:.2f}s')


if __name__ == '__main__':
    try:
        main()
    except (AssertionError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f'[FAIL] {exc}')
