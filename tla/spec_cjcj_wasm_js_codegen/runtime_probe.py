"""Replay the straight-line builder DSL in WasmRuntimeHelpers.cj, without cjc.

The module envelope and LEB encodings are independent Python implementations.
Unknown statements fail closed. Only the generated Wasm is passed to V8.
"""

import json
import re
import struct
import subprocess
from base64 import b64encode
from pathlib import Path

HEADER = b"\0asm\1\0\0\0"


def leb(x, signed=False):
    if x < 0 and not signed:
        raise ValueError(x)
    data = bytearray()
    while True:
        b = x & 127
        x >>= 7
        if x == (-1 if signed and b & 64 else 0):
            return bytes(data) + bytes([b])
        data.append(b | 128)


def sized(b):
    return leb(len(b)) + b


def section(tag, body):
    return bytes([tag]) + sized(body)


def vec(items):
    return leb(len(items)) + b"".join(items)


def constant(x):
    return b"\x41" + leb(x, True) + b"\x0b"


def extract(binary):
    types = {k: int(v, 16) for k, v in re.findall(r"let (WASM_\w+): UInt8 = 0x(\w+)u8", binary)}
    assert_equal(
        [types["WASM_" + k] for k in ("I32", "I64", "F32", "F64", "VOID")], [127, 126, 125, 124, 64]
    )
    ops = {
        k: int(v, 16)
        for k, v in re.findall(r"func (\w+)\([^\n]*?\): Unit \{ code.byte\(0x(\w+)u8\)", binary)
    }
    mem = {
        k: (int(v, 16), int(e))
        for k, v, e in re.findall(r"func (\w+)\([^\n]*?\): Unit \{ memOp\(0x(\w+)u8, (\d+)u32,", binary)
    }
    names = "i32Load i64Load f32Load f64Load i32Load8S i32Load8U i32Load16S i32Load16U i32Store i64Store f32Store f64Store i32Store8 i32Store16".split()
    assert_equal(
        [mem[k] for k in names],
        list(zip([*range(40, 48), *range(54, 60)], [2, 3, 2, 3, 0, 0, 1, 1, 2, 3, 2, 3, 0, 1])),
    )
    names = "unreachable nop block loop ifOp elseOp end br brIf returnOp call drop select localGet localSet localTee globalGet globalSet memorySize memoryGrow memoryCopy memoryFill i32Const i64Const f32Const f64Const".split()
    assert_equal(
        [ops[k] for k in names],
        [
            0,
            1,
            2,
            3,
            4,
            5,
            11,
            12,
            13,
            15,
            16,
            26,
            27,
            32,
            33,
            34,
            35,
            36,
            63,
            64,
            252,
            252,
            65,
            66,
            67,
            68,
        ],
    )
    for name, sub in (("memoryCopy", 10), ("memoryFill", 11)):
        if f"func {name}(): Unit {{ code.byte(0xFCu8); code.u32({sub}u32)" not in binary:
            raise ValueError(name)
    return types, ops, mem


def assert_equal(value, expected):
    if value != expected:
        raise ValueError(f"compiler encoding drift: {value} vs {expected}")


def number(expr, env):
    value = re.sub(r"^Int32\((.*)\)$", r"\1", expr)
    if value in env:
        return env[value]
    return int(re.sub(r"u(?:8|32|64)$", "", value), 0)


def instruction(stmt, env, ops, mem):
    m = re.fullmatch(r"f\.(\w+)\((.*)\)", stmt)
    if not m:
        raise ValueError(f"unrecognized builder statement {stmt}")
    op, arg = m.groups()
    arg = arg.split(": ")[-1]
    if op == "op":
        return bytes([number(arg, env)])
    if op in mem:
        code, exp = mem[op]
        return bytes([code, exp]) + leb(number(arg or "0", env))
    code = bytes([ops[op]])
    if op in ("block", "loop", "ifOp"):
        return code + bytes([env[arg or "WASM_VOID"]])
    if op in ("memoryGrow", "memorySize"):
        return code + b"\0"
    if op in ("memoryCopy", "memoryFill"):
        return code + (b"\x0a\0\0" if op == "memoryCopy" else b"\x0b\0")
    if op == "f64Const":
        return code + struct.pack("<d", float(arg))
    if op == "f64ConstBits":
        return code + struct.pack("<Q", number(arg, env))
    if arg:
        code += leb(number(arg, env), op in ("i32Const", "i64Const"))
    return code


def helper(body, env, ops, mem):
    sig = re.search(r"mod.addFunc\(\[(.*?)\], \[(.*?)\]\)", body)
    params, results = [bytes(env[t] for t in re.findall(r"\w+", group)) for group in sig.groups()]
    locals_ = []
    instructions = bytearray()
    for line in body[sig.end() :].splitlines():
        for word in line.split("//")[0].split(";"):
            stmt = word.strip()
            if not stmt or stmt == "return idx":
                continue
            if stmt.startswith("let "):
                name, val = stmt[4:].split(" = ")
                local = re.fullmatch(r"f.addLocal\((\w+)\)", val)
                if local:
                    env[name] = len(params) + len(locals_)
                    locals_.append(bytes([1, env[local[1]]]))
                else:
                    env[name] = number(val, env)
            else:
                instructions.extend(instruction(stmt, env, ops, mem))
    return b"\x60" + sized(params) + sized(results), sized(vec(locals_) + instructions + b"\x0b")


def module(binary, runtime):
    env, ops, mem = extract(binary)
    env.update(gHeapPtr=0, impPrint=0, impPanic=1)
    types = [b"\x60\3\x7f\x7f\x7f\0", b"\x60\2\x7f\x7f\0"]
    imports = [sized(b"cj") + sized(name) + bytes([0, i]) for i, name in enumerate([b"print", b"panic"])]
    bodies, exports, segments = [], [sized(b"memory") + b"\2\0", sized(b"heap") + b"\3\0"], []

    def setting(name):
        return int(re.search(rf"{name}: UInt32 = (\d+)u32", binary)[1])

    start, minimum, maximum = map(setting, ["nextDataOffset", "initialPages", "maxPages"])
    data_matches = re.findall(r"(data\w+) = mod.addData\((.+), align: 1u32\)", runtime)
    if not data_matches:
        for name, prop_body in re.findall(
            r"public prop (data\w+): UInt32 \{ get\(\) \{\n(.*?)\n    \} \}", runtime, re.DOTALL
        ):
            m_data = re.search(r"mod\.addData\((.+?), align: 1u32\)", prop_body)
            if m_data:
                data_matches.append((name, m_data[1]))
    for name, literal in data_matches:
        data = b"\n" if literal == "[10u8]" else json.loads(literal.removesuffix(".toArray()")).encode()
        env[name] = start
        segments.append(b"\0" + constant(start) + sized(data))
        start += len(data)
    defs = {
        name: (re.findall(r"(\w+): ", args), body)
        for name, args, body in re.findall(
            r"private func (emit\w+)\((.*?)\): UInt32 \{(.*?)\n\}", runtime, re.DOTALL
        )
    }
    used = set()
    calls = [
        (symbol, name, argv, {})
        for symbol, name, argv in re.findall(
            r"^ +([a-zA-Z]+\w*) = (emit\w+)\((.*)\)$", runtime, re.MULTILINE
        )
    ]
    if not calls:
        for symbol, prop_body in re.findall(
            r"public prop (fn\w+): UInt32 \{ get\(\) \{\n(.*?)\n    \} \}", runtime, re.DOTALL
        ):
            m_call = re.search(r"let v = (emit\w+)\(([^)]+)\)", prop_body)
            if not m_call:
                continue
            extra = {}
            m_len = re.search(r"let len: Int32 = if \(compactTraps\) \{ \d+ \} else \{ (\d+) \}", prop_body)
            if m_len:
                extra["len"] = int(m_len[1])
            calls.append((symbol, m_call[1], m_call[2], extra))
    for symbol, name, argv, extra in calls:
        params, body = defs[name]
        actual = argv.split(", ")
        assert_equal((len(actual), actual[0]), (len(params), "mod"))
        local = env.copy()
        local.update(extra)
        local.update((key, number(val, local)) for key, val in zip(params[1:], actual[1:]))
        sig, code = helper(body, local, ops, mem)
        env[symbol] = len(types)
        exports.append(sized(symbol.encode()) + b"\0" + leb(len(types)))
        types.append(sig)
        bodies.append(code)
        used.add(name)
    assert_equal(set(defs), used)
    base = max(4096, (start + 15) & -16)
    wasm = (
        HEADER
        + section(1, vec(types))
        + section(2, vec(imports))
        + section(3, vec([leb(i) for i in range(2, len(types))]))
        + section(5, b"\1\1" + leb(minimum) + leb(maximum))
        + section(6, b"\1\x7f\1" + constant(base))
        + section(7, vec(exports))
        + section(10, vec(bodies))
        + section(11, vec(segments))
    )
    return wasm, len(bodies), minimum, maximum, start


def run(binary, runtime):
    wasm, count, minimum, maximum, start = module(binary, runtime)
    payload = dict(wasm=b64encode(wasm).decode(), lo=minimum, hi=maximum, start=start)
    options = subprocess.check_output(["node", "--v8-options"], text=True, timeout=3)
    flags = ["--experimental-wasm-exnref"] if "--experimental-wasm-exnref " in options else []
    proc = subprocess.run(
        ["node", *flags, str(Path(__file__).with_name("validate.cjs"))],
        input=json.dumps(payload),
        check=False,
        text=True,
        capture_output=True,
        timeout=9,
    )
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    report = json.loads(proc.stdout)
    print(
        f"[WASM] V8 validated {count} extracted runtime bodies, {report['scalars']} Unicode scalars, "
        f"allocator boundaries and EH probes ({report['eh']})"
    )
    return report
