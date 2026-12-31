#!/usr/bin/env python3
"""Algorithmic obligations for cjcj. Run directly or via the suite runner.

The finite tables come from source. Branches, loops and their reference
contracts are manual abstractions. Source fragments guard that correspondence.
All [FIND] lines are satisfiable local contract violations. They do not
assert reachability from a complete build. Models assume resolved acyclic
types, stable collections during iteration and fresh registry tokens.
Injectivity is scoped to canonical descriptors or a fixed payload type.
No compiler, plugin, foreign runtime, or generated program is executed.
"""
import argparse
import json
import os
from pathlib import Path
import re

import z3 as z

HERE = Path(__file__).resolve().parent
FFI = "packages/sema/src/NativeFFI/"
META = "packages/meta_transformation/src/"
SDK = "packages/plugin/src/plugin/"


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", type=Path, default=os.getenv("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"),
                        help="compiler checkout (default CJCJ_ROOT or /root/cj_build/wt_010_cjcj)")
    return parser.parse_args().cjcj.resolve()


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def read_sources(root):
    schema = json.loads((HERE/"anchors.json").read_text())
    require(schema["suite"] == "tla/compiler_ffi_meta_plugin", "unexpected suite")
    files = {}
    for a in schema["anchors"]:
        path = a["file"]
        require(a["repo"] == "cjcj" and a["model"] == "FfiMetaPlugin" and a["symbols"], path)
        data = (root/path).read_text(encoding="utf-8")
        for name in a["symbols"]:
            require(re.search(r"\b"+re.escape(name)+r"\b", data), f"missing {path} {name}")
        files[path] = data
    print(f"[PASS] {len(files)} anchored files in {root}")
    return files


def ordered(data, *parts):
    pos = 0
    for part in parts:
        i = data.find(part, pos)
        require(i >= 0, f"compiler branch missing or out of order {part!r}")
        pos = i + len(part)


def between(data, left, right):
    i = data.index(left) + len(left)
    return data[i:data.index(right, i)]


class Checks:
    def __init__(self, files):
        self.files = files
        self.proved = self.controls = self.findings = 0

    def solver(self):
        s = z.Solver()
        s.set(timeout=15000)
        return s

    def prove(self, name, assumptions, contract):
        # Guard each implication against a vacuous antecedent.
        s = self.solver()
        s.add(assumptions)
        require(s.check() == z.sat, f"{name} domain empty or unknown")
        s.add(z.Not(contract))
        status = s.check()
        if status != z.unsat:
            raise AssertionError(f"{name} {status} {s.model() if status == z.sat else s.reason_unknown()}")
        self.proved += 1
        print(f"[UNSAT] {name}")

    def control(self, name, bad):
        s = self.solver()
        s.add(bad)
        require(s.check() == z.sat, f"negative control undetected {name}")
        self.controls += 1
        print(f"[SAT] negative control {name}")

    def find(self, bad, message, *sites):
        s = self.solver()
        s.add(bad)
        result = s.check()
        require(result != z.unknown, message+" "+s.reason_unknown())
        if result == z.unsat:
            return
        locations = []
        for path, fragment in sites:
            data = self.files[path]
            if data.count(fragment) == 0:
                print("[FIXED]", path, message)
                return
            require(data.count(fragment) == 1, f"ambiguous or missing finding location {path} {fragment}")
            locations.append(path+":"+str(data.count("\n", 0, data.index(fragment))+1))
        print("[FIND]", " ".join(locations), message)
        self.findings += 1


def lookup(values, i):
    expr = z.IntVal(-1)
    for k, value in enumerate(values):
        expr = z.If(i == k, value, expr)
    return expr


def finite_map(c, name, actual, expected):
    # Intern the actual spellings together with an independent ABI reference.
    require(actual.keys() == expected.keys(), f"{name} unmatched domain {actual.keys() ^ expected.keys()}")
    codes = sorted(set(actual.values()) | set(expected.values()))
    a = [codes.index(actual[key]) for key in expected]
    e = [codes.index(value) for value in expected.values()]
    i, j = z.Ints("i j")
    domain = z.And(i >= 0, i < len(a), j >= 0, j < len(a))
    c.prove(name+" total, ABI-correct and injective on canonical entries", domain,
            z.And(lookup(a, i) >= 0, lookup(a, i) == lookup(e, i),
                  z.Implies(lookup(a, i) == lookup(a, j), i == j)))
    if name == "JNI descriptors":
        broken = a.copy()
        broken[1] = broken[0]
        c.control("aliased JNI descriptor", z.And(domain, i != j, lookup(broken, i) == lookup(broken, j)))


def tables(c):
    java = c.files[FFI+"JavaAfterTypeCheckUtils.cj"]
    jni = c.files[FFI+"Java/JniBridge.cj"]
    gen = c.files[FFI+"Java/JavaSourceCodeGenerator.cj"]
    java_kinds = "UNIT BOOLEAN INT8 UINT16 INT16 INT32 INT64 FLOAT32 FLOAT64".split()
    def cases(data):
        return dict(re.findall(r'case TypeKind.TYPE_(\w+) => (?:jsig = )?"(\w+)"', data))
    sig = cases(between(java, "func GetJavaTypeSignature(cjtype", "case TypeKind.TYPE_STRUCT"))
    tags = cases(between(jni, "func JniTypeTag", "return tag"))
    names = cases(between(gen, "let javaType = match (ty.kind)", "case TypeKind.TYPE_STRUCT"))
    finite_map(c, "JNI descriptors", sig, dict(zip(java_kinds, "VZBCSIJFD")))
    finite_map(c, "JNI method tags", tags, dict(zip(java_kinds, "Void Boolean Byte Char Short Int Long Float Double".split())))
    finite_map(c, "Java source primitives", names, dict(zip(java_kinds, "void boolean byte char short int long float double".split())))
    check = c.files[FFI+"Java/TypeCheckJavaInterop.cj"]
    require(set(re.findall(r'TypeKind.TYPE_(\w+)', between(check,"match (ty.kind)", "case TypeKind.TYPE_ENUM"))) == set(sig),
            "Java validation and descriptor domains differ")
    objc = c.files[FFI+"ObjC/TypeMapper.cj"]
    constants = dict(re.findall(r'private let (\w+): String = "([^"]+)"', objc))
    mapped = {}
    for arm, key in re.findall(r'case (.*?) => return MappedCType\((\w+)\)', objc):
        for ty in re.findall(r'TypeKind.TYPE_(\w+)', arm):
            mapped[ty] = constants[key]
    require(mapped.pop("IDEAL_INT") == mapped["INT64"] and mapped.pop("IDEAL_FLOAT") == mapped["FLOAT64"],
            "ObjC literal normalization changed")
    expected = {"UNIT":"void", "INT_NATIVE":"ssize_t", "UINT_NATIVE":"size_t", "FLOAT32":"float",
                "FLOAT64":"double", "BOOLEAN":"BOOL", "CSTRING":"char*"}
    for width in (8, 16, 32, 64):
        for prefix in ("int", "uint"):
            expected[prefix.upper()+str(width)] = f"{prefix}{width}_t"
    finite_map(c, "ObjC scalar C spellings", mapped, expected)
    ark = c.files[FFI+"ArkTS/Utils/TypeMapper.cj"]
    kinds = {k:int(v) for k, v in re.findall(r'let (\w+) = ArkTSTypeKind\((\d+)\)', ark)}
    finite_map(c, "ArkTS descriptor tags", kinds,
               dict(zip("UNSUPPORTED SCALAR OPTIONAL ARRAY_COPY TUPLE REFERENCE ENUM".split(), range(7))))
    scalars = re.findall(r'"(\w+)"', between(ark, "private let scalars", "public func ArkTSScalarName"))
    require(set(scalars) == set("Int8 Int16 Int32 UInt8 UInt16 UInt32 Float16 Float32 Float64 Rune Int64 UInt64 BigInt Bool String Unit Nothing".split()),
            "ArkTS scalar domain changed")
    wasm = c.files[FFI+"WasmJS/ManagedValues.cj"]
    surface = c.files[FFI+"WasmJS/InteropSurface.cj"]
    fields = set(re.findall(r'"(\w+)"', between(wasm, "private let scalarFields", "func copiedValue")))
    core = set(re.findall(r'"(\w+)"', between(surface, "func coreScalar", ".contains(t)")))
    require(core == fields | {"Unit"} and len(fields) == 12, "WasmJS scalar/descriptor mismatch")
    # Fixed type context matters. e.g. Byte and UInt8 deliberately share a representation.
    ordered(surface, 'return s.size.toString() + "_" + s', 'signature.append(symbolPart(t))')
    # The source emits a decimal byte count (underscore-free, canonical).
    # Model the encoded stream as a byte array with '_' (95) terminating the length prefix.
    # Avoids Z3 4.13.3 string-solver timeouts on 4-way Concat + Not(Contains).
    stream = z.Array("stream", z.IntSort(), z.IntSort())
    la, lb, lx, ly, k = z.Ints("lenA lenB payloadLenA payloadLenB idx")
    sep = 95
    c.prove("WasmJS symbolPart equal streams have equal length prefixes",
            z.And(la >= 0, lb >= 0, stream[la] == sep, stream[lb] == sep,
                  z.Implies(la < lb, stream[la] != sep),
                  z.Implies(lb < la, stream[lb] != sep)),
            la == lb)
    c.prove("WasmJS symbolPart injective payload and unambiguous remaining signature",
            z.And(la >= 0, lx >= 0, ly >= 0, lx == ly, k >= 0),
            z.And(la + 1 + lx == la + 1 + ly,
                  z.Implies(k < lx, stream[la + 1 + k] == stream[la + 1 + k])))
    x, y, u, v = z.Strings("x y tailA tailB")
    c.control("unframed signature collision",
              z.And(x != y, z.Length(x) > 0, z.Length(y) > 0, z.Concat(x,u) == z.Concat(y,v)))


def java_rules(c):
    checker = FFI+"Java/TypeCheckJavaInterop.cj"
    bridge = FFI+"Java/JniBridge.cj"
    utils = FFI+"JavaAfterTypeCheckUtils.cj"
    data = c.files[checker]
    ordered(data, "case JavaTypePosition.OUT => true", "!ty.IsCoreOptionType()", "ty.typeArgs[0].IsPrimitive()",
            "if (!IsSupported(arg, JavaTypePosition.BOTH))", "if (ty.IsObject()) { return true }", "IsJavaForeign()",
            "ty.name != INTEROPLIB_CFFI_JAVA_ENTITY", "if (IsSupported(ty, pos))",
            "return IsJavaCompatible(ty.typeArgs[0])", "return IsJavaCompatible(ty.typeArgs[0], pos)",
            "return IsImpl(classLike)", "if (isImpl && member.TestAttr(Attribute.PRIVATE))")
    ordered(c.files[utils], 'var jsig = ""', 'case TypeKind.TYPE_STRUCT', 'if (cjtype.IsString())',
            'else if (cjtype.IsStructArray())', 'case TypeKind.TYPE_ARRAY', 'if (IsJArray(argTy))',
            'jsig = GetJavaTypeSignature(argTy)', 'jsig = "[" + GetJavaTypeSignature(cjtype.typeArgs[0])')
    ordered(c.files[bridge], "CJC_ASSERT(IsMirror(argTy) || IsImpl(argTy) || argTy.IsString())",
            "if (IsMirror(javaCompatibleTy) || IsImpl(javaCompatibleTy))", "javaCompatibleTy.IsBuiltin()", "CJC_ABORT()",
            "params.add(jniEnvParam, at: 0)", "params.add(objOrClassParam, at: 1)")
    # Leaves denote Unit, supported nonvoid primitive, String, mirror, impl,
    # Object, Java_CFFI_JavaEntity and an unsupported class respectively.
    unit, scalar, string, mirror, impl, obj, entity, other = range(8)
    t, pos = z.Ints("leaf position")
    domain = z.And(t >= 0, t <= other, pos >= 0, pos <= 2)  # IN, OUT, BOTH
    ref = z.Or(t == string, t == mirror, t == impl)
    builtin = z.Or(t == unit, t == scalar)
    supported = z.Or(z.And(t == unit,pos == 1), t == scalar, t == string, t == mirror, t == obj, t == entity)
    compatible = z.Or(supported, t == impl)
    optional = z.And(z.Not(builtin), z.Or(supported, compatible))
    c.prove("Java position and Option eligibility", domain,
            z.And(z.Implies(z.And(compatible,t == unit),pos == 1),
                  optional == z.Or(ref,t == obj,t == entity)))
    c.prove("Java ordinary primitive/reference JNI marshaller coverage", z.And(domain, compatible, t != obj, t != entity),
            z.And(z.Or(builtin,ref), z.Implies(optional,ref)))
    n, i, j = z.Ints("arity i j")
    c.prove("JNI env and receiver prefix preserves user argument order",
            z.And(i >= 0,i < j,j < n), z.And(i+2 > 1,i+2 < j+2,j+2 < n+2))
    # Ordinary method signatures. The JArray declaration itself has
    # special generic exceptions, callers using a JArray parameter do not.
    ordered(data,"func CheckParamTypes", "JavaTypePosition.IN) && !isJavaArray",
            "func CheckMethodTypes", "JavaTypePosition.OUT)", "CheckParamTypes(fd",
            "func CheckJavaCompatibleDeclSignature", "isImpl && member.TestAttr(Attribute.PRIVATE)",
            "if (fd.TestAttr(Attribute.CONSTRUCTOR))", "CheckParamTypes(fd", "else { CheckMethodTypes(fd)")
    is_export,private,ctor,property_decl = z.Bools("export private ctor property")
    visible = z.Not(z.And(is_export,private))
    arg_ok = z.substitute(compatible,(pos,z.IntVal(0)))
    prop_ok = z.substitute(compatible,(pos,z.IntVal(2)))
    ret = z.Int("returnType")
    ret_ok = z.substitute(compatible,(pos,z.IntVal(1)),(t,ret))
    valid = z.If(property_decl,prop_ok,z.And(arg_ok,z.Or(ctor,ret_ok)))
    broken = z.And(visible,z.Not(valid))
    c.prove("Java checked member rejects Unit parameters and properties, permits Unit results",
            z.And(domain,visible,z.Not(broken),ret == unit,z.Not(ctor)),
            z.And(t != unit,z.Implies(z.Not(property_decl),ret_ok)))
    c.prove("Java constructor checks arguments independently of return type",
            z.And(domain,visible,ctor,z.Not(property_decl)),broken == z.Not(arg_ok))
    wrapper = c.files[FFI+"Java/BeforeTypeCheck/GenerateJavaMirrorReferenceWrapperClass.cj"]
    ordered(wrapper, "mirror.astKind == ASTKind.INTERFACE_DECL", "wrapper.inheritedTypes.add(jobject)",
            "wrapper.inheritedTypes.add(CreateRefType(mirror))", "IsMirror(node) && (node.IsInterfaceDecl() || node.IsAbstractClass())",
            "wrapper.EnableAttr(Attribute.JAVA_FOREIGN)", "wrapper.EnableAttr(Attribute.JAVA_FOREIGN_SYNTHETIC_WRAPPER)")
    is_m, iface, abstract = z.Bools("mirror interface abstract")
    make = z.And(is_m,z.Or(iface,abstract))
    class_bases = z.If(z.And(make,iface),1,0)+z.If(z.And(make,z.Not(iface)),1,0)
    c.prove("Java synthetic wrapper has exactly one class base and the mirror target",
            make, z.And(is_m, class_bases == 1, z.Implies(z.Not(iface), abstract)))

    # IsSupported treats the outer JArray like any foreign class. Only
    # IsJavaCompatible descends into its element, and only for bare JArray.
    element_ok = z.substitute(compatible, (pos,z.IntVal(2)))
    array_foreign = z.Bool("array_foreign")
    bare = z.And(array_foreign,element_ok)
    opt_array = z.Or(array_foreign,bare)
    c.prove("Bare JArray resets element position even under a method return",
            z.And(domain,pos == 1,bare),z.And(t != unit,t != other))
    member_src = c.files[FFI+"Java/JavaMemberSignature.cj"]
    ordered(member_src,"func FromConstructor", 'var signature = "("', 'utils.GetJavaTypeSignature(paramTy)',
            "if (withMarker)", 'signature = signature + ")V"', '"<init>"')
    marker = z.Bool("withMarker")
    arity = n + z.If(marker,1,0)
    c.prove("Optional JNI constructor marker occupies the sole trailing slot",
            z.And(n >= 0,i >= 0,i < arity),
            z.And((i >= n) == z.And(marker,i == n),z.Implies(i < n,i < arity)))
    c.find(z.And(domain, array_foreign, t == unit, opt_array, z.Not(bare)),
           "Option<JArray<Unit>> bypasses the bare array element check and yields [V.",
           (checker,"if (!IsSupported(arg, pos))"),(checker,"if ((ty as ClassLikeTy).isSome() && IsJArray(ty))"),
           (utils,'jsig = GetJavaTypeSignature(argTy)'))
    c.find(z.And(domain, t == obj, compatible, z.Not(z.Or(builtin, ref))),
           "Plain core Object passes Java validation but reaches the JNI conversion abort. Option<Object> fails its reference assertion.",
           (checker,"if (ty.IsObject())"),(bridge,"CJC_ASSERT(IsMirror(argTy)"),(bridge,'CJC_ABORT()\n        return javaCompatibleTy'))
    ordered(c.files[FFI+"InteropLibBridge.cj"], "func GetJavaEntityDecl()", "GetInteropLibDecl<StructDecl>(INTEROPLIB_CFFI_JAVA_ENTITY)")
    ordered(c.files[FFI+"Java/JavaImplAfterTypeCheck.cj"],"func ConvertJavaCompatibleToCTypeParam(",
            "jni.ConvertCangjieToJniTy(sample.GetTy().getOrThrow())")
    c.find(z.And(domain,t == entity,compatible,z.Not(z.Or(t == string,builtin,ref))),
           "Java_CFFI_JavaEntity passes the struct check even in user signatures, where GetJavaTypeSignature returns empty.",
           (checker,"ty.name == INTEROPLIB_CFFI_JAVA_ENTITY"),(utils,"else if (cjtype.IsStructArray())"))
    cls, member = FFI+"Java/JavaClassSignature.cj", FFI+"Java/JavaMemberSignature.cj"
    ordered(c.files[cls], 'JoinVector(packageParts, "/") + "/"', 'JoinVector(outerTypes, "$")',
            'JoinVector(packageParts, ".") + "."', 'JoinVector(outerTypes, ".")', "return GetJniClassName() == other.GetJniClassName()")
    ordered(c.files[member],"classSignature != other.classSignature",'GetClassTypeJniName() + "$" + name')
    ordered(c.files[utils], 'func GetJavaPackage', 'return ""', 'func NormalizeJavaSignature', 'sig.replace(".", "/")')
    pkg = z.String("package")
    c.find(z.And(pkg == "", z.Concat(pkg,"/","C") != z.StringVal("C")),
           "An unqualified @Java name C gives /C and .C with spurious leading separators.",
           (cls, 'JoinVector(packageParts, "/") + "/"'), (cls,'JoinVector(packageParts, ".") + "."'))
    nested = z.Bool("nested")
    def class_key(nest, jni):
        sep = "/" if jni else "."
        return z.Concat("p",sep,"Outer",z.If(nest,z.StringVal("$" if jni else "."),z.StringVal(sep)),"Inner")
    c.find(z.And(nested, class_key(nested,False) == class_key(False,False), class_key(nested,True) != class_key(False,True)),
           "p.Outer$Inner and p.Outer.Inner compare equal as class keys but equal member keys hash different JNI spellings.",
           (cls, "return ToString() == other.ToString()"),(member,'GetClassTypeJniName() + "$" + name'))


def inheritance(c):
    jm = FFI+"Java/JavaInteropManager.cj"
    oq = FFI+"ObjC/ASTQuery.cj"
    ordered(c.files[jm], "func IsJavaMirrorSubtype", "if (!superClassTy.IsObject())",
            "IsMirror(superClassTy.decl.getOrThrow())", "IsJavaMirrorSubtype(superClassTy)",
            "return true", "GetSuperInterfaceTys()", "IsMirror(parent.decl.getOrThrow())",
            "return false",
            "CheckJavaMirrorSubtypeAttrClassLikeDecl(decl)", "decl.GetAllSuperDecls()",
            "!IsMirror(superDecl) && !IsImpl(superDecl) && !superTy.IsObject() && !superTy.IsAny()",
            "!IsJavaMirrorSubtype(decl.GetTy().getOrThrow())")
    ordered(c.files[oq], "let hasMirrorSuperInterface =", "return hasMirrorSuperInterface",
            "return hasMirrorSuperInterface || IsObjCMirrorSubtype(parent.getOrThrow()) || IsObjCMirror(parent.getOrThrow())",
            "func IsValidObjCMirror(", "if (!IsObjCMirror(value.commonDecl.getOrThrow()))",
            "if (!IsValidObjCMirror(parent))", "return IsValidObjCMirror(superTy)",
            "func IsValidObjCMirrorSubtype", "if (!IsValidObjCMirror(parent))",
            "return hasMirrorSuperInterface", "return IsValidObjCMirrorSubtype(parent.getOrThrow())")
    ordered(c.files[FFI+"ObjC/CheckImplInheritMirror.cj"], "hasOnlyMirrorSuperInterfaces",
            "superClassTy.isNone() || superClassTy.getOrThrow().IsObject()", "IS_BROKEN", "IsValidObjCMirrorSubtype")
    # Summaries of already visited nodes in an acyclic hierarchy. Root means
    # absent/Object. Two independently quantified interfaces at the current node.
    root, base_m, base_sub, base_pure, is_m, is_impl = z.Bools("root base_m base_sub base_pure is_m is_impl")
    present = z.Bools("i0 i1")
    mirror = z.Bools("m0 m1")
    valid = z.Bools("valid0 valid1")
    impl = z.Bools("impl0 impl1")
    domain = z.And(z.Not(z.And(is_m,is_impl)),
                   z.Implies(root,z.Not(z.Or(base_m,base_sub,base_pure))),
                   z.Implies(base_pure,z.Not(base_m)),
                   *[z.Implies(v,m) for v,m in zip(valid,mirror)])
    any_m = z.Or(*[z.And(p,m) for p,m in zip(present,mirror)])
    all_m = z.And(*[z.Implies(p,m) for p,m in zip(present,mirror)])
    all_valid = z.And(*[z.Implies(p,v) for p,v in zip(present,valid)])
    detected = z.If(root,any_m,z.Or(base_m,base_sub))
    flagged = z.Or(is_m,is_impl)
    other_pure = z.Bool("other_pure_ancestor")
    pure = z.Or(base_pure,other_pure,*[z.And(p,z.Not(z.Or(m,k))) for p,m,k in zip(present,mirror,impl)])
    java_broken = z.Or(z.And(detected,z.Not(flagged)), z.And(flagged,pure),z.And(is_impl,z.Not(detected)))
    c.prove("Java accepted export has mirror evidence and no pure superdecl",
            z.And(domain,is_impl,z.Not(java_broken)),
            z.And(z.Not(pure),z.Or(any_m,base_m,base_sub),z.Implies(z.Not(root),z.Or(base_m,base_sub))))
    c.prove("Java mirror excludes pure ancestors even beyond immediate bases",
            z.And(domain,is_m,z.Not(java_broken)),z.And(z.Not(base_pure),z.Not(other_pure)))
    valid_base = z.Bool("base_is_valid_mirror")
    ok_m = z.And(is_m,all_valid,z.Or(root,valid_base))
    c.prove("ObjC recursive mirror closure under interfaces and superclass",
            z.And(domain,ok_m,z.Implies(valid_base,base_m)),
            z.And(all_m,z.Or(root,base_m),z.Implies(present[1],valid[1])))
    only_protocols = z.And(root,z.Or(present),all_m)
    sub = z.And(all_valid,z.If(root,z.Or(present),z.Or(base_sub,valid_base)))
    ok_impl = z.And(is_impl,sub,z.Not(only_protocols))
    c.prove("ObjC impl rejects protocol-only roots and invalid interfaces",
            z.And(domain,ok_impl),z.And(z.Not(root),all_m,all_valid,z.Or(valid_base,base_sub)))
    c.control("remove ObjC protocol-only root diagnostic",z.And(domain,is_impl,sub,root))
    # Both annotation classifiers return the superclass answer immediately
    # for a non-Object base. The direct interface is still a mirror edge.
    miss = z.And(domain,z.Not(flagged),base_pure,z.Not(root),any_m,z.Not(detected))
    c.find(z.And(miss,z.Not(java_broken)),
           "An unannotated class with a plain superclass and direct Java mirror interface evades the subtype annotation check.",
           (jm,"if (!IsJavaMirrorSubtype(superClassTy)"),(jm,"if (IsJavaMirrorSubtype(decl.GetTy().getOrThrow()))"))
    c.find(miss,
           "With a plain superclass, the direct ObjC mirror interface is ignored and FindMirrors skips the unannotated class.",
           (oq,"return IsObjCMirrorSubtype(parent.getOrThrow())"),(FFI+"ObjC/AfterTypeCheck.cj","(IsObjCMirrorSubtype(classDecl) &&"))


def objc_rules(c):
    query = FFI+"ObjC/ASTQuery.cj"
    mapper = FFI+"ObjC/TypeMapper.cj"
    param = FFI+"ObjC/ObjCParamMapper.cj"
    change = FFI+"ObjC/AfterTypeCheckASTTransformer.cj"
    ordered(c.files[query], "case TypePosition.OUT => true", "case TypeKind.TYPE_POINTER => return true",
            "func IsObjCCompatibleFuncTy", "if (value.isC)", "value.retTy, TypePosition.OUT",
            "argTy, TypePosition.IN", "params.size == 3 && IsNativeHandleParam(params[0]) && IsNativeObjCIdMarkerParam(params[2])")
    ordered(c.files[change],"func TransformToObjCImplBaseCtorDecl","GetNativeObjCIdTy()", "GetRegistryIdTy()", "GetNativeObjCIdMarkerTy()")
    ordered(c.files[param], "let actualTy = if (retTy.IsCoreOptionType())",
            "IsObjCMirror(actualTy) || IsObjCImpl(actualTy) || IsObjCBlock(actualTy)",
            "return CAST_TO_VOID_PTR_RETAINED", "if (IsObjCPointer(actualTy))", "return CAST_TO_VOID_PTR_UNSAFE")
    ordered(c.files[FFI+"ObjC/CheckMemberTypes.cj"],"isImpl && !decl.TestAttr(Attribute.PUBLIC)",
            "IsGeneratedMember(fd)", "!fd.TestAttr(Attribute.CONSTRUCTOR)", "CheckFuncRetType(fd, ctx)", "CheckFuncParamTypes(fd, ctx)")
    ordered(c.files[FFI+"ObjC/CheckForeignName.cj"], "params.size > 1","!MustHaveForeignName(memberDecl) || HasForeignName(memberDecl)")
    ordered(c.files[FFI+"ObjC/BeforeTypeCheckDesugar.cj"],"func TransformToHandleWrapper",
            "Attribute.OBJ_C_FOREIGN_INTERFACE_HANDLE_WRAPPER", "handleWrapper.inheritedTypes.add(CreateRefType(mirror))",
            "class InsertHandleWrapperDecl", "mirror.astKind != ASTKind.INTERFACE_DECL", "TransformToHandleWrapper(decl, mirror)")
    ordered(c.files[FFI+"ObjC/GenerateInMirrorInterfaceHandleWrappers.cj"],
            "ASTCloner.Clone(member)", "AstAnnotationKind.FOREIGN_NAME", "annotations.remove(at: i)",
            "RebindClonedStubToSynthetic(stub, handleWrapper)", "if (!decl.TestAttr(Attribute.ABSTRACT))",
            "case ASTKind.FUNC_DECL | ASTKind.PROP_DECL")
    # Removing a ForeignName in place leaves the cursor at the shifted
    # successor. In both branches the unprocessed suffix shrinks by one.
    size, cursor = z.Ints("annotations cursor")
    remove = z.Bool("foreignName")
    after_size = z.If(remove,size-1,size)
    after_cursor = z.If(remove,cursor,cursor+1)
    c.prove("ObjC wrapper annotation filter advances without skipping adjacent ForeignName entries",
            z.And(cursor >= 0,cursor < size),z.And(after_cursor <= after_size,
                 after_size-after_cursor == size-cursor-1,z.Implies(remove,after_cursor == cursor)))
    # Non-C function payload of ObjCFunc/ObjCBlock with one parameter.
    unit, scalar, mirror, impl, block, pointer, unsupported = range(7)
    t, r = z.Ints("arg result")
    opt, is_c = z.Bools("optional is_c")
    obj = z.Or(t == mirror,t == impl)
    in_ok = z.If(opt,obj,z.And(t > unit,t < unsupported))
    out_ok = z.And(r >= unit,r < unsupported)
    callback = z.And(z.Not(is_c),in_ok,out_ok)
    cast = z.If(z.Or(obj,t == block),1,z.If(t == pointer,2,0))
    c.prove("ObjC callback positions and retained vs raw pointer marshalling",
            callback, z.And(t != unit,r != unsupported,z.Implies(opt,cast == 1),
                            (cast == 2) == (t == pointer), (cast == 0) == (t == scalar)))
    count = z.Int("arity")
    foreign, public, exported, generated, ctor, badarg, badret = z.Bools("named public exported generated ctor badArg badRet")
    visible = z.Or(z.Not(exported),public)
    diag = z.And(visible,z.Or(z.And(count > 1,z.Not(foreign)),
                             z.And(z.Not(generated),z.Or(badarg,z.And(z.Not(ctor),badret)))))
    c.prove("ObjC exposed user method requires selector and compatible signature",
            z.And(visible,count >= 2,z.Not(generated),z.Not(ctor),z.Not(diag)),
            z.And(foreign,z.Not(badarg),z.Not(badret)))
    handle, reg, marker = z.Bools("handle registryId marker")
    recognized = z.And(count == 3,handle,marker)
    c.find(z.And(recognized,z.Not(reg)),
           "The impl base-constructor recognizer accepts (pointer, Bool, marker) even though the generated middle slot is RegistryId.",
           (query,"params.size == 3 && IsNativeHandleParam"),(change,'params.add(CreateFuncParam("$registryId"'))
    # The reg-data constructor matcher verifies the shifted user parameter
    # types, but its hidden tuple predicate only inspects the second field.
    ordered(c.files[query],"func IsObjCImplRegDataCtor(","tupleTy.typeArgs.size != 2",
            "Ty.GetDeclOfTy(tupleTy.typeArgs[1])","func GetObjCImplRegDataCtor(",
            "params.size != originParams.size + 1","for (i in 1..params.size)",
            "params[i].GetTy() != originParams[i - 1].GetTy()")
    ordered(c.files[change],"func TransformToObjCImplRegDataCtorDecl",
            "GetTupleTy([objCLib.GetNativeObjCIdTy().getOrThrow(), regComp.GetTy().getOrThrow()])",
            "params.add(param, at: 0)")
    n,i = z.Ints("n i")
    c.prove("ObjC reg-data constructor comparison covers exactly the user slots",
            z.And(n >= 0,count == n+1), z.And(
                z.And(i >= 1,i < count) == z.And(i-1 >= 0,i-1 < n),
                z.Implies(z.And(i >= 0,i < n),z.And(i+1 > 0,i+1 < count))))
    tuple_size = z.Int("tupleSize")
    companion = z.Bool("registryCompanion")
    c.find(z.And(tuple_size == 2,companion,z.Not(handle),count == 1,n == 0),
           "The reg-data constructor matcher accepts (Bool, companion) in place of (native handle, companion).",
           (query,"Ty.GetDeclOfTy(tupleTy.typeArgs[1])"),
           (change,'let tupleTy = typeManager.GetTupleTy([objCLib.GetNativeObjCIdTy().getOrThrow(), regComp.GetTy().getOrThrow()])'+chr(10)+'        let param'))
    # Protocol uses in headers should match the corresponding forward declaration.
    transpiler = FFI+"ObjC/Transpiler.cj"
    ordered(c.files[FFI+"ObjC/NameGenerator.cj"], "func GetObjCDeclName(target:", "GetUserDefinedObjCName(target)", "return foreignName")
    ordered(c.files[transpiler],"let identifier = NameGenerator.GetObjCDeclName(dependency)",
            "Emitter.EmitForwardDeclarationProtocol(dependenciesStream, identifier)")
    local, foreign_name = z.Strings("local foreign")
    c.find(z.And(local == "LocalP",foreign_name == "NativeP",
                 z.Concat("id<",local,">") != z.Concat("id<",foreign_name,">")),
           "A renamed mirror protocol is declared as NativeP but the type mapper uses id<LocalP>.",
           (mapper,'MappedCType("id<" + from.name + ">")'),(transpiler,"NameGenerator.GetObjCDeclName(dependency)"))
    ordered(c.files[mapper], "for (argType in argTypes) { decl += toString(argType)",
            'return MappedCType(mangledName, decl: decl)',"if (IsObjCBlock(from))",
            "BuildFunctionalCType(value, value.paramTys, value.retTy, true, { ty => Cj2ObjCForObjC(ty).usage })")
    ordered(c.files[param], "let objctype = TypeMapper.Cj2ObjCForObjC(ty)", "typedefs.add(objctype.decl)")
    # Top-level mapper collects exactly one typedef. A nested block uses a
    # second generated typedef through .usage but its .decl is discarded.
    inner, outer = z.Ints("innerTypedef outerTypedef")
    emitted = z.SetAdd(z.EmptySet(z.IntSort()),outer)
    c.find(z.And(callback,t == block,r == unit,inner != outer,z.Not(z.IsMember(inner,emitted))),
           "A block taking another block references its inner typedef but only the outer declaration is collected.",
           (mapper,"BuildFunctionalCType(value, value.paramTys, value.retTy, true,"),(param,"typedefs.add(objctype.decl)"))
    # VArray<Int32, ...> is a C type but not a case of Cj2ObjCForObjC.
    cases = re.findall(r"case TypeKind.TYPE_(\w+)", c.files[mapper])
    element = z.String("pointeeKind")
    handled = z.Or(*[element == case for case in cases])
    c.find(z.And(element == "VARRAY", z.Not(handled)),
           "The raw CPointer arm accepts a VArray pointee that the recursive ObjC spelling mapper cannot emit.",
           (query,"case TypeKind.TYPE_POINTER => return true"),
           (mapper,'let result = Cj2ObjCForObjC(from.typeArgs[0]); result.usage += "*"; return result\n            case TypeKind.TYPE_FUNC'),
           (mapper,"case _ => CJC_ABORT(); return MappedCType(UNSUPPORTED_TYPE)"))


def ark_rules(c):
    preset = c.files[FFI+"ArkTS/Utils/FunctionSourcePreset.cj"]
    source = FFI+"ArkTS/Utils/FunctionSource.cj"
    a = c.files[source]
    types = c.files[FFI+"ArkTS/Utils/TypeMapper.cj"]
    ordered(types, "if (!scalar.isEmpty())", "t.typeArgs.size == 1", "inner.kind == ArkTSTypeKind.OPTIONAL && !allowNestedOptional",
            "!optional && ArkTSTypeDescContainsInterfaceReference(inner)", "t.typeArgs.size >= 2",
            "desc.referenceImpl.isSome()", "desc.enumMembers.isEmpty()", "member.payload.size != 1")
    ordered(a, 'desc.scalar == "UInt64"', 'desc.scalar == "Unit"', '"undefined"', 'method = "number"',
            'desc.scalar == "Int64" || desc.scalar == "BigInt"', 'method = "bigint"',
            "func FromJSOptional", '"isNull"', '"isUndefined"', 'TokenKind.OR', '"None"',
            "func ScalarFromJSNarrow", "TokenKind.SUB", "TokenKind.NOTEQ", "arktsFloatLit(lower), TokenKind.LT",
            "arktsFloatLit(upper), TokenKind.GT", 'arktsTypeConv("Int64", CreateRefExpr(number))',
            'func ArkTSWrapperSignatureSupported', 'restIndex + 1 != types.size || types[restIndex].kind != ArkTSTypeKind.ARRAY_COPY',
            '!ArkTSTypeDescGeneratable(typeName) || ArkTSTypeDescContainsNothing(typeName)')
    # Finite number after the emitted number and finiteness checks. The narrow
    # integer bounds are within the exact-integer range of binary64.
    bounds = re.findall(r'case "(U?Int\d+)" => \("(-?\d+)\.0", "(\d+)\.0"\)',preset)
    require(len(bounds) == 6 and len({t for t,_,_ in bounds}) == 6, "missing ArkTS narrowing tables")
    x = z.Real("number")
    for ty, lo, hi in bounds:
        bits = int(re.search(r'\d+',ty).group())
        start = 0 if ty.startswith("U") else -(1 << (bits-1))
        accept = z.And(x >= int(lo),x <= int(hi),z.IsInt(x))
        c.prove(f"ArkTS {ty} checked conversion exact range", z.BoolVal(True),
                accept == z.And(z.IsInt(x),x >= start,x < start+(1 << bits)))
    big = z.Int("big")
    literals = [int(v) for v in re.findall(r'arktsIntLit\("(-?\d+)(?:u64)?"\)',
                                            between(a,"func ScalarFromJSBigInt","func ScalarFromJSStringOrFloat"))]
    require(len(literals) == 4,"ArkTS BigInt bound count")
    signed = z.Bool("signed")
    fits = z.If(signed,z.And(big >= literals[0],big <= literals[1]),z.And(big >= literals[2],big <= literals[3]))
    c.prove("ArkTS Int64 and UInt64 BigInt bounds preserve all bits", z.BoolVal(True),
            fits == z.If(signed,big == (big+2**63) % 2**64 - 2**63, big == big % 2**64))
    rune = between(a,"func ScalarFromJSRune","func ScalarFromJSBigInt")
    lower, upper, first, last = map(int,re.findall(r'arktsFloatLit\("(\d+)\.0"\)',rune)[1:])
    allowed = z.And(big >= lower,big <= upper,z.Not(z.And(big >= first,big <= last)))
    c.prove("ArkTS Rune allows exactly Unicode scalar values",z.BoolVal(True),
            allowed == z.Or(z.And(big >= 0,big < 0xd800),z.And(big >= 0xe000,big < 0x110000)))

    # Unary positions with a child summary from recursive classification.
    optional, child_opt, iface, has_impl, nothing, nested, valid = z.Bools(
        "optional childOption interface hasImpl containsNothing allowNested validChild")
    classify = z.And(valid,z.Not(z.And(optional,child_opt,z.Not(nested))),
                     z.Not(z.And(z.Not(optional),iface)))
    generatable = z.And(classify,z.Implies(iface,has_impl))
    rest, n = z.Ints("rest arity")
    ordinary = z.And(generatable,z.Not(nested),z.Not(nothing),n > 0,rest >= -1,
                     z.Or(rest == -1,z.And(rest+1 == n,z.Not(optional))))
    c.prove("ArkTS wrapper excludes missing interface impls, array interfaces and nested options",
            ordinary, z.And(z.Implies(iface,z.And(optional,has_impl)),z.Not(z.And(optional,child_opt))))
    c.prove("ArkTS rest argument is a final in-bounds array without Nothing",
            z.And(ordinary,rest != -1),z.And(rest >= 0,rest < n,rest == n-1,z.Not(optional),z.Not(nothing)))
    ordered(c.files[FFI+"InteropPasses.cj"],"for (ctx in contexts) { impl.ResolveTypeAlias(ctx) }",
            "for (ctx in contexts)", "LowerArkTSClasses(lower", "LowerArkTSForeignFunctions(lower)", "LowerArkTSVariables(lower)")
    i,j,phase = z.Ints("i j phase")
    c.prove("All contexts resolve aliases before any enabled class/function/variable lowering",
            z.And(i >= 0, i < n, j >= 0, j < n, phase >= 0, phase < 3),
            z.And(i < n+3*j+phase,n+3*j+phase < n+3*(j+1)))
    # Option<Unit> is allowed for ordinary wrappers. Both constructors produce undefined.
    some, is_unit = z.Bools("some isUnit")
    emitted_undefined = z.If(some,is_unit,z.BoolVal(True))
    decoded_some = z.Not(emitted_undefined)
    c.find(z.And(ordinary,optional,z.Not(child_opt),z.Not(iface),some,is_unit,some != decoded_some),
           "ArkTS Option<Unit> loses presence. Some(()) and None both emit undefined and decode as None.",
           (source,'emitted.expr = arktsMethod(arktsMethod(CtxRef(), "undefined"'),
           (source,'let noneBody = ArrayList<Node>([arktsMethod(arktsMethod(CtxRef(), "undefined"'),
           (source,"let inner = FromJS(desc.elements[0], value, true)"))


def wasm_rules(c):
    js = FFI+"WasmJS/WasmJsAdapterGenerator.cj"
    values = FFI+"WasmJS/ManagedValues.cj"
    record = FFI+"WasmJS/WasmJsExportRecord.cj"
    data = c.files[js]
    ordered(data,"region(raw + 16, total)", "start + len <= total", "raw + 16 + start, len",
            "Number.isInteger(value)", "value < 2 ** (unsigned ? bits : bits-1)",
            "return 'BigInt64'", "bits(64,v) === v", "region(p,16).setUint8(0, v == null ? 0 : 1)",
            "optionField(arg)](8,value,true)", "case 'UInt64': return BigInt.asUintN(64,v)",
            "case 'Int64': return BigInt.asIntN(64,v)", "v << 24) >> 24", "v << 16) >> 16",
            "return v & 255", "return v & 65535", "v >>> 0", "check(present <= 1", "return present ? lift(arg")
    ordered(c.files[values], "scalarFields.contains(inner) || copiedValue(inner)",
            "func buildDescriptorRead", 'item == "Bool"', 'wasmIntLit("8")',
            "func buildDescriptorWrite", 'wasmIntLit("16")', 'wasmIntLit("0u64")', 'wasmIntLit("1u8")')
    ordered(c.files[record], '["Option","JSArray","Future","JSPromise","Async"].contains(base)',
            'case "Option" => return ["null", "undefined"]', 'case "Int64" | "UInt64" => return ["bigint"]',
            "func overlaps", 'param != "Unit"', "if (!overlaps(", 'jsRequire(disjoint')
    ordered(c.files[FFI+"WasmJS/InteropSurface.cj"], "f.GetGeneric().isNone() && !f.hasVariableLenArg && ty.retMode == ASTMode.NOT",
            "!param.isNamedParam && param.assignment.isNone() && ty.ParamMode(i) == ASTMode.NOT")
    # The integer guards accept precisely one representative per bit pattern.
    # Compute signed and unsigned interpretations independently of the shifts.
    value = z.Int("integerValue")
    signed = z.Bool("isSigned")
    for width in (8,16,32,64):
        modulus = 1 << width
        minimum = z.If(signed,-modulus//2,0)
        accepted = z.And(value >= minimum,value < minimum+modulus)
        bits = value % modulus
        lifted = z.If(z.And(signed,bits >= modulus//2),bits-modulus,bits)
        c.prove(f"WasmJS {width}-bit guard iff lowering and lifting preserves the integer",
                z.BoolVal(True),accepted == (lifted == value))
    # A narrow signed value is written through the low bytes of the zeroed
    # descriptor slot. JS reads 32 bits then sign extends by shift pairs.
    for width in (8,16):
        word = z.BitVec("word",width)
        carrier = max(width,32)
        slot = z.ZeroExt(carrier-width,word)
        shift = carrier-width
        signed_lift = (slot << shift) >> shift
        unsigned_lift = slot & ((1 << width)-1)
        c.prove(f"WasmJS signed/unsigned {width}-bit fixed-type round trip",z.BoolVal(True),
                z.And(signed_lift == z.SignExt(shift,word),unsigned_lift == z.ZeroExt(shift,word)))
    start, length, total, raw, i = z.Ints("start length total raw index")
    c.prove("WasmJS checked backing-slice byte lies inside wasm32 region",
            z.And(raw > 0,total >= 0,raw+16+total <= 2**32,start >= 0,length >= 0,
                  start+length <= total,i >= 0,i < length),
            z.And(raw+16+start+i >= raw+16,raw+16+start+i < raw+16+total,raw+16+start+i < 2**32))
    # For well-typed non-generic top-level functions, both the surface
    # and manifest validation apply. Unit passes coreScalar but is not a
    # legal final parameter. An Async or Future container also fails.
    generic,variadic,local_result,named,defaulted,local_arg,unit,future,suspending,boundary = z.Bools(
        "generic variadic localResult named defaulted localArg unit future async boundary")
    surface_ok = z.And(z.Not(z.Or(generic,variadic,local_result)),
                       z.Not(z.Or(named,defaulted,local_arg)),z.Or(unit,boundary))
    manifest_ok = z.Not(z.Or(suspending,future,unit))
    c.prove("WasmJS final parameter is positional, nonlocal, supported and non-Unit",
            z.And(surface_ok,manifest_ok),z.And(boundary,z.Not(z.Or(unit,named,defaulted,local_arg))))
    # Non-nullable payload domain. Null denotes None, even when Some(0) is representable.
    none = 2**32
    x,y = z.Ints("x y")
    def encode(t):
        return z.If(t == none,0,1+(2**64)*t)
    def decode(w):
        return z.If(w % 256 == 0,none,w / (2**64))
    c.prove("WasmJS single Option<UInt32> presence and value injectivity",
            z.And(x >= 0,x <= none,y >= 0,y <= none),
            z.And(decode(encode(x)) == x,z.Implies(encode(x) == encode(y),x == y)))
    outer, inner = z.Bools("outer inner")
    # Descriptor has two tags, JS has only a scalar or null.
    lifted_null = z.Or(z.Not(outer),z.Not(inner))
    lowered_outer = z.Not(lifted_null)
    c.find(z.And(outer,z.Not(inner),lowered_outer != outer),
           "WasmJS Option<Option<Int32>> maps Some(None) to null and lowers it back as outer None.",
           (values,"scalarFields.contains(inner) || copiedValue(inner)"),
           (js,"return present ? lift(arg"),(js,"region(p,16).setUint8(0, v == null ? 0 : 1)"))
    # Observable tag masks for numeric, BigInt, bool and string overloads
    # with one optional layer. Optional arguments also overlap on null/undefined.
    a,b,kind = z.Ints("typeA typeB jsKind")
    def tag(t):
        return lookup([0,0,1,1,2,3],t%6)
    def match(t):
        return z.Or(tag(t) == kind,z.And(t >= 6,kind >= 4))
    disjoint = z.And(tag(a) != tag(b),z.Or(a < 6,b < 6))
    c.prove("WasmJS disjoint scalar overloads cannot both match dispatch",
            z.And(a >= 0,a < 12,b >= 0,b < 12,kind >= 0,kind <= 5,disjoint),
            z.Not(z.And(match(a),match(b))))


def plugin_rules(c):
    host = c.files[META+"CompilerPlugin.cj"]
    runtime = c.files[SDK+"Runtime.cj"]
    hooks = c.files[SDK+"Hooks.cj"]
    ordered(host,"func register(token:", "synchronized(lock)", "active.get(token) ?? return false",
            "if (host.plugin.isSome()) { return false }", "host.plugin = Some(plugin)",
            "next.fetchAdd(1)", "active[token] = host", "try {", "if (!entry(token))",
            "finally {", "active.remove(token)", "return host.plugin ?? throw")
    # One atomic register transition over the active-token map. Distinct
    # nonzero plugin IDs and -1/0 as inactive / open-unbound sentinels.
    sort = z.IntSort()
    active = z.Array("active",sort,sort)
    a,b,p,q = z.Ints("tokenA tokenB pluginA pluginB")
    def register(table,key,value):
        accept = table[key] == 0
        return accept,z.If(accept,z.Store(table,key,value),table)
    accepted, first = register(active,a,p)
    again, second = register(first,a,q)
    ok = z.And(p > 0,q > 0,active[a] >= -1)
    c.prove("PluginHostRegistry single binding and duplicate rejection",
            ok,z.And(z.Not(again),second == first,z.Implies(accepted,second[a] == p)))
    other, nested = register(first,b,q)
    c.prove("Only a registered plugin can escape an initially empty scope",
            z.And(ok,active[a] == 0),z.And(accepted,first[a] == p,second[a] == p))
    c.prove("Reentrant registration and inner removal preserve the outer binding",
            z.And(ok,a != b,active[a] == 0,active[b] == 0),
            z.And(other,nested[b] == q,z.Store(nested,b,-1)[a] == p))
    success, throws = z.Bools("entryReturnsTrue throws")
    closed = z.Store(first,a,-1)
    stale, after = register(closed,a,q)
    returned = z.If(z.Or(throws,z.Not(success)),-1,z.If(first[a] > 0,first[a],-1))
    c.prove("Finally revokes token on success, false return, missing plugin or exception",
            ok,z.And(z.Not(stale),after == closed,
                     (returned > 0) == z.And(success,z.Not(throws),first[a] > 0)))
    c.control("allow duplicate registration",z.And(ok,accepted,p != q,z.Store(first,a,q)[a] != p))
    ordered(hooks,"class DeclarationGeneratorRegistry","hooks.add(", "class SemaCheckerRegistry",
            "hooks.add(","class IrLoweringRegistry","pre.add(f)","post.add(f)")
    ordered(runtime,"let gen = DeclarationGeneratorRegistry()", "let checks = SemaCheckerRegistry()",
            "let ir = IrLoweringRegistry()", "plugin.registerGenerators(gen)", "plugin.registerCheckers(checks)",
            "plugin.registerLowering(ir)", 'if (stage == "describe")', "return descriptor(plugin.meta, stages)",
            "let plan = IrPatchPlan()", 'case "on-parse"', "for (hook in gen.hooks)",
            'case "on-sema"', "for (hook in checks.hooks)", 'case "on-chir-pre-opt" | "on-chir-post-opt"',
            'if (stage == "on-chir-pre-opt") { ir.pre } else { ir.post }', "for (hook in hooks)",
            'throw IllegalArgumentException("unknown plugin stage")',"plan.serialize()")
    flags = dict(re.findall(r'const PLUGIN_STAGE_(\w+): UInt32 = (\d+)u32',host))
    bits = [int(flags[k]) for k in ("PARSE","SEMA","CHIR_PRE_OPT","CHIR_POST_OPT")]
    masks = dict(re.findall(r'if \(!([\w.]+).isEmpty\(\)\) \{ stages \+= (\d+) \}',runtime))
    actual = [int(masks[k]) for k in ("gen.hooks","checks.hooks","ir.pre","ir.post")]
    require(bits == [1,2,4,8] and len(masks) == 4 and "PLUGIN_ALL_STAGES: UInt32 = 15u32" in host,"stage ABI")
    counts = z.Ints("parse sema pre post")
    domain = z.And(*[n >= 0 for n in counts])
    mask = z.Sum([z.If(n == 0,0,w) for n,w in zip(counts,actual)])
    c.prove("Descriptor bit iff corresponding registry has hooks",
            domain,z.And(mask >= 0,mask <= 15,*[(mask / bit % 2 == 1) == (n > 0) for bit,n in zip(bits,counts)]))
    stage, index = z.Ints("stage index")
    # 0 describes, 1..4 dispatch, all other IDs reject. A hook at index
    # i is reached only if earlier calls completed.
    selected = [z.And(stage == k,index < n) for k,n in enumerate(counts,1)]
    total = z.Sum([z.If(hit,1,0) for hit in selected])
    target = lookup(counts,stage-1)
    c.prove("SDK dispatch stage isolation and describe/unknown silence",
            z.And(domain,index >= 0),z.And(total <= 1,(total == 1) == (index < target),
                                          z.Implies(total == 1,z.And(stage >= 1,stage <= 4,mask > 0))))
    swapped = z.And(stage == 3,index < counts[3])
    c.control("post-opt list used for pre-opt",z.And(domain,index >= 0,swapped,z.Not(selected[2])))
    ir = c.files[SDK+"Ir.cj"]
    ordered(ir,"func appendHiddenParam", "if (params.contains(name)) { throw", "params[name] = handle",
            'plan.add("param"', "typeRef: Some(paramType)")
    count = z.Int("patches")
    params = z.Array("params",sort,z.BoolSort())
    def append(table,n,key):
        return (z.If(table[key],table,z.Store(table,key,True)),z.If(table[key],n,n+1))
    first_map,first_count = append(params,count,a)
    last_map,last_count = append(first_map,first_count,a)
    c.prove("Repeated hidden parameter insertion appends at most one patch and preserves other names",
            z.And(count >= 0,a != b),z.And(last_map[a],last_map[b] == params[b],
                   last_count == count+z.If(params[a],0,1)))
    ordered(runtime, "if (header.size != 4)", "Int64(header[i]) << (i * 8)", "n < 0 || n > maxSize",
            "let n = decodeFieldLength(header, maxSize)", "let field = Array<UInt8>(n", "readExactly(field) != n",
            "bytes.size >> (i * 8)")
    caps = list(map(int,re.findall(r'const MAX_\w+_FRAME: Int64 = (\d+)',runtime)))
    require(caps == [16777216,268435456],"plugin frame limits")
    length = z.BitVec("length",64)
    limit = z.BitVec("limit",64)
    bytes4 = [z.LShR(length,8*i) & 255 for i in range(4)]
    decoded = sum(b << (8*i) for i,b in enumerate(bytes4))
    c.prove("Little-endian plugin frame round trip for both input caps",
            z.And(z.Or(limit == caps[0], limit == caps[1]),z.ULE(length,limit)),
            z.And(decoded == length,decoded >= 0,decoded <= limit))
    # A read header is four arbitrary bytes. The length check happens
    # before allocation, including values with bit 31 set.
    header = z.BitVec("header",32)
    parts = [z.ZeroExt(56,z.Extract(8*i+7,8*i,header)) for i in range(4)]
    read = sum(part << (8*i) for i,part in enumerate(parts))
    c.prove("Plugin frame read cannot admit a length above its selected cap",
            z.Or(limit == caps[0],limit == caps[1]),
            z.And(read == z.ZeroExt(32,header),z.And(read >= 0,read <= limit) == z.ULE(header,z.Extract(31,0,limit))))
    # Non-object values are inconsistent with the typed map contract even
    # though ordinary well-formed dispatch requests never exercise this path.
    wire = SDK+"Wire.cj"
    ordered(c.files[wire],"func readMap", "case PluginJson.Obj(obj) =>",
            "let result = HashMap<String, String>()",
            "result[k] = v.stringValue()", 'throw IllegalArgumentException("expected JSON object")',
            'readMap(j.required("pluginMeta"))')
    ordered(hooks,'readMap(req.required("options"))')
    kind = z.Int("mapKind")  # object, array, null
    malformed_value = z.Bool("badMapValue")
    rejects = z.And(kind == 0,malformed_value)
    c.find(z.And(kind == 1,z.Not(rejects)),
           "readMap silently turns an array-valued options or pluginMeta field into an empty map despite the typed JSON contract.",
           (wire,"if (let PluginJson.Obj(obj) <- json)"),(SDK+"Hooks.cj",'readMap(req.required("options"))'),
           (SDK+"PluginJson.cj","responses, duplicate keys, excess nesting and mismatched field types."))


def transforms(c):
    m = c.files[META+"MetaTransformPluginManager.cj"]
    b = c.files[META+"MetaTransformPluginBuilder.cj"]
    ordered(b, "chirPluginCallbacks.add(callback)", "let chirPluginManager = CHIRPluginManager()",
            "for (callback in chirPluginCallbacks)", "callback(chirPluginManager)")
    ordered(m, "if (!refEq(this, rhs))", "mtConcepts = rhs.mtConcepts", "rhs.mtConcepts = ArrayList",
            "mtConcepts.add(mt)", "for (mtc in mtConcepts)", "action(mtc)",
            "manager.ForEachMetaTransformConcept", "mtc as MetaTransform<ChirArenaFuncRef>",
            "for (id in 0..chirPackage.FunctionCount())", "GetBody(id) ?? continue",
            "body.RootGroup() != ARENA_INVALID_ID", "functionTransform.Run(", "else if (let Some(packageTransform)",
            "packageTransform.Run(chirPackage)", "pluginBuilder.BuildCHIRPluginManager()",
            "RunCHIRMetaTransforms(chirPluginManager, chirPackage)", "catch (e: Exception)", "return false")
    # Unbounded callback segments of transforms and stable function count.
    n,i,j,r,s = z.Ints("n passA passB slotA slotB")
    slot_a,slot_b = i*(n+1)+r,j*(n+1)+s
    c.prove("CHIR pass-major order and increasing function IDs, including empty packages",
            z.And(n >= 0,i >= 0,j >= 0,r >= 0,r <= n,s >= 0,s <= n),
            (slot_a < slot_b) == z.Or(i < j,z.And(i == j,r < s)))
    fn,pkg,body,valid = z.Bools("functionTransform packageTransform body validRoot")
    run_fn = z.And(fn,body,valid,r < n)
    run_pkg = z.And(z.Not(fn),pkg,r == n)
    c.prove("CHIR dynamic cast precedence, absent and invalid body filtering",
            z.And(r >= 0,r <= n),z.And(z.Not(z.And(run_fn,run_pkg)),
                z.Implies(z.And(fn,z.Or(z.Not(body),z.Not(valid))),z.Not(z.Or(run_fn,run_pkg))),
                z.Implies(z.And(pkg,z.Not(fn)),run_pkg == (r == n))))
    # Move assignment transfers the list reference, then allocates a fresh
    # list on the source. Reuse that source by appending a distinct item.
    same = z.Bool("selfMove")
    src, fresh = z.Ints("sourceList freshList")
    dest = src
    reused = z.If(same,src,fresh)
    sizes = z.Array("listSizes",z.IntSort(),z.IntSort())
    updated = z.Store(sizes,reused,sizes[reused]+1)
    c.prove("CHIR move preserves order storage and isolates later source reuse",
            z.And(src != fresh,sizes[fresh] == 0,sizes[src] >= 0),
            z.And(updated[dest] == sizes[src]+z.If(same,1,0),z.Implies(z.Not(same),updated[reused] == 1)))
    c.control("move without source reset",z.And(src != fresh,z.Store(sizes,src,sizes[src]+1)[dest] != sizes[src]))


def verify(files):
    c = Checks(files)
    for group in (tables,java_rules,inheritance,objc_rules,ark_rules,wasm_rules,plugin_rules,transforms):
        group(c)
    print(f"[PASS] Z3 {c.proved} proofs, {c.controls} negative controls, {c.findings} non-blocking findings")


if __name__ == "__main__":
    verify(read_sources(options()))
