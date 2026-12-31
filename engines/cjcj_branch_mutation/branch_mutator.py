#!/usr/bin/env python3
"""Cangjie branch mutator. With no arguments, build and run the cjcj campaign.

--scan PATH lists applicable edits as JSON Lines. --emit FILE INDEX writes one
mutated source to stdout, using the one-based index from --scan on that file.
Neither operation writes to the input tree. No third-party Python dependencies.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

SWAP = {'<': '<=', '>': '>=', '==': '!=', '&&': '||'}
SWAP.update({v: k for k, v in SWAP.items()})
LEX = re.compile(r'\s+|//[^\n]*|/\*|#+["\']|"""|\x27{3}|["\x27`]|\w+|'
                 r'<<=|>>=|<=|>=|!=|==|&&|\|\||<-|=>|->|<<|>>|.', re.S)


def tokens(src):
    """Offsets refer to untouched source, including comments and line endings."""
    pos = 0
    while pos < len(src):
        token = LEX.match(src, pos)
        s, start, pos = token[0], pos, token.end()
        if s.isspace() or s.startswith('//'):
            continue
        if s == '/*':
            depth = 1
            while depth:
                mark = re.search(r'/\*|\*/', src[pos:])
                if not mark:
                    raise ValueError('Unclosed block comment')
                depth += 1 if mark[0] == '/*' else -1
                pos += mark.end()
            continue
        if s[-1] in ('"', "'", '`'):
            end = s[::-1]
            while pos < len(src) and not src.startswith(end, pos):
                pos += 2 if len(s) == 1 and src[pos] == '\\' else 1
            if pos >= len(src):
                raise ValueError(f'Unclosed literal near offset {start}')
            pos += len(end)
            s = 'LITERAL'
        yield s, start, pos


@dataclass(frozen=True)
class Edit:
    line: int
    column: int
    kind: str
    start: int
    end: int
    replacement: str
    cond_start: int
    cond_end: int

    def apply(self, text):
        return text[:self.start] + self.replacement + text[self.end:]

    def describe(self, text):
        return dict(line=self.line, column=self.column, mutation=SWAP.get(self.kind)
                    and f'{self.kind} -> {SWAP[self.kind]}' or self.kind,
                    condition=text[self.cond_start:self.cond_end],
                    before=text[self.start:self.end], after=self.replacement,
                    edit_line=text.count('\n', 0, self.start)+1,
                    edit_column=self.start-text.rfind('\n', 0, self.start))


def discover(text):
    """Balanced if conditions. Skip patterns introducing bindings, generic
    arguments and non-standalone returns. Each edit changes one source span."""
    ts = list(tokens(text))
    t = [x[0] for x in ts]
    pairs, stack = {}, []
    for i, token in enumerate(t):
        if token in ('(', '{', '['):
            stack.append(i)
        elif token in (')', '}', ']'):
            if not stack or t[stack[-1]] != {')': '(', '}': '{', ']': '['}[token]:
                raise ValueError(f'unbalanced delimiters at {ts[i][1]}')
            pairs[stack.pop()] = i
    if stack:
        raise ValueError('unclosed delimiter')
    for i, tok in enumerate(t):
        if tok != 'if' or t[i+1:i+2] != ['(']:
            continue
        j = pairs[i+1]
        if t[j+1:j+2] != ['{'] or 'let' in t[i+2:j] or i+2 == j:
            continue
        left, right = ts[i+1][2], ts[j][1]
        start = ts[i][1]
        line = text.count('\n', 0, start)+1
        column = start-text.rfind('\n', 0, start)

        def edit(kind, replacement, a=left, b=right):
            return Edit(line, column, kind, a, b, replacement, left, right)

        cond = text[left:right]
        yield edit('negate', '!(' + cond + ')')
        for value in ('true', 'false'):
            if cond.strip() != value:
                yield edit('force ' + value, value)
        stop = pairs[j+1]
        # Require a standalone, single-return block, never an if-expression arm.
        if (t[j+2:j+3] == ['return'] and t[stop+1:stop+2] != ['else']
                and (i == 0 or t[i-1] in ('{', ';') or
                     ('\n' in text[ts[i-1][2]:start] and t[i-1] not in ('else', '=', '=>', 'return')))
                and ';' not in t[j+3:stop-1] and '{' not in t[j+3:stop]
                and (j+3 == stop or '\n' not in text[ts[j+2][2]:ts[stop-1][2]].strip())):
            yield edit('remove guard', '', start, ts[stop][2])
        generic = 0
        for k in range(i+2, j):
            op, a, b = ts[k]
            # Distinguish calls like map.get<T>(x) and nested Array<List<T>>.
            if op == '<' and (generic or (a == ts[k-1][2] and
                    re.match(r'[\w.,?<>:\s\[\]]+>\s*(?:\(|\.|\)|\[|\{|,|$)', text[b:right]))):
                generic += 1
                continue
            if generic:
                if op in ('>', '>>'):
                    generic = max(0, generic-len(op))
                continue
            if op in SWAP:
                yield edit(op, SWAP[op], a, b)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--scan', type=Path, metavar='FILE_OR_DIRECTORY')
    group.add_argument('--emit', nargs=2, metavar=('FILE', 'INDEX'))
    parser.add_argument('--jobs', type=int, default=5, help='concurrent package builds')
    args = parser.parse_args()
    if args.scan or args.emit:
        src = args.scan or Path(args.emit[0])
        if not src.exists() or args.emit and not src.is_file():
            parser.error('input must exist, --emit requires a file')
        for path in sorted(src.rglob('*.cj')) if src.is_dir() else [src]:
            text = path.read_bytes().decode()
            for n, edit in enumerate(discover(text), 1):
                if args.scan:
                    print(json.dumps(dict(file=str(path), index=n, **edit.describe(text)), ensure_ascii=False))
                elif n == int(args.emit[1]):
                    sys.stdout.write(edit.apply(text))
                    return
        if args.emit:
            parser.error('edit index out of range')
        return
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    sys.dont_write_bytecode = True
    from campaign import run
    run(discover, args.jobs)


if __name__ == '__main__':
    main()
