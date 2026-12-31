"""Optional reproduction with an already built cjcj and a compatible SDK."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PREFIX = "@Annotation\npublic class Tag { public const init() {} }\n"
CASES = {
    "static-field": "class C { static var x: Int64 = 1\n const init() {} }",
    "varray-index": "const a: VArray<Int64, $2> = [1,2]\nconst b = a[0]",
    "inc": "struct S { var x = 0\n const init() { x++ } }",
    "weak-param": "const func f(x: Int64): Int64 { const y = x\n return y }\nconst a = f(1)",
    "nonpublic": "@Annotation\nclass Tag { public const init() {} }",
    "empty-target": PREFIX.replace("@Annotation", "@Annotation[target: []]") + "@Tag\nclass C {}",
    "empty-args": PREFIX + "@Tag[]\nclass C {}",
    "comma": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\n@Tag[1,]\nclass C {}",
    "wrong-target": PREFIX.replace("@Annotation", "@Annotation[target: [Parameter]]") + "@Tag\nclass C {}",
    "nonconst-arg": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\nfunc f(): Int64 { 1 }\n@Tag[f()]\nclass C {}",
    "overflow": "const a: Int8 = 127i8 + 1i8",
    "zero": "const a: Int64 = 1 / 0",
    "safe": "@ConstSafe\nconst func f(): Int64 { var x = 1\n return x }",
    "nested-lambda": "struct S { var x = 0\n const init() { let f = { => this.x = 2 } } }",
    "iface": "interface I { const func f(): Int64 }\nfunc g(i: I): Int64 { i.f() }",
    "super": "open class B { public init() {} }\nclass C <: B { const init() {} }",
    "coalesce": "const a: ?Int64 = Some(1)\nconst b = a ?? 2",
    "nested-write": "struct S { var x = 0\n const init() {} }\nstruct T { var s = S()\n const init() {} }\nfunc f() { const t = T()\n t.s.x = 2 }",
    "extension": "struct S {}\nextend S { static const x = 1 }",
    "overload": "@Annotation\npublic class Tag { public const init() {}\n public init(x: Int64) {} }\n@Tag[2]\nclass C {}",
    "local-param": PREFIX + "func f() { func g(@Tag x: Int64) {} }",
    "this-static": "class C { let a = 1\n const init() {}\n static const func f(): Int64 { a } }",
    "member-arg": "struct S { var x = 0\n const init() {}\n const init(a: Int64) { x = a } }",
    "try-overflow": "const a: Int8 = try { 127i8 + 1i8 } catch (e: OverflowException) { 0i8 }",
    "param-anno": PREFIX + "const func foo(@Tag x: Int64): Int64 { x }",
    "bad-param-anno": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\nfunc f(): Int64 { 1 }\nconst func foo(@Tag[f()] x: Int64): Int64 { x }",
    "call-lambda": "const func f(x: () -> Int64): Int64 { x() }",
    "nonconst-init": "class B { public init() {} }\nconst x = B()",
    "bad-regular-param": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\nfunc f(): Int64 { 1 }\nfunc foo(@Tag[f()] x: Int64): Int64 { x }",
    "bad-global-param": PREFIX.replace("@Annotation", "@Annotation[target: [Type]]")
    + "func foo(@Tag x: Int64): Int64 { x }",
    "bad-init-param": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\nfunc f(): Int64 { 1 }\nclass C { const init(@Tag[f()] x: Int64) {} }",
    "ctor-arg": "@Annotation\npublic class Tag { public const init() {}\n public init(x: Int64) {} }\nconst func foo(@Tag[1] x: Int64): Int64 { x }",
    "bad-enum": PREFIX.replace("@Annotation", "@Annotation[target: [MemberVariable]]")
    + "enum E { | @Tag A | B }",
    "bad-local": PREFIX + "func foo() { @Tag let a = 1 }",
    "param-let": "const func f(): Int64 { let x = 1\n const y = x\n return y }\nconst a = f()",
    "varray-bad-arg": "const a: VArray<Int64, $2> = [1,2]\n@Annotation\npublic class Tag { public const init(x: Int64) {} }\n@Tag[a[1]]\nclass C {}",
    "runtime": "const func f(x: Int64): Int64 { x }\nvar a = 1\nfunc g(): Int64 { f(a) }",
    "prop": "struct S { const init() {}\n prop x: Int64 { get() { 1 } } }\nconst a = S().x",
    "bad-param-used": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\nfunc f(): Int64 { 1 }\npublic const func foo(@Tag[f()] x: Int64): Int64 { x }\nconst a = foo(1)",
    "extend-mut": "struct S { const init() {} }\nextend S { mut const func foo(): Int64 { 1 } }",
    "extend-read": "struct S { public let x = 1\n public const init() {} }\nextend S { public const func foo(): Int64 { x } }",
    "extend-this": "struct S { public let x = 1\n public const init() {} }\nextend S { public const func foo(): Int64 { this.x } }",
    "bad-interface": "interface I { const func f(): Int64 }\nstruct S <: I { public func f(): Int64 { 1 } }",
    "bad-builtin": "@Annotation\nopen class A { const init() {} }",
    "var-in-fn": "const func foo(): Int64 { var x = 0\n return x }",
    "no-ctor": "@Annotation\npublic class Tag { public init() {} }",
    "repeated": PREFIX + "@Tag\n@Tag\nclass C {}",
    "nonpure-lambda": "const f = { => var a = 0\n a }",
    "read-external": "let a = 1\nconst func f(): Int64 { a }",
    "tri": 'const a = "ok"\nconst b = "test ${a}"',
    "empty-meta": "@Annotation[]\npublic class Tag { public const init() {} }",
    "comma-meta": "@Annotation[target: [Type],]\npublic class Tag { public const init() {} }",
    "bad-bang": "@Annotation\npublic class Tag { public const init(x: Int64) {} }\nfunc f(): Int64 { 1 }\n@!Tag[f()]\nclass C {}",
    "bad-global": "var x = 1\nconst b = x",
    "bad-field": "func f(): Int64 { 1 }\nstruct S { let x = f()\n const init() {} }",
    "bad-target-kind": "@Annotation[target: [0]]\npublic class Tag { public const init() {} }",
    "missing": "const a: Int64",
    "runtime-const": "const func f(x: Int64): Int64 { x }\nvar a = 1\nconst b = f(a)",
    "param-global": PREFIX.replace("@Annotation", "@Annotation[target: [Parameter]]")
    + "func foo(@Tag x: Int64): Int64 { x }",
    "array": "const a: Array<Int64> = [1]",
    "varray-size": "const a: VArray<Int64, $2> = [1,2]\nconst b = a.size",
}

# Baseline observations with the inspected checkout's built target/release/bin/cjc.
# Compiler acceptance is independent of specification legality.
ACCEPTED = frozenset(
    """
varray-index inc nonpublic empty-target empty-args iface coalesce local-param member-arg
param-anno bad-param-anno call-lambda bad-init-param ctor-arg varray-bad-arg runtime
bad-param-used extend-mut extend-this repeated empty-meta param-global
""".split()
)


def replay(key):
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
        Path(tmp, "test.cj").write_text(CASES[key] + "\nmain() {}\n")
        p = subprocess.run(
            [os.environ["CJC"], "--output-type=obj", "--save-temps", tmp, "test.cj", "-o", tmp + "/test.o"],
            env=dict(os.environ, TMPDIR=tmp, HOME=tmp),
            cwd=tmp,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
        output = re.sub(r"\x1b\[[0-9;]*m", "", p.stdout)
        if p.returncode not in (0, 1) or (p.returncode and "error:" not in output):
            raise RuntimeError(output[:800])
        verdict = p.returncode == 0
        if verdict and not Path(tmp, "test.o").is_file():
            raise RuntimeError("missing object for " + key)
        status = "accept" if verdict else "reject"
        diagnostic = next((line for line in output.splitlines() if "error:" in line), "")
        print(key, status, diagnostic, flush=True)
        return verdict == (key in ACCEPTED)


if __name__ == "__main__":
    if not os.getenv("CJC"):
        sys.exit("Set CJC to the absolute path of the built compiler. See RULES.md.")
    changed = [key for key in sys.argv[1:] or CASES if not replay(key)]
    if changed:
        sys.exit("Compiler outcomes changed for " + ", ".join(changed))
