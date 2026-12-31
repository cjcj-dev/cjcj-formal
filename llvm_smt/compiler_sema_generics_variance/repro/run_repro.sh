#!/bin/bash
# Compile and run the findings. Not part of the suite run: it needs a cjc binary.
#   CANGJIE_HOME=<sdk> run_repro.sh <cjc> <scratch-dir>
CJC=${1:?cjc}; OUT=$(mkdir -p "${2:?scratch}" && cd "$2" && pwd); HERE=$(cd "$(dirname "$0")" && pwd)
: "${CANGJIE_HOME:?}"
export LD_LIBRARY_PATH=$CANGJIE_HOME/third_party/llvm/lib:$CANGJIE_HOME/runtime/lib/linux_x86_64_cjnative:$CANGJIE_HOME/tools/lib
ulimit -v 40000000
build() { rm -f p; s=$(date +%s%N); timeout 20 "$CJC" "$1" --output-dir . -o p > log 2>&1; rc=$?
    echo "$2: compile rc=$rc $(( ($(date +%s%N) - s) / 1000000 ))ms $(sed 's/\x1b\[[0-9;]*m//g' log | grep -am1 '^error' | cut -c1-100)"; }
cd "$OUT" || exit 1
for f in "$HERE"/*.cj; do
    build "$f" "$(basename "$f" .cj)"
    [ -x p ] && { timeout 5 ./p 2>/dev/null; echo "  run rc=$?"; }
done
for n in 5 7 8 9 10; do python3 "$HERE/gen_alias_chain.py" $n > chain.cj; build chain.cj "alias chain $n"; done
