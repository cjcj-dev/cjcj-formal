#!/bin/bash
# Compile every repro and print the verdict. Not part of the suite run: it needs a cjc binary.
#   CANGJIE_HOME=<sdk> [CJ_RT=<dir of a matching libcangjie-runtime.so>] run_repro.sh <cjc> <scratch-dir> [name-glob]
# *_local.cj     compiled with --enable-local-mode; ACCEPTED means sema produced no error
# *_ir_local.cj  as above, and lists the allocators in the finalized LLVM IR
# others         compiled and, when that succeeds, run
CJC=${1:?cjc}; OUT=$(mkdir -p "${2:?scratch}" && cd "$2" && pwd); HERE=$(cd "$(dirname "$0")" && pwd)
: "${CANGJIE_HOME:?}"
export LD_LIBRARY_PATH=${CJ_RT:+$CJ_RT:}$CANGJIE_HOME/third_party/llvm/lib:$CANGJIE_HOME/runtime/lib/linux_x86_64_cjnative:$CANGJIE_HOME/tools/lib
for f in "$HERE"/${3:-*}.cj; do
    n=$(basename "$f" .cj); d=$OUT/$n; rm -rf "$d"; mkdir -p "$d"; cd "$d" || exit 1
    case $n in
        *_local)
            timeout 50 "$CJC" -g -Woff all --experimental --enable-local-mode --dump-ir "$f" --output-dir . -o p > log 2>&1
            ir=$(ls p_IR/0_*/0-default.ll 2>/dev/null)
            sed -i 's/\x1b\[[0-9;]*m//g' log
            if [ -n "$ir" ]; then echo "$n: ACCEPTED"; else echo "$n: REJECTED $(grep -m1 -oE '\^ .*' log)"; fi
            case $n in *_ir_local) grep -oE '@llvm\.cj\.malloc[a-z.]*object\(ptr @"[^"]*"' "$ir" | sort | uniq -c;; esac;;
        *)
            for flags in "" "-O2 --disable-reflection"; do
                timeout 50 "$CJC" $flags "$f" --output-dir . -o p > log 2>&1; rc=$?
                echo "$n [$flags]: compile rc=$rc $(sed 's/\x1b\[[0-9;]*m//g' log | grep -m1 '^error' | cut -c1-90)"
                [ $rc = 0 ] && { ./p; echo "run rc=$?"; }
            done;;
    esac
done
