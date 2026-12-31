"""Differential tests against the workspace binary. All compilation is isolated."""
from pathlib import Path
from tempfile import TemporaryDirectory
import re

from driver import Driver, TMP, CJC


def check_live(extra_names, ffi_cases):
    with TemporaryDirectory(prefix="ch13-17-", dir=TMP) as temp:
        d = Driver(Path(temp))
        rc, version = d.invoke(d.work, d.compiler, '--version')
        if rc or '(cjcj)' not in version or not Path(d.compiler).samefile(CJC):
            raise RuntimeError(f'wrong compiler: {version}')
        print(CJC, version.splitlines()[0], flush=True)
        return probes(d, extra_names, ffi_cases)


OBJ = ('--output-type=obj',)
EXE = ('-o', 'program')
CFG = ('--cfg', 'feature=xyz')


def probes(d, extra_names, ffi_cases):
    groups = rejected = executed = 0

    def test(name, source, *, flags=OBJ, errors=None, output=None, note=None, gap=''):
        nonlocal groups, rejected, executed
        files = source if isinstance(source, dict) else {'test.cj': source}
        code, log = d.compile(name, files, flags)
        cwd = d.work/name
        if errors:
            # Match every primary diagnostic to its own source location.
            found = re.findall(r'^error: ([^\n]+)\n\s*==> (\w+\.cj:\d+):', log, re.M)
            expected = list(errors.items()) if isinstance(errors, dict) else errors
            remaining = list(found)
            for loc, fragment in expected:
                for item in remaining:
                    if item[1] == loc and fragment in item[0]:
                        remaining.remove(item)
                        break
                else:
                    raise RuntimeError(f'{name}: missing {loc} {fragment}\n{log}')
            if (code != 1 or remaining or log.count('error: ') != len(expected)
                    or (note and note not in log)):
                raise RuntimeError(f'{name}: expected {errors}, got {code}\n{log}')
            rejected += len(found)
            summary = f'{len(found)} expected diagnostics'
        else:
            if code or 'error: ' in log:
                raise RuntimeError(f'{name}: compilation failed ({code})\n{log}')
            summary = 'compiled'
            if output is not None:
                status, got = d.invoke(cwd, './program')
                if status or got != output:
                    raise RuntimeError(f'{name}: exit {status}, got {got!r}, expected {output!r}')
                executed += 1
                summary = f'printed {got!r}'
            elif flags == ('--compile-macro',):
                if not (cwd/'m.cjo').is_file() or not (cwd/'lib-macro_m.so').is_file():
                    raise RuntimeError('missing compiled macro artifacts')
            elif not any(p.stat().st_size for p in cwd.glob('*.o')):
                raise RuntimeError(f'{name}: missing object')
        groups += 1
        print(f'  {gap or "PASS"} {name}: {summary}', flush=True)

    def package(modifier):
        return {'a.cj': f'package p\n{modifier}func value():Int64 {{7}}',
                'b.cj': 'package p\nmain(){println(value())}'}
    test('private-other-file', package('private '), errors={'b.cj:2': "undeclared identifier 'value'"})
    test('default-internal', package(''), flags=EXE, output='7')

    test('foreign-valid', '''foreign func f(x:Int32):Unit
func g():Unit {unsafe {f(1)}}
foreign func v(x:VArray<Int32, $2>):Unit
main(){}''')

    valid, invalid, diagnostics = [], [], []
    for declaration, ok, arg, ret in ffi_cases:
        if ok:
            valid.append(declaration)
            continue
        invalid.append(declaration)
        loc = f'test.cj:{len(invalid)}'
        if arg == 1:
            diagnostics.append((loc, 'CFunc cannot have arguments of type Unit'))
        if arg == 2:
            diagnostics.append((loc, 'arguments type of CFunc must be instantiated with CType'))
        if ret == 2:
            diagnostics.append((loc, 'return type of CFunc must be instantiated with CType'))
        if ret == 3:
            diagnostics.append((loc, "return type of CFunc cannot be 'VArray'"))
    if len(valid) != 4 or len(invalid) != 12:
        raise RuntimeError('FFI signature coverage changed')
    test('ffi-matrix-valid', '\n'.join(valid+['main(){}']))
    test('ffi-matrix-invalid', '\n'.join(invalid+['main(){}']),
         flags=OBJ+('--error-count-limit', 'all'), errors=diagnostics)

    # Group independent failures to amortize startup. Count and check each one.
    test('semantic-negatives', '''foreign func array(x:Array<Int32>):Unit
foreign func named(x!:Int32):Unit
foreign func unit(x: Unit):Unit
foreign func result(x: Int32):VArray<Int32, $2>
foreign func f(x:Int32):Unit
func g():Unit {f(1)}
const func bad():Int64 {var x=41; x}
const text = "n=${42}"
func dyn(): Int64 {7}
const v = dyn()
func other():Int64 {var x=1; let y: Future<Int64> = spawn { x }; y.get()}
@Annotation public class A {public init(){}}
main(){}''', flags=OBJ+('--error-count-limit', 'all'), errors={
        'test.cj:1': 'arguments type of CFunc must be instantiated with CType',
        'test.cj:2': 'CFunc cannot have named arguments',
        'test.cj:3': 'CFunc cannot have arguments of type Unit',
        'test.cj:4': "return type of CFunc cannot be 'VArray'",
        'test.cj:6': 'invoked in unsafe context',
        'test.cj:7': "cannot define 'var' variable in 'const' function",
        'test.cj:8': "expected 'const' expression",
        'test.cj:10': "expected 'const' expression",
        'test.cj:11': "'spawn' expressions cannot capture mutable variables",
        'test.cj:12': "class with '@Annotation' should have 'const' constructor",
    })
    test('macro-negatives', '''macro package m
import std.ast.*
macro Echo(x: Tokens):Tokens {x}
public macro Many(x: Tokens,y: Tokens,z: Tokens):Tokens {x}
public macro Bad(x: Int64):Tokens {quote(42)}
public func h():Unit {}''', flags=('--compile-macro',), errors={
        'test.cj:3': "macro declaration must be modified with 'public'",
        'test.cj:4': 'too many parameters in macro declaration',
        'test.cj:5': "parameter type must be 'Tokens'",
        'test.cj:6': "cannot use 'public' on func declarations in a macro package",
    })
    test('macros', '''macro package m
import std.ast.*
public macro Inner(x: Tokens):Tokens {quote(41)}
public macro Outer(x: Tokens):Tokens {if (x.size == 1) {return quote($x + 1)}; quote(0)}
public macro Generate(x: Tokens):Tokens {quote(@When[test] $x)}
public macro Pair(attr: Tokens, input: Tokens):Tokens {quote($attr + $input)}''',
         flags=('--compile-macro',))
    use = ('--import-path', str(d.work/'macros'))
    test('nested', '''import m.*
main(){println(@Outer(@Inner(2+3)))}''', flags=EXE+use, output='42')
    test('generated-when', '''import m.*
@Generate func g():Unit {}
main(){}''', flags=OBJ+use, errors={'test.cj:2': 'error originates in the macro'},
         note='unexpected conditional compilation directive')

    test('removed-import', '''@When[test || (feature != "xyz" && !debug)]
import unknownpkg.X
@When[feature == "xyz" && !test]
func value():Int64 {7}
main(){println(value())}''', flags=EXE+CFG, output='7')
    test('retained-import', '''@When[!test]
import unknownpkg.X
main(){}''', errors={'test.cj:2': "can not find package 'unknownpkg'"})
    test('custom-ordering', '''@When[feature > "abc" && feature >= "xyz" && feature < "zzz" && feature <= "xyz"]
func value():Int64 {7}
main(){println(value())}''', flags=EXE+CFG, output='7', gap='GAP-1')
    test('extra-builtins', '@When['+' || '.join(sorted(extra_names))+']\nimport unknownpkg.X\nmain(){}',
         gap='EXT-1')

    test('future-lock-const', '''import std.sync.*
@Annotation[target: [Type]] public class Mark {public const init(){}}
@Mark @Mark class C {}
const func add(x:Int64):Int64 {let y=x+1; y}
const answer = add(41)
func calc(m:Mutex):Int64 {synchronized(m){return answer}}
main(){
 let x = Mutex()
 let y: Future<Int64> = spawn { calc(x) }
 println(y.get())
 println(x.tryLock())
 x.unlock()
}''', flags=EXE, output='42\ntrue')
    test('const-value-array', '''const a:VArray<Int64, $2> = [1,2]
main(){println(a[1])}''', flags=EXE, output='2')
    test('const-array-reading', '''const a = [1,2]
main(){}''', errors={'test.cj:1': "expected 'const' expression"},
         note="expressions of type 'Array' are not constant", gap='AMB-1')
    test('target-mismatch', '''@Annotation[target: [Type]] public class Mark {public const init(){}}
@Mark func g():Unit {}
main(){g()}''', errors={'test.cj:2': "'@Mark' not applicable to global function"})
    test('nonconst-annotation', '''@Annotation public class Mark {public const init(x:Int64){}}
func dynamicVal():Int64 {42}
@Mark[dynamicVal()] class C {}
main(){}''', errors={'test.cj:3': "expected 'const' expression"})
    test('empty-target', '''@Annotation[target: []] public class Mark {public const init(){}}
@Mark class C {}
@Mark func f():Unit {}
main(){f()}''', gap='GAP-2')
    return groups, rejected, executed
