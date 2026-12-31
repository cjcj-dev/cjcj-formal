"""Print a Cangjie program with N acyclic aliases whose last one expands to depth 2**(N-1).
Usage: gen_alias_chain.py N"""
import sys
n = int(sys.argv[1])
print("type A1<T> = Array<T>")
for k in range(2, n + 1):
    print(f"type A{k}<T> = A{k-1}<A{k-1}<T>>")
print("main(): Int64 { return 0 }")
