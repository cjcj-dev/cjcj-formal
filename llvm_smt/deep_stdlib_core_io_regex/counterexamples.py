#!/usr/bin/env python3
"""SAT queries for actual paths, independent of the paired mutation controls."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
import json
from engine import A, Body, HERE, I, M, N, O, between, constant, inside, pins
from z3 import BitVec, Bool, BoolVal, Bools, IntVal, Ints, Solver, UGT, ULT, sat


def witness(name, path, **values):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(path)
    result = check_z3(solver)
    if result != sat:
        raise RuntimeError((name, result))
    model = solver.model()
    print(
        name, "SAT", ", ".join(f"{k}={model.eval(v, model_completion=True)}" for k, v in values.items())
    )


n, i, j, a, b, s, e, p, k, r = Ints("size index next begin stop start end position count result")
lead = BitVec("lead", 8)
q = Body("core/char_extension", 111)
C = "core/string_common"
high = [constant(C, f"HIGH_{i}_UInt8") for i in range(1, 6)]
accepted = N(
    O(q.g(112, i, n), q.g(117, lead, high[0]), q.g(121, lead, high[1]), q.g(126, lead, high[4]))
)
q = Body("core/char_extension", 136)
width = I(
    q.x(139, lead, high[2], rx=r"case (.*) =>"),
    int(q.at(139).split()[-1]),
    I(
        q.x(140, lead, high[3], rx=r"case (.*) =>"),
        int(q.at(140).split()[-1]),
        int(q.at(141).split()[-1]),
    ),
)
invalid = O(ULT(lead, 194), UGT(lead, 244))
for value in (0xC0, 0xF5):
    witness("C1", A(accepted, invalid, lead == value, i == 0, n == 4), lead=lead, width=width)
q = Body("core/char_extension", 208)
prev = q.x(209, i)
witness("C2", A(n == 1, i == 2, q.g(212, prev), N(inside(prev, n))), size=n, index=i, access=prev)
q = Body("core/string", 3161)
other = Body("core/array", 666)
hs = Bool("hasStart")
begin = q.x(3162, i)
array_begin = I(other.g(667, hs), i, 0)
witness(
    "C3",
    A(i == 1, n == 2, N(hs), N(q.g(3179, begin, n, n)), begin != array_begin),
    hasStart=hs,
    stringStart=begin,
    arrayStart=array_begin,
    end=n,
)
continuation = lambda q, line, pos, n, ch: q.g(
    line, pos, n, ch, aliases={q.match(line, r"(arrayGetUnchecked\(.*?\)\))")[1]: "byte"}
)
slice_body = q
for key, line, guard, empty in [
    ("io/byte_buffer", 116, 117, 121),
    ("io/byte_buffer", 135, 136, 140),
    ("io/buffered_input_stream", 69, 70, 75),
]:
    q = Body(key, line)
    q.need("return 0")
    early = q.g(guard, n)
    witness(
        "I1",
        A(n == (-1 if line == 69 else 0), k == 0, early, q.g(empty, k)),
        line=IntVal(line),
        available=n,
        destination=k,
        returned=I(early, 0, -1),
    )
q = Body("io/byte_buffer", 162)
q.need("return None")
witness("I2", A(n == 0, q.g(163, n)), available=n, returnsNone=q.g(163, n))
q = Body("io/byte_buffer", 182)
new_end = p + q.x(187, I(q.g(183, n), n, 0), k)
witness(
    "I3",
    A(p == 3, n == -2, k == 0, N(q.g(185, k, 4, p)), new_end > p + n),
    start=p,
    oldEnd=p + n,
    written=k,
    newEnd=new_end,
)
q = Body("io/buffered_output_stream", 158)
q.match(0, r"finally\s*\{\s*outputStream.close\(\)\s*_closed = true")
fails, wasClosed = Bools("closeThrows wasClosed")
newClosed = I(A(q.g(159, wasClosed, aliases={"isClosed()": "closed"}), fails), wasClosed, True)
witness("I4", A(N(wasClosed), fails, N(newClosed)), throws=fails, closedFlag=newClosed)

q = Body("io/string_writer", 182)
wrapper, resource_closed = Bools("wrapperClosed underlyingClosed")
broadcast = Body("io/buffered_output_stream", 113)
broadcast.need("_closed || ((outputStream as Resource)?.isClosed() ?? false)")
witness(
    "I5",
    A(
        N(wrapper),
        resource_closed,
        O(wrapper, resource_closed),
        N(q.g(183, wrapper)),
        k == 1,
        p == 0,
        n == 4096,
        N(q.g(186, k, n, p)),
    ),
    wrapper=wrapper,
    underlying=resource_closed,
    buffered=k,
)
q = Body("io/byte_buffer", 257)
growth = Body("io/byte_buffer", 372)
q.need("checkGrowSize(myData.size, additional)")
witness(
    "I6",
    A(p == 0, n == 1, k == M, N(q.g(262, p, n, p, k)), growth.g(373, n, k), p + k <= M),
    capacity=n,
    occupied=p,
    additional=k,
    requestedEnd=p + k,
    chosenMinimum=n + k,
)
q = Body("core/string_builder", 714)
witness("C4", A(p == 0, n == 32, k == -1, q.g(715, n, p, k)), end=p, capacity=n, additional=k)

file = "regex/matcher"
q = Body(file, 262)
region = A(N(q.g(263, a, n)), N(q.g(266, b, n)), N(q.g(269, a, b)), between(s, 0, n), between(e, s, n))
q = Body(file, 45)
full = A(N(q.g(46, a)), N(q.g(52, e, s, n)))
witness(
    "R1",
    A(region, n == 2, a == 1, b == 2, s == a, e == b, N(full)),
    begin=a,
    end=b,
    start=s,
    stop=e,
    accepted=full,
)
witness(
    "R1",
    A(region, n == 2, a == 0, b == 1, s == 0, e == n, full, e > b),
    begin=a,
    end=b,
    start=s,
    stop=e,
    accepted=full,
)
q = Body(file, 64)
q.need("return regex.findFromAnchored(input, begin, group: true)")
witness("R2", A(region, n == 2, s == a, a == 0, b == 1, e == n, e > b), regionEnd=b, start=s, stop=e)
q = Body(file, 133)
q.need("regex.findAll(input, group: true)")
scan = Body("regex/regex", 190)
origin = int(scan.at(194).split()[-1])
witness(
    "R3",
    A(region, n == 2, a == 1, b == 2, s == origin, e == s + 1, s < a),
    begin=a,
    end=b,
    start=s,
    stop=e,
)
q = Body("regex/regex", 123)
stop = q.step(152, e)
byte = BitVec("nextByte", 8)
dot_ok = N(q.g(147, i, j, BoolVal(True), e, n, lead, aliases={"input[end]": "byte"}))
witness(
    "R4",
    A(
        n == 3,
        s == 0,
        i == 1,
        j == 1,
        e == s + i,
        lead == 0xC3,
        byte == 0xA9,
        dot_ok,
        continuation(slice_body, 3186, stop, n, byte),
    ),
    size=n,
    spanEnd=stop,
    atEnd=byte,
)
q = Body("regex/regex", 594)
witness("R5", A(k == 0, q.g(595, k), k <= 0), limit=k, returnsInput=q.g(595, k))
q = Body("argopt/arg_opt", 372)
cut = int(q.match(377, r"\[0\.\.(\d+)\]")[1])
witness(
    "A1",
    A(
        n == 3,
        byte == 0xA9,
        N(q.g(373, n, aliases={"args[i].size": "len"})),
        continuation(slice_body, 3186, IntVal(cut), n, byte),
    ),
    size=n,
    cut=IntVal(cut),
    atCut=byte,
)
q.need("shortStr.indexOf(key[1])", 'this.argMap.add(key, "")')
format_bytes = b"a:"
seen = q.g(379, i)
arg = N(q.g(380, i, n))
witness(
    "A2",
    A(
        n == len(format_bytes),
        i == format_bytes.index(b":"),
        seen,
        N(arg),
        q.g(386, k, aliases={"args[i].size": "len"}),
        k == 2,
    ),
    colonIndex=i,
    hasArgument=arg,
    tokenSize=k,
)
q = Body("argopt/arg_opt", 330)
q.need("optArg = args[i + 1]")
witness(
    "A3",
    A(i == 0, n == 2, s == -1, q.g(361, BoolVal(True), s), N(q.g(362, i, n)), lead == 45),
    optionIndex=i,
    valueIndex=i + 1,
    valueFirstByte=lead,
)
q = Body("argopt/arg_opt", 372)
witness(
    "A4",
    A(n == 5, N(q.g(386, n, aliases={"args[i].size": "len"})), q.g(393, i, k), i == 3, k == 4),
    firstTokenSize=n,
    finalOption=i,
    argc=k,
)
q = Body("argopt/arg_opt", 330)
witness(
    "A5",
    A(s == 7, q.g(358, BoolVal(False), BoolVal(False), s)),
    split=s,
    unparsed=q.g(358, BoolVal(False), BoolVal(False), s),
)
pins_saved = json.loads((HERE / "source_sha256.json").read_text())
if any(pins_saved[f] != sha for f, sha in pins.items()):
    raise RuntimeError("source drift")
