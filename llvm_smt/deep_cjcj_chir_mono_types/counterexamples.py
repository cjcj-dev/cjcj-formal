#!/usr/bin/env python3
"""Unmutated, bounded discrepancy queries. Kept outside the paired evidence stream."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
from engine import *
from cycles import components


def show(name, condition, **fields):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(condition)
    result = check_z3(solver)
    if result != sat:
        raise RuntimeError((name, result))
    m = solver.model()
    print(name, "SAT", *(f"{k}={m.eval(v,model_completion=True)}" for k, v in fields.items()))


# Empty type E reached twice from P. A completed visit is not an active edge.
s = body("CFFICheck", "IsStructZeroSized").need(
    "if(SameTy(ty,structTy)){return false}",
    "visited.add(structTy)",
    "IsZeroSizedTyImpl(memberTy,visited)",
)
root, left, right = bvs("root left right")
keep = "visited.remove" not in s.s
expected = And(root != left, root != right)
actual = And(root != left, root != right, Not(And(keep, left == right)))
show(
    "F1",
    And(root == 1, left == 2, expected, Not(actual)),
    parent=root,
    first=left,
    second=right,
    zero=actual,
)

# Field wrappers accepted by the recursive traversal.
field = body(R, "AddField").need("AddField(owner,arg)", "field.IsStruct()||field.IsEnum()")
wrappers = re.findall(r"fieldis(\w+Ty)\)\{for", field.s)
n = bv("length", 64)
v_edge = And(n > 0, "VArrayTy" in wrappers)
layout = body(L, "ContainsActiveEnum", "visiting:").need("ContainsActiveEnum(ty.Arg(i),visiting)")
codegen_edge = And(n > 0, "TYPE_VARRAY){returnfalse}" not in layout.s)
show(
    "F2", And(n == 1, codegen_edge, Not(v_edge)), length=n, sema_cycle=v_edge, layout_cycle=codegen_edge
)
update = body(R, "checkAndUpdateDeclTyWithNewTy").need(
    "for(typeArg in tupleTy.typeArgs)", "SameTy(typeArg,specifiedTy)", "if(!hasSpecifiedTy){return}"
)
depth = bv("tuple_depth")
reaches = And("TupleTy" in wrappers, UGT(depth, 0))
changed = Or(depth == 0, depth == 1, "checkAndUpdateDeclTyWithNewTy(" in update.s)
show("F3", And(depth == 2, reaches, Not(changed)), depth=depth, edge=reaches, rewrite=changed)

# X->A, X->B insert A before B. A->C, C->B, B->A complete a cyclic SCC.
sub = body(R, "SubGraph").need(
    "vertexOrder[left.objectId].compare", "subGraph.AddVertex(u)", "subGraph.AddArc(u,v)"
)
arc = body(R, "AddArc").need("AddVertex(u)AddVertex(v)")
assert components((1 << 2) | (1 << 7) | (1 << 3)) == 511
ordered = []
for u in [0, 1, 2]:
    if u not in ordered:
        ordered.append(u)
    v = [2, 0, 1][u]
    if "AddVertex(v)" in arc.s and v not in ordered:
        ordered.append(v)
s = body(R, "PeekEnumToBox").need("edges.values.size>maxInDegree")
b, c = bvs("Bdegree Cdegree")


def pick(order):
    best = val(0)
    winner = val(INVALID)
    for i in order:
        if not i:
            continue
        d = {1: b, 2: c}[i]
        winner = If(UGT(d, best), val(i), winner)
        best = If(UGT(d, best), d, best)
    return winner


old, new = pick([0, 1, 2]), pick(ordered)
show("F4", And(b == 1, c == 1, old != new), degree_B=b, degree_C=c, expected=old, chosen=new)

# Numeric boundaries. The sum is computed in one extra bit before comparison.
s = body(M, "GetArrayTy", "elemTy:").need("realDims+=arrayTy.dims")
outer, inner = bvs("outer inner", 64)
rank = ZeroExt(1, outer) + ZeroExt(1, inner)
show("F5", And(inner == 1, UGT(rank, 2**64 - 1)), outer=outer, inner=inner, mathematical_rank=rank)
s = body(L, "EnumLayout").need("if(hasRef||ty.row.argLen!=0)", "UInt32(size))", "size+=n")
tag = s.num(r"letsize=(\d+)\+\(unionSize")
payload = bv("payload", 64)
raw = payload + tag
width = s.num(r"LLVMInt8TypeInContext\(ctx.raw\),UInt(\d+)\(size\)")
show(
    "F6",
    And(payload == 2**32 - 4, wide(Extract(width - 1, 0, raw)) != raw),
    payload=payload,
    total=raw,
    low_bits=Extract(width - 1, 0, raw),
)

# Conditional pipeline gaps. The receiver, input arena and scope are explicit
# hypotheses, not evidence of a well-typed user program reaching these states.
s = body(V, "BindOwner").need(
    "ArenaOptKind(types,param,TypeKind.TYPE_GENERIC)", "bindings[param]=types.TypeArgument(ty,i)"
)
body(Q, "ArenaBindPattern").need(
    "return bound==actual", "ArenaOptBind(types,types.TypeArgument(pattern,i)"
)
body(V, "MergeType").need("for(id in ArenaExtensions(types,ty)){MergeMethods(")
body(Q, "ArenaExtensions").need("return types.ExtendsOf(row.defId)")
p, q, x, y = bvs("param0 param1 actual0 actual1")
mapping = Const("initial", ArraySort(BitVecSort(32), BitVecSort(32)))
after = Store(Store(mapping, p, x), q, y)
consistent = Implies(p == q, x == y)
show(
    "F7",
    And(p == 7, q == 7, x == 10, y == 11, Not(consistent), Select(after, p) != x),
    first=p,
    second=q,
    arg0=x,
    arg1=y,
    bound=Select(after, p),
    pattern_ok=consistent,
)
# A single nested generic of an extension with no prior bindings.
kind = bv("pattern_arg", 8)
leaf = bv("leaf")
nested = If(kind == K["GENERIC"], leaf, val(INVALID))
show(
    "F7b",
    And(kind == K["STRUCT"], leaf == 10, nested != leaf),
    wrapper=kind,
    needed=leaf,
    stored_or_missing=nested,
)
s = body(D, "CreateInstFuncIfPossible").need(
    "if(ArenaOptGeneric(types,signature)){return None}",
    "register(row.typeId)",
    "fn.genericParams=ArenaSpan()",
)
body(D, "RegisterType").need("ArenaOptSubstitute(types,id,bindings)")
body(Q, "ArenaOptSubstitute").need("if(row.argLen==0){return id}")
assert s.s.count("ArenaOptGeneric(") == 1
t, u, arg = bvs("T U concrete")
signature = arg  # direct mapping of the only signature leaf T
local = If(u == t, arg, u)
open_sig = oneof(signature, t, u)
show(
    "F8",
    And(t == 7, u == 8, arg == 10, Not(open_sig), oneof(local, t, u)),
    formal=t,
    local_binder=u,
    signature=signature,
    local_after=local,
)

s = body(
    "MultiTypeSubstUtils", "generateTypeMappingByArgs", "func generateTypeMappingByArgs(srcArgs"
).need("typeMapping.Put(genTy,instantiateTy)", "if(srcArgs.size!=instantiateArgs.size)")
body(G, "Instantiate").need(
    "mapping.entries.size!=params.typeParameters.size", "mapping.entries.ValueAt(i).HasGeneric()"
)
FILES["TypeSubst"] = "packages/ast/src/TypeSubst.cj"
body("TypeSubst", "TypeSubst.Put").need("entries.Set(Ptr<GenericsTy>(tyVar),ty)")
body("TypeSubst", "SubstOrderedMap.Set").need("keys[low]==key", "values[low]=value", "return")
size = If(p == q, 1, 2)
show(
    "F9",
    And(p == 7, q == 7, x == 10, y == 11, size == 1, Not(consistent)),
    map_size=size,
    actual0=x,
    actual1=y,
    stored=Select(after, p),
    pattern_ok=consistent,
)
