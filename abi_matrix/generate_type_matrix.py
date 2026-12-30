#!/usr/bin/env python3
"""Property-based Cangjie differential test generator for Native vs Wasm32 ABI parity.

Emits a standalone runnable Cangjie (`.cj`) program exercising combinations of:
  Types:
    - Int64
    - String
    - Object
    - Array<Int64>
    - VArray<Int64, $4>
    - VArray<Int64, $8>
    - CPointer<Int64>
    - Option<Int64>
    - Option<Object>
    - Node (recursive Option<Node>)
    - @C[align: 64] struct Aligned64
    - @C[align: 128] struct Aligned128

  Verification axes:
    1. subtype checks   (`is`, `as`, `TypeInfo.of<T>().isSubtypeOf(...)`)
    2. interface ext    (`extend T <: MatrixTag` virtual/mtable dispatch)
    3. generic boxing   (generic `Boxed<T>`, `asAny<T>`, `identity<T>`, alignment checks)
    4. std.reflect      (`TypeInfo.of<T>()`, `TypeInfo.of(v)`, `qualifiedName`, subtype parity)

Running the generated program under `--mode native` and `--mode wasm` emits
canonicalized `CASE|<axis>|<subject>|<result>` lines so Native and Wasm32
outputs can be diffed byte-for-byte.

usage: generate_type_matrix.py --mode {native,wasm} [--seed N] [--out FILE]
"""
import argparse
import random
import sys
from pathlib import Path

MATRIX_TYPES = [
    "Int64",
    "String",
    "Object",
    "Array<Int64>",
    "VArray<Int64, $4>",
    "VArray<Int64, $8>",
    "CPointer<Int64>",
    "Option<Int64>",
    "Option<Object>",
    "Node",
    "Aligned64",
    "Aligned128",
]

# Types that participate in `extend T <: MatrixTag` and `Any` boxing cleanly
EXTENDABLE_TYPES = [
    ("Int64", "vInt", "Int64"),
    ("String", "vStr", "String"),
    ("Object", "vObj", "Object"),
    ("Array<Int64>", "vArr", "Array<Int64>"),
    ("Option<Int64>", "vOptIntSome", "Option<Int64>"),
    ("Option<Object>", "vOptObjSome", "Option<Object>"),
    ("Node", "vNode", "Node"),
    ("Aligned64", "vA64", "Aligned64"),
    ("Aligned128", "vA128", "Aligned128"),
]


def render_cangjie(mode: str, seed: int) -> str:
    rng = random.Random(seed)
    ptr_size = 8 if mode == "native" else 4

    # Deterministic property-based selection of cross-type subtype pairs
    subtype_types = [
        "Int64", "String", "Object", "Array<Int64>",
        "Option<Int64>", "Option<Object>", "Node", "Aligned64", "Aligned128",
    ]
    all_pairs = [(a, b) for a in subtype_types for b in subtype_types]
    # Keep all diagonal + Object/Node pairs, plus a seeded sample of off-diagonal pairs
    must_pairs = [(t, t) for t in subtype_types] + [
        ("Node", "Object"),
        ("Object", "Node"),
        ("String", "Object"),
        ("Option<Object>", "Option<Int64>"),
        ("Aligned64", "Aligned128"),
        ("Aligned128", "Aligned64"),
    ]
    extra_pool = [p for p in all_pairs if p not in must_pairs]
    rng.shuffle(extra_pool)
    selected_pairs = must_pairs + extra_pool[:18]

    # Build subtype check statements
    subtype_lines = []
    for lhs, rhs in selected_pairs:
        label = f"{lhs}<:{rhs}"
        subtype_lines.append(
            f'    emit("subtype", "{label}", boolStr(TypeInfo.of<{lhs}>().isSubtypeOf(TypeInfo.of<{rhs}>())))'
        )
    # Include VArray and CPointer self/cross reflection subtype checks
    for special in ("VArray<Int64, $4>", "VArray<Int64, $8>", "CPointer<Int64>"):
        subtype_lines.append(
            f'    emit("subtype", "{special}<:{special}", boolStr(TypeInfo.of<{special}>().isSubtypeOf(TypeInfo.of<{special}>())))'
        )
    subtype_lines.append(
        '    emit("subtype", "VArray<Int64, $4><:VArray<Int64, $8>", '
        'boolStr(TypeInfo.of<VArray<Int64, $4>>().isSubtypeOf(TypeInfo.of<VArray<Int64, $8>>())))'
    )

    # Build interface extension dispatch checks
    ext_lines = []
    for type_name, var_name, expected_tag in EXTENDABLE_TYPES:
        ext_lines.append(f'    emit("iface_ext", "{type_name}", dispatchTag({var_name}))')
        ext_lines.append(
            f'    emit("iface_is", "{type_name}", boolStr(({var_name} as MatrixTag).isSome()))'
        )
    ext_lines.append('    emit("iface_ext", "Option<Int64>:None", dispatchTag(vOptIntNone))')
    ext_lines.append('    emit("iface_ext", "Option<Object>:None", dispatchTag(vOptObjNone))')

    # Build generic boxing checks (including ti.align=64/128 generic layout & Option niche)
    boxing_lines = [
        '    let bInt = Boxed<Int64>(vInt)',
        '    let bStr = Boxed<String>(vStr)',
        '    let bObj = Boxed<Object>(vObj)',
        '    let bArr = Boxed<Array<Int64>>(vArr)',
        '    let bOptIntSome = Boxed<Option<Int64>>(vOptIntSome)',
        '    let bOptIntNone = Boxed<Option<Int64>>(vOptIntNone)',
        '    let bOptObjSome = Boxed<Option<Object>>(vOptObjSome)',
        '    let bOptObjNone = Boxed<Option<Object>>(vOptObjNone)',
        '    let bNode = Boxed<Node>(vNode)',
        '    let bA64 = Boxed<Aligned64>(vA64)',
        '    let bA128 = Boxed<Aligned128>(vA128)',
        '    emit("generic_box", "Int64", "${bInt.unbox()}")',
        '    emit("generic_box", "String", bStr.unbox())',
        '    emit("generic_box", "Object", boolStr(refEq(bObj.unbox(), vObj)))',
        '    emit("generic_box", "Array<Int64>", "${bArr.unbox().size}:${bArr.unbox()[0]}:${bArr.unbox()[2]}")',
        '    emit("generic_box", "Option<Int64>:Some", "${bOptIntSome.unbox().getOrThrow()}")',
        '    emit("generic_box", "Option<Int64>:None", boolStr(bOptIntNone.unbox().isNone()))',
        '    emit("generic_box", "Option<Object>:Some", boolStr(bOptObjSome.unbox().isSome()))',
        '    emit("generic_box", "Option<Object>:None", boolStr(bOptObjNone.unbox().isNone()))',
        '    emit("generic_box", "Node:depth", "${bNode.unbox().chainLen()}")',
        '    emit("generic_box", "Aligned64", "${bA64.unbox().tag}:${bA64.unbox().value}")',
        '    emit("generic_box", "Aligned128", "${bA128.unbox().tag}:${bA128.unbox().value}")',
        '    emit("generic_box", "VArray<Int64, $4>", "${v4[0]}:${v4[3]}")',
        '    emit("generic_box", "VArray<Int64, $8>", "${v8[0]}:${v8[7]}")',
        '    emit("generic_box", "CPointer<Int64>:isNull", boolStr(vPtr.isNull()))',
        '    // Over-aligned @C layout checks (catches sext i8 ti.align == 128 -> -128)',
        '    let a64Ok = alignOf<Aligned64>() == 64 && sizeOf<Aligned64>() == 64',
        '    let a128Ok = alignOf<Aligned128>() == 128 && sizeOf<Aligned128>() == 128',
        '    let ptrAlignOk = alignOf<CPointer<Int64>>() == EXPECTED_PTR_SIZE',
        '    emit("layout", "Aligned64", boolStr(a64Ok))',
        '    emit("layout", "Aligned128", boolStr(a128Ok))',
        '    emit("layout", "CPointer<Int64>:ptrAlign", boolStr(ptrAlignOk))',
        '    // Generic TypeInfo round-trip through Any',
        '    emit("any_roundtrip", "Int64", boolStr((asAny<Int64>(vInt) as Int64).getOrThrow() == vInt))',
        '    emit("any_roundtrip", "String", boolStr((asAny<String>(vStr) as String).getOrThrow() == vStr))',
        '    emit("any_roundtrip", "Node", boolStr((asAny<Node>(vNode) as Node).getOrThrow().chainLen() == 3))',
        '    emit("any_roundtrip", "Aligned64", boolStr((asAny<Aligned64>(vA64) as Aligned64).getOrThrow().value == 640u32))',
        '    emit("any_roundtrip", "Aligned128", boolStr((asAny<Aligned128>(vA128) as Aligned128).getOrThrow().value == 1280u32))',
    ]

    # Build std.reflect checks across all 12 types
    reflect_lines = [
        '    emit("reflect", "Int64:eq", boolStr(TypeInfo.of<Int64>() == TypeInfo.of(vInt)))',
        '    emit("reflect", "String:eq", boolStr(TypeInfo.of<String>() == TypeInfo.of(vStr)))',
        '    emit("reflect", "Object:eq", boolStr(TypeInfo.of<Object>() == TypeInfo.of(vObj)))',
        '    emit("reflect", "Array<Int64>:eq", boolStr(TypeInfo.of<Array<Int64>>() == TypeInfo.of(vArr)))',
        '    emit("reflect", "Option<Int64>:eq", boolStr(TypeInfo.of<Option<Int64>>() == TypeInfo.of(vOptIntSome)))',
        '    emit("reflect", "Option<Object>:eq", boolStr(TypeInfo.of<Option<Object>>() == TypeInfo.of(vOptObjSome)))',
        '    emit("reflect", "Node:eq", boolStr(TypeInfo.of<Node>() == TypeInfo.of(vNode)))',
        '    emit("reflect", "Aligned64:eq", boolStr(TypeInfo.of<Aligned64>() == TypeInfo.of(vA64)))',
        '    emit("reflect", "Aligned128:eq", boolStr(TypeInfo.of<Aligned128>() == TypeInfo.of(vA128)))',
        '    emit("reflect", "VArray<Int64, $4>:nonEmptyName", boolStr(!TypeInfo.of<VArray<Int64, $4>>().qualifiedName.isEmpty()))',
        '    emit("reflect", "VArray<Int64, $8>:nonEmptyName", boolStr(!TypeInfo.of<VArray<Int64, $8>>().qualifiedName.isEmpty()))',
        '    emit("reflect", "CPointer<Int64>:nonEmptyName", boolStr(!TypeInfo.of<CPointer<Int64>>().qualifiedName.isEmpty()))',
        '    emit("reflect", "VArray4!=VArray8", boolStr(TypeInfo.of<VArray<Int64, $4>>() != TypeInfo.of<VArray<Int64, $8>>()))',
        '    emit("reflect", "Boxed<Aligned64>!=Boxed<Aligned128>", boolStr(TypeInfo.of<Boxed<Aligned64>>() != TypeInfo.of<Boxed<Aligned128>>()))',
        '    emit("reflect", "Boxed<Node>:eq", boolStr(TypeInfo.of<Boxed<Node>>() == TypeInfo.of(bNode)))',
    ]

    return f"""// Auto-generated by abi_matrix/generate_type_matrix.py
// Mode: {mode} (EXPECTED_PTR_SIZE = {ptr_size}), Seed: {seed}
// Covers: {", ".join(MATRIX_TYPES)}
// Axes:   subtype checks, interface extensions, generic boxing, std.reflect

import std.reflect.*

const EXPECTED_PTR_SIZE: UIntNative = {ptr_size}

public interface MatrixTag {{
    func matrixTag(): String
}}

public class Node {{
    public let id: Int64
    public let next: Option<Node>

    public init(id: Int64, next: Option<Node>) {{
        this.id = id
        this.next = next
    }}

    public func chainLen(): Int64 {{
        match (this.next) {{
            case Some(n) => 1 + n.chainLen()
            case None => 1
        }}
    }}
}}

@C[align: 64]
public struct Aligned64 {{
    public var tag: UInt8 = 64u8
    public var value: UInt32 = 640u32
}}

@C[align: 128]
public struct Aligned128 {{
    public var tag: UInt8 = 128u8
    public var value: UInt32 = 1280u32
}}

public class Boxed<T> {{
    private let value: T

    public init(v: T) {{
        this.value = v
    }}

    public func unbox(): T {{
        this.value
    }}
}}

extend Int64 <: MatrixTag {{
    public func matrixTag(): String {{ "Int64:${{this}}" }}
}}

extend String <: MatrixTag {{
    public func matrixTag(): String {{ "String:${{this}}" }}
}}

extend Object <: MatrixTag {{
    public func matrixTag(): String {{ "Object" }}
}}

extend Array<Int64> <: MatrixTag {{
    public func matrixTag(): String {{ "Array<Int64>:${{this.size}}" }}
}}

extend Option<Int64> <: MatrixTag {{
    public func matrixTag(): String {{
        match (this) {{
            case Some(v) => "Option<Int64>:Some(${{v}})"
            case None => "Option<Int64>:None"
        }}
    }}
}}

extend Option<Object> <: MatrixTag {{
    public func matrixTag(): String {{
        match (this) {{
            case Some(_) => "Option<Object>:Some"
            case None => "Option<Object>:None"
        }}
    }}
}}

extend Node <: MatrixTag {{
    public func matrixTag(): String {{ "Node:${{this.id}}:len=${{this.chainLen()}}" }}
}}

extend Aligned64 <: MatrixTag {{
    public func matrixTag(): String {{ "Aligned64:${{this.tag}}:${{this.value}}" }}
}}

extend Aligned128 <: MatrixTag {{
    public func matrixTag(): String {{ "Aligned128:${{this.tag}}:${{this.value}}" }}
}}

func asAny<T>(v: T): Any {{
    v
}}

func dispatchTag(t: MatrixTag): String {{
    t.matrixTag()
}}

func boolStr(b: Bool): String {{
    if (b) {{ "true" }} else {{ "false" }}
}}

func emit(axis: String, subject: String, result: String): Unit {{
    println("CASE|${{axis}}|${{subject}}|${{result}}")
}}

main(): Int64 {{
    let vInt: Int64 = 42
    let vStr: String = "cjcj-abi"
    let vObj: Object = Object()
    let vArr: Array<Int64> = [10, 20, 30]
    var v4: VArray<Int64, $4> = [1, 2, 3, 4]
    var v8: VArray<Int64, $8> = [1, 2, 3, 4, 5, 6, 7, 8]
    let vPtr: CPointer<Int64> = CPointer<Int64>()
    let vOptIntSome: Option<Int64> = Some(77)
    let vOptIntNone: Option<Int64> = None
    let vOptObjSome: Option<Object> = Some(vObj)
    let vOptObjNone: Option<Object> = None
    let vNode: Node = Node(1, Some(Node(2, Some(Node(3, None)))))
    let vA64: Aligned64 = Aligned64()
    let vA128: Aligned128 = Aligned128()

    // 1. Subtype matrix
{chr(10).join(subtype_lines)}

    // 2. Interface extensions
{chr(10).join(ext_lines)}

    // 3. Generic boxing & layout invariants
{chr(10).join(boxing_lines)}

    // 4. std.reflect parity
{chr(10).join(reflect_lines)}

    println("MATRIX_DONE|mode=canonical|seed={seed}")
    return 0
}}
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate differential Native vs Wasm32 Cangjie ABI type-matrix test."
    )
    parser.add_argument(
        "--mode",
        choices=("native", "wasm"),
        default="native",
        help="target mode for pointer-width expectation (output stays canonicalized for diffing)",
    )
    parser.add_argument("--seed", type=int, default=2026, help="PRNG seed for subtype pair sampling")
    parser.add_argument("-o", "--out", type=Path, help="output .cj file path (default: stdout)")
    args = parser.parse_args()

    src = render_cangjie(args.mode, args.seed)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(src, encoding="utf-8")
        print(f"Wrote {args.out} ({len(src.splitlines())} lines, mode={args.mode}, seed={args.seed})")
    else:
        sys.stdout.write(src)
    return 0


if __name__ == "__main__":
    sys.exit(main())
