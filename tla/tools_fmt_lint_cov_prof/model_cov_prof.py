"""gcov aggregation, big-endian profile framing and weighted prefix trees."""
from collections import Counter
from itertools import product


def gcov(records):
    """processGcovBody after the source header. A branch inherits the last line."""
    line = -1
    noncode, miss, hit, edges = set(), set(), set(), {}
    for row in records:
        fields = row.strip().split(":", 2)
        first = fields[0].strip()
        if not row.strip() or first.startswith(("call", "function", "=")):
            continue
        if len(fields) > 1:
            line = int(fields[1])
            if line == -1:
                raise ValueError(row)
        if first.startswith("-") or "@Test" in row:
            noncode.add(line)
        elif first.startswith("#"):
            miss.add(line)
        elif first[0].isdigit():
            int(first)
            hit.add(line)
        elif first.startswith("branch"):
            words = row.strip().split()
            edges[line, int(words[1])] = int(words[3]) if words[3].isdigit() else 0
        else:
            raise ValueError(row)
    return noncode, miss, hit, edges


def merge(runs, fault=""):
    noncode, miss, hit, edges = set(), set(), set(), {}
    for n, m, h, e in runs:
        noncode.update(n)
        miss.update(m)
        hit.update(h)
        for key, count in e.items():
            edges[key] = count + (0 if fault == "overwrite" else edges.get(key, 0))
    return noncode - hit - miss, miss if fault == "overlap" else miss-hit, hit, edges


def coverage(data, branch):
    _, miss, hit, edges = data
    total, covered = ((len(edges), sum(v > 0 for v in edges.values())) if branch else
                      (len(miss)+len(hit), len(hit)))
    # All generated ratios avoid ambiguous half ties.
    return total, covered, round(1000.0*covered/total)/10 if total and covered else 0.0


def cov_checks(s):
    # Each event is one run for one physical row. Priority and sums are
    # recomputed from the full history, independently of set subtraction.
    rows = (("-:N:x",), ("#####:N:x",), ("2:N:x",),
            ("#####:N:x", "branch 0 never executed"),
            ("1:N:x", "branch 0 taken 0", "branch 1 taken 3"),
            ("1:N:x", "branch 0 taken 2", "branch 1 never executed"))
    status = (0, 1, 2, 1, 2, 2)
    values = ((), (), (), (0,), (0,3), (2,0))
    runs = {(l,r): gcov([row.replace("N", str(l)) for row in rows[r]])
            for l,r in product((1,2), range(len(rows)))}

    def exact(history):
        data = merge(runs[key] for key in history)
        lines = {l: max(status[r] for j,r in history if l == j) for l,_ in history}
        edges = {(l,b): sum(values[r][b] for j,r in history if j == l and b < len(values[r]))
                 for l,r in history for b in range(len(values[r]))}
        if edges != data[3] or any(data[i] != {l for l in lines if lines[l] == i} for i in range(3)):
            return False
        totals = [(sum(v > 0 for v in lines.values()), sum(v == 2 for v in lines.values())),
                  (len(edges), sum(bool(v) for v in edges.values()))]
        for branch, (t,h) in enumerate(totals):
            tenths = (2000*h+t)//(2*t) if t else 0
            if coverage(data, branch) != (t,h,tenths/10) or not 0 <= tenths <= 1000:
                return False
        return True

    s.bfs("gcov priority, branch sums and percentages", [()],
          lambda x: (x+(event,) for event in runs if len(x)<4), exact)
    for fault in ("overwrite", "overlap"):
        pair = [runs[1,3], runs[1,5], runs[1,4]]
        s.negative("coverage "+fault, (set(),set(),{1},{(1,0):2,(1,1):3}), merge(pair), merge(pair,fault))
    p = "cjcov/src/core/parsecov.cj"
    s.require(coverage(gcov(["0:1:x"]), False)[2] == 100, "numeric zero")
    s.find(p, "gcovData.covered.add(lineno)", "0:1:x reports a hit despite zero executions")
    s.require(coverage(gcov(['1:1:println("@Test")']), False)[0] == 0, "literal filter")
    s.find(p, 'newLine.contains("@Test")', 'println("@Test") in a hit row removes executable code from totals')
    orphan = gcov(["branch 0 taken 2", "1:4:x"])
    s.require((-1,0) in orphan[3] and orphan[2] == {4}, "unmapped rows")
    s.find(p, "var lineno: Int64 = -1", "leading branch counted at -1 and out-of-range rows count without a source row")
    s.require(gcov(["1:1:x","branch 0 taken 1","branch 0 taken 0"])[3][1,0] == 0, "repeat edge")
    s.find(p, "branchSubMap[branchField] =", "repeated branch 0 counts 1 then 0 in one input lose the hit")
    try:
        gcov(["1:1:x", "branch 0 taken"])
    except IndexError:
        s.find(p, "Int64.tryParse(fields[3])", "short branch 0 taken reads past the three available fields")
    else:
        raise AssertionError("missing short branch witness")
    large = merge([gcov(["1:1:x", "branch 0 taken 9223372036854775807"]),
                   gcov(["1:1:x", "branch 0 taken 1"])])
    s.require(large[3][1,0] == 2**63, "Int64 addition")
    s.find(p, "newData[key] = newData[key] + value", "merging Int64.Max and 1 for one edge exceeds Int64 without a range check")


class Invalid(ValueError):
    pass


class Cursor:
    def __init__(self, buf):
        self.buf = buf
        self.pos = 0
        self.limit = len(buf)

    def take(self, n):
        if n < 0 or n > self.limit - self.pos:
            raise Invalid("truncated")
        begin = self.pos
        self.pos += n
        return self.buf[begin:self.pos]

    def number(self, n=4):
        return int.from_bytes(self.take(n), "big")

    def end(self, width):
        length = self.number(width)
        if length > self.limit-self.pos:
            raise Invalid("record length")
        return self.pos + length

    def check_count(self, count, stride):
        if count > (self.limit-self.pos)//stride:
            raise Invalid("count")


def heap(c, version, meta, width, objects):
    while c.pos < c.limit:
        tag = c.number(1)
        if tag in (1,2,255):
            c.take(width + (8 if tag == 2 else 0))
            continue
        if tag == 32:
            c.take(meta + (8 if version == 2 else 4))
            continue
        if not 33 <= tag <= 45:
            raise Invalid("heap tag")
        oid = c.number(width)
        if oid in objects:
            raise Invalid("duplicate object")
        shape = (33,34,35,36,33,33,34,35,36,33,34,35,36)[tag-33]
        if shape == 35:
            c.take(4)
            if c.number(1) not in (4,9,10,11):
                raise Invalid("primitive")
            refs = ()
        else:
            if shape == 36:
                c.take(4)
            if shape == 33:
                c.take(meta)
            n = c.number()
            if shape != 33:
                c.take(meta)
            c.check_count(n,width)
            refs = tuple(c.number(width) for _ in range(n))
        objects[oid] = refs


def parse(buf, fault=""):
    c = Cursor(buf)
    magic = c.take(22)[:21]
    if magic not in (b"CANGJIE PROFILE 1.0.1", b"CANGJIE PROFILE 1.0.2"):
        raise Invalid("magic")
    version = int(magic[-1:])
    declared = c.number()
    if declared not in (4,8):
        raise Invalid("ID width")
    width, meta = (8,8) if version == 1 else (declared,4)
    c.take(8)
    strings, frames, traces, samples, objects = {}, {}, {}, {}, {}
    while c.pos < c.limit:
        tag = c.number(1)
        if tag == 1:
            end = c.end(meta)
            if end-c.pos < meta:
                raise Invalid("string length")
            sid = c.number(meta)
            strings[sid] = c.take(end-c.pos).decode()
            continue
        if tag == 2 and version == 2:
            c.take(12)
            continue
        outer = c.limit
        end = c.end(8)
        c.limit = end
        if tag == 2:
            c.take(16)
        elif tag == 4:
            fid, name = c.number(meta), c.number(meta)
            c.take(meta+4)
            frames[fid] = name
        elif tag == 5:
            tid = c.number()
            c.take(4)
            n = c.number()
            c.check_count(n,meta)
            traces[tid] = tuple(c.number(meta) for _ in range(n))
        elif tag == 10:
            c.take(8+2*width)
        elif tag == 12:
            heap(c,version,meta,width,objects)
        elif tag == 13:
            period, n = c.number(), c.number()
            c.check_count(n,8)
            for _ in range(n):
                weight, tid = c.number(), c.number()
                samples[period,tid] = weight
        else:
            c.pos = end
        if c.pos != end and fault != "slack":
            raise Invalid("length mismatch")
        c.pos, c.limit = end, outer
    return objects, samples, traces, frames, strings


def be(value, width=4):
    return (value % (1 << (8*width))).to_bytes(width, "big")


def header(version=2, width=4):
    return b"CANGJIE PROFILE 1.0." + str(version).encode() + b"\0" + be(width) + be(0,8)


def record(tag, body):
    return be(tag,1) + be(len(body),8) + body


def cpu(entries, period=1000):
    return record(13, be(period)+be(len(entries))+b"".join(be(n)+be(tid) for n,tid in entries))


def write_samples(stream, fault=False):
    """ProfileWriter 1.0.2 at a fixed timestamp and frequency."""
    ids, stacks = {}, {}
    for names in stream:
        if not names:
            continue
        encoded = [name.encode() for name in names]
        for name in encoded:
            ids.setdefault(name, len(ids)+1)
        key = (b"".join(encoded) if fault else
               b"".join(str(len(name)).encode()+b":"+name for name in encoded))
        frames = tuple(ids[name] for name in encoded)
        old, count = stacks.get(key, (frames, 0))
        stacks[key] = old, count+1

    parts = [header()]
    for name, i in ids.items():
        parts.append(b"\x01"+be(len(name)+4)+be(i)+name)
    for i in ids.values():
        parts.append(record(4, be(i)+be(i)+bytes(8)))
    entries = []
    for tid, (frames, count) in enumerate(stacks.values(), 1):
        body = be(tid)+be(0)+be(len(frames))+b"".join(map(be, frames))
        parts.append(record(5, body))
        entries.append((count, tid))
    return b"".join(parts) + cpu(entries)


def accepted(data, fault=""):
    try:
        parse(data,fault)
        return True
    except Invalid:
        return False


def report(parsed):
    _, samples, traces, frames, strings = parsed
    stacks = []
    for (_,tid), weight in samples.items():
        if not traces.get(tid) or any(f not in frames for f in traces[tid]):
            raise Invalid("unresolved trace")
        stacks.append((tuple(strings.get(frames[f], "") for f in traces[tid]), weight))
    if not sum(n for _,n in stacks):
        raise Invalid("empty report")
    return stacks


def fold(stacks, fault=""):
    # Tuple keys represent nested children maps, with () as synthetic root.
    counts, flat_self, children = Counter({():0}), Counter(), Counter()
    for names, weight in stacks:
        flat_self[names[0]] += weight
        for name in names:
            children[name] += weight
        if len(names) == 1:
            children[names[0]] -= weight
        path = ()
        counts[path] += weight
        for name in names if fault == "reverse" else reversed(names):
            path += (name,)
            counts[path] += 1 if fault == "unit" else weight
    return counts, flat_self, children


def conserved(stacks, fault=""):
    inc, flat, _ = fold(stacks,fault)
    total = sum(w for _,w in stacks)
    if not (sum(flat.values()) == inc[()] == total):
        return False
    exclusive = 0
    for path, n in inc.items():
        self_count = n - sum(v for p,v in inc.items() if p and p[:-1] == path)
        endpoint = sum(w for names,w in stacks if names == path[::-1])
        if self_count != endpoint or not 0 <= self_count <= n:
            return False
        exclusive += self_count
    return exclusive == total


def profile_checks(s):
    # Serialize whole streams, then pass the decoded stacks to the fold.
    # Distinct names can have identical concatenations, delimiters or NULs.
    names = [(), ("a","bc"), ("ab","c"), ("a",), ("a","a"), ("叶:", "x\0")]
    def round_trip(stream):
        parsed = parse(write_samples(stream))
        want = Counter(path for path in stream if path)
        if not want:
            try:
                report(parsed)
            except Invalid:
                return True
            return False
        got = report(parsed)
        return len(got) == len(want) and dict(got) == want and conserved(got)

    s.bfs("writer to profile parser to flamegraph", [()],
          lambda x: (x+(t,) for t in names if len(x)<4), round_trip)
    pair = names[1:3]
    s.negative("unframed stack names", dict(Counter(pair)),
               dict(report(parse(write_samples(pair)))),
               dict(report(parse(write_samples(pair, True)))))

    # Independent byte fixtures for both versions and both ID widths.
    for v, declared in product((1,2), (4,8)):
        w = 8 if v == 1 else declared
        m = 8 if v == 1 else 4
        base = header(v,declared)
        obj = b"!" + be(7,w) + be(1,m) + be(2) + be(8,w)+be(9,w)
        table = b""
        for i, name in enumerate(("叶", "a"), 1):
            data = name.encode()
            table += b"\x01"+be(m+len(data),m)+be(i,m)+data
            table += record(4, be(i,m)*2 + be(0,m) + be(1))
        table += record(5, be(1)+be(0)+be(2)+be(1,m)+be(2,m))
        stream = base + table + record(12,obj) + cpu([(3,1)])
        p = parse(stream)
        s.require(p[0] == {7:(8,9)} and report(p) == [(("叶","a"),3)], (v,declared))
        for payload in (record(12,obj), cpu([(3,1)])):
            for i in range(1,len(payload)):
                s.require(not accepted(base+payload[:i]), ("partial record",v,declared,i))
        for bad in (record(12,obj+obj), record(12,obj[:-1])+cpu([]),
                    record(12,b"\x00"), record(13,be(0)+be(2**32-1)),
                    record(5,be(1)+be(0)+be(2**32-1)), b"\x0d"+be(2**64-1,8)):
            s.require(not accepted(base+bad), ("malformed frame",bad))
    s.require(not accepted(header(2,3)) and not accepted(header(3)) and
              all(not accepted(header()[:i]) for i in range(34)), "header")
    extra = header()+record(13,be(3)+be(0)+b"x")
    s.negative("CPU trailing bytes", False, accepted(extra), accepted(extra,"slack"))
    # Count/body agreement, including short payloads that would otherwise
    # read from a following record. Trailing zero is not a legal heap subtag.
    def frame_next(state):
        tag,w,n,size,phase = state
        if phase == 0:
            prefix = be(1000) if tag == 13 else b"!"+be(7,w)+be(1)
            buf = (prefix+be(n)+bytes(size))[:size]
            yield tag,w,n,size,1+int(accepted(header(2,w)+record(tag,buf)+cpu([])))
    def frame_safe(state):
        tag,w,n,size,phase = state
        exact = 8+8*n if tag == 13 else 9+w+n*w
        return not phase or (phase == 2) == (size == exact or (tag == 12 and size == 0))
    s.bfs("heap and CPU record framing", product((12,13),(4,8),range(4),range(44),(0,)),
          frame_next, frame_safe)
    events = list(product((("a",),("b",),("a","a"),("b","a"),("a","b","a")), (0,1,3)))
    s.bfs("weighted flamegraph", [()], lambda x: (x+(e,) for e in events if len(x)<4), conserved)
    example = [(("a",),1), (("b","a"),3)]
    for fault in ("reverse","unit"):
        s.negative("flame "+fault, True, conserved(example), conserved(example,fault))
    f = "cjprof/src/hprof.cj"
    s.require(accepted(header()[:21]+b"X"+header()[22:]+cpu([])), "non-NUL header")
    s.find(f, "let magic = String.fromUtf8", "a non-NUL byte at header offset 21 is accepted despite writer framing")
    for payload in (cpu([(1,7),(2,7)]), cpu([(1,7)])+cpu([(2,7)])):
        s.require(parse(header()+payload+cpu([(5,7)],2000))[1] == {(1000,7):2,(2000,7):5}, "duplicate")
    s.find(f, "entries[trace] = n", "same period/trace counts 1 then 2 decode as 2, losing 1 under additive semantics")
    s.require(parse(header()+cpu([(2**32,1)]))[1][1000,1] == 0, "count truncation")
    s.find("cjprof/src/sample_writer.cj", "out.big(counts[i],4)", "UInt64 count 2^32 serializes to zero in four bytes")
    s.require(fold([(("a","a"),1)])[2]["a"] == 2, "flat recursion")
    s.find("cjprof/src/report.cj", "count.children += stack.count", "one recursive [a,a] sample gives flat Children 200%")
    limit = (2**64-1)//10000
    s.require(limit*10000 + limit//2 >= 2**64, "percent intermediate")
    s.find("cjprof/src/report.cj", "part*10000", f"part=total={limit} overflows UInt64 when adding the rounding bias")


def run(s):
    cov_checks(s)
    profile_checks(s)
