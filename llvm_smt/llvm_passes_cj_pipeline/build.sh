#!/bin/bash
set -eu
cd "$(dirname "$0")"
export TMPDIR="$PWD/build" L="${CJ_LLVM_BUILD:?set CJ_LLVM_BUILD}" P="${CJCJ_ROOT:?set CJCJ_ROOT}/llvm_passes"
mkdir -p build
export FLAGS="$("$L/bin/llvm-config" --cxxflags) -I$P/include -fPIC -g0 -O0"
find "$P/lib" -name '*.cpp' -print0 | xargs -0 -P 4 -n1 bash -c 'o="build/$(basename "$1" .cpp).o"; if [[ ! -f "$o" || "$1" -nt "$o" ]]; then clang++-20 $FLAGS -c "$1" -o "$o"; fi' _
clang++-20 -shared -fuse-ld=lld build/*.o -o build/cj.so
"$L/bin/opt" -load-pass-plugin="$PWD/build/cj.so" -passes=cj-barrier-opt -disable-output "$P/testcases/cj-barrier-opt-leaf-cse.ll"
