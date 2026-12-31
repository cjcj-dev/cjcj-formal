# Source findings

## TarGzip skips explicit cleanup when Tar throws

The two stream overloads in `stdx.compress` construct a gzip wrapper, invoke a Tar operation and then close the wrapper. The last statement is reachable only after a normal return from Tar. The source-derived witnesses reproduce the following local paths.

| Wrapper and call site | Throw site | Satisfying observations |
|---|---|---|
| `src/stdx/compress/tar_gzip.cj:53` · `TarGzip.archive` · lines 54–56 | `src/stdx/compress/tar/tar.cj:56` · `Tar.archive` | `constructed=true`, `exists(fromDir)=false`, `tar_throws=true`, `close_called=false` |
| `src/stdx/compress/tar_gzip.cj:75` · `TarGzip.extract` · lines 76–78 | `src/stdx/compress/tar/tar.cj:129` · `Tar.extract` | `constructed=true`, `exists(entryPath)=true`, `overwrite=false`, `tar_throws=true`, `close_called=false` |

The first case uses a missing input directory and a working output stream. The second assumes successful decoding of an ordinary entry and successful parent checks before encountering an already existing destination file. Neither case requires a failure in the constructor. The file overloads have their own managed file scope, which does not call the gzip wrapper's close method.

The consequence established here is loss of deterministic cleanup. `CompressOutputStream.close` calls `deflateEnd` in a finally block and `DecompressInputStream.close` calls `inflateEnd` in `src/stdx/compress/zlib/zlib_stream.cj:253,426`. The underlying objects also have finalizers in `zlib/deflate.cj:65` and `zlib/inflate.cj:61`. A permanent resource leak has not been established.

Use an exception-safe scope for each owned wrapper and preserve the original error if cleanup also throws. For compression, decide explicitly whether failure should finish a partial archive or release compressor resources without finalizing it. Keep the caller's supplied stream ownership unchanged.

The model propagates call completion along the extracted sequence, assumes successful construction, and asks whether the explicit close can be skipped. Both results are SAT on the original source. They are separate from the mutation counts. The counted contracts for these methods check preservation of the existing conditional call sequence.

## Other packages and limitations

No other source discrepancy was confirmed in the scanned packages. During generation, 97 candidate local access conditions admitted a countermodel before another contract was selected. For example, an isolated upper-bound test may admit a negative cursor when the initializer and previous loop iterations are absent. These candidates received no safety credit. A local countermodel alone does not establish that the state can be reached from a method entry. The checked properties leave other behavior open.
