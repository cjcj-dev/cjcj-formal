"""Record the decoder, lexer and parser sources that the Z3 queries model."""
import hashlib
import json
from pathlib import Path
import re
import sys


def extract(std, stdx):
    files = {}

    def read(repository, root, path, *guards):
        data = (root / path).read_bytes()
        text = ' '.join(data.decode().split())
        files[f'{repository}:{path}'] = hashlib.sha256(data).hexdigest()
        for guard in guards:
            if guard not in text:
                raise ValueError(f'{path}: missing {guard}')
        return text

    ast = 'libs/std/ast/'
    read('std', std, ast + 'from_bytes.cj', 'UInt16(bytes[0]) | (UInt16(bytes[1]) << 8)',
         'getUInt16(bytes[2..])')
    read('std', std, ast + 'lex_internal.cj', 'while (isDigitOf(at(q), 16))', 'v = v * 16 +',
         'if (at(q) != 0x7D || n == 0 || n > 8)', 'UInt16(n)',
         'if (p >= src.size) { fail("unterminated block comment") }',
         "if (src[p] == b'/' && at(p + 1) == 0x2A) { depth++ p += 2")
    read('std', std, ast + 'token_cursor.cj', 'case RSHIFT_ASSIGN => (TokenKind.GT, ">", TokenKind.GE, ">=")',
         'if (head.kind == kind) { remainder = tail return head }', 'remainder = None index++')
    read('std', std, ast + 'expr_parser.cj', 'if (binding > precedence) { break }',
         'if (isNonAssociative(precedence)) { throw UnexpectedTokenException() }',
         'if (kind != TokenKind.COALESCING && kind != TokenKind.EXP) { break }',
         'valueOf(parseOperation(precedence, context, parseOperand(context)))')
    read('stdx', stdx, 'src/stdx/chir/wire.cj', 'if (pos < 0 || pos > data.size - size)',
         'bits |= UInt64(data[pos + i]) << (8 * i)', 'if (offset < 4)', 'checkSpan(data, pos + offset, 4)',
         'checkSpan(data, start, length + 1)', 'if (data[start + length] != 0)',
         'vtSize < 4 || vtSize % 2 != 0 || objSize < 4', '(vt < pos + 4 && pos < vt + vtSize)',
         'reserve((width - (used + following) % width) % width)',
         'UInt8((value >> (8 * i)) & 0xff)', 'UInt64(used + 4 - Int64(target))',
         'align(4, following: bytes.size + 1)', 'prepend(UInt64(table - tableStart), 2)')
    read('stdx', stdx, 'src/stdx/syntax/source_lexer.cj',
         'if (first < 0xc2 || first >= 0xf8 || offset + size > bytes.size)',
         'value = (value << 6) | (next & 0x3f)')
    codec = read('stdx', stdx, 'src/stdx/chir/chir_format_codec.cj', 'enum CHIRFormat_CHIRTypeKind')
    reader = read('stdx', stdx, 'src/stdx/chir/deserialize.cj', 'let lhs = getValue(operands[0])')
    kinds = re.findall(r'case CHIRTypeKind_(\w+) => \d+', codec)
    convert = reader.split('private func convertTypeKind(')[1].split('private func ')[0]
    converted = re.findall(r'CHIRTypeKind_(\w+) => TypeKind', convert)
    return {'files': files, 'type_kinds': kinds, 'converted_kinds': converted}


if __name__ == '__main__':
    data = extract(*map(Path, sys.argv[1:]))
    path = Path(__file__).with_name('snapshot.json')
    if path.exists():
        if json.loads(path.read_text()) != data:
            sys.exit('Source drift: review the decoder contracts')
        print('snapshot matches')
    else:
        path.write_text(json.dumps(data, indent=2) + '\n')
