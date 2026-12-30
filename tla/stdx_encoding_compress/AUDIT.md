# JSON, Base64, Hex and tar bounded audit

Reviewed stdx `1d65f0dedd8ab43916be029aa5b9d33a8655f8d3` at
`/tmp/wt_stdx_enc_log`. Source paths below are relative to `src/stdx/`
unless otherwise indicated. These checks run logic models in memory.
The findings are source traces. They do not depend on running Cangjie,
native code, archive extraction or filesystem operations.

## Verification results

TLC 2026.12.27.014309 (52a6ba2), Java 17, one worker. Both searches
finished with zero states left on the queue and no errors.

| Model | Generated | Distinct | Search depth | Bound |
| --- | ---: | ---: | ---: | --- |
| JsonParserState | 3,065 | 314 | 18 | 5 open containers |
| TarArchiveState | 22,400 | 13,738 | 29 | 0–3 entries, sizes 0, 1, 511, 512, 513, 1024, 1025 |

* **JSON** compares a parser with an opening-delimiter stack against a
  predictive grammar that tracks pending productions. Both must agree on
  rejection and on acceptance at EOF. Only empty containers may close
  before the first element or key. After a comma the next element or key
  is mandatory. The depth limit bounds the state space even with repeated
  members and whitespace. Lexical validity is an input to TLC.
  See `encoding/json/json_value.cj:81-83` and `encoding/json/native.cj:14`,
  `:179-191`, `:215-316` and `:318-380`.
* **Tar** compares writer offsets and reader cursors to the sum of
  `512 * (1 + ceil(size/512))` per entry. Reads consume one block, half
  the remainder rounded down, or the full remainder (including drain).
  No header can start before payload and padding finish. The writer adds
  two zero blocks. On its first end indication the reader has consumed one.
  See `compress/tar/tar_entry.cj:141-165`, `compress/tar/tar_writer.cj:56-89`
  and `compress/tar/tar_reader.cj:31-33`, `:65-98`, `:285-299`, `:335-422`.
  The model assumes successful I/O, validated sizes and an immutable archive.
  It makes no liveness claim.

On temporary copies, changing the parser's post-comma state to allow an
empty array violated `GrammarAgreement` on the token pattern `[value,]`.
Always adding the padding gap violated `WriterLayout` for size zero.
These two TLC mutations were discarded.

## Python checks

`bfs_stdx_encoding_compress.py` exited 0 in 2.28 and 3.42 seconds under a 30-second
timeout on Python 3.13.3. All 12 negative controls distinguished the changed
rule from the reference. A missed control or invariant failure exits nonzero.

| Area | Bounded evidence |
| --- | --- |
| JSON structure | 30,896 BFS edges through 10 tokens at depth 4. The 566 accepted words exactly equal a separately generated grammar. Additional texts cover literals, whitespace, mismatched delimiters, trailing input and array/object depth 99–101. |
| JSON strings | All ASCII characters raw and after a backslash, all 65,536 single UTF-16 escapes, nine surrogate pairs, malformed escapes and 9,618 quoted-string round trips with UTF-8 byte-count checks across both HTML settings. |
| JSON numbers | The scanner agrees with the RFC 8259 decimal grammar on all 137,257 strings of length 0–6 over `01.eE+-`. Separate cases exercise signed 64-bit limits, fallback, fractions, exponents and finite range. |
| Base64 and Hex | 202,993 inputs per codec. All byte strings through length 2, then lengths 3–6 over bytes 0, 1, 15, 16, 63, 64, 255. Independent encoding checks use whole-integer bit groups and hexadecimal rendering. |
| Tar | 1,111 archives of 0–3 entries over ten sizes near block boundaries, every proper prefix of one 2,560-byte archive, one low-bit flip at each of 512 header positions, octal limits, bad padding and 1,100 PAX value lengths with a second record and a GNU NUL-terminated name. |

The JSON reference uses RFC 8259 sections 2–7 with the DOM's scalar-value
policy for escaped surrogates. The grammar permits spellings such as `1e309`
that exceed the finite numeric representation. The range model uses Python
floating point and checks the decimal fast path separately. See
`encoding/json/native.cj:382-470`, `:513-583` and `:593-706` and
`encoding/json/write_buffer.cj:19-66`, `:171-194`. The DOM deliberately
extends the grammar with binary, octal and hexadecimal integer prefixes
(`encoding/json/native.cj:393-403`, `:478-510` and, from checkout root,
`doc/libs_stdx_en/encoding/json/json_package_api/encoding_json_package_classes.md:964`).
Strict rejection of `0x1` in the model is therefore a reference decision.
The suite does not claim full RFC conformance of stdx.

Base64 requires complete quartets, padding only at the end, and zero
unused low bits. The checks vary every final sextet, every byte in each
position of two quartets and short padding layouts. Hex requires complete
pairs after skipping space, tab, CR and LF. Empty input succeeds, nonempty
whitespace alone fails, and `=` has no special meaning. The model combines
the unrolled and scalar pair decoders. See
`encoding/base64/base64_string.cj:18-112`, `:125-170` and
`encoding/hex/hex_string.cj:18-117`, `:133-148`.

The tar byte model projects headers to flag, octal size and unsigned
checksum, counting bytes 148–155 as spaces. Its strict envelope requires
zero padding and exactly two terminal blocks, as emitted by this writer.
This is a writer round-trip check. The reader skips padding without checking
its contents. PAX lengths include the decimal digits, space, key, equals
sign, value and newline. GNU long-name sizes include the terminating NUL.
See `compress/tar/tar_header_buffer.cj:13-48`, `:61-116`,
`compress/tar/encode.cj:14-35`, `:59-76`, `compress/tar/parse.cj:83-106`,
`compress/tar/pax_tar_entry.cj:44-47`, `:59-117` and
`compress/tar/gnu_tar_entry.cj:24-55`. GNU base-256, general metadata
semantics, native float formatting and streaming JSON are outside the model.

The controls allow trailing commas, an extra nesting level, raw controls,
leading zeros, nonzero pad bits in each Base64 tail, a lost Hex nibble,
a skipped checksum and extra aligned padding. Two more compare the reader's
end test with the writer envelope, and one allows a dangling PAX length.

## Source findings

### [FIND] An empty leaf can exceed the JSON reader's nesting limit

`encoding/json/json_object.cj:58-62` and `:1036-1038` start compact writing
at depth zero. `encoding/json/write_buffer.cj:585-618` checks the current
depth before descending. A chain of 101 arrays ending in an empty array
visits depths 0 through 100 and can be written. Reading that output counts
the innermost opening bracket as depth 101 and fails
(`encoding/json/native.cj:253-266`). Count open containers consistently on
both paths. The Python witness also checks the neighboring lengths 100 and 102.

### [FIND] Object keys ignore the requested HTML escaping mode

`encoding/json/json_object.cj:1295-1297` and `:1343-1345` pass `htmlSafe=false`.
In `encoding/json/write_buffer.cj:222-235`, `:605-606`, `:623` and `:651-655`,
keys use the default true flag while string values inherit false. For an
ampersand as both key and value, the key becomes `\u0026` and the value
stays `&`. Decoded text is unchanged. Pass the same flag to both key writers.

### [FIND] A nonzero tar header can signal end of archive

`compress/tar/tar_header_buffer.cj:100-109` tests only the eight checksum
bytes for an all-NUL end marker. A block beginning with `a` followed by
511 NULs terminates iteration before checksum validation. A single zero
block also suffices, despite the two-block writer convention.
See `compress/tar/tar_header.cj:94-96`, `:113-119`,
`compress/tar/tar_reader.cj:65-71` and `compress/tar/tar_writer.cj:77-89`.
Check the whole first block. Treat requiring a second block as a separate
strictness choice for readers that tolerate short trailers.

### [FIND] PAX accepts a partial final length

For the bytes `6 a=b\n9`, the first record completes and the final digit
is consumed in `Length`. The final state check succeeds while the record
start still points at that digit. Require both `Length` and
`position == data.size` at EOF. See `compress/tar/tar_reader.cj:163-196`
and `:219-230`.

### [FIND] Replacing a global PAX key counts the key twice

`compress/tar/tar_reader.cj:144-160` adds every key length, then subtracts
only the old value length on replacement. Updating `k=a` to `k=b` counts
three bytes for a two-byte map. Repeated updates can reach the 32 MiB
limit ahead of the retained data. Charge the key only on insertion.

### [FIND] USTAR splits long names using a reversed slice

For `a/` followed by 99 ASCII `b` characters, separator index 1 passes
`compress/tar/ustar_tar_entry.cj:33-52` and `:55-60`. The local `name` is
assigned the one-byte left substring, then the right slice uses bounds
`2..1`. The reader joins `prefix/name`
(`compress/tar/tar_header.cj:201-207`). Use the original length for
the right bound, store the left part in the 155-byte prefix and the right
part in the 100-byte name, and allow exact fits
(`compress/tar/tar_header_buffer.cj:22-29`, `:47-48`).

## Reproduction

From the formal repository root, set `JAVA` to the Java executable and
`TLA2TOOLS_JAR` to an absolute jar path. This checkout locates TLC in
`scripts/verify_all.py:85-100`. It has no `tla/run_tla.py`.

```sh
python3 scripts/check_source_anchors.py --stdx /tmp/wt_stdx_enc_log
python3 scripts/check_source_anchors.py --stdx /tmp/wt_stdx_enc_log --no-siblings -v
cd tla/stdx_encoding_compress
timeout 30 python3 -B bfs_stdx_encoding_compress.py
(
  set -e
  mkdir .check
  scratch=$PWD/.check
  export scratch
  trap 'python3 -B -c "import shutil,os; shutil.rmtree(os.environ[\"scratch\"])"' EXIT
  cp *.cfg *.tla .check/
  cd .check
  for spec in JsonParserState TarArchiveState
  do
    "$JAVA" -XX:-UsePerfData -XX:+UseParallelGC -Xmx512m \
      -Djava.io.tmpdir="$PWD" -Duser.home="$PWD" -cp "$TLA2TOOLS_JAR" \
      tlc2.TLC -workers 1 -metadir "meta$spec" -config "$spec.cfg" "$spec.tla"
  done
)
```

All 117 symbol and pattern checks across 19 files passed. A separate
`--require-all` run with just this manifest and the unchanged checker
also passed 19/19 with no skips. The first command above exited 1 on
unrelated manifests against auto-discovered sibling repositories. With
`--no-siblings`, the stdx run passed with zero failures. Anchors check
source presence and selected constants. They cannot establish semantic equivalence.
