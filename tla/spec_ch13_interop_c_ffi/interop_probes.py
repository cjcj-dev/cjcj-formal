"""Small Cangjie programs for comparison. Each probe occupies one source line.
Verdicts are from Chapter 13. Batches partition by previously observed outcome
to isolate successful compilations from unrelated diagnostic recovery.
"""
from typing import NamedTuple


class Probe(NamedTuple):
    legal: bool
    citation: str
    site: str
    description: str
    source: str


U = "unsafe Context"
F = "The foreign Keyword and @C"
C = "CFunc"
I = "inout Parameters"
V = "VArray Type"
S = "Structs"
P = "Pointers"
T = "CType Interface"
K = "Calling Convention"
B = "Primitive Types"
A = "Array Type"

HEADER = """@C struct Empty {}
@C struct Pair { var n: Int32 = 0 }
interface Marker {}
class NoC {}
struct Container { var n: Int32 = 0 }
class Owner { var data = Container() }
foreign func scalar(n: Int32): Unit
foreign func consume(p: CPointer<Int32>): Unit
foreign func emptyPtr(p: CPointer<Empty>): Unit
foreign func strPtr(p: CPointer<CString>): Unit
foreign func vector(p: VArray<Int32, $3>): Unit
foreign func vectorPtr(p: CPointer<VArray<Int32, $3>>): Unit
foreign func vari(n: Int32, ...): Unit
unsafe func danger(): Unit {}
func acceptType(x: CType) {}
func ordinary(p: CPointer<Int32>) {}
@C func exported(x: Int32): Unit {}
main() {}
"""

# file stems resolve through anchors.json. The :line points to the relevant
# predicate, including the nearest accepting branch for a missing check.
ACCEPTED = [
    Probe(True, K+" 338", "CFFICheck:237", "top-level @C and explicit convention",
          "@CallingConv[CDECL] @C func explicitC(): Unit {}"),
    Probe(True, K+" 316-338", "CFFICheck:247", "block CDECL inheritance",
          "@CallingConv[CDECL] foreign { func clockA(): Int32; func clockB(): Int32 }"),
    Probe(True, F+" 81-87", "FFICheck:25", "foreign default ABI and explicit @C",
          "@C foreign func ab(p: CPointer<Unit>): Unit"),
    Probe(True, C+" 174-196", "TypeCheckBuiltinExpr:918", "pointer and callback constructors",
          "func convert() { let p = CPointer<Int8>(exported); let f = CFunc<(Int32)->Unit>(p); unsafe { f(1) } }"),
    Probe(True, U+" 24-35", "CFFICheck:532", "unsafe function body",
          "unsafe func guarded() { scalar(1); danger() }"),
    Probe(True, F+" 122", "TypeCheckUtil:1093", "heterogeneous variadics",
          "func extras() { unsafe { vari(0, 1i32, true) } }"),
    Probe(True, I+" 255-265", "CallArguments:253", "struct member",
          "func field() { var x = Container(); unsafe { consume(inout x.n) } }"),
    Probe(True, V+" 601-607", "CallArguments:85", "VArray by reference to both formal types",
          "func arrays() { var x: VArray<Int32, $3> = [1,2,3]; unsafe { vector(inout x); consume(inout x) } }"),
    Probe(True, T+" 766-790", "Types:864", "implicit struct subtype on assignment",
          "func boxed() { var c: CType = Pair() }"),
    Probe(True, P+" 440-444", "TypeCheckBuiltinExpr:839", "guarded pointer cast",
          "func safeCast(p: CPointer<Int8>): CPointer<Int32> { unsafe { CPointer<Int32>(p) } }"),
    Probe(True, C+" 130-147", "ClosureCapture:256", "noncapturing callback",
          "func id() { let f: CFunc<(Int32)->Int32> = { x => x } }"),
    Probe(False, P+" 440-444", "TypeCheckBuiltinExpr:839", "pointer reinterpretation outside unsafe",
          "func cast(p: CPointer<Int8>): CPointer<Int32> { CPointer<Int32>(p) }"),
    Probe(False, C+" 211", "TypeCheckType:504", "external T hidden under CPointer in parameter",
          "func gen<T>(f: CFunc<(CPointer<T>)->Unit>) where T <: CType {}"),
    Probe(False, C+" 211", "TypeCheckType:507", "external T hidden under CPointer in result",
          "func ret<T>(p: CPointer<T>): CFunc<()->CPointer<T>> where T <: CType { CFunc<()->CPointer<T>>(p) }"),
    Probe(False, B+" 390", "Types:859", "Unit in a VArray element slot",
          "foreign func units(x: VArray<Unit, $2>): Unit"),
    Probe(False, I+" 236", "CallArguments:95", "inout Int32 supplied to by-value foreign Int32",
          "func byref() { var x = 1i32; unsafe { scalar(inout x) } }"),
    Probe(False, I+" 236", "CallArguments:95", "inout Int32 supplied to by-value @C Int32",
          "func byrefC() { var x = 1i32; unsafe { exported(inout x) } }"),
    Probe(False, I+" 236", "CallArguments:95", "inout Int32 supplied to by-value callback Int32",
          "func byrefLambda() { let f: CFunc<(Int32)->Unit> = { x => () }; var x = 1i32; unsafe { f(inout x) } }"),
    Probe(False, F+" 122 + "+T+" 795", "TypeCheckUtil:1093", "CType itself passed as variadic argument",
          "func existential(x: CType) { unsafe { vari(1,x) } }"),
    Probe(False, C+" 147", "ClosureCapture:263", "nested lambda captures an outer parameter across CFunc",
          "func nested(x: Int32) { let f: CFunc<()->Int32> = { => let g = { => x }; g() } }"),
]

REJECTED = [
    Probe(True, F+" 122 + "+V+" 580-601", "TypeCheckCall:4623",
          "by-value VArray vararg without a declared VArray formal (Chapter 13 reading)",
          "func vaExtra() { var v: VArray<Int32, $2> = [1,2]; unsafe { vari(0, v) } }"),
    Probe(True, C+" 130-174 + "+F+" 122", "TypeCheckDecl:489",
          "binding a variadic foreign CFunc to a variable (Chapter 13 reading)",
          "func bind() { let f = vari }"),
    Probe(False, S+" 681", "TypeCheckDecl:862", "implements interface", "@C struct Impl <: Marker {}"),
    Probe(False, S+" 681", "TypeCheckExtend:257", "extends interface", "extend Empty <: Marker {}"),
    Probe(False, S+" 685", "TypeCheckDecl:547", "enum payload", "enum Choice { Val(Pair) }"),
    Probe(False, T+" 795", "PreCheck:1177", "explicit CType", "class BadC <: CType {}"),
    Probe(False, T+" 795", "PreCheck:1177", "inherited CType", "interface BadI <: CType {}"),
    Probe(False, T+" 795", "TypeCheckExtend:168", "extended CType", "extend NoC <: CType {}"),
    Probe(False, F+" 81", "CFFICheck:164", "class target", "@C class Invalid {}"),
    Probe(False, F+" 81", "CFFICheck:166", "member target", "class M { @C func member(): Unit {} }"),
    Probe(False, F+" 103", "CFFICheck:363", "variable in foreign block", "foreign { var wrong: Int32 = 0 }"),
    Probe(False, F+" 122", "CFFICheck:409", "named foreign", "foreign func namedF(n!: Int32 = 0): Unit"),
    Probe(False, F+" 122", "TypeCheckUtil:1093", "non-C vararg", 'func invalidExtra() { unsafe { vari(1, "hi") } }'),
    Probe(False, B+" 390", "TypeCheckCall:3199", "Unit vararg", "func unitExtra() { unsafe { vari(1, ()) } }"),
    Probe(True, I+" 247-265 + "+S+" 699", "CFFICheck:548", "inout empty @C struct rejected as zero-sized",
          "func ez() { var x = Empty(); unsafe { emptyPtr(inout x) } }"),
    Probe(True, V+" 580-607 + "+I+" 251", "CFFICheck:136", "inout zero-length VArray rejected as zero-sized",
          "func vz() { var x: VArray<Int32, $0> = []; unsafe { consume(inout x) } }"),
    Probe(True, V+" 613", "TypeManager:4250", "CPointer<VArray<T,N>> to CPointer<T>",
          "func flatten(p: CPointer<VArray<Int32, $3>>): CPointer<Int32> { p }"),
    Probe(True, V+" 613", "TypeManager:4250", "CPointer<T> to CPointer<VArray<T,N>>",
          "func expand(p: CPointer<Int32>): CPointer<VArray<Int32, $3>> { p }"),
    Probe(True, V+" 607-613", "CallArguments:85", "inout VArray to equivalent pointer formal",
          "func pointerVA() { var a: VArray<Int32, $3> = [1,2,3]; unsafe { vectorPtr(inout a) } }"),
    Probe(True, S+" 705-732", "TypeCheckBuiltinExpr:721", "chapter example VArray(item: 0) requires repeat instead",
          "@C struct Example { var a: VArray<Int32, $2> = VArray<Int32, $2>(item: 0) }"),
    Probe(True, T+" 766-790", "TypeCheckCall:3211", "implicit @C struct subtype rejected at CType argument",
          "func send() { acceptType(Pair()) }"),
    Probe(False, U+" 35", "CFFICheck:532", "unguarded foreign call", "func raw() { scalar(1) }"),
    Probe(False, U+" 35", "CFFICheck:532", "unguarded unsafe call", "func rawU() { danger() }"),
    Probe(False, U+" 41", "TypeCheckReference:1431", "unsafe function value", "func value() { unsafe { let f = danger } }"),
    Probe(False, C+" 190", "TypeCheckCall:5113", "unguarded callback", "func call(f: CFunc<()->Unit>) { f() }"),
    Probe(False, C+" 147", "ClosureCapture:347", "direct capture",
          "func capture(x: Int32) { let f: CFunc<()->Int32> = { => x } }"),
    Probe(False, C+" 211", "TypeCheckType:30", "bare generic signature",
          "func external<T>(f: CFunc<(T)->Unit>) where T <: CType {}"),
    Probe(False, C+" 184", "CFFICheck:409", "named default", "@C func named(x!: Int32 = 0): Unit {}"),
    Probe(False, F+" 81", "CFFICheck:161", "generic @C function", "@C func generic<T>(): Unit {}"),
    Probe(False, S+" 693", "TypeCheckDecl:857", "generic @C struct", "@C struct Param<T> {}"),
    Probe(False, S+" 677", "CFFICheck:502", "non-C field", '@C struct Bad { var x: String = "" }'),
    Probe(False, S+" 689", "ClosureCapture:342", "captured C struct",
          "func cap() { let x = Pair(); let f = { => x.n }; f() }"),
    Probe(False, B+" 390", "CFFICheck:497", "Unit field", "@C struct BadField { var x: Unit = () }"),
    Probe(False, B+" 390", "CFFICheck:413", "Unit parameter", "foreign func voidArg(x: Unit): Unit"),
    Probe(False, A+" 544", "CFFICheck:416", "Array parameter", "foreign func arr(x: Array<Int32>): Unit"),
    Probe(False, "Functions 746", "CFFICheck:416", "ordinary function parameter", "foreign func fn(x: (Int32)->Int32): Unit"),
    Probe(False, T+" 795", "CFFICheck:416", "CType itself", "foreign func ct(x: CType): Unit"),
    Probe(False, V+" 595", "FuncBodyCheck:432", "VArray result", "foreign func vr(): VArray<Int32, $3>"),
    Probe(False, V+" 601", "TypeCheckCall:4623", "missing inout",
          "func missing() { var a: VArray<Int32, $3> = [1,2,3]; unsafe { vector(a) } }"),
    Probe(False, V+" 601", "TypeManager:4239", "wrong array length",
          "func size() { var a: VArray<Int32, $2> = [1,2]; unsafe { vector(inout a) } }"),
    Probe(False, P+" 425", "InstantiatedChecker:717", "bad pointer element", "func badPtr(p: CPointer<String>) {}"),
    Probe(False, P+" 440", "CFFICheck:532", "subtract without unsafe", "func minus(p: CPointer<Int32>) { let y = p - 1 }"),
    Probe(False, P+" 440", "CFFICheck:532", "write without unsafe", "func write(p: CPointer<Int32>) { p.write(1) }"),
    Probe(False, A+" 544-550", "CFFICheck:532", "acquire without unsafe", "func pin(a: Array<Int32>) { let h = acquireArrayRawData(a) }"),
    Probe(False, P+" 440", "CFFICheck:532", "read without unsafe", "func read(p: CPointer<Int32>) { let y = p.read() }"),
    Probe(False, P+" 440", "CFFICheck:532", "add without unsafe", "func add(p: CPointer<Int32>) { let y = p + 1 }"),
    Probe(False, I+" 247", "TypeCheckCall:4611", "ordinary inout call",
          "func normal() { var x = 1i32; ordinary(inout x) }"),
    Probe(False, I+" 251", "CallArguments:108", "CString reference",
          "func str(s: CString) { var x = s; unsafe { strPtr(inout x) } }"),
    Probe(False, I+" 255", "CallArguments:173", "immutable",
          "func immutable() { let x = 1i32; unsafe { consume(inout x) } }"),
    Probe(False, I+" 265", "CallArguments:244", "class-derived reference",
          "func heap() { var x = Owner(); unsafe { consume(inout x.data.n) } }"),
    Probe(False, K+" 316", "CFFICheck:247", "non-CDECL", "@CallingConv[OTHER] foreign func alt(): Unit"),
    Probe(False, K+" 338", "CFFICheck:237", "non-CFunc", "@CallingConv[CDECL] func plain(): Unit {}"),
]

# This particular diagnostic may refer to a synthesized location :0:0.
BODY = [Probe(True, C+" 147,211", "CFuncLambdaGenerics:91",
              "body-only generic use with closed signature (Chapter 13 reading)",
              "func body<T>() where T <: CType { let f: CFunc<()->Unit> = { => let p = CPointer<T>() } }")]

PARSER = [
    Probe(True, F+" 122", "ParseDecl:1426", "sole trailing ellipsis rejected (Chapter 13 reading)",
          "foreign func alone(...): Unit"),
    Probe(False, F+" 122", "ParseDecl:1429", "nonfinal ellipsis", "foreign func middle(n: Int32, ..., x: Int32): Unit"),
    Probe(False, F+" 75", "ParserModifierRules:75", "modifier", "public foreign func qual(): Unit"),
    Probe(False, F+" 87", "ParseDecl:1843", "untyped parameter", "foreign func untyped(x): Unit"),
    Probe(False, F+" 87", "ParseDecl:984", "foreign body", "foreign func withBody(): Unit {}"),
    Probe(False, F+" 87", "ParseDecl:971", "missing result", "foreign func implicit()"),
    Probe(False, F+" 87", "ParseDecl:963", "generic foreign", "foreign func poly<T>(): Unit"),
]
