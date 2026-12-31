"""Check Cangjie tables against the Unicode release named in unicode_extension.cj."""
import re
from pathlib import Path
from zipfile import ZipFile

SOURCE = "unicode/unicode_extension.cj"


def scalar(c):
    return 0 <= c <= 0x10ffff and not 0xd800 <= c <= 0xdfff


def lookup(rows, cp):
    # Half-open interval as in isRuneInRange / findCaseRange.
    low, high = 0, len(rows)
    while low < high:
        mid = (low + high) // 2
        row = rows[mid]
        if cp < row[0]:
            high = mid
        elif cp > row[1]:
            low = mid + 1
        else:
            return row
    return None


def parse(text):
    tables = {}
    for line, raw in enumerate(text.splitlines(), 1):
        m = re.match(r'let (\w+): Array<(\w+Range)> = \[', raw)
        if m:
            name, kind = m.groups()
            rows = tables[name] = []
            continue
        m = re.match(r'\s+(\w+Range)\((.*)\)', raw)
        if not m or not tables:
            continue
        assert m[1] == kind
        if kind == 'SpecialCaseRange':
            a = b = int(m[2].split(',')[0], 0)
            lower, title, upper = (tuple(int(n, 0) for n in s.split(','))
                                   for s in re.findall(r'\[([^]]+)\]', m[2]))
            payload = upper, lower, title
        else:
            x, y, *payload = m[2].split(',')
            a, b = int(x, 0), int(y, 0)
            payload = tuple(p.strip() for p in payload)
        assert scalar(a) and scalar(b) and a <= b and not a <= 0xd800 <= b
        rows.append((a, b, payload, line))
    assert len(tables) == 16 and all(tables.values())
    return tables


def properties(read, file, wanted=None):
    result = {}
    for raw in read(file):
        data = raw.split('#')[0].strip()
        if data:
            span, key = map(str.strip, data.split(';'))
            if wanted is None or key in wanted:
                ends = [int(n, 16) for n in span.split('..')]
                result.setdefault(key, []).append((ends[0], ends[-1]))
    return result


def points(rows):
    return {cp for a, b, *_ in rows for cp in range(a, b + 1)}


def reference_checks(read, props):
    # Independent UCD properties. std.unicode has neither an XID lexer nor a
    # grapheme segmenter. Exercise the same interval search on both datasets.
    def ranges(rows):
        expanded = points(rows)
        assert all(scalar(a) and scalar(b) and a <= b and not a <= 0xd800 <= b
                   for a, b in rows)
        assert all(x[1] < y[0] for x, y in zip(rows, rows[1:]))
        for cp in {c for a, b in rows for c in (a, a-1, b, b+1)}:
            assert bool(lookup(rows, cp)) == (cp in expanded)
    for name in ('XID_Start', 'XID_Continue'):
        ranges(props[name])
    start, cont = props['XID_Start'], props['XID_Continue']
    assert points(start) <= points(cont)
    for s, valid in [('A9', True), ('π_2', True), ('漢\u0301', True),
                     ('0x', False), ('\u0301a', False), ('a b', False)]:
        assert all(lookup(cont if i else start, ord(c)) for i, c in enumerate(s)) == valid

    classes = properties(read, 'auxiliary/GraphemeBreakProperty.txt')
    ep = properties(read, 'emoji/emoji-data.txt', {'Extended_Pictographic'})['Extended_Pictographic']
    all_rows = []
    for k, rows in classes.items():
        ranges(rows)
        all_rows.extend((a, b, k) for a, b in rows)
    all_rows.sort()
    assert all(x[1] < y[0] for x, y in zip(all_rows, all_rows[1:]))
    # UAX #29 extended grapheme cluster boundaries, Unicode 13 GB3..GB999.
    def boundary(seq, i):
        a, b = seq[i-1:i+1]
        if (a, b) == ('CR', 'LF'):
            return False
        if {a, b} & {'CR', 'LF', 'Control'}:
            return True
        if (a == 'L' and b in ('L', 'V', 'LV', 'LVT') or
            a in ('LV', 'V') and b in ('V', 'T') or
            a in ('LVT', 'T') and b == 'T' or
            b in ('Extend', 'ZWJ', 'SpacingMark') or a == 'Prepend'):
            return False
        if a == 'ZWJ' and b == 'EP':
            j = i - 2
            while j >= 0 and seq[j] == 'Extend':
                j -= 1
            return j < 0 or seq[j] != 'EP'
        if a == b == 'Regional_Indicator':
            j = i - 1
            while j >= 0 and seq[j] == a:
                j -= 1
            return (i - 1 - j) % 2 == 0
        return True

    count = 0
    for line in read('auxiliary/GraphemeBreakTest.txt'):
        tokens = line.split('#')[0].split()
        if tokens:
            seq = []
            for token in tokens[1::2]:
                cp = int(token, 16)
                row = lookup(all_rows, cp)
                seq.append(row[2] if row else 'EP' if lookup(ep, cp) else 'Other')
            assert ['÷'] + ['÷' if boundary(seq, i) else '×' for i in range(1, len(seq))] + ['÷'] == tokens[::2], tokens
            count += 1
    assert count > 500
    print(f'[OK] Unicode 13 reference only: XID_Start/Continue, {count} grapheme tests')


def check_unicode(text, report):
    tables = parse(text)
    def line_of(fragment, after=''):
        return text[:text.index(fragment, text.index(after))].count('\n') + 1
    def find(line, msg):
        report(SOURCE, line, msg)
    def hit(name, cp):
        return lookup(tables[name], cp) is not None

    with ZipFile(Path(__file__).with_name('ucd13.zip')) as archive:
        def read(name):
            return archive.read(name).decode('utf8').splitlines()
        props = properties(read, 'DerivedCoreProperties.txt',
                           {'Uppercase', 'Lowercase', 'Cased', 'Case_Ignorable', 'XID_Start', 'XID_Continue'})
        props.update(properties(read, 'PropList.txt', {'White_Space'}))
        reference_checks(read, props)
        simple, special, category, ccc, contextual = {}, {}, {}, {}, {}
        for line in read('UnicodeData.txt'):
            f = line.split(';')
            c = int(f[0], 16)
            if f[1].endswith(', First>'):
                first = c
            if f[2][0] in 'LN':
                category.setdefault(f[2], set()).update(range(first if f[1].endswith(', Last>') else c, c+1))
            if int(f[3]):
                ccc[c] = int(f[3])
            if any(f[12:15]):
                simple[c] = tuple(int(x, 16) if x else c for x in f[12:15])
        for line in read('SpecialCasing.txt'):
            f = [s.strip() for s in line.split('#')[0].split(';')]
            if f[0]:
                mapping = tuple(tuple(int(v, 16) for v in f[i].split()) for i in (3, 1, 2))
                if f[4]:
                    contextual[int(f[0], 16), f[4]] = mapping
                else:
                    special[int(f[0], 16)] = mapping

    def diff(name, real, expected):
        for tag, delta in [('missing', expected-real), ('extra', real-expected)]:
            if delta:
                c = min(delta)
                row = lookup(tables[name], c)
                loc = row[3] if row else line_of('let '+name+':')
                find(loc, f'{name} {tag} {len(delta)} scalars vs UCD 13, first U+{c:04X}')

    actual = {}
    for name, rows in tables.items():
        # The search path and membership are constant between consecutive
        # start/end+1 events. Compare against the entire union, even on overlaps.
        expected = points(rows)
        events = sorted({0, 0x110000} | {p for a, b, *_ in rows for p in (a, b+1)})
        found = set()
        for a, stop in zip(events, events[1:]):
            if lookup(rows, a):
                found.update(range(a, stop))
        assert found <= expected
        if found != expected:
            c = min(expected-found)
            loc = next(r[3] for r in rows if r[0] <= c <= r[1])
            find(loc, f'{name} binary search misses {len(expected-found)} listed scalars, first U+{c:04X} (search at 3218)')
        actual[name] = found
        if name in ('CASE_RANGES', 'SPECIAL_CASE_RANGES'):
            assert all(x[1] < y[0] for x, y in zip(rows, rows[1:]))

    for name, key in [('LOWER_CASE_LETTER','Ll'), ('UPPER_CASE_LETTER','Lu'),
                      ('TITLE_CASE_LETTER','Lt'), ('MODIFIER_LETTER','Lm'), ('OTHER_LETTER','Lo'),
                      ('DECIMAL_NUMBER','Nd'), ('LETTER_NUMBER','Nl'), ('OTHER_NUMBER','No')]:
        diff(name, actual[name], category[key])
    for prop in ('Upper', 'Lower'):
        name = 'OTHER_' + prop.upper() + '_CASE'
        diff(name, actual[name], points(props[prop+'case']) - category['Lu' if prop == 'Upper' else 'Ll'])
    diff('WHITE_SPACE', actual['WHITE_SPACE'], points(props['White_Space']))
    diff('CASE_IGNORABLE_RANGES', actual['CASE_IGNORABLE_RANGES'], points(props['Case_Ignorable']))
    diff('ABOVE_COMBINING_MARK_RANGES', actual['ABOVE_COMBINING_MARK_RANGES'],
         {c for c in ccc if ccc[c] == 230})
    for c in range(128):
        assert hit('LOWER_CASE_LETTER', c) == (97 <= c <= 122)
        assert hit('UPPER_CASE_LETTER', c) == (65 <= c <= 90)
        assert hit('DECIMAL_NUMBER', c) == (48 <= c <= 57)
        assert hit('WHITE_SPACE', c) == (c == 32 or 9 <= c <= 13)

    errors, full_map = {}, {}
    for c in set(simple) | set(special) | actual['CASE_RANGES'] | actual['SPECIAL_CASE_RANGES']:
        row = lookup(tables['CASE_RANGES'], c)
        sc = lookup(tables['SPECIAL_CASE_RANGES'], c)
        for k, verb in enumerate(('upper','lower','title')):
            off = row[2][k] if row else '0'
            if off == 'UPPERLOWER':
                single = row[0] + ((c-row[0]) & ~1) + (k == 1)
            elif off == 'SPECIAL_UNICODE':
                single = c
            else:
                single = c + int(off, 0)
                if not 0 <= single <= 0x10ffff:
                    single = c
            full = sc[2][k] if off == 'SPECIAL_UNICODE' and sc else (single,)
            assert scalar(single) and 1 <= len(full) <= 3 and all(map(scalar, full))
            full_map[c,k] = full
            target = simple.get(c, (c,)*3)[k]
            expected = special[c][k] if c in special else (target,)
            for mode, got, want in [('Rune', (single,), (target,)), ('String', full, expected)]:
                if got != want:
                    loc = row[3] if row else line_of('let CASE_RANGES:')
                    if off == 'SPECIAL_UNICODE':
                        loc = line_of('case caseRange.'+verb+' == SPECIAL_UNICODE => rune') if mode == 'Rune' else (sc[3] if sc else loc)
                    errors.setdefault((loc, mode, verb), []).append((c, got, want))
    for (loc, mode, verb), cases in sorted(errors.items()):
        c, got, want = min(cases)
        fmt = lambda seq: ' '.join(f'U+{v:04X}' for v in seq)
        find(loc, f'{mode} {verb} U+{c:04X} gives {fmt(got)}, expected {fmt(want)} ({len(cases)} mismatches)')

    # Contextual counterexamples. Each witness starts with a real source predicate.
    cased = set.union(*(actual[x+'_CASE_LETTER'] for x in ('UPPER','LOWER','TITLE')))
    ign = actual['CASE_IGNORABLE_RANGES']
    def final(prefix, suffix, case_set, skip):
        def near(seq):
            return next((c for c in seq if c not in skip), None) in case_set
        return near(reversed(prefix)) and not near(suffix)
    for before, after in [('Ⅰ',''), ('A',"'B"), ('A','\u0301B'), ('A',''), ('','')]:
        p, q = list(map(ord, before)), list(map(ord, after))
        if final(p, q, cased, ign) != final(p, q, points(props['Cased']), points(props['Case_Ignorable'])):
            find(line_of('private func isCased') if any(c not in cased for c in p) else line_of('private func isCaseIgnorable'),
                 f'wrong final sigma in {(before+"Σ"+after)!r} when lowercasing')
    # isDotFollow scans until CCC=0 or 230. Compare its actual predicate on
    # I + c + U+0307 with the CCC predicate, excluding c=dot itself.
    passes = actual['COMBINING_MARK_RANGES'] - actual['ABOVE_COMBINING_MARK_RANGES']
    want_pass = {c for c in ccc if ccc[c] != 230}
    for delta, reason in [(passes-want_pass, 'skips a blocker'), (want_pass-passes, 'stops early')]:
        if delta - {0x307}:
            c = min(delta - {0x307})
            find(line_of('if (!isCombiningMark(rune) ||'), f'TR/AZ I U+{c:04X} U+0307 {reason} (CCC={ccc.get(c,0)})')
    # Rune options take the SPECIAL_UNICODE branch before caseChangeForLetterI.
    dotted = lookup(tables['CASE_RANGES'], 0x130)
    if dotted[2][1] == 'SPECIAL_UNICODE' and contextual[0x130,'tr'][1] != (0x130,):
        loc = line_of('case caseRange.lower == SPECIAL_UNICODE => rune', 'func findRuneWithOption')
        find(loc, 'TR/AZ Rune lower U+0130 returns U+0130, String lower and SpecialCasing give U+0069')
    # toSpecialChange only tailors Turkish/Azeri i. LT emits both code points.
    for k in (0, 2):
        got = full_map[0x69,k] + full_map.get((0x307,k),(0x307,))
        expected = (0x49,) + contextual[0x307,'lt After_Soft_Dotted'][k]
        if got != expected:
            find(line_of('toCaseSpecialArray(rune, ct)', 'private func toSpecialChange'),
                 f'LT {("upper" if k == 0 else "title")} of i U+0307 retains dot above, expected I')
    # More_Above looks beyond all nonzero combining classes. An intervening
    # starter must block a following acute accent, even if in the mark table.
    blockers = passes - set(ccc)
    if blockers and hit('ABOVE_COMBINING_MARK_RANGES', 0x301):
        find(line_of('if (!isCombiningMark(rune))'),
             f'LT lower I U+{min(blockers):04X} U+0301 adds dot past a CCC=0 blocker')
    print(f'[OK] scanned {len(tables)} std.unicode tables, all case outputs scalar, {len(simple)} UCD simple records')
