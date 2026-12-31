"""Shared contracts for library calls across the translation boundary."""
import z3 as z

STRING = '@_CNat6StringE'
HASHER = '@_CNat13DefaultHasherE'
MAP = 'Ref<@_CNac7HashMapIG_G0_E<Int64,Int32>>'
CONTAINS = '@_CNac7HashMapIliE8containsHl'
GET = '@_CNac7HashMapIliE3getHl'
WRITE = '@_CNat13DefaultHasher5writeHl'
EQUAL = {f'@_CNat6String10{kind}HRNatY0_E': kind for kind in ('equalBytes', 'sameVector')}
SIMD = z.BitVec('sdk.simd', 1)


def abstract(name, bits, *args):
    return z.Function(name, *(v.sort() for v in args), z.BitVecSort(bits))(*args)


def lookup(address, key):
    # An arbitrary option result for each receiver/key pair.
    return abstract('map.none', 1, address, key), abstract('map.payload', 32, address, key)


def write(state, word):
    return abstract('hasher.write', 64, state, word)
